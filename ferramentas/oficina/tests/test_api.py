import base64

from janela.api import Api
from nucleo.atendente import Atendente
from test_atendente import FakeBox, _ordem
from sinteticos import quadros_lr


class Relogio:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _api(tmp_path, box):
    relogio = Relogio()
    a = Atendente(box, tmp_path)
    api = Api(a, box, relogio=relogio)
    a.progresso = api.progresso
    return api, a, relogio


def test_estado_sem_box(tmp_path):
    box = FakeBox([])
    box.conectada = lambda: False
    api, _, _ = _api(tmp_path, box)
    e = api.estado()
    assert e["box"] is False and e["fila"] == [] and e["atual"] is None and e["prontas"] == []


def test_box_consultada_no_maximo_a_cada_3_s(tmp_path):
    box = FakeBox([])
    chamadas = []
    box.conectada = lambda: chamadas.append(1) or True
    api, _, relogio = _api(tmp_path, box)
    api.estado()
    relogio.t = 2.9
    api.estado()
    assert len(chamadas) == 1
    relogio.t = 3.1
    api.estado()
    assert len(chamadas) == 2


def test_atual_segue_progresso(tmp_path):
    api, _, _ = _api(tmp_path, FakeBox([]))
    api.progresso({"id": "1795819039142", "estado": "processando", "placa": "P", "foto": "0001_x.png"})
    api.progresso({"id": "1795819039142", "camada": "reconstrucao"})
    assert api.estado()["atual"] == {"id": "1795819039142", "placa": "P", "foto": "0001_x.png", "tipo": "aumento",
                                     "camada": "reconstrucao"}
    api.progresso({"id": "1795819039142", "estado": "pronto"})
    assert api.estado()["atual"] is None


def test_fila_vem_do_atendente(tmp_path):
    box = FakeBox([_ordem("1795819039142"), _ordem("1795819030000", estado="pronto")])
    api, a, _ = _api(tmp_path, box)
    a._proxima()
    assert [o["id"] for o in api.estado()["fila"]] == ["1795819039142"]


def test_imagem_so_do_historico(tmp_path):
    box = FakeBox([_ordem()], quadros_lr())
    api, a, _ = _api(tmp_path, box)
    a.atende_uma()
    assert api.imagem("0000000000000", "antes") == ""
    assert api.imagem("1795819039142", "../../etc") == ""
    url = api.imagem("1795819039142", "depois")
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1])[:8] == b"\x89PNG\r\n\x1a\n"
    pronta = api.estado()["prontas"][0]
    assert pronta["estado"] == "pronto" and "antes" not in pronta and "depois" not in pronta


def test_analise_na_janela(tmp_path):
    from test_atendente import FakeClaude
    box = FakeBox([_ordem(tipo="analise")])
    box.arquivos = {"0001_x.png"}
    a = Atendente(box, tmp_path, claude=FakeClaude())
    api = Api(a, box, relogio=Relogio())
    vistos = []
    a.progresso = lambda e: (api.progresso(e), vistos.append(api.estado()["atual"]))
    a.atende_uma()
    assert any(v and v["tipo"] == "analise" and v["camada"] == "leitura" for v in vistos)
    pronta = api.estado()["prontas"][0]
    assert (pronta["tipo"], pronta["leitura"], pronta["imagem_lida"]) == ("analise", "HULYN", "0001_x.png")
    assert api.imagem(pronta["id"], "antes").startswith("data:image/png;base64,")
    assert api.imagem(pronta["id"], "depois") == ""
