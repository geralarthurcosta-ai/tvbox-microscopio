"""Liga uma camada do display engine da Allwinner (driver disp2, kernel BSP 4.9) a um buffer.

Sem o hwcomposer do Android, nenhuma camada fica ativa e a tela fica preta. Este script
configura a camada pelo ioctl DISP_LAYER_SET_CONFIG (0x47) do /dev/disp. O layout das
structs foi copiado de include/video/sunxi_display2.h do BSP 4.9 do H616 (sun50iw9).

Uso:
  disp_layer.py fb      [--tela WxH]   liga o /dev/graphics/fb0 (ARGB8888) em tela cheia
  disp_layer.py off                    desliga a camada 0 do canal 0
"""
import argparse
import ctypes as C
try:
    import fcntl
except ImportError:       # no PC só se testam as estruturas
    fcntl = None
import os
import struct

DISP_LAYER_SET_CONFIG = 0x47
FBIOGET_FSCREENINFO = 0x4602
FBIOGET_VSCREENINFO = 0x4600

DISP_FORMAT_ARGB_8888 = 0x00
DISP_BT709 = 0x101
LAYER_MODE_BUFFER = 0


class Rect(C.Structure):
    _fields_ = [("x", C.c_int), ("y", C.c_int), ("width", C.c_uint), ("height", C.c_uint)]


class RectSz(C.Structure):
    _fields_ = [("width", C.c_uint), ("height", C.c_uint)]


class Rect64(C.Structure):
    _fields_ = [("x", C.c_longlong), ("y", C.c_longlong), ("width", C.c_longlong), ("height", C.c_longlong)]


class FbInfo(C.Structure):
    _fields_ = [
        ("addr", C.c_ulonglong * 3),
        ("size", RectSz * 3),
        ("align", C.c_uint * 3),
        ("format", C.c_int),
        ("color_space", C.c_int),
        ("trd_right_addr", C.c_uint * 3),
        ("pre_multiply", C.c_bool),
        ("crop", Rect64),
        ("flags", C.c_int),
        ("scan", C.c_int),
    ]


class ColorOrFb(C.Union):
    _fields_ = [("color", C.c_uint), ("fb", FbInfo)]


class LayerInfo(C.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("mode", C.c_int),
        ("zorder", C.c_ubyte),
        ("alpha_mode", C.c_ubyte),
        ("alpha_value", C.c_ubyte),
        ("screen_win", Rect),
        ("b_trd_out", C.c_bool),
        ("out_trd_mode", C.c_int),
        ("u", ColorOrFb),
        ("id", C.c_uint),
    ]


class LayerConfig(C.Structure):
    _fields_ = [("info", LayerInfo), ("enable", C.c_bool), ("channel", C.c_uint), ("layer_id", C.c_uint)]


def fb_info(caminho: str):
    fd = os.open(caminho, os.O_RDWR)
    try:
        fix = fcntl.ioctl(fd, FBIOGET_FSCREENINFO, bytes(80))
        var = fcntl.ioctl(fd, FBIOGET_VSCREENINFO, bytes(160))
    finally:
        os.close(fd)
    smem_start, = struct.unpack_from("<Q", fix, 16)          # char id[16]; unsigned long smem_start
    # arm64: smem_len@24 type@28 type_aux@32 visual@36 xpan@40 ypan@42 ywrap@44 (+2 pad) line_length@48
    line_length, = struct.unpack_from("<I", fix, 48)
    xres, yres, xv, yv, xoff, yoff, bpp = struct.unpack_from("<7I", var, 0)
    return smem_start, line_length, xres, yres, yoff, bpp


DISP_SHADOW_PROTECT = 0x0D

_disp_fd = None


def _disp() -> int:
    global _disp_fd
    if _disp_fd is None:
        _disp_fd = os.open("/dev/disp", os.O_RDWR)
    return _disp_fd


# ---------------------------------------------------------------- dispositivo de saída (HDMI)
DISP_DEVICE_SET_CONFIG = 0x14
DISP_DEVICE_GET_CONFIG = 0x15
SAIDA_HDMI = 4
COR = {"rgb": 0, "yuv444": 1, "yuv422": 2}
FAIXA = {"auto": 0, "completa": 1, "limitada": 2}


class ConfigDispositivo(C.Structure):
    """struct disp_device_config: os 10 campos conhecidos e folga para as variantes do BSP."""
    _fields_ = [(n, C.c_uint) for n in ("type", "mode", "format", "bits", "eotf", "cs", "dvi_hdmi", "range",
                                         "scan", "aspect_ratio")] + [("reservado", C.c_uint * 22)]


def le_dispositivo(tela: int = 0) -> ConfigDispositivo:
    cfg = ConfigDispositivo()
    fcntl.ioctl(_disp(), DISP_DEVICE_GET_CONFIG, (C.c_ulong * 4)(tela, C.addressof(cfg), 0, 0))
    return cfg


def aplica_dispositivo(cfg: ConfigDispositivo, tela: int = 0) -> None:
    fcntl.ioctl(_disp(), DISP_DEVICE_SET_CONFIG, (C.c_ulong * 4)(tela, C.addressof(cfg), 0, 0))


def aplica(cfg: LayerConfig, tela: int = 0) -> None:
    """Aplica a configuração de forma atômica.

    Com DISP_SHADOW_PROTECT ligado, o driver não copia os registradores-sombra para o hardware
    no meio da atualização. A troca acontece inteira no próximo vsync. Sem isso, o display engine
    acumulava erros (dezenas por segundo) e a saída HDMI perdia quadros.
    """
    fd = _disp()
    fcntl.ioctl(fd, DISP_SHADOW_PROTECT, (C.c_ulong * 4)(tela, 1, 0, 0))
    try:
        fcntl.ioctl(fd, DISP_LAYER_SET_CONFIG, (C.c_ulong * 4)(tela, C.addressof(cfg), 1, 0))
    finally:
        fcntl.ioctl(fd, DISP_SHADOW_PROTECT, (C.c_ulong * 4)(tela, 0, 0, 0))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("acao", choices=["fb", "off"])
    ap.add_argument("--tela", default="1920x1080")
    a = ap.parse_args()
    tw, th = (int(v) for v in a.tela.split("x"))

    cfg = LayerConfig()
    cfg.channel, cfg.layer_id = 0, 0
    if a.acao == "off":
        cfg.enable = False
        aplica(cfg)
        print("camada desligada")
        return

    addr, pitch, w, h, yoff, bpp = fb_info("/dev/graphics/fb0")
    print(f"fb0: phys=0x{addr:x} pitch={pitch} {w}x{h} yoffset={yoff} bpp={bpp}")
    i = cfg.info
    i.mode = LAYER_MODE_BUFFER
    i.zorder, i.alpha_mode, i.alpha_value = 0, 1, 255
    i.screen_win = Rect(0, 0, tw, th)
    i.fb.addr[0] = addr + yoff * pitch
    i.fb.size[0] = RectSz(pitch // (bpp // 8), h)
    i.fb.align[0] = 4
    i.fb.format = DISP_FORMAT_ARGB_8888
    i.fb.color_space = DISP_BT709
    i.fb.crop = Rect64(0, 0, w << 32, h << 32)
    cfg.enable = True
    aplica(cfg)
    print(f"camada canal 0 / layer 0 ligada ao fb0, janela {tw}x{th}")


if __name__ == "__main__":
    main()
