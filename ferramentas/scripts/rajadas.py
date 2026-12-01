"""Rajada guardada com cada foto: os quadros crus (NV12) logo depois do disparo, para o aumento de resolução.

<placa>/.rajadas/<base>.nv12.gz   quadros concatenados, zlib nível 1
<placa>/.rajadas/<base>.json      n, w, h, formato, t, foto, toque {max_px, veredito}, tela {recorte, brilho, rotacao}
O .json é gravado por último: quem acha o .json acha a rajada inteira.
"""
import json
import os
import shutil
import zlib

PASTA = ".rajadas"
N_QUADROS = 24
MINIMO_QUADROS = 8
MINIMO_LIVRE = 1 << 30


def caminhos(midia):
    pasta_m, nome = os.path.split(midia)
    base = os.path.join(pasta_m, PASTA, os.path.splitext(nome)[0])
    return base + ".nv12.gz", base + ".json"


def tem(midia):
    return all(os.path.exists(c) for c in caminhos(midia))


def _troca(tmp, destino):
    os.chmod(tmp, 0o644)
    os.replace(tmp, destino)


def grava(midia, quadros, info):
    dados, meta = caminhos(midia)
    os.makedirs(os.path.dirname(dados), exist_ok=True)
    comprimido = zlib.compress(b"".join(quadros), 1)
    with open(dados + ".tmp", "wb") as f:
        f.write(comprimido)
    _troca(dados + ".tmp", dados)
    with open(meta + ".tmp", "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, separators=(",", ":"))
    _troca(meta + ".tmp", meta)
    return len(comprimido)


def apaga(midia):
    apagou = False
    for c in reversed(caminhos(midia)):
        try:
            os.remove(c)
            apagou = True
        except OSError:
            pass
    return apagou


def espaco_ok(pasta="/mnt/fotos", minimo=MINIMO_LIVRE):
    try:
        return shutil.disk_usage(pasta).free >= minimo
    except OSError:
        return False
