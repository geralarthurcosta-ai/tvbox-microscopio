import threading


import rajadas
from nucleo.atendente import Atendente
from nucleo.analise import AnaliseErro
from nucleo.box import BoxErro, FotoAusente, RajadaAusente
from sinteticos import nv12, quadros_lr, ruido


class FakeBox:
    def __init__(self, ordens, quadros=None, falha=None, brilho=50):
        self.ordens, self.quadros, self.falha, self.brilho = ordens, quadros, falha, brilho
        self.comandos, self.resultados = [], []

    def conectada(self):
        return True

    def fila(self):
        return [dict(o) for o in self.ordens]

    def envia(self, linha):
        self.comandos.append(linha)

    def puxa_rajada(self, placa, foto, destino):
        if self.falha:
            raise self.falha
        h, w = self.quadros[0].shape
        midia = destino / foto
        midia.parent.mkdir(parents=True, exist_ok=True)
        rajadas.grava(str(midia), [nv12(q) for q in self.quadros],
                      {"n": len(self.quadros), "w": w, "h": h, "formato": "nv12",
                       "tela": {"recorte": [0, 0, w, h], "brilho": self.brilho}})
        return tuple(map(type(destino), rajadas.caminhos(str(midia))))

    def envia_resultado(self, png, relatorio):
        self.resultados.append((png, relatorio))

    arquivos = ()
    analises = ()
    sinais = ()

    def tem_arquivo(self, placa, nome):
        return nome in self.arquivos

    def puxa_arquivo(self, placa, nome, destino):
        if nome not in self.arquivos:
            raise FotoAusente(nome)
        self.puxado = nome
        destino.write_bytes(b"png")

    def envia_analise(self, registro, pasta):
        self.analises = [*self.analises, registro]

    def sinal(self, claude):
        self.sinais = [*self.sinais, claude]


class FakeClaude:
    def __init__(self, erro=None, ok=True):
        self.erro, self.ok = erro, ok

    def disponivel(self):
        return self.ok

    def le(self, pasta):
        if self.erro:
            raise AnaliseErro(self.erro)
        assert (pasta / "imagem.png").exists()
        return {"tipo": "analise", "linhas": [{"texto": "HULYN", "certeza": "alta", "duvidosos": ""}],
                "componente": "", "observacoes": "", "modelo": "m", "quando": "q", "imagem_lida": "",
                "segundos": 1.0, "tokens_entrada": 1, "tokens_saida": 1, "custo_usd": 0.01}


def _ordem(id_="1795819039142", estado="na_fila", criada=1.0, tipo="aumento", foto="0001_x.png"):
    return {"id": id_, "tipo": tipo, "placa": "P", "foto": foto, "fator": 2, "criada": criada, "estado": estado}


def test_ciclo_completo(tmp_path):
    box = FakeBox([_ordem()], quadros_lr())
    entrada = Atendente(box, tmp_path).atende_uma()
    assert box.comandos == ["ordem_pega 1795819039142", "ordem_pronta 1795819039142"]
    assert entrada["estado"] == "pronto" and entrada["segundos"] > 0
    png, rel = box.resultados[0]
    assert png.exists() and rel["usados"] >= 10 and "segundos" in rel


def test_antes_com_o_brilho_da_tela(tmp_path):
    import cv2
    import numpy as np
    medianas = {}
    for brilho in (50, 80):
        entrada = Atendente(FakeBox([_ordem()], quadros_lr(), brilho=brilho), tmp_path / str(brilho)).atende_uma()
        medianas[brilho] = [float(np.median(cv2.imread(str(entrada[q]), cv2.IMREAD_GRAYSCALE)))
                            for q in ("antes", "depois")]
    sobe_antes, sobe_depois = (medianas[80][i] - medianas[50][i] for i in (0, 1))
    assert sobe_depois > 50 and abs(sobe_antes - sobe_depois) < 4


def test_pega_a_mais_antiga(tmp_path):
    box = FakeBox([_ordem("1795819039999", criada=5.0), _ordem("1795819039142", criada=1.0),
                   _ordem("1795819030000", estado="pronto", criada=0.5)], quadros_lr())
    Atendente(box, tmp_path).atende_uma()
    assert box.comandos[0] == "ordem_pega 1795819039142"


def test_filtro_erro_vira_ordem_erro(tmp_path):
    box = FakeBox([_ordem()], ruido())
    entrada = Atendente(box, tmp_path).atende_uma()
    assert box.comandos[-1].startswith("ordem_erro 1795819039142 a peça")
    assert entrada["estado"] == "erro"


def test_rajada_sumiu_vira_ordem_erro(tmp_path):
    box = FakeBox([_ordem()], falha=RajadaAusente("sem rajada"))
    Atendente(box, tmp_path).atende_uma()
    assert box.comandos[-1].startswith("ordem_erro 1795819039142 a rajada")


def test_adb_cai_no_meio(tmp_path):
    box = FakeBox([_ordem()], falha=BoxErro("cabo"))
    assert Atendente(box, tmp_path).atende_uma() is None
    assert box.comandos == ["ordem_pega 1795819039142"]


def test_fila_vazia(tmp_path):
    box = FakeBox([_ordem(estado="pronto")])
    assert Atendente(box, tmp_path).atende_uma() is None
    assert box.comandos == []


def test_progresso_e_historico(tmp_path):
    eventos = []
    box = FakeBox([_ordem()], quadros_lr())
    a = Atendente(box, tmp_path, progresso=eventos.append)
    a.atende_uma()
    camadas = [e["camada"] for e in eventos if "camada" in e]
    assert camadas == ["registro", "reconstrucao", "media", "polimento"]
    assert eventos[-1] == {"id": "1795819039142", "estado": "pronto"}
    assert a.historico[0]["antes"].exists() and a.historico[0]["depois"].exists()


def test_roda_para(tmp_path):
    box = FakeBox([])
    parar = threading.Event()
    t = threading.Thread(target=Atendente(box, tmp_path).roda, args=(parar, 0.05))
    t.start()
    parar.set()
    t.join(2)
    assert not t.is_alive()


def test_analise_le_a_ia_quando_existe(tmp_path):
    box = FakeBox([_ordem(tipo="analise")])
    box.arquivos = {"0001_x.png", "0001_x_ia.png"}
    entrada = Atendente(box, tmp_path, claude=FakeClaude()).atende_uma()
    assert box.puxado == "0001_x_ia.png"
    assert box.comandos == ["ordem_pega 1795819039142", "ordem_pronta 1795819039142"]
    assert box.analises[0]["imagem_lida"] == "0001_x_ia.png"
    assert entrada["tipo"] == "analise" and entrada["leitura"] == "HULYN" and entrada["antes"].exists()


def test_analise_le_a_foto_sem_ia(tmp_path):
    box = FakeBox([_ordem(tipo="analise")])
    box.arquivos = {"0001_x.png"}
    Atendente(box, tmp_path, claude=FakeClaude()).atende_uma()
    assert box.puxado == "0001_x.png"


def test_analise_espera_o_aumento_da_mesma_foto(tmp_path):
    box = FakeBox([_ordem("1795819039999", tipo="analise", criada=1.0),
                   _ordem("1795819030000", estado="processando", criada=2.0)])
    assert Atendente(box, tmp_path, claude=FakeClaude()).atende_uma() is None
    assert box.comandos == []


def test_analise_de_outra_foto_nao_espera(tmp_path):
    box = FakeBox([_ordem("1795819039999", tipo="analise", foto="0002_y.png"),
                   _ordem("1795819030000", estado="processando", criada=2.0)])
    box.arquivos = {"0002_y.png"}
    Atendente(box, tmp_path, claude=FakeClaude()).atende_uma()
    assert box.comandos[0] == "ordem_pega 1795819039999"


def test_analise_erro_vira_ordem_erro(tmp_path):
    box = FakeBox([_ordem(tipo="analise")])
    box.arquivos = {"0001_x.png"}
    entrada = Atendente(box, tmp_path, claude=FakeClaude(erro="Claude: Not logged in")).atende_uma()
    assert box.comandos[-1] == "ordem_erro 1795819039142 Claude: Not logged in"
    assert entrada["estado"] == "erro" and entrada["tipo"] == "analise"


def test_analise_foto_sumiu(tmp_path):
    box = FakeBox([_ordem(tipo="analise")])
    Atendente(box, tmp_path, claude=FakeClaude()).atende_uma()
    assert box.comandos[-1].startswith("ordem_erro 1795819039142 a foto")


def test_sinal_de_vida(tmp_path):
    box = FakeBox([])
    parar = threading.Event()
    t = threading.Thread(target=Atendente(box, tmp_path, claude=FakeClaude(ok=False)).roda, args=(parar, 0.02))
    t.start()
    threading.Event().wait(0.2)
    parar.set()
    t.join(2)
    assert len(box.sinais) >= 3 and set(box.sinais) == {False}
