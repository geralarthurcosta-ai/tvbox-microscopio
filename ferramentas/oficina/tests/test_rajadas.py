import json
import zlib

import rajadas

QUADRO = 640 * 480 * 3 // 2


def _foto(tmp_path):
    p = tmp_path / "P"
    p.mkdir()
    foto = p / "0001_20261127-100000.png"
    foto.write_bytes(b"png")
    return str(foto)


def test_grava_le_de_volta(tmp_path):
    midia = _foto(tmp_path)
    quadros = [bytes([k]) * QUADRO for k in range(24)]
    n = rajadas.grava(midia, quadros, {"n": 24, "w": 480, "h": 640, "formato": "nv12"})
    dados, meta = rajadas.caminhos(midia)
    assert dados.endswith("P/.rajadas/0001_20261127-100000.nv12.gz".replace("/", __import__("os").sep))
    with open(dados, "rb") as f:
        bruto = f.read()
    assert len(bruto) == n
    assert zlib.decompress(bruto) == b"".join(quadros)
    with open(meta, encoding="utf-8") as f:
        assert json.load(f)["n"] == 24
    assert rajadas.tem(midia)


def test_apaga(tmp_path):
    midia = _foto(tmp_path)
    rajadas.grava(midia, [b"\0" * QUADRO] * 8, {"n": 8})
    assert rajadas.apaga(midia)
    assert not rajadas.tem(midia)
    assert not any(__import__("os").path.exists(c) for c in rajadas.caminhos(midia))
    assert not rajadas.apaga(midia)


def test_espaco_ok(tmp_path):
    assert rajadas.espaco_ok(str(tmp_path), minimo=1)
    assert not rajadas.espaco_ok(str(tmp_path), minimo=1 << 60)
