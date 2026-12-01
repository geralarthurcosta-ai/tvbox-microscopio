import pytest

import mapa_botoes
import teclado


@pytest.mark.parametrize("n, sel, topo, esperado", [
    (5, 4, 0, 0),        # lista curta: nunca rola
    (12, 0, 0, 0),
    (12, 7, 0, 0),       # último visível
    (12, 8, 0, 1),       # desce um
    (12, 11, 1, 4),      # fim da lista
    (12, 0, 4, 0),       # laço: do último para o primeiro
    (12, 11, 0, 4),      # laço: do primeiro para o último
    (12, 5, 4, 4),       # dentro da janela: não mexe
    (12, 3, 4, 3),       # sobe um
])
def test_janela_menu(n, sel, topo, esperado):
    assert mapa_botoes.janela_menu(n, sel, topo, 8) == esperado


def _t(txt="", alvo=None):
    return {"txt": txt, "alvo": len(txt) if alvo is None else alvo}


def test_digita_no_fim_e_troca_no_meio():
    t = _t("abc")
    teclado.digita(t, "d", 10)
    assert (t["txt"], t["alvo"]) == ("abcd", 4)
    t["alvo"] = 1
    teclado.digita(t, "X", 10)
    assert (t["txt"], t["alvo"]) == ("aXcd", 2)


def test_insere_no_meio_no_modo_nota():
    t = _t("ab", alvo=1)
    teclado.digita(t, "Z", 10, insere=True)
    assert (t["txt"], t["alvo"]) == ("aZb", 2)


def test_limite():
    t = _t("a" * 5)
    teclado.digita(t, "b", 5)
    assert t["txt"] == "a" * 5
    t = _t("a" * 5, alvo=0)
    teclado.digita(t, "b", 5, insere=True)
    assert t["txt"] == "a" * 5


def test_apaga():
    t = _t("abc", alvo=1)
    teclado.apaga(t)
    assert (t["txt"], t["alvo"]) == ("ac", 1)
    t = _t("abc")
    teclado.apaga(t)
    assert (t["txt"], t["alvo"]) == ("ab", 2)


def test_apaga_antes_do_cursor_no_modo_nota():
    t = _t("abc", alvo=1)
    teclado.apaga(t, antes=True)
    assert (t["txt"], t["alvo"]) == ("bc", 0)


def test_layout_da_nota_tem_acentos_e_espaco():
    teclas = [k for linha in teclado.LAYOUT["nota"] for k in linha]
    for k in ("á", "ã", "ç", "õ", "?", "(", "ESPACO", "SALVAR", "APAGA", "SHIFT"):
        assert k in teclas
    assert teclado.ESPACO["nota"] == " " and teclado.ESPACO["nome"] == "-"
    assert teclado.MAXIMO["nota"] == 200 and teclado.MAXIMO["nome"] == 32


@pytest.mark.parametrize("n, alvo, vis, esperado", [(10, 10, 30, 0), (100, 100, 30, 71), (100, 0, 30, 0), (100, 50, 30, 21)])
def test_janela_campo(n, alvo, vis, esperado):
    ini = teclado.janela_campo(n, alvo, vis)
    assert ini == esperado and ini <= alvo <= ini + vis


def test_submenu_tela():
    assert mapa_botoes.OPCOES["monitor"] == ["tela_orientacao", "tela_formato", "tela_cor", "tela_faixa", "tela_detectar"]
    v = mapa_botoes.OPCOES["ao_vivo"]
    assert v.index("monitor") == v.index("ajuda") - 1 and "tela" not in v      # "tela" é ligar/desligar a tela
    for a in mapa_botoes.OPCOES["monitor"]:
        assert mapa_botoes.rotulo("monitor", a) != a
    assert mapa_botoes.rotulo("ao_vivo", "monitor") == "tela"
