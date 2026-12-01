"""Controle da saída de vídeo (HDMI) do display engine Allwinner (disp2, BSP 4.9).

Uso:
  disp_saida.py info                  mostra a configuração atual da saída
  disp_saida.py reset [--modo 10]     desliga e religa a saída HDMI no modo dado (10 = 1080p60)
  disp_saida.py rgb [--modo 10]       religa em RGB faixa cheia (para adaptador HDMI-VGA)

Modos (enum disp_tv_mode): 4=720p50 5=720p60 9=1080p50 10=1080p60
VGA via HDMI: 0x50=640x480 0x51=800x600 0x52=1024x768 0x41=1280x1024
"""
import argparse
import ctypes as C
import fcntl
import os
import time

DISP_DEVICE_SWITCH = 0x0F
DISP_DEVICE_SET_CONFIG = 0x14
DISP_DEVICE_GET_CONFIG = 0x15
DISP_OUTPUT_TYPE_NONE = 0
DISP_OUTPUT_TYPE_HDMI = 4


class DeviceConfig(C.Structure):
    _fields_ = [(n, C.c_uint) for n in (
        "type", "mode", "format", "bits", "eotf", "cs", "dvi_hdmi", "range", "scan", "aspect_ratio", "reserve1")]


def ioctl(fd, cmd, *args):
    return fcntl.ioctl(fd, cmd, (C.c_ulong * 4)(*args, *([0] * (4 - len(args)))))


def le_config(fd) -> DeviceConfig:
    cfg = DeviceConfig()
    ioctl(fd, DISP_DEVICE_GET_CONFIG, 0, C.addressof(cfg))
    return cfg


def mostra(cfg: DeviceConfig) -> str:
    return " ".join(f"{n}={getattr(cfg, n):#x}" for n, _ in DeviceConfig._fields_)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("acao", choices=["info", "reset", "rgb"])
    ap.add_argument("--modo", type=lambda s: int(s, 0), default=10)
    a = ap.parse_args()
    fd = os.open("/dev/disp", os.O_RDWR)
    try:
        atual = le_config(fd)
        print("antes:", mostra(atual))
        if a.acao == "info":
            return
        ioctl(fd, DISP_DEVICE_SWITCH, 0, DISP_OUTPUT_TYPE_NONE, 0)
        time.sleep(0.5)
        if a.acao == "reset":
            ioctl(fd, DISP_DEVICE_SWITCH, 0, DISP_OUTPUT_TYPE_HDMI, a.modo)
        else:
            novo = DeviceConfig.from_buffer_copy(atual)
            novo.type, novo.mode = DISP_OUTPUT_TYPE_HDMI, a.modo
            novo.format = 0      # DISP_CSC_TYPE_RGB
            novo.cs = 0x100      # DISP_GBR
            novo.range = 1       # 0-255
            novo.bits = 0        # 8 bits
            ioctl(fd, DISP_DEVICE_SET_CONFIG, 0, C.addressof(novo))
        time.sleep(1)
        print("depois:", mostra(le_config(fd)))
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
