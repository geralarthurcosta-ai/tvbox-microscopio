"""Fila de ordens de serviço das ferramentas de IA: um JSON de uma linha por ordem em /mnt/fotos/.fila/.

Tipos: "aumento" (aumento de resolução) e "analise" (leitura pelo Claude). Ordem antiga sem tipo é aumento.
Uma foto tem no máximo uma ordem viva de cada tipo.

Só a estação grava aqui; a Oficina (PC) lê pelo ADB e muda o estado pelos comandos ordem_* do FIFO.
Estados: na_fila -> processando -> pronto | erro. Uma ordem parada em 'processando' volta para a fila
(reabre_orfas), e um resultado que chegue depois disso ainda é aceito.
"""
import json
import os
import re
import time

RAIZ = "/mnt/fotos/.fila"
ESTADOS = ("na_fila", "processando", "pronto", "erro")
VIVOS = ("na_fila", "processando")
TIPOS = ("aumento", "analise")
ID_RE = re.compile(r"\d{13}")
_TRANSICOES = {"na_fila": {"processando", "pronto", "erro"}, "processando": {"pronto", "erro", "na_fila"}}


def _arquivo(id_, raiz):
    return os.path.join(raiz, f"{id_}.json")


def _grava(ordem, raiz):
    os.makedirs(raiz, exist_ok=True)
    destino = _arquivo(ordem["id"], raiz)
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(ordem, ensure_ascii=False, separators=(",", ":")) + "\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, destino)
    return ordem


def le(id_, raiz=RAIZ):
    try:
        with open(_arquivo(id_, raiz), encoding="utf-8") as f:
            ordem = json.load(f)
    except (OSError, ValueError):
        return None
    ordem.setdefault("tipo", "aumento")
    return ordem


def lista(raiz=RAIZ):
    try:
        nomes = os.listdir(raiz)
    except OSError:
        return []
    ordens = [le(n[:-5], raiz) for n in nomes if n.endswith(".json") and ID_RE.fullmatch(n[:-5])]
    return sorted((o for o in ordens if o), key=lambda o: o["criada"])


def da_foto(placa, foto, tipo="aumento", raiz=RAIZ):
    achadas = [o for o in lista(raiz) if o["placa"] == placa and o["foto"] == foto and o["tipo"] == tipo]
    return achadas[-1] if achadas else None


def cria(placa, foto, fator=2, tipo="aumento", raiz=RAIZ):
    if tipo not in TIPOS:
        raise ValueError(f"tipo {tipo!r} não existe")
    viva = da_foto(placa, foto, tipo, raiz)
    if viva and viva["estado"] in VIVOS:
        raise ValueError(f"{placa}/{foto} já tem ordem de {tipo} {viva['estado']}")
    agora = time.time()
    n = int(agora * 1000)
    while os.path.exists(_arquivo(f"{n:013d}", raiz)):
        n += 1
    return _grava({"id": f"{n:013d}", "tipo": tipo, "placa": placa, "foto": foto, "fator": int(fator), "criada": agora,
                   "atualizada": agora, "estado": "na_fila"}, raiz)


def muda(id_, estado, raiz=RAIZ, **extra):
    ordem = le(id_, raiz)
    if ordem is None:
        raise ValueError(f"ordem {id_} não existe")
    if estado not in _TRANSICOES.get(ordem["estado"], ()):
        raise ValueError(f"ordem {id_}: {ordem['estado']} -> {estado} não vale")
    ordem.update(extra, estado=estado, atualizada=time.time())
    return _grava(ordem, raiz)


def reabre_orfas(agora, limite_s=600, raiz=RAIZ):
    reabertas = []
    for o in lista(raiz):
        if o["estado"] == "processando" and agora - o["atualizada"] > limite_s:
            muda(o["id"], "na_fila", raiz)
            reabertas.append(o["id"])
    return reabertas


def _remove(filtro, raiz):
    n = 0
    for o in lista(raiz):
        if filtro(o):
            try:
                os.remove(_arquivo(o["id"], raiz))
                n += 1
            except OSError:
                pass
    return n


def remove_da_foto(placa, foto, raiz=RAIZ):
    return _remove(lambda o: o["placa"] == placa and o["foto"] == foto, raiz)


def remove_ordem(id_, raiz=RAIZ):
    return _remove(lambda o: o["id"] == id_, raiz)


def remove_da_placa(placa, raiz=RAIZ):
    return _remove(lambda o: o["placa"] == placa, raiz)


def renomeia_placa(antigo, novo, raiz=RAIZ):
    n = 0
    for o in lista(raiz):
        if o["placa"] == antigo:
            o["placa"] = novo
            _grava(o, raiz)
            n += 1
    return n


def versao(raiz=RAIZ):
    try:
        return os.stat(raiz).st_mtime_ns
    except OSError:
        return 0
