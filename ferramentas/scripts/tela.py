"""Geometria da tela da estação: orientação do monitor, janela do vídeo e EDID (puro, testado no PC).

orientacao = graus em que o monitor foi girado no sentido horário (0 horizontal, 90 vertical,
180 horizontal reversa, 270 vertical reversa). A interface é desenhada no tamanho lógico (o que a
pessoa vê) e o buffer físico (1280x720, como o painel) leva o conteúdo girado o mesmo tanto no
sentido anti-horário: Pillow ROTATE_90 / ffmpeg transpose=2 para 90.
"""
from PIL import Image

ORIENTACOES = (0, 90, 180, 270)
NOMES = {0: "horizontal", 90: "vertical", 180: "horizontal reversa", 270: "vertical reversa"}
FISICO = (1280, 720)
_GIRO = {90: Image.ROTATE_90, 180: Image.ROTATE_180, 270: Image.ROTATE_270}
FILTRO_FFMPEG = {0: None, 90: "transpose=2", 180: "hflip,vflip", 270: "transpose=1"}

# (número no driver disp, nome, largura, altura, Hz, entrelaçado) — sunxi_display2.h do BSP 4.9
MODOS = [
    (2, "480p", 720, 480, 60, False), (3, "576p", 720, 576, 50, False),
    (4, "720p50", 1280, 720, 50, False), (5, "720p60", 1280, 720, 60, False),
    (6, "1080i50", 1920, 1080, 50, True), (7, "1080i60", 1920, 1080, 60, True),
    (9, "1080p50", 1920, 1080, 50, False), (10, "1080p60", 1920, 1080, 60, False),
    (0x1B, "1080p30", 1920, 1080, 30, False), (0x1C, "2160p30", 3840, 2160, 30, False),
]
VIC_PARA_MODO = {2: 2, 3: 2, 17: 3, 18: 3, 19: 4, 4: 5, 20: 6, 5: 7, 31: 9, 16: 10, 34: 0x1B, 95: 0x1C}


def modo(numero):
    return next((m for m in MODOS if m[0] == numero), None)


def dims_logicas(orientacao):
    return (FISICO[1], FISICO[0]) if orientacao in (90, 270) else FISICO


def para_fisico(img, orientacao):
    return img if orientacao == 0 else img.transpose(_GIRO[orientacao])


def para_logico(img, orientacao):
    """Desfaz para_fisico (usado pelo print da tela, que lê o buffer físico)."""
    return img if orientacao == 0 else img.transpose(_GIRO[(360 - orientacao) % 360])


def gira_nv12(y, uv, w, h, orientacao):
    """Gira um quadro NV12 (planos Y e UV de w x h) como para_fisico: o Y como "L" e o UV como pares
    "LA" (um par U,V por pixel de croma). Em C (Pillow): ~1 ms por quadro 640x480 na box."""
    if orientacao == 0:
        return y, uv
    g = _GIRO[orientacao]
    return (Image.frombytes("L", (w, h), y).transpose(g).tobytes(),
            Image.frombytes("LA", (w // 2, h // 2), uv).transpose(g).tobytes())


def retangulo_fisico(x, y, w, h, orientacao, dims):
    """O retângulo lógico (x, y, w, h) depois de girado como em para_fisico, numa imagem de tamanho dims."""
    lw, lh = dims
    if orientacao == 90:
        return y, lw - (x + w), h, w
    if orientacao == 180:
        return lw - (x + w), lh - (y + h), w, h
    if orientacao == 270:
        return lh - (y + h), x, h, w
    return x, y, w, h


def quadro_tela(img_w, img_h, orientacao):
    return (img_h, img_w) if orientacao in (90, 270) else (img_w, img_h)


def _cabe(w, h, area_w, area_h):
    """(x, y, w, h) de um retângulo w:h ampliado para caber, centralizado, em area_w x area_h."""
    if w * area_h >= h * area_w:
        ew, eh = area_w, area_w * h // w
    else:
        ew, eh = area_h * w // h, area_h
    return (area_w - ew) // 2, (area_h - eh) // 2, ew, eh


def janela_video(img_w, img_h, recorte, orientacao, tela_w, tela_h):
    """(janela física na tela, recorte no quadro girado). recorte = (x0, y0, cw, ch) na imagem."""
    x0, y0, cw, ch = recorte
    lw, lh = (tela_h, tela_w) if orientacao in (90, 270) else (tela_w, tela_h)
    janela = retangulo_fisico(*_cabe(int(cw), int(ch), lw, lh), orientacao, (lw, lh))
    return janela, retangulo_fisico(x0, y0, int(cw), int(ch), orientacao, (img_w, img_h))


def area_video_logica(img_w, img_h, orientacao):
    return _cabe(img_w, img_h, *dims_logicas(orientacao))


def quebra_linhas(texto, medir, largura, sep="  ·  "):
    """Linhas que cabem na largura (medir(texto) -> largura). Quebra primeiro nos separadores " · " e,
    num trecho que sozinho não cabe, entre as palavras. Uma palavra maior que a largura fica inteira."""
    linhas, atual = [], ""
    for trecho in texto.split(sep):
        junto = atual + sep + trecho if atual else trecho
        if medir(junto) <= largura:
            atual = junto
            continue
        if atual:
            linhas.append(atual)
        atual = ""
        for palavra in trecho.split(" "):
            junto = atual + " " + palavra if atual else palavra
            if atual and medir(junto) > largura:
                linhas.append(atual)
                atual = palavra
            else:
                atual = junto
    if atual:
        linhas.append(atual)
    return linhas


# ---------------------------------------------------------------- EDID
def _soma_ok(bloco):
    return len(bloco) == 128 and sum(bloco) % 256 == 0


def le_edid(dados):
    """Fabricante, nome, modo nativo (w, h, Hz) e VICs da extensão CEA; None se o EDID não vale."""
    b = bytes(dados)
    if len(b) < 128 or b[:8] != bytes([0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0]) or not _soma_ok(b[:128]):
        return None
    f = int.from_bytes(b[8:10], "big")
    fabricante = "".join(chr(64 + ((f >> s) & 0x1F)) for s in (10, 5, 0))
    nativo, nome = None, ""
    for d in (54, 72, 90, 108):
        t = b[d:d + 18]
        pclk = int.from_bytes(t[0:2], "little") * 10000
        if pclk and nativo is None:
            hact, hbl = t[2] | (t[4] >> 4) << 8, t[3] | (t[4] & 0xF) << 8
            vact, vbl = t[5] | (t[7] >> 4) << 8, t[6] | (t[7] & 0xF) << 8
            nativo = (hact, vact, round(pclk / ((hact + hbl) * (vact + vbl))))
        elif not pclk and t[3] == 0xFC:
            nome = t[5:18].split(b"\n")[0].decode("ascii", "replace").strip()
    vics, yuv444 = [], False
    if len(b) >= 256 and b[126] >= 1 and b[128] == 0x02 and _soma_ok(b[128:256]):
        ext, i = b[128:256], 4
        yuv444 = bool(ext[3] & 0x20)                  # CEA: o monitor aceita YCbCr 4:4:4
        while i < max(4, ext[2]):
            tag, n = ext[i] >> 5, ext[i] & 0x1F
            if tag == 2:
                vics += [v & 0x7F for v in ext[i + 1:i + 1 + n]]
            i += 1 + n
    return {"fabricante": fabricante, "nome": nome, "nativo": nativo, "vics": vics, "yuv444": yuv444}


def cor_auto(edid, boot):
    """Cor da saída no automático: sem EDID fica a do boot; com EDID, YUV444 só se o monitor declara
    (sem a extensão CEA o monitor é DVI e só entende RGB)."""
    if not edid:
        return boot
    return "yuv444" if edid.get("yuv444") else "rgb"


MODOS_EMERGENCIA = (10, 5, 2)          # sem EDID, HOME 5x percorre 1080p60 -> 720p60 -> 480p


def proximo_modo_emergencia(atual):
    if atual in MODOS_EMERGENCIA:
        return MODOS_EMERGENCIA[(MODOS_EMERGENCIA.index(atual) + 1) % len(MODOS_EMERGENCIA)]
    return MODOS_EMERGENCIA[0]


def escolhe_modo(edid, atual):
    """Melhor modo progressivo do driver para o monitor; sem EDID (ou sem candidato), fica o atual."""
    if not edid or not edid.get("nativo"):
        return atual
    nw, nh, nhz = edid["nativo"]
    aceitos = {VIC_PARA_MODO[v] for v in edid["vics"] if v in VIC_PARA_MODO}
    cands = [m for m in MODOS if not m[5] and m[2] <= nw and m[3] <= nh and m[4] <= 60
             and (m[0] in aceitos if aceitos else m[4] <= nhz)]
    return max(cands, key=lambda m: (m[2] * m[3], m[4]))[0] if cands else atual
