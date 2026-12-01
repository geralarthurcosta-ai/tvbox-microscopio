import os

import pytest

import fila
import placas
import rajadas


@pytest.fixture
def fotos(tmp_path, monkeypatch):
    monkeypatch.setattr(placas, "FOTOS", str(tmp_path))
    monkeypatch.setattr(placas, "LIXEIRA", str(tmp_path / ".lixeira"))
    placas.cria("P")
    midia = os.path.join(placas.pasta("P"), "0001_20261127-100000.png")
    with open(midia, "wb") as f:
        f.write(b"png")
    rajadas.grava(midia, [b"\0" * 64] * 8, {"n": 8})
    fila.cria("P", os.path.basename(midia), raiz=os.path.join(str(tmp_path), ".fila"))
    return tmp_path, midia


def test_remove_midia_leva_rajada_e_ordem(fotos):
    raiz, midia = fotos
    placas.remove_midia(midia)
    assert not os.path.exists(midia)
    assert not rajadas.tem(midia)
    assert fila.lista(raiz=os.path.join(str(raiz), ".fila")) == []


def test_renomeia_leva_ordem(fotos):
    raiz, midia = fotos
    placas.renomeia("P", "Q")
    nova = os.path.join(placas.pasta("Q"), os.path.basename(midia))
    assert rajadas.tem(nova)
    assert fila.da_foto("Q", os.path.basename(midia), raiz=os.path.join(str(raiz), ".fila"))


def test_apaga_placa_leva_ordens(fotos):
    raiz, _ = fotos
    placas.apaga("P")
    assert fila.lista(raiz=os.path.join(str(raiz), ".fila")) == []


def test_rajadas_fora_da_galeria(fotos):
    _, midia = fotos
    assert placas.midias("P") == [midia]
