import json
import zlib
from pathlib import Path

import cv2
import numpy as np

import superres

MARGEM = 16
MINIMO_USADOS = 4


class FiltroErro(Exception):
    pass


def le_rajada(dados, meta):
    info = json.loads(Path(meta).read_text(encoding="utf-8"))
    w, h = info["w"], info["h"]
    tam = w * h * 3 // 2
    bruto = zlib.decompress(Path(dados).read_bytes())
    quadros = [cv2.cvtColor(np.frombuffer(bruto, np.uint8, tam, k * tam).reshape(h * 3 // 2, w), cv2.COLOR_YUV2RGB_NV12)
               for k in range(len(bruto) // tam)]
    return quadros, info


def pole(rgb):
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    luz = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply(lab[..., 0])
    lab[..., 0] = cv2.addWeighted(luz, 1.5, cv2.GaussianBlur(luz, (0, 0), 1.0), -0.5, 0)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)


def _caixa(recorte, w, h):
    x0, y0, cw, ch = recorte
    return max(x0, MARGEM), max(y0, MARGEM), min(x0 + cw, w - MARGEM), min(y0 + ch, h - MARGEM)


def _brilho(rgb, brilho):
    desloc = (brilho - 50) * 12 // 5
    if not desloc:
        return rgb
    ycc = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb)
    ycc[..., 0] = np.clip(ycc[..., 0].astype(np.int16) + desloc, 0, 255).astype(np.uint8)
    return cv2.cvtColor(ycc, cv2.COLOR_YCrCb2RGB)


def como_na_tela(rgb, info):
    return _brilho(rgb, info["tela"].get("brilho", 50))


def filtra(quadros_rgb, info, fator=2, progresso=None):
    avisa = progresso or (lambda camada: None)
    h, w = quadros_rgb[0].shape[:2]
    caixa = _caixa(info["tela"]["recorte"], w, h)
    saida, si = superres.super_resolve(quadros_rgb, caixa, fator, progresso=avisa)
    if si["usados"] < MINIMO_USADOS:
        raise FiltroErro("a peça saiu do enquadramento" if si["fora"] >= len(quadros_rgb) / 2 else "a peça mexeu demais")
    avisa("polimento")
    saida = como_na_tela(pole(saida), info)
    return saida, {"fator": fator, "n": len(quadros_rgb), "usados": si["usados"], "cobertura": si["cobertura"],
                   "desloc_max": round(float(si["desloc_max"]), 2), "caixa": [int(v) for v in caixa]}
