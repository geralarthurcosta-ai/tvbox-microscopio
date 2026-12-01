import shutil
import threading
import time
from pathlib import Path

import cv2

import placas

from . import analise, filtro
from .box import BoxErro, FotoAusente, RajadaAusente

HISTORICO = 20


def _grava_png(caminho, rgb):
    ok, dados = cv2.imencode(".png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        raise OSError(f"não codificou {caminho}")
    Path(caminho).write_bytes(dados.tobytes())


class Atendente:
    def __init__(self, box, trabalho, progresso=None, claude=None):
        self.box = box
        self.claude = claude or analise.Claude()
        self.trabalho = Path(trabalho)
        self.progresso = progresso or (lambda evento: None)
        self.historico = []
        self.ultima_fila = []

    def _proxima(self):
        ordens = self.box.fila()
        self.ultima_fila = sorted((o for o in ordens if o.get("estado") == "na_fila"), key=lambda o: o["criada"])
        aumentando = {(o["placa"], o["foto"]) for o in ordens
                      if o.get("tipo", "aumento") == "aumento" and o.get("estado") in ("na_fila", "processando")}
        for o in self.ultima_fila:
            if o.get("tipo", "aumento") == "analise" and (o["placa"], o["foto"]) in aumentando:
                continue
            return o
        return None

    def _guarda(self, entrada):
        self.historico.insert(0, entrada)
        for velha in self.historico[HISTORICO:]:
            shutil.rmtree(self.trabalho / velha["id"], ignore_errors=True)
        del self.historico[HISTORICO:]
        self.progresso({"id": entrada["id"], "estado": entrada["estado"]})
        return entrada

    def _erro(self, ordem, motivo, t0):
        try:
            self.box.envia(f"ordem_erro {ordem['id']} {motivo}")
        except BoxErro:
            pass
        return self._guarda({"id": ordem["id"], "tipo": ordem.get("tipo", "aumento"), "placa": ordem["placa"],
                             "foto": ordem["foto"], "estado": "erro",
                             "motivo": motivo, "segundos": round(time.monotonic() - t0, 1), "antes": None,
                             "depois": None})

    def atende_uma(self):
        try:
            ordem = self._proxima()
        except BoxErro:
            return None
        if ordem is None:
            return None
        if ordem.get("tipo", "aumento") == "analise":
            return self._analisa(ordem)
        return self._aumenta(ordem)

    def _analisa(self, ordem):
        id_, t0 = ordem["id"], time.monotonic()
        pasta = self.trabalho / id_
        foto = ordem["foto"]
        try:
            self.box.envia(f"ordem_pega {id_}")
            self.progresso({"id": id_, "estado": "processando", "placa": ordem["placa"], "foto": foto, "tipo": "analise"})
            alvo = foto
            ia = foto.rsplit(".", 1)[0] + "_ia.png"
            if not foto.rsplit(".", 1)[0].endswith("_ia") and self.box.tem_arquivo(ordem["placa"], ia):
                alvo = ia
            pasta.mkdir(parents=True, exist_ok=True)
            imagem = pasta / analise.IMAGEM
            self.box.puxa_arquivo(ordem["placa"], alvo, imagem)
            self.progresso({"id": id_, "camada": "leitura"})
            registro = {**self.claude.le(pasta), "imagem_lida": alvo}
            self.box.envia_analise(registro, pasta)
            self.box.envia(f"ordem_pronta {id_}")
        except FotoAusente:
            return self._erro(ordem, "a foto não está mais na box", t0)
        except analise.AnaliseErro as e:
            return self._erro(ordem, str(e), t0)
        except BoxErro:
            self.progresso({"id": id_, "estado": "interrompida"})
            return None
        return self._guarda({"id": id_, "tipo": "analise", "placa": ordem["placa"], "foto": foto, "estado": "pronto",
                             "motivo": None, "segundos": round(time.monotonic() - t0, 1), "antes": imagem,
                             "depois": None, "imagem_lida": alvo, "leitura": placas.texto_leitura(registro)})

    def _aumenta(self, ordem):
        id_, t0 = ordem["id"], time.monotonic()
        pasta = self.trabalho / id_
        try:
            self.box.envia(f"ordem_pega {id_}")
            self.progresso({"id": id_, "estado": "processando", "placa": ordem["placa"], "foto": ordem["foto"]})
            dados, meta = self.box.puxa_rajada(ordem["placa"], ordem["foto"], pasta)
            quadros, info = filtro.le_rajada(dados, meta)
            saida, rel = filtro.filtra(quadros, info, ordem.get("fator", 2),
                                       lambda camada: self.progresso({"id": id_, "camada": camada}))
            x0, y0, x1, y1 = rel["caixa"]
            antes, depois = pasta / "antes.png", pasta / "depois.png"
            _grava_png(antes, filtro.como_na_tela(quadros[0][y0:y1, x0:x1], info))
            _grava_png(depois, saida)
            rel["segundos"] = round(time.monotonic() - t0, 1)
            self.box.envia_resultado(depois, rel)
            self.box.envia(f"ordem_pronta {id_}")
        except RajadaAusente:
            return self._erro(ordem, "a rajada não está mais na box", t0)
        except filtro.FiltroErro as e:
            return self._erro(ordem, str(e), t0)
        except BoxErro:
            self.progresso({"id": id_, "estado": "interrompida"})
            return None
        return self._guarda({"id": id_, "tipo": "aumento", "placa": ordem["placa"], "foto": ordem["foto"], "estado": "pronto",
                             "motivo": None, "segundos": rel["segundos"], "antes": antes, "depois": depois,
                             "usados": rel["usados"], "n": rel["n"], "cobertura": rel["cobertura"]})

    def _batimento(self, parar, intervalo):
        while not parar.is_set():
            try:
                self.box.sinal(self.claude.disponivel())
            except Exception:
                pass
            parar.wait(intervalo)

    def roda(self, parar, intervalo=3.0):
        threading.Thread(target=self._batimento, args=(parar, intervalo), daemon=True).start()
        while not parar.is_set():
            try:
                feita = self.atende_uma()
            except Exception as e:
                self.progresso({"id": None, "estado": "falha", "motivo": repr(e)})
                feita = None
            if feita is None:
                parar.wait(intervalo)
