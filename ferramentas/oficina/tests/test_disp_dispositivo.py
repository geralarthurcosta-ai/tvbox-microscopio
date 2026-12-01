import ctypes

import disp_layer


def test_estrutura_do_dispositivo():
    C = disp_layer.ConfigDispositivo
    assert ctypes.sizeof(C) == 128
    campos = ["type", "mode", "format", "bits", "eotf", "cs", "dvi_hdmi", "range", "scan", "aspect_ratio"]
    assert [getattr(C, c).offset for c in campos] == list(range(0, 40, 4))


def test_constantes():
    assert disp_layer.SAIDA_HDMI == 4
    assert disp_layer.COR == {"rgb": 0, "yuv444": 1, "yuv422": 2}
    assert disp_layer.FAIXA == {"auto": 0, "completa": 1, "limitada": 2}
    assert (disp_layer.DISP_DEVICE_SET_CONFIG, disp_layer.DISP_DEVICE_GET_CONFIG) == (0x14, 0x15)
