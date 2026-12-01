from nucleo import trava


def test_segunda_instancia(tmp_path):
    p = tmp_path / "oficina.trava"
    primeira = trava.pega(p)
    assert primeira is not None
    assert trava.pega(p) is None
    primeira.close()
    assert trava.pega(p) is not None
