import cv2
import numpy as np
import pytest

import rajadas
import superres
from nucleo import filtro
from sinteticos import nv12, quadros_lr, rgb, ruido, verdade


def _info(w, h, brilho=50):
    return {"n": 12, "tela": {"recorte": [0, 0, w, h], "brilho": brilho}}


def test_ganho_sobre_lanczos(monkeypatch):
    monkeypatch.setattr(filtro, "pole", lambda x: x)
    lr = quadros_lr()
    h, w = lr[0].shape
    saida, rel = filtro.filtra([rgb(q) for q in lr], _info(w, h))
    x0, y0, x1, y1 = rel["caixa"]
    alvo = verdade()[y0 * 2:y1 * 2, x0 * 2:x1 * 2]
    lan = cv2.resize(lr[0].astype(np.float32), (w * 2, h * 2), interpolation=cv2.INTER_LANCZOS4)[y0 * 2:y1 * 2, x0 * 2:x1 * 2]
    y = cv2.cvtColor(saida, cv2.COLOR_RGB2GRAY).astype(np.float32)
    assert y.shape == alvo.shape
    assert superres.psnr(y, alvo) - superres.psnr(lan, alvo) > 2.5
    assert rel["usados"] >= 10 and rel["fator"] == 2 and rel["n"] == 12


def test_pecas_soltas_viram_erro():
    qs = ruido()
    with pytest.raises(filtro.FiltroErro, match="mexeu|enquadramento"):
        filtro.filtra([rgb(q) for q in qs], _info(120, 70))


def test_polimento_sem_halo():
    img = np.full((100, 200), 60, np.float32)
    img[:, 100:] = 190
    img = cv2.GaussianBlur(img, (0, 0), 1.5).astype(np.uint8)
    out = cv2.cvtColor(filtro.pole(rgb(img)), cv2.COLOR_RGB2GRAY).astype(int)
    esq, dir_ = int(np.median(out[:, :80])), int(np.median(out[:, 120:]))
    assert out[:, :97].max() <= esq + 12
    assert out[:, 103:].min() >= dir_ - 12


def test_progresso_em_ordem():
    eventos = []
    lr = quadros_lr()
    h, w = lr[0].shape
    filtro.filtra([rgb(q) for q in lr], _info(w, h), progresso=eventos.append)
    assert eventos == ["registro", "reconstrucao", "media", "polimento"]


def test_brilho_da_tela():
    lr = quadros_lr()
    h, w = lr[0].shape
    a, _ = filtro.filtra([rgb(q) for q in lr], _info(w, h, 50))
    b, _ = filtro.filtra([rgb(q) for q in lr], _info(w, h, 60))
    dif = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY).mean() - cv2.cvtColor(a, cv2.COLOR_RGB2GRAY).mean()
    assert 18 < dif < 26


def test_le_rajada(tmp_path):
    foto = tmp_path / "P" / "0001_x.png"
    foto.parent.mkdir()
    foto.write_bytes(b"png")
    cinza = np.tile(np.arange(480, dtype=np.uint8), (640, 1))
    rajadas.grava(str(foto), [nv12(cinza)] * 24, {"n": 24, "w": 480, "h": 640, "formato": "nv12"})
    dados, meta = rajadas.caminhos(str(foto))
    quadros, info = filtro.le_rajada(dados, meta)
    assert len(quadros) == 24 and quadros[0].shape == (640, 480, 3) and info["n"] == 24
    assert abs(int(quadros[0][10, 200, 1]) - round((200 - 16) * 255 / 219)) <= 2
