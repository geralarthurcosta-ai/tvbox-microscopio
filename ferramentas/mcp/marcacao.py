"""Acha o chip e as linhas da marcação no quadro, sem mandar imagem para o Claude.

1. Chip: a maior região retangular escura e de cor longe da dominante (a da máscara da placa), com
   fechamento e abertura morfológicos e retângulo mínimo com preenchimento alto.
2. Texto: traços claros sobre o topo escuro do chip (top-hat branco, que tira o fundo e os reflexos
   largos), limiar de Otsu dentro do chip.
3. Linhas: perfil de projeção dos traços (soma por linha ou por coluna); cada linha de texto é uma
   faixa entre vales. As duas direções são testadas (o quadro chega em pé, então o texto pode estar na
   vertical), e fica a de faixas mais marcadas.
"""
import cv2
import numpy as np

AREA_CHIP_MIN = 0.02         # fração do quadro
PREENCHIMENTO_MIN = 0.70     # área do contorno / área do retângulo mínimo


def acha_chip(rgb):
    """(x0, y0, x1, y1) do chip em pixels, ou None.

    O brilho não separa o chip da placa (o topo do chip e a máscara verde ficam parecidos no cinza),
    mas a cor separa: a cor dominante do quadro é a da máscara, e o encapsulamento (preto ou cinza)
    fica longe dela no plano a*b* do Lab. Serigrafia e ilhas também ficam longe, mas são claras, e
    saem pelo limite de brilho."""
    lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (0, 0), 2), cv2.COLOR_RGB2LAB).astype(np.float32)
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    dist = np.hypot(a - np.median(a), b - np.median(b))
    _, longe = cv2.threshold(np.clip(dist * 4, 0, 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    _, claro = cv2.threshold(L.astype(np.uint8), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    escuro = cv2.bitwise_not(claro)
    # Com o chip ocupando a maior parte do quadro (zoom óptico nele), a cor dominante passa a ser a do
    # próprio chip e a cor não o separa mais. Aí vale só o brilho: o topo do chip é o escuro.
    return _maior_retangulo(cv2.bitwise_and(longe, escuro)) or _maior_retangulo(escuro)


def _maior_retangulo(mascara):
    """Maior região quase retangular da máscara, depois de fechar o texto e tirar trilhas, ou None.
    Região que toca as quatro bordas é a cena, não um chip."""
    h, w = mascara.shape
    k = max(5, min(h, w) // 40)
    elem = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    mascara = cv2.morphologyEx(mascara, cv2.MORPH_CLOSE, elem)     # fecha os traços claros do texto
    mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, elem)      # tira trilhas e ruído
    contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    melhor = None
    for c in contornos:
        area = cv2.contourArea(c)
        if area < AREA_CHIP_MIN * h * w:
            continue
        (_, _), (rw, rh), _ = cv2.minAreaRect(c)
        if rw * rh == 0 or area / (rw * rh) < PREENCHIMENTO_MIN:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        if x <= 1 and y <= 1 and x + bw >= w - 1 and y + bh >= h - 1:
            continue
        if melhor is None or area > melhor[0]:
            melhor = (area, cv2.boundingRect(c))
    if melhor is None:
        return None
    x, y, bw, bh = melhor[1]
    return x, y, x + bw, y + bh


def _faixas(perfil, minimo):
    """Trechos contíguos do perfil acima de 20% do máximo (as linhas), sem os de menos de 'minimo' px."""
    if perfil.max() <= 0:
        return []
    acima = perfil > 0.2 * perfil.max()
    faixas, ini = [], None
    for i, v in enumerate(list(acima) + [False]):
        if v and ini is None:
            ini = i
        elif not v and ini is not None:
            if i - ini >= minimo:
                faixas.extend(_parte(perfil, ini, i, minimo))
            ini = None
    return faixas


def _parte(perfil, ini, fim, minimo):
    """Parte a faixa no vale interno mais fundo, se ele ficar abaixo de metade do menor dos picos dos
    dois lados (duas linhas próximas, ou o chip um pouco inclinado, não chegam a 20% do máximo)."""
    if fim - ini < 2 * minimo:
        return [(ini, fim)]
    v = ini + minimo + int(np.argmin(perfil[ini + minimo:fim - minimo]))
    if perfil[v] < 0.5 * min(perfil[ini:v].max(), perfil[v:fim].max()):
        return _parte(perfil, ini, v, minimo) + _parte(perfil, v, fim, minimo)
    return [(ini, fim)]


def acha_linhas(cinza, chip):
    """Linhas de texto dentro do chip: (orientacao, [(x0, y0, x1, y1) em pixels do quadro]).

    Perfil de projeção da máscara dos traços: somando por linha (texto na horizontal) ou por coluna
    (na vertical), cada linha de texto vira uma faixa separada por vales. Fica a direção em que as
    faixas são mais marcadas (maior variação do perfil)."""
    x0, y0, x1, y1 = chip
    m = max(3, int(0.09 * min(x1 - x0, y1 - y0)))            # fora as ilhas e os pinos da borda
    roi = cinza[y0 + m:y1 - m, x0 + m:x1 - m]
    if min(roi.shape) < 16:
        return "horizontal", []
    k = max(9, (min(roi.shape) // 8) | 1)
    topo = cv2.morphologyEx(roi, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    _, tracos = cv2.threshold(cv2.GaussianBlur(topo, (3, 3), 0), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    tracos = cv2.morphologyEx(tracos, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0
    perfis = {"horizontal": tracos.sum(axis=1).astype(np.float32), "vertical": tracos.sum(axis=0).astype(np.float32)}
    marcado = {o: float(p.std() / (p.mean() + 1e-6)) for o, p in perfis.items()}
    orient = max(marcado, key=marcado.get)
    perfil = np.convolve(perfis[orient], np.ones(3) / 3, mode="same")
    saida = []
    for ini, fim in _faixas(perfil, 4):
        faixa = tracos[ini:fim, :] if orient == "horizontal" else tracos[:, ini:fim].T
        cols = np.nonzero(faixa.sum(axis=0))[0]
        if len(cols) < 4:
            continue
        a, b = int(cols[0]), int(cols[-1]) + 1
        folga = max(2, (fim - ini) // 4)
        if orient == "horizontal":
            caixa = (a - folga, ini - folga, b + folga, fim + folga)
        else:
            caixa = (ini - folga, a - folga, fim + folga, b + folga)
        saida.append((x0 + m + caixa[0], y0 + m + caixa[1], x0 + m + caixa[2], y0 + m + caixa[3]))
    return orient, saida


def localiza(rgb):
    """Chip e linhas num quadro RGB. Devolve {"chip", "orientacao", "linhas"} em pixels (ou chip None)."""
    cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = cinza.shape
    chip = acha_chip(rgb)
    isolado = chip is not None
    if not isolado:                       # chip enchendo o quadro: as linhas são procuradas nele todo
        chip = (0, 0, w, h)
    orient, linhas = acha_linhas(cinza, chip)
    linhas = [(max(0, int(a)), max(0, int(b)), min(w, int(c)), min(h, int(d))) for a, b, c, d in linhas]
    # Faixa colada na borda do chip costuma ser a fileira de pinos. Sem chip isolado, a borda é a do
    # quadro e o texto também chega perto dela: aí só conta a faixa fina (pinos), não a linha de texto.
    alts = [(d - b) if orient == "horizontal" else (c - a) for a, b, c, d in linhas]
    borda = []
    for (a, b, c, d), alt in zip(linhas, alts):
        dist = min(b - chip[1], chip[3] - d) if orient == "horizontal" else min(a - chip[0], chip[2] - c)
        borda.append(dist < 1.5 * alt if isolado else dist < 2 * alt and alt < 0.6 * max(alts))
    return {"chip": chip if isolado else None, "orientacao": orient, "linhas": linhas, "borda": borda}
