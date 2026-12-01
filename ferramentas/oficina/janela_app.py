import sys
import threading
from pathlib import Path

from janela.api import Api
from nucleo import trava
from nucleo.atendente import Atendente
from nucleo.box import Box
from oficina import ADB, DADOS

UI = Path(__file__).resolve().parent / "janela" / "ui"


def _embute(caminho, fecha):
    texto = caminho.read_text("utf-8")
    if fecha in texto.lower():
        raise ValueError(f"{caminho} contém {fecha}")
    return texto


def documento():
    modelo = (UI / "index.html").read_text("utf-8")
    estilo = "<style>\n" + _embute(UI / "app.css", "</style") + "\n</style>"
    script = "<script>\n" + _embute(UI / "app.js", "</script") + "\n</script>"
    return modelo.replace("<!--STYLE-->", estilo).replace("<!--SCRIPTS-->", script)


def main():
    import webview

    t = trava.pega(DADOS / "oficina.trava")
    if t is None:
        return 0
    box = Box(ADB)
    atendente = Atendente(box, DADOS / "trabalho")
    api = Api(atendente, box)
    atendente.progresso = api.progresso
    parar = threading.Event()
    threading.Thread(target=atendente.roda, args=(parar,), daemon=True).start()
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["REMOTE_DEBUGGING_PORT"] = None
    janela = webview.create_window("Oficina", html=documento(), js_api=api, width=760, height=860, min_size=(560, 600))
    janela.events.closing += lambda *_: parar.set()
    webview.start(http_server=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
