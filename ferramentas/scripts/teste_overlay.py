"""Teste da camada de sobreposição (ARGB) por cima do vídeo do microscópio.

Desenha uma retícula e um texto num buffer 1280x720 dentro da memória do fb0 (a partir de 1 MiB,
depois dos buffers de vídeo) e liga o canal 2 / camada 0 do display engine, com transparência por
pixel, escalado para 1920x1080. Uso: python3 teste_overlay.py [off]
"""
import mmap
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, "/root")
from disp_layer import LayerConfig, Rect, Rect64, RectSz, aplica, fb_info  # noqa: E402

W, H = 1280, 720
OFF = 1 << 20  # 1 MiB
CANAL = 2

cfg = LayerConfig()
cfg.channel, cfg.layer_id = CANAL, 0
if len(sys.argv) > 1 and sys.argv[1] == "off":
    cfg.enable = False
    aplica(cfg)
    print("overlay desligado")
    sys.exit()

img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
cx, cy = W // 2, H // 2
verde = (64, 196, 170, 255)
d.line([(cx - 60, cy), (cx - 12, cy)], fill=verde, width=3)
d.line([(cx + 12, cy), (cx + 60, cy)], fill=verde, width=3)
d.line([(cx, cy - 60), (cx, cy - 12)], fill=verde, width=3)
d.line([(cx, cy + 12), (cx, cy + 60)], fill=verde, width=3)
d.ellipse([cx - 150, cy - 150, cx + 150, cy + 150], outline=(236, 239, 242, 160), width=2)
fonte = ImageFont.truetype("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", 30)
d.rounded_rectangle([20, 20, 460, 76], radius=10, fill=(20, 23, 27, 190))
d.text((36, 30), "Lab Arthur · teste de camada", font=fonte, fill=(236, 239, 242, 255))

phys = fb_info("/dev/graphics/fb0")[0]
fd = os.open("/dev/graphics/fb0", os.O_RDWR)
mem = mmap.mmap(fd, OFF + W * H * 4, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
mem[OFF:OFF + W * H * 4] = img.tobytes("raw", "BGRA")

i = cfg.info
i.mode = 0
i.zorder, i.alpha_mode, i.alpha_value = 1, 0, 255  # alfa por pixel
i.screen_win = Rect(0, 0, 1920, 1080)
i.fb.addr[0] = phys + OFF
i.fb.size[0] = RectSz(W, H)
i.fb.align[0] = 4
i.fb.format = 0x00  # ARGB8888 (bytes B,G,R,A na memória)
i.fb.color_space = 0x101
i.fb.crop = Rect64(0, 0, W << 32, H << 32)
cfg.enable = True
aplica(cfg)
print("overlay ligado no canal", CANAL)
