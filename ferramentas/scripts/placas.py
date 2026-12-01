"""Armazenamento das placas da estação: pastas, lixeira, anotações, notas de voz e miniaturas.

Cada placa é uma pasta em /mnt/fotos/<nome>/:
    placa.json                 nome e data de criação
    NNNN_<data>.png / .mp4     fotos e vídeos (como estavam na tela)
    NNNN_<data>.anot.json      anotações do item: pinos (posição relativa 0..1) e notas
    NNNN_<data>_nota01.wav     áudio de cada nota de voz (o texto fica no .anot.json)
    .originais/                quadro original inteiro de cada foto
    .miniaturas/               miniaturas da galeria (refeitas quando faltam)
    .rajadas/                  rajada de cada foto, para o aumento de resolução (rajadas.py)
    .registro.log              registro da placa: uma linha por evento, só cresce
    README.md                  itens atuais e o registro, refeito a cada evento (atualiza_readme)
As ordens das ferramentas de IA ficam em /mnt/fotos/.fila/ (fila.py) e acompanham a foto e a placa.
A leitura com IA de um item fica em "analises" no .anot.json dele, mais uma nota de texto.
Apagar uma placa move a pasta para /mnt/fotos/.lixeira/<nome>__<data>/, que é esvaziada depois de
LIXEIRA_DIAS dias.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

import fila
import rajadas

FOTOS = "/mnt/fotos"
LIXEIRA = f"{FOTOS}/.lixeira"
LIXEIRA_DIAS = 2
NOME_MAX = 32
OCULTAS = {"lost+found"}
MINI_W, MINI_H = 256, 192
REGISTRO = ".registro.log"
README = "README.md"
CERTEZAS = ("alta", "media", "baixa")
LINHAS_MAX, TEXTO_MAX = 8, 80
_TRAVA_REGISTRO = threading.RLock()   # a estação registra de várias threads


def nome_valido(nome):
    nome = "".join(ch for ch in nome.strip().replace(" ", "-") if ch.isalnum() or ch in "-_.")[:NOME_MAX]
    return nome.strip(".-")


def pasta(nome):
    return os.path.join(FOTOS, nome)


def _raiz_fila():
    return os.path.join(FOTOS, ".fila")


def existe(nome):
    return bool(nome) and os.path.isdir(pasta(nome))


def hora_valida():
    return time.localtime().tm_year >= 2025          # a box não tem bateria de relógio


def _agora():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return None


def _meta_nova(nome):
    """placa.json de uma placa nova. Com o relógio ainda não acertado, a data fica pendente: guarda o
    relógio errado e o boot, e corrige_datas() acerta quando a hora chegar (no mesmo boot)."""
    if hora_valida():
        return {"nome": nome, "criada": _agora()}
    return {"nome": nome, "criada": None, "criada_relogio": time.time(), "criada_boot": _boot_id()}


def cria(nome):
    """Cria a placa (ou só garante o placa.json e o registro de uma pasta antiga). Devolve True se é nova."""
    p = pasta(nome)
    nova = not os.path.isdir(p)
    os.makedirs(p, exist_ok=True)
    meta = os.path.join(p, "placa.json")
    if not os.path.exists(meta):
        with open(meta, "w", encoding="utf-8") as f:
            json.dump(_meta_nova(nome), f, ensure_ascii=False, indent=1)
    if nova:
        registra(nome, f"placa {nome} criada")
    else:
        garante_registro(nome)
    return nova


def corrige_datas(desloc):
    """Chamada quando o relógio é acertado: desloc = hora certa - hora errada, em segundos.

    Placas criadas sem hora neste mesmo boot ganham a data certa (relógio errado + desloc). As de
    outro boot não têm como ser corrigidas e ficam com "criada": null (data desconhecida).
    Devolve os nomes corrigidos."""
    if not os.path.isdir(FOTOS):
        return []
    boot, feitas = _boot_id(), []
    for n in os.listdir(FOTOS):
        meta = os.path.join(pasta(n), "placa.json")
        dados = _le_json(meta, None)
        if not dados or "criada_relogio" not in dados:
            continue
        if boot and dados.get("criada_boot") == boot:
            dados["criada"] = time.strftime("%Y-%m-%d %H:%M:%S",
                                            time.localtime(dados["criada_relogio"] + desloc))
            feitas.append(n)
        else:
            dados["criada"] = None
        dados.pop("criada_relogio", None)
        dados.pop("criada_boot", None)
        _grava_json(meta, dados)
    return feitas


def midias(nome, excluir=None):
    p = pasta(nome)
    if not os.path.isdir(p):
        return []
    return sorted(os.path.join(p, n) for n in os.listdir(p)
                  if n.endswith((".png", ".mp4")) and os.path.join(p, n) != excluir)


def lista():
    """Placas existentes, a mais recente primeiro: [{nome, itens, alterada}]."""
    if not os.path.isdir(FOTOS):
        return []
    saida = []
    for n in os.listdir(FOTOS):
        p = pasta(n)
        if n.startswith(".") or n in OCULTAS or not os.path.isdir(p):
            continue
        itens = midias(n)
        alterada = max([os.path.getmtime(i) for i in itens] + [os.path.getmtime(p)])
        saida.append({"nome": n, "itens": len(itens), "alterada": alterada})
    return sorted(saida, key=lambda x: -x["alterada"])


def renomeia(antigo, novo):
    novo = nome_valido(novo)
    if not novo or novo == antigo:
        return None
    if os.path.exists(pasta(novo)):
        raise FileExistsError(novo)
    os.rename(pasta(antigo), pasta(novo))
    meta = os.path.join(pasta(novo), "placa.json")
    dados = _le_json(meta, {"criada": _agora()})
    dados["nome"] = novo
    dados.setdefault("historico", []).append({"renomeada_de": antigo, "em": _agora()})
    _grava_json(meta, dados)
    fila.renomeia_placa(antigo, novo, raiz=_raiz_fila())
    registra(novo, f"placa renomeada de {antigo} para {novo}")
    return novo


def apaga(nome):
    """Move a placa inteira para a lixeira. Devolve o caminho na lixeira."""
    registra(nome, "placa apagada (movida para a lixeira)")
    os.makedirs(LIXEIRA, exist_ok=True)
    destino = os.path.join(LIXEIRA, f"{nome}__{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.move(pasta(nome), destino)
    fila.remove_da_placa(nome, raiz=_raiz_fila())
    return destino


def esvazia_lixeira(dias=LIXEIRA_DIAS):
    """Apaga de vez o que está na lixeira há mais de 'dias'. Devolve a lista do que apagou."""
    if not os.path.isdir(LIXEIRA):
        return []
    limite = time.time() - dias * 86400
    apagados = []
    for n in os.listdir(LIXEIRA):
        p = os.path.join(LIXEIRA, n)
        if os.path.getmtime(p) < limite:
            shutil.rmtree(p, ignore_errors=True)
            apagados.append(n)
    return apagados


# ---------------------------------------------------------------- anotações
def _base(midia):
    return os.path.splitext(midia)[0]


def arquivo_anot(midia):
    return _base(midia) + ".anot.json"


def _le_json(caminho, padrao):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def _grava_json(caminho, dados):
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    os.replace(tmp, caminho)


def anotacoes(midia):
    a = _le_json(arquivo_anot(midia), {})
    a.setdefault("pinos", [])
    a.setdefault("notas", [])
    return a


def tem_anotacao(midia):
    a = anotacoes(midia)
    return bool(a["pinos"] or a["notas"])


def adiciona_pino(midia, x, y):
    a = anotacoes(midia)
    n = max([p["n"] for p in a["pinos"]], default=0) + 1
    a["pinos"].append({"n": n, "x": round(x, 4), "y": round(y, 4), "quando": _agora()})
    _grava_json(arquivo_anot(midia), a)
    return n


def remove_ultimo_pino(midia):
    a = anotacoes(midia)
    if not a["pinos"]:
        return None
    p = a["pinos"].pop()
    for nota in a["notas"]:
        if nota.get("pino") == p["n"]:
            nota["pino"] = None
    _grava_json(arquivo_anot(midia), a)
    return p["n"]


def _copia_audio(midia, audio_origem):
    """Copia o áudio da fala para NNNN_notaKK.wav, com o primeiro KK livre (o número da nota muda
    quando uma nota é apagada, o do arquivo não). Devolve o nome do arquivo, ou None."""
    if not audio_origem or not os.path.exists(audio_origem):
        return None
    k = 1
    while os.path.exists(f"{_base(midia)}_nota{k:02d}.wav"):
        k += 1
    destino = f"{_base(midia)}_nota{k:02d}.wav"
    shutil.copyfile(audio_origem, destino)
    return os.path.basename(destino)


def adiciona_nota(midia, texto, audio_origem=None, pino=None, registrar=True):
    """Guarda uma nota (texto + cópia do áudio da fala) presa ao item e, se houver, a um pino.
    registrar=False para notas automáticas, cujo evento já vai para o registro por outro caminho."""
    a = anotacoes(midia)
    audio = _copia_audio(midia, audio_origem)
    a["notas"].append({"texto": texto, "audio": audio, "pino": pino, "quando": _agora()})
    _grava_json(arquivo_anot(midia), a)
    k = len(a["notas"])
    if registrar:
        registra_item(midia, f"nota {k} em {curto(midia)}" + (f" (pino {pino})" if pino else "") + f": {texto}")
    return k


def _nota(a, k):
    if not 1 <= k <= len(a["notas"]):
        raise ValueError(f"nota {k} não existe (o item tem {len(a['notas'])})")
    return a["notas"][k - 1]


def edita_nota(midia, k, texto, audio_origem=None):
    """Troca o texto da nota k (1, 2...), mantendo o pino. Com audio_origem (nota regravada pela voz),
    troca também o áudio; sem ele (texto corrigido pelo PC), o áudio original fica."""
    a = anotacoes(midia)
    n = _nota(a, k)
    novo = _copia_audio(midia, audio_origem)
    if novo:
        if n.get("audio"):
            try:
                os.remove(os.path.join(os.path.dirname(midia), n["audio"]))
            except OSError:
                pass
        n["audio"] = novo
    n["texto"] = texto
    n["editada"] = _agora()
    _grava_json(arquivo_anot(midia), a)
    registra_item(midia, f"nota {k} de {curto(midia)} editada: {texto}")


def apaga_nota(midia, k):
    """Apaga a nota k e o áudio dela. O pino da nota sai junto se nenhuma outra nota usa ele.
    Devolve o número do pino removido, ou None."""
    a = anotacoes(midia)
    n = _nota(a, k)
    a["notas"].remove(n)
    if n.get("audio"):
        try:
            os.remove(os.path.join(os.path.dirname(midia), n["audio"]))
        except OSError:
            pass
    pino = n.get("pino")
    if pino and not any(o.get("pino") == pino for o in a["notas"]):
        a["pinos"] = [p for p in a["pinos"] if p["n"] != pino]
    else:
        pino = None
    _grava_json(arquivo_anot(midia), a)
    registra_item(midia, f"nota {k} de {curto(midia)} apagada: {n.get('texto', '')}")
    return pino


def remove_midia(midia, registrar=True):
    """Apaga o item e tudo que é dele: original, anotações, áudios das notas e miniatura. O registro da
    placa guarda o que se sabia do item (notas e leitura); registrar=False quando ele vai ser trocado."""
    pasta_m, nome = os.path.split(midia)
    resumo = _resumo(midia) if registrar else None
    base = os.path.basename(_base(midia))
    alvos = [midia, os.path.join(pasta_m, ".originais", nome), arquivo_anot(midia),
             os.path.join(pasta_m, ".miniaturas", base + ".png")]
    alvos += [os.path.join(pasta_m, n) for n in os.listdir(pasta_m) if re.fullmatch(re.escape(base) + r"_nota\d+\.wav", n)]
    for a in alvos:
        try:
            os.remove(a)
        except OSError:
            pass
    rajadas.apaga(midia)
    fila.remove_da_foto(os.path.basename(pasta_m), nome, raiz=_raiz_fila())
    if registrar:
        tipo = "apagado" if midia.endswith(".mp4") else "apagada"
        registra_item(midia, f"{curto(midia)} {tipo}" + (f" ({resumo})" if resumo else ""))
    else:
        atualiza_readme(os.path.basename(pasta_m))


# ---------------------------------------------------------------- miniaturas
def miniatura(midia):
    """Caminho da miniatura (256x192) do item, gerando se ainda não existe."""
    pasta_m = os.path.join(os.path.dirname(midia), ".miniaturas")
    destino = os.path.join(pasta_m, os.path.basename(_base(midia)) + ".png")
    if os.path.exists(destino) and os.path.getmtime(destino) >= os.path.getmtime(midia):
        return destino
    os.makedirs(pasta_m, exist_ok=True)
    try:
        r = subprocess.run(["/usr/bin/ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", midia,
                            "-frames:v", "1", "-vf", f"scale={MINI_W}:{MINI_H}:force_original_aspect_ratio=decrease,"
                            f"pad={MINI_W}:{MINI_H}:(ow-iw)/2:(oh-ih)/2", destino], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return destino if r.returncode == 0 else None


# ---------------------------------------------------------------- girar foto já salva
def gira_foto(midia, graus=90):
    """Gira uma foto salva (sentido horário): a foto, o original, os pinos e a miniatura."""
    from PIL import Image
    graus = int(graus) % 360
    if graus == 0 or not midia.endswith(".png"):
        return False
    for caminho in (midia, os.path.join(os.path.dirname(midia), ".originais", os.path.basename(midia))):
        if os.path.exists(caminho):
            with Image.open(caminho) as im:
                girada = im.rotate(-graus, expand=True)      # PIL gira no sentido anti-horário
            girada.save(caminho)
    a = anotacoes(midia)
    for p in a["pinos"]:
        for _ in range(graus // 90):                       # 90° horário: (x, y) -> (1 - y, x)
            p["x"], p["y"] = round(1 - p["y"], 4), round(p["x"], 4)
    if a["pinos"] or a["notas"]:
        _grava_json(arquivo_anot(midia), a)
    try:
        os.remove(os.path.join(os.path.dirname(midia), ".miniaturas", os.path.basename(_base(midia)) + ".png"))
    except OSError:
        pass
    registra_item(midia, f"{curto(midia)} girada {graus}°")
    return True


# ---------------------------------------------------------------- leitura com IA
def _texto(v, maximo, nome):
    """Texto numa linha só, com no máximo 'maximo' caracteres, cortado numa palavra inteira (com "…")."""
    if not isinstance(v, str):
        raise ValueError(f"{nome} não é texto")
    v = " ".join(v.split())
    if len(v) <= maximo:
        return v
    corte = v[:maximo - 1].rsplit(" ", 1)[0] if " " in v[:maximo - 1] else v[:maximo - 1]
    return corte.rstrip(" ,;.:") + "…"


def _numero(v, nome):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{nome} não é número")
    return v


def valida_analise(dados):
    """Confere e limpa o registro de leitura que vem do PC. Levanta ValueError se não serve."""
    if not isinstance(dados, dict) or not isinstance(dados.get("linhas"), list):
        raise ValueError("sem linhas")
    if len(dados["linhas"]) > LINHAS_MAX:
        raise ValueError(f"mais de {LINHAS_MAX} linhas")
    linhas = []
    for l in dados["linhas"]:
        if not isinstance(l, dict):
            raise ValueError("linha inválida")
        if not isinstance(l.get("texto"), str):
            raise ValueError("texto da linha não é texto")
        texto = " ".join(l["texto"].split())
        if len(texto) > TEXTO_MAX:
            raise ValueError(f"linha com mais de {TEXTO_MAX} caracteres")
        certeza = str(l.get("certeza", "")).replace("é", "e")
        if certeza not in CERTEZAS:
            raise ValueError(f"certeza {certeza!r}")
        linhas.append({"texto": texto, "certeza": certeza, "duvidosos": _texto(l.get("duvidosos") or "", 200, "duvidosos")})
    limpo = {"linhas": linhas}
    for campo, maximo in (("componente", 200), ("observacoes", 400), ("modelo", 60), ("quando", 30)):
        limpo[campo] = _texto(dados.get(campo) or "", maximo, campo)
    imagem = _texto(dados.get("imagem_lida") or "", 80, "imagem_lida")
    if imagem and not re.fullmatch(r"[\w.-]+", imagem):
        raise ValueError("imagem_lida inválida")
    limpo["imagem_lida"] = imagem
    for campo in ("segundos", "tokens_entrada", "tokens_saida", "custo_usd"):
        if campo in dados:
            limpo[campo] = _numero(dados[campo], campo)
    return limpo


def texto_leitura(dados):
    linhas = [l["texto"] + (" (?)" if l["certeza"] == "baixa" else "") for l in dados.get("linhas", []) if l["texto"]]
    return " / ".join(linhas) or "nada legível"


def adiciona_analise(midia, dados):
    """Guarda a leitura com IA no item (em "analises" e como nota de texto) e no registro da placa."""
    dados = valida_analise(dados)
    dados["gravada"] = _agora()
    a = anotacoes(midia)
    a.setdefault("analises", []).append(dados)
    texto = texto_leitura(dados)
    a["notas"].append({"texto": f"Leitura com IA: {texto}", "audio": None, "pino": None, "quando": _agora()})
    _grava_json(arquivo_anot(midia), a)
    registra_item(midia, f"{curto(midia)} analisada com IA: {texto}")
    return texto


# ---------------------------------------------------------------- registro e README da placa
def curto(midia):
    """Nome curto do item no registro: 0026, 0026_ia."""
    base = os.path.basename(_base(midia))
    return base[:4] + ("_ia" if base.endswith("_ia") else "")


def _resumo(midia):
    a = anotacoes(midia)
    partes = []
    notas = [n["texto"] for n in a["notas"] if not n["texto"].startswith("Leitura com IA:")]
    if notas:
        partes.append("notas: " + "; ".join(notas))
    if a.get("analises"):
        partes.append("leitura com IA: " + texto_leitura(a["analises"][-1]))
    return "; ".join(partes)


def registra(nome, texto):
    """Acrescenta uma linha ao registro da placa e refaz o README."""
    p = pasta(nome)
    if not os.path.isdir(p):
        return
    quando = time.strftime("%Y-%m-%d %H:%M") if hora_valida() else "(sem hora)".ljust(16)
    with _TRAVA_REGISTRO:
        with open(os.path.join(p, REGISTRO), "a", encoding="utf-8") as f:
            f.write(f"{quando}  {' '.join(str(texto).split())}\n")
        atualiza_readme(nome)


def registra_item(midia, texto):
    registra(os.path.basename(os.path.dirname(midia)), texto)


def garante_registro(nome):
    """Placa sem registro (de antes do registro existir) ganha a primeira linha e o README."""
    if not os.path.isdir(pasta(nome)) or os.path.exists(os.path.join(pasta(nome), REGISTRO)):
        return False
    registra(nome, f"registro iniciado ({_contagem(midias(nome), ', ', ' e ')})")
    return True


def _contagem(itens, sep, ultimo):
    ni = sum(_base(m).endswith("_ia") for m in itens)
    nv = sum(m.endswith(".mp4") for m in itens)
    nf = len(itens) - ni - nv
    partes = [f"{nf} foto{'s' if nf != 1 else ''}"] + ([f"{ni} melhorada{'s' if ni != 1 else ''} com IA"] if ni else []) +         [f"{nv} vídeo{'s' if nv != 1 else ''}"]
    return sep.join(partes[:-1]) + ultimo + partes[-1]


def _leitura_md(an, pasta_m):
    partes = []
    for l in an["linhas"]:
        extra = l["certeza"] + (f"; duvidoso: {l['duvidosos']}" if l.get("duvidosos") else "")
        partes.append(f"{l['texto']} [{extra}]")
    lida = an.get("imagem_lida")
    if lida:
        lida = f"de `{lida}`" + ("" if os.path.exists(os.path.join(pasta_m, lida)) else " (apagada)")
    fonte = ", ".join(x for x in (lida or "", an.get("quando", ""),
                                  an.get("modelo", "")) if x)
    linhas = [f"Leitura com IA ({fonte}): " + (" / ".join(partes) or "nada legível")]
    if an.get("componente"):
        linhas.append(f"Componente: {an['componente']}")
    if an.get("observacoes"):
        linhas.append(f"Observações: {an['observacoes']}")
    return linhas


def _detalhes_md(midia, recuo):
    a = anotacoes(midia)
    linhas = []
    for k, n in enumerate(a["notas"], 1):
        if n["texto"].startswith("Leitura com IA:"):
            continue
        linhas.append(f"{recuo}- nota {k}" + (f" (pino {n['pino']})" if n.get("pino") else "") + f": {n['texto']}")
    if a.get("analises"):
        linhas += [f"{recuo}- {l}" for l in _leitura_md(a["analises"][-1], os.path.dirname(midia))]
    return linhas


def atualiza_readme(nome):
    """Refaz o README.md da placa: itens atuais (com notas e leitura) e o registro inteiro."""
    with _TRAVA_REGISTRO:
        _atualiza_readme(nome)


def _atualiza_readme(nome):
    p = pasta(nome)
    if not os.path.isdir(p):
        return
    criada = _le_json(os.path.join(p, "placa.json"), {}).get("criada") or ""
    if not (criada[:4].isdigit() and int(criada[:4]) >= 2025):
        criada = "data desconhecida"
    itens = midias(nome)
    md = [f"# {nome}", "", f"Criada: {criada} · " + _contagem(itens, " · ", " · "), "",
          "Gerado pela estação a cada mudança. O registro no fim só cresce (cópia de `.registro.log`).", "",
          "## Itens", ""]
    for m in itens:
        base = _base(m)
        if base.endswith("_ia") and os.path.exists(base[:-3] + ".png"):
            continue
        tipo = "vídeo" if m.endswith(".mp4") else ("foto melhorada" if base.endswith("_ia") else "foto")
        md.append(f"- **{curto(m)}** ({tipo}, `{os.path.basename(m)}`)")
        md += _detalhes_md(m, "  ")
        ia = base + "_ia.png"
        if not base.endswith("_ia") and os.path.exists(ia):
            md.append(f"  - melhorada com IA: `{os.path.basename(ia)}`")
            md += _detalhes_md(ia, "    ")
    if not itens:
        md.append("- nenhum item")
    md += ["", "## Registro", ""]
    try:
        with open(os.path.join(p, REGISTRO), encoding="utf-8") as f:
            for linha in f.read().splitlines():
                quando, _, texto = linha.partition("  ")
                md.append(f"- `{quando.strip()}` {texto.strip()}")
    except OSError:
        pass
    with _TRAVA_REGISTRO:
        tmp = os.path.join(p, README + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(md) + "\n")
        os.replace(tmp, os.path.join(p, README))
