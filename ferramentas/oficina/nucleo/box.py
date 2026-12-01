import json
import re
import subprocess
import time
from pathlib import Path

FIFO = "/run/estacao.cmd"
FILA = "/mnt/fotos/.fila"
RESULTADO = "/data/oficina-resultado"
ANALISE = "/data/oficina-analise.json"
NOME_RE = re.compile(r"[\w.-]+")
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class BoxErro(Exception):
    pass


class RajadaAusente(BoxErro):
    pass


class FotoAusente(BoxErro):
    pass


class Box:
    def __init__(self, adb):
        self.adb = Path(adb)
        self._hora = False

    def _adb(self, *args, entrada=None, timeout=20):
        try:
            r = subprocess.run([str(self.adb), *args], input=entrada, capture_output=True, timeout=timeout,
                               creationflags=SEM_JANELA)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise BoxErro(f"adb {args[0]}: {e}") from None
        if r.returncode != 0:
            raise BoxErro(f"adb {args[0]}: {r.stderr.decode(errors='replace').strip()[:200]}")
        return r.stdout

    def conectada(self):
        try:
            return self._adb("get-state", timeout=5).strip() == b"device"
        except BoxErro:
            return False

    def fila(self):
        saida = self._adb("exec-out", f'for f in {FILA}/*.json; do [ -f "$f" ] && cat "$f"; done')
        ordens = []
        for linha in saida.decode("utf-8", errors="replace").splitlines():
            try:
                ordens.append(json.loads(linha))
            except ValueError:
                pass
        return ordens

    def _envia(self, linha):
        self._adb("shell", f"cat > {FIFO}", entrada=(linha + "\n").encode("utf-8"))

    def envia(self, linha):
        if not self._hora:
            self._envia(f"hora {int(time.time())}")
            self._hora = True
        self._envia(" ".join(linha.split()))

    def puxa_rajada(self, placa, foto, destino):
        if not (NOME_RE.fullmatch(placa) and NOME_RE.fullmatch(foto)):
            raise RajadaAusente(f"nome inválido: {placa}/{foto}")
        base = foto.rsplit(".", 1)[0]
        remoto = f"/mnt/fotos/{placa}/.rajadas/{base}"
        if b"sim" not in self._adb("exec-out", f'[ -f "{remoto}.json" ] && [ -f "{remoto}.nv12.gz" ] && echo sim'):
            raise RajadaAusente(f"{placa}/{foto} sem rajada")
        local = Path(destino) / ".rajadas"
        local.mkdir(parents=True, exist_ok=True)
        dados, meta = local / f"{base}.nv12.gz", local / f"{base}.json"
        self._adb("pull", f"{remoto}.nv12.gz", str(dados), timeout=120)
        self._adb("pull", f"{remoto}.json", str(meta))
        return dados, meta

    def _caminho(self, placa, nome):
        if not (NOME_RE.fullmatch(placa) and NOME_RE.fullmatch(nome)):
            raise FotoAusente(f"nome inválido: {placa}/{nome}")
        return f"/mnt/fotos/{placa}/{nome}"

    def tem_arquivo(self, placa, nome):
        return b"sim" in self._adb("exec-out", f'[ -f "{self._caminho(placa, nome)}" ] && echo sim')

    def puxa_arquivo(self, placa, nome, destino):
        if not self.tem_arquivo(placa, nome):
            raise FotoAusente(f"{placa}/{nome} não existe")
        self._adb("pull", self._caminho(placa, nome), str(destino), timeout=60)

    def envia_analise(self, registro, pasta):
        js = Path(pasta) / "analise.json"
        js.write_text(json.dumps(registro, ensure_ascii=False), encoding="utf-8")
        self._adb("push", str(js), ANALISE)

    def sinal(self, claude):
        self.envia(f"oficina_viva claude={1 if claude else 0} hora={int(time.time())}")

    def envia_resultado(self, png, relatorio):
        png = Path(png)
        js = png.with_suffix(".json")
        js.write_text(json.dumps(relatorio, ensure_ascii=False), encoding="utf-8")
        self._adb("push", str(png), RESULTADO + ".png", timeout=120)
        self._adb("push", str(js), RESULTADO + ".json")
