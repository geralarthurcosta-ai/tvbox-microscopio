import base64
import threading
import time

CONSULTA_BOX_S = 3.0
CAMPOS_PRONTA = ("id", "tipo", "placa", "foto", "estado", "segundos", "motivo", "usados", "n", "cobertura",
                 "leitura", "imagem_lida")


class Api:
    def __init__(self, atendente, box, relogio=time.monotonic):
        self._atendente = atendente
        self._box = box
        self._relogio = relogio
        self._trava = threading.Lock()
        self._atual = None
        self._box_em = None
        self._box_ok = False

    def progresso(self, evento):
        with self._trava:
            if evento.get("estado") == "processando":
                self._atual = {"id": evento["id"], "placa": evento.get("placa"), "foto": evento.get("foto"),
                               "tipo": evento.get("tipo", "aumento"), "camada": None}
            elif evento.get("camada") and self._atual and self._atual["id"] == evento["id"]:
                self._atual["camada"] = evento["camada"]
            elif evento.get("estado"):
                self._atual = None

    def _box_conectada(self):
        agora = self._relogio()
        if self._box_em is None or agora - self._box_em >= CONSULTA_BOX_S:
            self._box_em = agora
            try:
                self._box_ok = bool(self._box.conectada())
            except Exception:
                self._box_ok = False
        return self._box_ok

    def estado(self):
        with self._trava:
            atual = dict(self._atual) if self._atual else None
        return {"box": self._box_conectada(),
                "fila": [{"id": o["id"], "placa": o["placa"], "foto": o["foto"],
                          "tipo": o.get("tipo", "aumento")} for o in self._atendente.ultima_fila],
                "atual": atual,
                "prontas": [{k: h.get(k) for k in CAMPOS_PRONTA} for h in self._atendente.historico]}

    def imagem(self, id_, qual):
        if qual not in ("antes", "depois"):
            return ""
        for h in self._atendente.historico:
            if h["id"] == id_ and h.get(qual) and h[qual].exists():
                return "data:image/png;base64," + base64.b64encode(h[qual].read_bytes()).decode("ascii")
        return ""
