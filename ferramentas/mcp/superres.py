"""Super-resolução por vários quadros (a parte do "DLSS" que traz detalhe real, sem rede neural).

Cada quadro de 640x480 amostra a peça numa posição um pouco diferente (tremor da bancada, toque de
leve). Com o deslocamento de cada quadro medido com precisão de fração de pixel, as amostras de todos
caem em pontos diferentes de uma grade 2x (ou 3x) mais fina, e a imagem é reconstruída nela:

  1. Registro: correlação de fase (chute) e ECC euclidiano (translação + rotação, subpixel) contra o
     quadro mais nítido, só na região de interesse. Quadros que não casam bem são descartados.
  2. Reconstrução: cada pixel de cada quadro é "carimbado" na posição dele na grade fina (bilinear),
     e a convolução normalizada (gaussiana) preenche entre as amostras.
  3. Retroprojeção iterativa (IBP): simula cada quadro a partir da estimativa (borra como o pixel do
     sensor + óptica, reamostra na posição do quadro) e devolve o erro para a grade. Desfaz o borrão
     da integração do pixel sem inventar detalhe: só converge para o que os quadros mostram.

Sem deslocamento entre quadros não há ganho (sai a média, mais lisa). A cobertura de fase diz quanto
da grade fina os deslocamentos realmente preencheram.

A luminância passa pela super-resolução; a cor vem da média alinhada, ampliada (o croma da câmera já
é de meia resolução e o olho lê forma pela luminância).
"""
import math

import cv2
import numpy as np

ECC_MIN = 0.80               # correlação mínima do ECC para o quadro entrar


def _cinza(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)


def _nitidez(g):
    return float(cv2.Laplacian(g, cv2.CV_32F)[1:-1, 1:-1].var())


def registra(cinzas, caixa, margem=16, ref=0):
    """Alinha cada quadro ao de referência (o primeiro, o mais perto da captura que escolheu a região).

    1. Grosso: correlação de fase no quadro inteiro reduzido. Se a placa escorregar, o recorte de cada
       quadro acompanha esse deslocamento e a região não sai do enquadramento.
    2. Fino: ECC euclidiano (translação + rotação, subpixel) no recorte, a partir do resíduo do grosso.

    Devolve (ref, recorte_ref, alinhados, fora). recorte_ref = (x0, y0, x1, y1) da região com margem no
    quadro de referência; alinhados = [(indice, W 2x3, cc, (ox, oy))], com o recorte do quadro em
    recorte_ref + (ox, oy) e W levando coordenadas do recorte de referência para as desse recorte
    (convenção do cv2.findTransformECC); fora = quadros em que a região saiu do quadro."""
    h, w = cinzas[0].shape
    x0, y0, x1, y1 = caixa
    rx0, ry0 = max(0, x0 - margem), max(0, y0 - margem)
    rx1, ry1 = min(w, x1 + margem), min(h, y1 + margem)
    reduzidos = [cv2.resize(g, (w // 2, h // 2), interpolation=cv2.INTER_AREA) for g in cinzas]
    janela_q = cv2.createHanningWindow(reduzidos[0].shape[::-1], cv2.CV_32F)
    modelo = cinzas[ref][ry0:ry1, rx0:rx1]
    janela = cv2.createHanningWindow(modelo.shape[::-1], cv2.CV_32F)
    criterio = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 80, 1e-6)
    saida, fora = [], 0
    for k, g in enumerate(cinzas):
        if k == ref:
            saida.append((k, np.float32([[1, 0, 0], [0, 1, 0]]), 1.0, (0, 0)))
            continue
        (gx, gy), _ = cv2.phaseCorrelate(reduzidos[ref], reduzidos[k], janela_q)
        gx, gy = gx * 2, gy * 2
        if x0 + gx < 0 or y0 + gy < 0 or x1 + gx > w or y1 + gy > h:
            fora += 1                                     # a própria região saiu do quadro
            continue
        # Até meia margem o fino resolve sozinho; acima, a janela acompanha o deslocamento, presa dentro
        # do quadro (perto da borda, o que falta do grosso fica para o fino).
        ox, oy = (0, 0) if math.hypot(gx, gy) < margem / 2 else (int(round(gx)), int(round(gy)))
        ox, oy = min(max(ox, -rx0), w - rx1), min(max(oy, -ry0), h - ry1)
        c = g[ry0 + oy:ry1 + oy, rx0 + ox:rx1 + ox]
        (dx, dy), _ = cv2.phaseCorrelate(modelo, c, janela)
        W = np.float32([[1, 0, dx], [0, 1, dy]])
        try:
            cc, W = cv2.findTransformECC(modelo, c, W, cv2.MOTION_EUCLIDEAN, criterio, None, 3)
        except cv2.error:
            continue
        if cc >= ECC_MIN:
            saida.append((k, W, float(cc), (ox, oy)))
    return ref, (rx0, ry0, rx1, ry1), saida, fora


def recortes(imagens, recorte_ref, alinhados):
    """Recorte de cada quadro alinhado, já deslocado pelo alinhamento grosso: {indice: array}."""
    rx0, ry0, rx1, ry1 = recorte_ref
    return {k: imagens[k][ry0 + oy:ry1 + oy, rx0 + ox:rx1 + ox] for k, _, _, (ox, oy) in alinhados}


def _posicoes_hr(W, forma, fator):
    """Posição, na grade fina do recorte de referência, de cada pixel do recorte do quadro."""
    h, w = forma
    v, u = np.mgrid[0:h, 0:w].astype(np.float32)
    A, t = W[:, :2].astype(np.float64), W[:, 2].astype(np.float64)
    Ai = np.linalg.inv(A)
    pu, pv = u - t[0], v - t[1]
    x = Ai[0, 0] * pu + Ai[0, 1] * pv
    y = Ai[1, 0] * pu + Ai[1, 1] * pv
    return ((x + 0.5) * fator - 0.5).astype(np.float32), ((y + 0.5) * fator - 0.5).astype(np.float32)


def _carimbos(pos, pesos, forma_hr):
    """Índices e pesos bilineares de todas as amostras na grade fina, um par por canto, calculados uma vez
    (as posições não mudam entre as iterações). Canto fora da grade: índice 0 com peso 0."""
    H, Wd = forma_hr
    cantos = []
    for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        idxs, wts = [], []
        for k, (X, Y) in pos.items():
            x0, y0 = np.floor(X), np.floor(Y)
            fx, fy = X - x0, Y - y0
            xi, yi = x0.astype(np.int64) + dx, y0.astype(np.int64) + dy
            wb = (fx if dx else 1 - fx) * (fy if dy else 1 - fy) * pesos[k]
            ok = (xi >= 0) & (xi < Wd) & (yi >= 0) & (yi < H)
            idxs.append(np.where(ok, yi * Wd + xi, 0).ravel())
            wts.append(np.where(ok, wb, 0).ravel())
        cantos.append((np.concatenate(idxs), np.concatenate(wts).astype(np.float64)))
    return cantos


def _soma(cantos, valores, forma_hr):
    H, Wd = forma_hr
    acc = np.zeros(H * Wd)
    for idx, w in cantos:
        acc += np.bincount(idx, weights=w * valores, minlength=H * Wd)
    return acc.reshape(H, Wd)


def reconstroi(cortes, alinhados, fator=2, iteracoes=30, sigma_psf=None, sigma_carimbo=None):
    """Luminância na grade fina a partir dos recortes (float32) e dos alinhamentos de registra()."""
    h, w = next(iter(cortes.values())).shape
    H, Wd = h * fator, w * fator
    # Alisamento entre amostras: 0,3 x fator. Mais largo apaga o detalhe que os deslocamentos trazem;
    # mais estreito deixa buracos e a retroprojeção diverge (medido no teste sintético).
    sig_carimbo = sigma_carimbo if sigma_carimbo is not None else 0.3 * fator
    # Borrão suposto (pixel do sensor + óptica): 0,4 x fator. Não dá para medir pelos quadros (imagem
    # mais nítida com borrão maior gera os mesmos quadros), e supor maior que o real cria halos que
    # parecem traço. No teste sintético, 0,4 nunca ficou abaixo do Lanczos, mesmo com o borrão real
    # 30% menor ou 55% maior.
    sig_psf = sigma_psf if sigma_psf is not None else 0.4 * fator
    pos = {a[0]: _posicoes_hr(a[1], (h, w), fator) for a in alinhados}
    cantos = _carimbos(pos, {a[0]: a[2] for a in alinhados}, (H, Wd))
    wt = cv2.GaussianBlur(_soma(cantos, 1.0, (H, Wd)), (0, 0), sig_carimbo)
    divisor = np.maximum(wt, 1e-6)

    def projeta(valores):
        return cv2.GaussianBlur(_soma(cantos, valores, (H, Wd)), (0, 0), sig_carimbo) / divisor

    hr = projeta(np.concatenate([cortes[k].astype(np.float64).ravel() for k in pos]))
    for _ in range(iteracoes):
        borrado = cv2.GaussianBlur(hr.astype(np.float32), (0, 0), sig_psf)
        erros = np.concatenate([(cortes[k] - cv2.remap(borrado, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)).ravel()
                                for k, (X, Y) in pos.items()])
        hr = hr + projeta(erros)
    return np.clip(hr, 0, 255).astype(np.float32), wt


def cobertura(alinhados, fator):
    """Fração das fator x fator fases subpixel da grade fina que algum quadro ocupou."""
    fases = {(int(round(a[1][0, 2] * fator)) % fator, int(round(a[1][1, 2] * fator)) % fator) for a in alinhados}
    return len(fases) / (fator * fator)


def super_resolve(quadros_rgb, caixa, fator=2, iteracoes=30, progresso=None):
    """quadros_rgb: lista de HxWx3 uint8 (mesmo tamanho); caixa: (x0, y0, x1, y1) em pixels no primeiro
    quadro. Devolve (imagem RGB uint8 da caixa ampliada fator x, info). progresso(etapa), se dado, é
    chamado com "registro", "reconstrucao" e "media" antes de cada etapa."""
    avisa = progresso or (lambda etapa: None)
    cinzas = [_cinza(q) for q in quadros_rgb]
    avisa("registro")
    ref, rec, alinhados, fora = registra(cinzas, caixa)
    rx0, ry0, rx1, ry1 = rec
    avisa("reconstrucao")
    y_hr, _ = reconstroi(recortes(cinzas, rec, alinhados), alinhados, fator, iteracoes)
    avisa("media")
    # cor: média alinhada no recorte, ampliada
    h, w = ry1 - ry0, rx1 - rx0
    soma = np.zeros((h, w, 3), np.float64)
    for k, corte in recortes(quadros_rgb, rec, alinhados).items():
        W = next(a[1] for a in alinhados if a[0] == k)
        soma += cv2.warpAffine(corte.astype(np.float32), W, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                               borderMode=cv2.BORDER_REFLECT)
    media = np.clip(soma / len(alinhados), 0, 255).astype(np.uint8)
    ycc = cv2.cvtColor(cv2.resize(media, (w * fator, h * fator), interpolation=cv2.INTER_CUBIC), cv2.COLOR_RGB2YCrCb)
    ycc[..., 0] = np.clip(y_hr + 0.5, 0, 255).astype(np.uint8)
    rgb = cv2.cvtColor(ycc, cv2.COLOR_YCrCb2RGB)
    x0, y0, x1, y1 = caixa
    rgb = rgb[(y0 - ry0) * fator:(y1 - ry0) * fator, (x0 - rx0) * fator:(x1 - rx0) * fator]
    deslocs = [math.hypot(ox + W[0, 2], oy + W[1, 2]) for _, W, _, (ox, oy) in alinhados]
    rot = [abs(math.degrees(math.atan2(W[1, 0], W[0, 0]))) for _, W, _, _ in alinhados]
    info = {"quadros": len(quadros_rgb), "usados": len(alinhados), "fora": fora, "referencia": ref,
            "cobertura": cobertura(alinhados, fator), "desloc_max": max(deslocs), "rot_max": max(rot),
            "cc_min": min(a[2] for a in alinhados)}
    return rgb, info


# ---------------------------------------------------------------- teste sintético
def simula(verdade, n, fator, desloc=1.5, rot=0.3, ruido=1.5, semente=1, psf=None, transformacoes=None):
    """Quadros de baixa resolução de uma imagem de alta (cinza float), com deslocamentos e rotação
    aleatórios, borrão do pixel e ruído. O quadro 0 fica sem deslocamento. Se 'transformacoes' for
    uma lista, recebe a transformação verdadeira de cada quadro em coordenadas de baixa resolução
    (a mesma convenção de registra(): quadro(W x) = referência(x))."""
    rng = np.random.default_rng(semente)
    H, W = verdade.shape
    psf = psf if psf is not None else 0.45 * fator
    saida = []
    for k in range(n):
        dx, dy = (0.0, 0.0) if k == 0 else rng.uniform(-desloc, desloc, 2) * fator
        ang = 0.0 if k == 0 else rng.uniform(-rot, rot)
        M = cv2.getRotationMatrix2D((W / 2, H / 2), ang, 1.0)
        M[:, 2] += (dx, dy)
        if transformacoes is not None:          # alta -> baixa: x_hr = (x + 0.5) f - 0.5
            S = np.array([[fator, 0, 0.5 * fator - 0.5], [0, fator, 0.5 * fator - 0.5], [0, 0, 1]])
            transformacoes.append((np.linalg.inv(S) @ np.vstack([M, [0, 0, 1]]) @ S)[:2])
        img = cv2.warpAffine(verdade, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        img = cv2.GaussianBlur(img, (0, 0), psf)
        lr = cv2.resize(img, (W // fator, H // fator), interpolation=cv2.INTER_AREA)
        lr = lr + rng.normal(0, ruido, lr.shape)
        saida.append(np.clip(lr, 0, 255).astype(np.float32))
    return saida


def psnr(a, b):
    return 10 * math.log10(255 ** 2 / max(float(np.mean((a.astype(np.float64) - b) ** 2)), 1e-9))
