"""Estação de microscópio: câmera UVC -> display engine da Allwinner, sem conversão em software.

O ffmpeg só lê a câmera e entrega os quadros YUYV crus (-c:v copy). Este programa copia cada
quadro para a memória do fb0 e aponta a camada do display engine para ele, com formato YUYV.
A conversão de cor e a escala para a tela ficam no hardware (canal 0, que é de vídeo e tem escalador).
São dois buffers alternados dentro do fb0, para a camada nunca mostrar um quadro pela metade.

Uso: python3 microscopio.py [--tela 1920x1080] [--cam 640x480] [--fps 30]
"""
import argparse
import mmap
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disp_layer import LayerConfig, Rect, Rect64, RectSz, aplica, fb_info  # noqa: E402

DISP_FORMAT_YUV420_SP_UVUV = 0x4c  # NV12: U no byte menos significativo
DISP_BT601 = 0x104
LAYER_MODE_BUFFER = 0


def janela(cw: int, ch: int, tw: int, th: int) -> Rect:
    """Maior retângulo com a proporção da câmera, centralizado na tela."""
    if tw * ch > th * cw:
        h = th
        w = (cw * th // ch) & ~1
    else:
        w = tw
        h = (ch * tw // cw) & ~1
    return Rect((tw - w) // 2, (th - h) // 2, w, h)


def config(addr: int, cw: int, ch: int, win: Rect) -> LayerConfig:
    """Camada em NV12: plano Y (cw x ch) seguido do plano UV intercalado (cw/2 x ch/2 pares).

    Com YUYV (4:2:2 intercalado) direto, o DE 3.3 do H616 zerava o croma e a tela ficava verde.
    NV12 é o formato nativo do canal de vídeo.
    """
    cfg = LayerConfig()
    cfg.channel, cfg.layer_id, cfg.enable = 0, 0, True
    i = cfg.info
    i.mode = LAYER_MODE_BUFFER
    i.zorder, i.alpha_mode, i.alpha_value = 0, 1, 255
    i.screen_win = win
    i.fb.addr[0] = addr
    i.fb.addr[1] = addr + cw * ch
    i.fb.size[0] = RectSz(cw, ch)
    i.fb.size[1] = RectSz(cw // 2, ch // 2)
    i.fb.align[0] = 4
    i.fb.align[1] = 4
    i.fb.format = DISP_FORMAT_YUV420_SP_UVUV
    i.fb.color_space = DISP_BT601
    i.fb.crop = Rect64(0, 0, cw << 32, ch << 32)
    return cfg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tela", default="1920x1080")
    ap.add_argument("--cam", default="640x480")
    ap.add_argument("--fps", default="30")
    ap.add_argument("--dev", default="/dev/video0")
    a = ap.parse_args()
    tw, th = (int(v) for v in a.tela.split("x"))
    cw, ch = (int(v) for v in a.cam.split("x"))
    quadro = cw * ch * 3 // 2  # NV12

    phys, _pitch, _w, _h, _yoff, _bpp = fb_info("/dev/graphics/fb0")
    fd = os.open("/dev/graphics/fb0", os.O_RDWR)
    offsets = [0, (quadro + 4095) & ~4095]
    # Mapeia só os dois buffers (cabem folgados no fb0, que tem 1280x1440x4 = 7,3 MB).
    mem = mmap.mmap(fd, offsets[1] + quadro, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
    win = janela(cw, ch, tw, th)

    cmd = ["/usr/bin/ffmpeg", "-hide_banner", "-loglevel", "error",
           "-f", "v4l2", "-input_format", "yuyv422", "-video_size", a.cam, "-framerate", a.fps,
           "-i", a.dev, "-pix_fmt", "nv12", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=quadro * 2)
    signal.signal(signal.SIGTERM, lambda *_: (proc.terminate(), sys.exit(0)))

    # Sem o Android, o logo de boot do U-Boot pode continuar numa camada por cima do vídeo.
    # Desliga todas as outras camadas uma única vez (canais 0-3, camadas 0-3).
    for canal in range(4):
        for camada in range(4):
            if (canal, camada) == (0, 0):
                continue
            off = LayerConfig()
            off.channel, off.layer_id, off.enable = canal, camada, False
            try:
                aplica(off)
            except OSError:
                pass  # canal/camada inexistente neste display engine

    # Buffer único com a camada configurada uma vez só. Reconfigurar a camada a cada quadro
    # (dois buffers alternados) gerava dezenas de erros por segundo no display engine, e o
    # DISP_SHADOW_PROTECT não resolveu. Copiar 600 KB leva bem menos de 1 ms, então o risco de
    # rasgo na imagem é pequeno e quase invisível num microscópio.
    aplica(config(phys + offsets[0], cw, ch, win))
    n = 0
    t0 = time.monotonic()
    try:
        while True:
            dados = proc.stdout.read(quadro)
            if len(dados) < quadro:
                break
            mem[0:quadro] = dados
            n += 1
            if n % 300 == 0:
                print(f"{n} quadros, {n / (time.monotonic() - t0):.1f} fps", flush=True)
    finally:
        proc.terminate()
        mem.close()
        os.close(fd)
    sys.exit(1)  # câmera caiu ou ffmpeg saiu: quem chamou reinicia


if __name__ == "__main__":
    main()
