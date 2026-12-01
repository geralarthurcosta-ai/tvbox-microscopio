from pathlib import Path

import pytest
from PIL import Image

import tela

DADOS = Path(__file__).parent / "dados"
LG = (DADOS / "edid-lg-ultragear.bin").read_bytes()


def _edid(w, h, hz, nome="TESTE"):
    """EDID mínimo (só o bloco 0): cabeçalho, fabricante, um detailed timing e o nome."""
    b = bytearray(128)
    b[0:8] = bytes([0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0])
    b[8:10] = (0x1E6D).to_bytes(2, "big")
    b[18], b[19] = 1, 3
    hb, vb = 160, 45
    pclk = round((w + hb) * (h + vb) * hz / 10000)
    d = 54
    b[d:d + 2] = pclk.to_bytes(2, "little")
    b[d + 2], b[d + 3], b[d + 4] = w & 0xFF, hb & 0xFF, ((w >> 8) << 4) | (hb >> 8)
    b[d + 5], b[d + 6], b[d + 7] = h & 0xFF, vb & 0xFF, ((h >> 8) << 4) | (vb >> 8)
    n = 72
    b[n + 3] = 0xFC
    b[n + 5:n + 18] = (nome.encode() + b"\n").ljust(13, b" ")
    b[127] = (-sum(b[:127])) % 256
    return bytes(b)


def test_dims():
    assert tela.dims_logicas(0) == (1280, 720) == tela.dims_logicas(180)
    assert tela.dims_logicas(90) == (720, 1280) == tela.dims_logicas(270)


@pytest.mark.parametrize("o", tela.ORIENTACOES)
def test_para_fisico_tamanho(o):
    assert tela.para_fisico(Image.new("RGBA", tela.dims_logicas(o)), o).size == (1280, 720)


@pytest.mark.parametrize("o, canto", [(0, (0, 0)), (90, (0, 719)), (180, (1279, 719)), (270, (1279, 0))])
def test_pixel_do_canto(o, canto):
    img = Image.new("RGB", tela.dims_logicas(o))
    img.putpixel((0, 0), (255, 0, 0))
    assert tela.para_fisico(img, o).getpixel(canto) == (255, 0, 0)


@pytest.mark.parametrize("o", tela.ORIENTACOES)
def test_retangulo_ida_e_volta(o):
    lw, lh = tela.dims_logicas(o)
    x, y, w, h = 100, 40, 300, 120
    img = Image.new("L", (lw, lh))
    img.paste(255, (x, y, x + w, y + h))
    fis = tela.para_fisico(img, o)
    assert fis.getbbox() == (lambda r: (r[0], r[1], r[0] + r[2], r[1] + r[3]))(
        tela.retangulo_fisico(x, y, w, h, o, (lw, lh)))


def test_quadro_tela():
    assert tela.quadro_tela(480, 640, 0) == (480, 640) and tela.quadro_tela(480, 640, 90) == (640, 480)


def test_janela_deitado_igual_a_hoje():
    assert tela.janela_video(480, 640, (0, 0, 480, 640), 0, 1920, 1080)[0] == (555, 0, 810, 1080)
    assert tela.janela_video(640, 480, (0, 0, 640, 480), 0, 1920, 1080)[0] == (240, 0, 1440, 1080)


def test_janela_em_pe_enche_a_largura():
    j, r = tela.janela_video(480, 640, (0, 0, 480, 640), 90, 1920, 1080)
    assert j == (240, 0, 1440, 1080) and r == (0, 0, 640, 480)


@pytest.mark.parametrize("o", tela.ORIENTACOES)
def test_recorte_com_zoom_nas_4(o):
    img = Image.new("L", (480, 640))
    img.paste(255, (0, 0, 240, 320))                 # o canto que o zoom 2 mostra
    _, r = tela.janela_video(480, 640, (0, 0, 240, 320), o, 1920, 1080)
    girado = tela.para_fisico(img, o) if o == 0 else img.transpose(
        {90: Image.ROTATE_90, 180: Image.ROTATE_180, 270: Image.ROTATE_270}[o])
    assert girado.getbbox() == (r[0], r[1], r[0] + r[2], r[1] + r[3])


def test_area_video():
    assert tela.area_video_logica(480, 640, 0) == (370, 0, 540, 720)
    assert tela.area_video_logica(480, 640, 90) == (0, 160, 720, 960)
    assert tela.area_video_logica(640, 480, 270) == (0, 370, 720, 540)


def test_edid_lg():
    e = tela.le_edid(LG)
    assert e["fabricante"] == "GSM" and e["nome"] == "LG ULTRAGEAR"
    assert e["nativo"][:2] == (1920, 1080) and 140 <= e["nativo"][2] <= 146
    assert 16 in e["vics"]


def test_edid_zerado_e_soma_errada():
    assert tela.le_edid(bytes(128)) is None and tela.le_edid(b"") is None
    ruim = bytearray(LG)
    ruim[20] ^= 0xFF
    assert tela.le_edid(bytes(ruim)) is None


def test_edid_sintetico():
    e = tela.le_edid(_edid(1280, 720, 60))
    assert e["nativo"] == (1280, 720, 60) and e["nome"] == "TESTE" and e["vics"] == []


def test_escolhe_modo():
    assert tela.escolhe_modo(tela.le_edid(LG), atual=10) == 10
    assert tela.escolhe_modo(None, atual=5) == 5
    assert tela.escolhe_modo(tela.le_edid(_edid(1280, 720, 60)), atual=10) == 5
    assert tela.escolhe_modo(tela.le_edid(_edid(1920, 1080, 50)), atual=5) == 9


@pytest.mark.parametrize("o", tela.ORIENTACOES)
def test_gira_nv12(o):
    w, h = 8, 6
    y = bytes(range(w * h))
    uv = bytes((i * 2) % 256 for i in range(w * h // 2))      # pares (U, V) por pixel de croma
    gy, guv = tela.gira_nv12(y, uv, w, h, o)
    esperado_y = tela.para_fisico(Image.frombytes("L", (w, h), y), o)
    assert gy == esperado_y.tobytes()
    gw, gh = tela.quadro_tela(w, h, o)
    plano = Image.frombytes("LA", (gw // 2, gh // 2), guv)
    original = Image.frombytes("LA", (w // 2, h // 2), uv)
    assert plano.tobytes() == tela.para_fisico(original, o).tobytes()


@pytest.mark.parametrize("o", tela.ORIENTACOES)
def test_para_logico_desfaz(o):
    img = Image.new("RGB", (40, 30))
    img.putpixel((3, 2), (255, 0, 0))
    assert tela.para_logico(tela.para_fisico(img, o), o).tobytes() == img.tobytes()


def test_quebra_linhas():
    q = lambda t, w: tela.quebra_linhas(t, len, w)
    assert q("curto", 20) == ["curto"]
    assert q("OK faz  ·  MENU fecha  ·  VOLTAR sobe", 22) == ["OK faz  ·  MENU fecha", "VOLTAR sobe"]
    assert q("uma frase comprida sem separador nenhum", 16) == ["uma frase", "comprida sem", "separador nenhum"]
    assert all(len(l) <= 16 for l in q("aviso  ·  uma parte comprida demais para caber  ·  fim", 16))
    assert q("palavragigantesemespaco", 5) == ["palavragigantesemespaco"]


def test_cor_pelo_edid():
    assert tela.le_edid(LG)["yuv444"] is True                 # HDMI com extensão CEA e YCbCr 4:4:4
    assert tela.le_edid(_edid(1280, 720, 60))["yuv444"] is False   # sem extensão: DVI, só RGB
    assert tela.cor_auto(tela.le_edid(LG), "boot") == "yuv444"
    assert tela.cor_auto(tela.le_edid(_edid(1280, 720, 60)), "boot") == "rgb"
    assert tela.cor_auto(None, "boot") == "boot"


def test_emergencia_sem_edid_percorre_modos():
    assert [tela.proximo_modo_emergencia(m) for m in (10, 5, 2, 9)] == [5, 2, 10, 10]
