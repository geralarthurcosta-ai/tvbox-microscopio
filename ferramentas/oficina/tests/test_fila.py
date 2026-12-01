import json

import pytest

import fila


def test_cria_e_le(tmp_path):
    o = fila.cria("P", "0001_x.png", raiz=tmp_path)
    assert o["estado"] == "na_fila"
    assert fila.ID_RE.fullmatch(o["id"])
    assert fila.le(o["id"], raiz=tmp_path) == o


def test_uma_ordem_viva_por_foto(tmp_path):
    o = fila.cria("P", "0001_x.png", raiz=tmp_path)
    with pytest.raises(ValueError):
        fila.cria("P", "0001_x.png", raiz=tmp_path)
    fila.muda(o["id"], "processando", raiz=tmp_path)
    with pytest.raises(ValueError):
        fila.cria("P", "0001_x.png", raiz=tmp_path)
    fila.muda(o["id"], "pronto", raiz=tmp_path)
    nova = fila.cria("P", "0001_x.png", raiz=tmp_path)
    assert nova["id"] != o["id"]
    assert fila.da_foto("P", "0001_x.png", raiz=tmp_path)["id"] == nova["id"]


def test_transicao_invalida(tmp_path):
    o = fila.cria("P", "0001_x.png", raiz=tmp_path)
    fila.muda(o["id"], "pronto", raiz=tmp_path)
    with pytest.raises(ValueError):
        fila.muda(o["id"], "processando", raiz=tmp_path)


def _envelhece(tmp_path, id_, segundos, agora):
    p = tmp_path / f"{id_}.json"
    o = json.loads(p.read_text(encoding="utf-8"))
    o["atualizada"] = agora - segundos
    p.write_text(json.dumps(o), encoding="utf-8")


def test_reabre_orfas(tmp_path):
    agora = 2_000_000_000.0
    velha = fila.cria("P", "0001_x.png", raiz=tmp_path)
    nova = fila.cria("P", "0002_x.png", raiz=tmp_path)
    for o, idade in ((velha, 601), (nova, 599)):
        fila.muda(o["id"], "processando", raiz=tmp_path)
        _envelhece(tmp_path, o["id"], idade, agora)
    assert fila.reabre_orfas(agora, raiz=tmp_path) == [velha["id"]]
    assert fila.le(velha["id"], raiz=tmp_path)["estado"] == "na_fila"
    assert fila.le(nova["id"], raiz=tmp_path)["estado"] == "processando"


def test_pronta_aceita_ordem_reaberta(tmp_path):
    o = fila.cria("P", "0001_x.png", raiz=tmp_path)
    fila.muda(o["id"], "processando", raiz=tmp_path)
    _envelhece(tmp_path, o["id"], 10 ** 9, 2_000_000_000.0)
    fila.reabre_orfas(2_000_000_000.0, raiz=tmp_path)
    assert fila.muda(o["id"], "pronto", raiz=tmp_path, segundos=12.0)["estado"] == "pronto"


def test_renomeia_e_remove(tmp_path):
    a = fila.cria("P", "0001_x.png", raiz=tmp_path)
    fila.cria("P", "0002_x.png", raiz=tmp_path)
    assert fila.renomeia_placa("P", "Q", raiz=tmp_path) == 2
    assert fila.da_foto("Q", "0001_x.png", raiz=tmp_path)["id"] == a["id"]
    assert fila.remove_da_foto("Q", "0001_x.png", raiz=tmp_path) == 1
    assert fila.remove_da_placa("Q", raiz=tmp_path) == 1
    assert fila.lista(raiz=tmp_path) == []


def test_arquivo_de_uma_linha(tmp_path):
    o = fila.cria("P", "0001_x.png", raiz=tmp_path)
    texto = (tmp_path / f"{o['id']}.json").read_text(encoding="utf-8")
    assert "\n" not in texto.rstrip("\n")


def test_versao_muda(tmp_path):
    antes = fila.versao(raiz=tmp_path / "nao-existe")
    assert antes == 0
    fila.cria("P", "0001_x.png", raiz=tmp_path)
    assert fila.versao(raiz=tmp_path) > 0


def test_tipos_uma_viva_por_tipo(tmp_path):
    a = fila.cria("P", "0001_x.png", raiz=tmp_path)
    b = fila.cria("P", "0001_x.png", tipo="analise", raiz=tmp_path)
    assert (a["tipo"], b["tipo"]) == ("aumento", "analise")
    with pytest.raises(ValueError):
        fila.cria("P", "0001_x.png", tipo="analise", raiz=tmp_path)
    assert fila.da_foto("P", "0001_x.png", raiz=tmp_path)["id"] == a["id"]
    assert fila.da_foto("P", "0001_x.png", tipo="analise", raiz=tmp_path)["id"] == b["id"]
    with pytest.raises(ValueError):
        fila.cria("P", "0001_x.png", tipo="outro", raiz=tmp_path)


def test_ordem_antiga_sem_tipo_e_aumento(tmp_path):
    o = fila.cria("P", "0001_x.png", raiz=tmp_path)
    del o["tipo"]
    (tmp_path / f"{o['id']}.json").write_text(json.dumps(o) + "\n", encoding="utf-8")
    assert fila.le(o["id"], raiz=tmp_path)["tipo"] == "aumento"
    with pytest.raises(ValueError):
        fila.cria("P", "0001_x.png", tipo="aumento", raiz=tmp_path)


def test_remove_da_foto_leva_os_dois_tipos(tmp_path):
    fila.cria("P", "0001_x.png", raiz=tmp_path)
    fila.cria("P", "0001_x.png", tipo="analise", raiz=tmp_path)
    assert fila.remove_da_foto("P", "0001_x.png", raiz=tmp_path) == 2
    assert fila.lista(raiz=tmp_path) == []


def test_remove_ordem_so_a_pedida(tmp_path):
    a = fila.cria("P", "0001_x.png", raiz=tmp_path)
    b = fila.cria("P", "0001_x.png", tipo="analise", raiz=tmp_path)
    assert fila.remove_ordem(a["id"], raiz=tmp_path) == 1
    assert [o["id"] for o in fila.lista(raiz=tmp_path)] == [b["id"]]
