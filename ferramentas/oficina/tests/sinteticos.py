import numpy as np
from PIL import Image, ImageDraw, ImageFont

import superres


def verdade(w=240, h=140):
    im = Image.new("L", (w, h), 30)
    d = ImageDraw.Draw(im)
    d.text((10, 10), "IP101GR", fill=200, font=ImageFont.truetype("arialbd.ttf", 22))
    d.text((10, 50), "2115H31 PD3650", fill=190, font=ImageFont.truetype("arial.ttf", 15))
    d.text((10, 85), "0123456789 BB8", fill=190, font=ImageFont.truetype("arial.ttf", 15))
    return np.asarray(im, np.float32)


def quadros_lr(n=12, desloc=1.5, rot=0.3, w=240, h=140):
    return [np.clip(q, 0, 255).astype(np.uint8) for q in superres.simula(verdade(w, h), n, 2, desloc=desloc, rot=rot)]


def rgb(cinza):
    return np.repeat(cinza[..., None], 3, axis=2)


def nv12(cinza):
    h, w = cinza.shape
    return cinza.tobytes() + bytes([128]) * (w * h // 2)


def ruido(n=12, w=120, h=70, semente=5):
    rng = np.random.default_rng(semente)
    return [rng.integers(0, 256, (h, w)).astype(np.uint8) for _ in range(n)]
