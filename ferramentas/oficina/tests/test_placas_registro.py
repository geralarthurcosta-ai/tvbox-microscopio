import os

import pytest

import placas

ANALISE = {"tipo": "analise", "imagem_lida": "0002_20261128-100000_ia.png", "modelo": "claude-opus-5-5",
           "segundos": 15.1, "tokens_entrada": 10216, "tokens_saida": 1005, "custo_usd": 0.055,
           "quando": "2026-11-28 10:05:00", "componente": "transformador de LAN",
           "observacoes": "texto girado 90°",
           "linhas": [{"texto": "HULYN", "certeza": "alta", "duvidosos": ""},
                      {"texto": "18OE-07NL", "certeza": "baixa", "duvidosos": "O ou 0"},
                      {"texto": "2243", "certeza": "alta", "duvidosos": ""}]}


@pytest.fixture
def placa(tmp_path, monkeypatch):
    monkeypatch.setattr(placas, "FOTOS", str(tmp_path))
    monkeypatch.setattr(placas, "LIXEIRA", str(tmp_path / ".lixeira"))
    placas.cria("P")
    return placas.pasta("P")


def _item(pasta, nome):
    caminho = os.path.join(pasta, nome)
    with open(caminho, "wb") as f:
        f.write(b"x")
    return caminho


def _registro(pasta):
    with open(os.path.join(pasta, ".registro.log"), encoding="utf-8") as f:
        return f.read().splitlines()


def _readme(pasta):
    with open(os.path.join(pasta, "README.md"), encoding="utf-8") as f:
        return f.read()


def test_placa_nova_tem_registro_e_readme(placa):
    linhas = _registro(placa)
    assert len(linhas) == 1 and linhas[0].endswith("placa P criada")
    assert _readme(placa).startswith("# P\n")


def test_registro_so_cresce(placa):
    placas.registra("P", "primeiro")
    placas.registra("P", "segundo\ncom quebra")
    linhas = _registro(placa)
    assert [l.split("  ", 1)[1] for l in linhas[1:]] == ["primeiro", "segundo com quebra"]
    assert "segundo com quebra" in _readme(placa)


def test_nota_e_apagar_item_ficam_no_registro(placa):
    foto = _item(placa, "0001_20261128-100000.png")
    placas.adiciona_nota(foto, "capacitor C4 estufado")
    placas.remove_midia(foto)
    texto = "\n".join(_registro(placa))
    assert "nota 1 em 0001: capacitor C4 estufado" in texto
    assert "0001 apagada" in texto and "capacitor C4 estufado" in texto.splitlines()[-1]
    assert "0001_20261128-100000.png" not in _readme(placa).split("## Registro")[0]


def test_nota_automatica_nao_registra(placa):
    foto = _item(placa, "0001_20261128-100000.png")
    placas.adiciona_nota(foto, "Aumento de resolução 2x", registrar=False)
    assert len(_registro(placa)) == 1


def test_remove_sem_registrar(placa):
    foto = _item(placa, "0001_20261128-100000_ia.png")
    placas.remove_midia(foto, registrar=False)
    assert len(_registro(placa)) == 1


def test_adiciona_analise(placa):
    foto = _item(placa, "0002_20261128-100000.png")
    _item(placa, "0002_20261128-100000_ia.png")
    texto = placas.adiciona_analise(foto, ANALISE)
    assert texto == "HULYN / 18OE-07NL (?) / 2243"
    a = placas.anotacoes(foto)
    assert a["analises"][0]["linhas"][1]["duvidosos"] == "O ou 0"
    assert a["notas"][0]["texto"] == "Leitura com IA: HULYN / 18OE-07NL (?) / 2243"
    assert "0002 analisada com IA: HULYN / 18OE-07NL (?) / 2243" in _registro(placa)[-1]
    readme = _readme(placa)
    itens = readme.split("## Itens")[1].split("## Registro")[0]
    assert "0002_20261128-100000_ia.png" in itens and "18OE-07NL" in itens and "O ou 0" in itens
    assert itens.count("**0002") == 1


def test_anotacao_preserva_analises(placa):
    foto = _item(placa, "0002_20261128-100000.png")
    placas.adiciona_analise(foto, ANALISE)
    placas.adiciona_pino(foto, 0.5, 0.5)
    placas.edita_nota(foto, 1, "corrigida")
    assert len(placas.anotacoes(foto)["analises"]) == 1


def test_apagar_item_analisado_guarda_a_leitura(placa):
    foto = _item(placa, "0002_20261128-100000.png")
    placas.adiciona_analise(foto, ANALISE)
    placas.remove_midia(foto)
    assert "HULYN / 18OE-07NL (?) / 2243" in _registro(placa)[-1]


@pytest.mark.parametrize("ruim", [
    {"linhas": "x"},
    {"linhas": [{"texto": "a" * 81, "certeza": "alta"}]},
    {"linhas": [{"texto": "ok", "certeza": "talvez"}]},
    {"linhas": [{"texto": "ok", "certeza": "alta"}] * 9},
    {"linhas": [{"texto": "ok", "certeza": "alta"}], "custo_usd": "caro"},
])
def test_valida_analise_recusa(ruim):
    with pytest.raises(ValueError):
        placas.valida_analise({**ANALISE, **ruim})


def test_valida_analise_limpa_quebras():
    dados = placas.valida_analise({**ANALISE, "observacoes": "a\nb", "componente": "c" * 500})
    assert dados["observacoes"] == "a b" and len(dados["componente"]) <= 200


def test_placa_antiga_ganha_registro(placa, monkeypatch):
    antiga = placas.pasta("Velha")
    os.makedirs(antiga)
    _item(antiga, "0001.png")
    assert placas.garante_registro("Velha") is True
    assert _registro(antiga)[0].endswith("registro iniciado (1 foto e 0 vídeos)")
    assert "**0001**" in _readme(antiga)
    assert placas.garante_registro("Velha") is False


def test_renomeia_registra_na_placa_nova(placa):
    placas.renomeia("P", "Q")
    assert _registro(placas.pasta("Q"))[-1].endswith("placa renomeada de P para Q")
    assert _readme(placas.pasta("Q")).startswith("# Q\n")


def test_readme_fora_da_galeria(placa):
    _item(placa, "0001_20261128-100000.png")
    placas.registra("P", "x")
    assert [os.path.basename(m) for m in placas.midias("P")] == ["0001_20261128-100000.png"]


def test_registro_de_varias_threads(placa):
    import threading
    ts = [threading.Thread(target=lambda k=k: [placas.registra("P", f"evento {k}-{j}") for j in range(15)]) for k in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    linhas = _registro(placa)
    assert len(linhas) == 1 + 6 * 15
    assert _readme(placa).count("evento ") == 6 * 15
    assert not [n for n in os.listdir(placa) if n.endswith(".tmp")]


def test_texto_longo_corta_na_palavra():
    longo = "palavra " * 60
    dados = placas.valida_analise({**ANALISE, "observacoes": longo,
                                   "linhas": [{"texto": "X", "certeza": "alta", "duvidosos": longo}]})
    for v in (dados["observacoes"], dados["linhas"][0]["duvidosos"]):
        assert v.endswith("…") and v[:-1].split()[-1] == "palavra" and len(v) <= 400


def test_registro_iniciado_conta_melhoradas(placa):
    antiga = placas.pasta("Velha2")
    os.makedirs(antiga)
    for n in ("0001_x.png", "0001_x_ia.png", "0002_y.png", "0003.mp4"):
        _item(antiga, n)
    placas.garante_registro("Velha2")
    assert _registro(antiga)[0].endswith("registro iniciado (2 fotos, 1 melhorada com IA e 1 vídeo)")


def test_leitura_marca_imagem_lida_apagada(placa):
    foto = _item(placa, "0002_20261128-100000.png")
    ia = _item(placa, "0002_20261128-100000_ia.png")
    placas.adiciona_analise(foto, ANALISE)
    itens = _readme(placa).split("## Registro")[0]
    assert "de `0002_20261128-100000_ia.png`," in itens
    placas.remove_midia(ia)
    itens = _readme(placa).split("## Registro")[0]
    assert "de `0002_20261128-100000_ia.png` (apagada)," in itens
