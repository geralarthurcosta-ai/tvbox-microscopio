import cv2
import numpy as np

import superres
from sinteticos import quadros_lr


def _carimba_antigo(acc, peso, X, Y, valores, p):
    H, Wd = acc.shape
    x0, y0 = np.floor(X).astype(np.int64), np.floor(Y).astype(np.int64)
    fx, fy = X - x0, Y - y0
    for dx, dy, wb in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = x0 + dx, y0 + dy
        ok = (xi >= 0) & (xi < Wd) & (yi >= 0) & (yi < H)
        idx = (yi[ok] * Wd + xi[ok]).ravel()
        wv = (wb[ok] * p).ravel()
        acc += np.bincount(idx, weights=wv * valores[ok].ravel(), minlength=H * Wd).reshape(H, Wd)
        peso += np.bincount(idx, weights=wv, minlength=H * Wd).reshape(H, Wd)


def _reconstroi_antigo(cortes, alinhados, fator=2, iteracoes=30):
    h, w = next(iter(cortes.values())).shape
    H, Wd = h * fator, w * fator
    sig_carimbo, sig_psf = 0.3 * fator, 0.4 * fator
    pos = {a[0]: superres._posicoes_hr(a[1], (h, w), fator) for a in alinhados}
    pesos = {a[0]: a[2] for a in alinhados}

    def projeta(erros):
        acc, wt = np.zeros((H, Wd)), np.zeros((H, Wd))
        for k, (X, Y) in pos.items():
            _carimba_antigo(acc, wt, X, Y, erros[k], pesos[k])
        acc = cv2.GaussianBlur(acc, (0, 0), sig_carimbo)
        wt = cv2.GaussianBlur(wt, (0, 0), sig_carimbo)
        return acc / np.maximum(wt, 1e-6), wt

    hr, wt = projeta({k: cortes[k].astype(np.float64) for k in pos})
    for _ in range(iteracoes):
        borrado = cv2.GaussianBlur(hr.astype(np.float32), (0, 0), sig_psf)
        erros = {k: cortes[k] - cv2.remap(borrado, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
                 for k, (X, Y) in pos.items()}
        corr, _ = projeta(erros)
        hr = hr + corr
    return np.clip(hr, 0, 255).astype(np.float32), wt


def test_reconstroi_igual_ao_antigo():
    lr = [q.astype(np.float32) for q in quadros_lr()]
    h, w = lr[0].shape
    _, rec, al, _ = superres.registra(lr, (16, 16, w - 16, h - 16))
    cortes = superres.recortes(lr, rec, al)
    novo, wt_novo = superres.reconstroi(cortes, al, 2)
    antigo, wt_antigo = _reconstroi_antigo(cortes, al, 2)
    assert np.abs(novo - antigo).max() < 0.05
    assert np.allclose(wt_novo, wt_antigo, atol=1e-4)
