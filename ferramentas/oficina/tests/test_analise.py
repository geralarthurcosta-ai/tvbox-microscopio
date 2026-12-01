import json
import sys
import threading

import pytest

from nucleo import analise
from nucleo.analise import AnaliseErro, Claude, extrai_json

LEITURA = {"linhas": [{"texto": "HULYN", "certeza": "alta", "duvidosos": ""},
                      {"texto": "18OE-07NL", "certeza": "media", "duvidosos": "O ou 0"}],
           "componente": "transformador", "observacoes": ""}


def test_extrai_json_com_cerca():
    texto = "Segue:\n```json\n" + json.dumps(LEITURA) + "\n```\nfim"
    assert extrai_json(texto) == LEITURA


def test_extrai_json_cru_com_chaves_no_texto():
    dados = {**LEITURA, "observacoes": "texto com { e } dentro"}
    assert extrai_json("  " + json.dumps(dados, ensure_ascii=False)) == dados


@pytest.mark.parametrize("ruim", ["sem json aqui", "{quebrado", "[1, 2]"])
def test_extrai_json_sem_objeto(ruim):
    with pytest.raises(AnaliseErro):
        extrai_json(ruim)


def _falso(tmp_path, saida, codigo=0, dorme=0):
    script = tmp_path / "claude_falso.py"
    script.write_text(
        "import json, sys, time, pathlib\n"
        f"time.sleep({dorme})\n"
        "pathlib.Path('args.json').write_text(json.dumps(sys.argv[1:]))\n"
        f"sys.stdout.write({saida!r})\n"
        f"sys.exit({codigo})\n", encoding="utf-8")
    return Claude([sys.executable, str(script)], timeout=5)


def _resposta(resultado, erro=False):
    return json.dumps({"is_error": erro, "result": resultado, "duration_ms": 15100, "total_cost_usd": 0.055,
                       "usage": {"input_tokens": 4, "cache_creation_input_tokens": 4211,
                                 "cache_read_input_tokens": 6001, "output_tokens": 1005},
                       "modelUsage": {"claude-opus-5-5": {}}})


def test_claude_le(tmp_path):
    (tmp_path / "imagem.png").write_bytes(b"png")
    c = _falso(tmp_path, _resposta("```json\n" + json.dumps(LEITURA) + "\n```"))
    r = c.le(tmp_path)
    assert r["linhas"] == LEITURA["linhas"] and r["componente"] == "transformador"
    assert (r["modelo"], r["segundos"], r["tokens_entrada"], r["tokens_saida"], r["custo_usd"]) == \
        ("claude-opus-5-5", 15.1, 10216, 1005, 0.055)
    args = json.loads((tmp_path / "args.json").read_text())
    assert args[0] == "-p" and "imagem.png" in args[1]
    assert args[args.index("--tools") + 1] == "Read" and args[args.index("--setting-sources") + 1] == ""


def test_claude_is_error(tmp_path):
    c = _falso(tmp_path, _resposta("Not logged in", erro=True))
    with pytest.raises(AnaliseErro, match="Claude"):
        c.le(tmp_path)


def test_claude_sem_json_na_resposta(tmp_path):
    c = _falso(tmp_path, _resposta("Não consigo ler."))
    with pytest.raises(AnaliseErro, match="resposta"):
        c.le(tmp_path)


def test_claude_linha_invalida(tmp_path):
    ruim = {"linhas": [{"texto": "x" * 200, "certeza": "alta"}]}
    c = _falso(tmp_path, _resposta(json.dumps(ruim)))
    with pytest.raises(AnaliseErro, match="leitura"):
        c.le(tmp_path)


def test_claude_codigo_de_saida(tmp_path):
    c = _falso(tmp_path, "", codigo=3)
    with pytest.raises(AnaliseErro):
        c.le(tmp_path)


def test_claude_tempo_esgotado(tmp_path):
    c = _falso(tmp_path, _resposta("{}"), dorme=3)
    c.timeout = 0.5
    with pytest.raises(AnaliseErro, match="tempo"):
        c.le(tmp_path)


def test_claude_ausente(tmp_path):
    c = Claude([str(tmp_path / "nao_existe.exe")], timeout=5)
    assert c.disponivel() is False
    with pytest.raises(AnaliseErro, match="não encontrado"):
        c.le(tmp_path)


def test_acha_executavel(monkeypatch):
    monkeypatch.setattr(analise.shutil, "which", lambda nome: None)
    monkeypatch.setattr(analise, "RESERVA", analise.Path(sys.executable))
    assert Claude().disponivel() is True


def test_sem_executavel(monkeypatch, tmp_path):
    monkeypatch.setattr(analise.shutil, "which", lambda nome: None)
    monkeypatch.setattr(analise, "RESERVA", tmp_path / "nada.exe")
    assert Claude().disponivel() is False


def test_threads_nao_compartilham_pasta(tmp_path):
    pastas = [tmp_path / "a", tmp_path / "b"]
    for p in pastas:
        p.mkdir()
    c = _falso(tmp_path, _resposta(json.dumps(LEITURA)))
    erros = []
    ts = [threading.Thread(target=lambda p=p: erros.append(c.le(p)["linhas"] != LEITURA["linhas"])) for p in pastas]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert erros == [False, False] and all((p / "args.json").exists() for p in pastas)


def test_box_sinal_leva_a_hora(monkeypatch):
    import time
    from nucleo.box import Box
    box = Box("adb.exe")
    enviados = []
    monkeypatch.setattr(box, "_adb", lambda *a, entrada=None, timeout=20: enviados.append(entrada.decode()) or b"")
    box.sinal(True)
    box.sinal(False)
    ultimas = [e.strip() for e in enviados if e.startswith("oficina_viva")]
    assert len(ultimas) == 2 and ultimas[0].startswith("oficina_viva claude=1 hora=")
    assert abs(int(ultimas[1].split("hora=")[1]) - time.time()) < 5 and "claude=0" in ultimas[1]
