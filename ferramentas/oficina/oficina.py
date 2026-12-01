import argparse
import os
import sys
import threading
from pathlib import Path

from nucleo import trava
from nucleo.atendente import Atendente
from nucleo.box import Box

RAIZ = Path(__file__).resolve().parent
ADB = RAIZ.parent / "platform-tools" / "adb.exe"
DADOS = Path(os.environ.get("LOCALAPPDATA", RAIZ)) / "Oficina"


def _mostra(evento):
    if evento.get("camada"):
        print(f"  {evento['id']}: {evento['camada']}", flush=True)
    else:
        extra = f" ({evento['motivo']})" if evento.get("motivo") else ""
        print(f"{evento.get('id')}: {evento['estado']}{extra}", flush=True)


def main():
    p = argparse.ArgumentParser(description="Oficina: atende a fila de aumento de resolução da estação")
    modo = p.add_mutually_exclusive_group(required=True)
    modo.add_argument("--atender", action="store_true", help="atende a fila até Ctrl+C")
    modo.add_argument("--uma", action="store_true", help="atende uma ordem e sai")
    args = p.parse_args()
    t = trava.pega(DADOS / "oficina.trava")
    if t is None:
        print("A Oficina já está aberta.")
        return 1
    atendente = Atendente(Box(ADB), DADOS / "trabalho", progresso=_mostra)
    if args.uma:
        feita = atendente.atende_uma()
        print(f"{feita['foto']}: {feita['estado']} em {feita['segundos']} s" if feita else "Nada na fila.")
        return 0
    parar = threading.Event()
    print("Atendendo a fila da estação. Ctrl+C para sair.", flush=True)
    try:
        atendente.roda(parar)
    except KeyboardInterrupt:
        parar.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
