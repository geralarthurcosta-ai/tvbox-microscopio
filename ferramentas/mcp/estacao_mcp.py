"""Servidor MCP da estação de microscópio (fase 5): o Claude Desktop e o Claude Code usam a box pelo ADB.

Roda no PC (stdio). A box continua offline: tudo passa pelo cabo USB (adb), sem rede.
Do lado da box:
  /run/estacao.cmd               FIFO de comandos da estação (uma linha por comando)
  /run/estacao.estado            estado atual em JSON
  /run/captura.png               quadro pedido pelo comando "captura" (fora da galeria)
  /usr/local/bin/galeria-json    galeria inteira em JSON (só leitura)
  /mnt/fotos/<placa>/            fotos, vídeos, anotações e notas de voz (ver placas.py)
No PC, o que é puxado fica em dados/capturas e dados/galeria/<placa>.

Orientação: a câmera entrega 640x480, mas a estação gira o quadro já na leitura da câmera, conforme
"rotacao" em /etc/estacao/config.json (comando "girar" ou botão do controle). Com 90° ou 270° o quadro
chega em pé (480x640). Tela, fotos, originais e capturas saem todos nessa mesma orientação.

Imagens vão para o Claude em PNG, sem perda: compressão com perda apaga a marcação a laser no topo preto
dos chips, e o custo em tokens depende só de largura x altura (o lado maior fica em até 1568 px).

Teste rápido sem cliente MCP:  .venv-mcp\\Scripts\\python mcp\\estacao_mcp.py --teste
"""
import io
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont

import marcacao  # noqa: E402  (mesma pasta)
import superres  # noqa: E402

FERRAMENTAS = Path(__file__).resolve().parents[1]
ADB = FERRAMENTAS / "platform-tools" / "adb.exe"
DADOS = FERRAMENTAS.parent / "dados"
CAPTURAS = DADOS / "capturas"
GALERIA = DADOS / "galeria"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NOME_MAX = 32                                       # igual a placas.py
ITEM_RE = re.compile(r"\d{4}[\w-]*\.(png|mp4)")      # NNNN[_data].png/.mp4
LADO_MAX = 1568              # acima disso a API reduz a imagem antes de o modelo ver: é só desperdício
LIMITE_PNG = 3_500_000       # bytes; em base64 fica ~4,7 MB, abaixo do limite de 5 MB por imagem da API
QUADROS_MAX = 8              # média de quadros: cada captura pelo ADB leva ~1 s (ffmpeg na box)
ZOOM_MIN, ZOOM_MAX = 1.0, 4.0                         # ZOOMS da estação: 1, 1,5, 2, 3 e 4
GIRO = {0: None, 90: PILImage.Transpose.ROTATE_270,   # graus no sentido horário, como o "girar" da box
        180: PILImage.Transpose.ROTATE_180, 270: PILImage.Transpose.ROTATE_90}
FOTO_PC = "/data/mcp-foto.png"                        # foto processada que a estação põe na galeria

# Avisos automáticos no texto do medir e do capturar
LIMIAR_SATURADO = 5.0        # % de pixels >= 250 na região: "saturado, baixe a luz"
QUEDA_FOCO = 0.40            # nitidez 40% abaixo da última medida (mesma região e zoom): "foco caiu"
DESLOC_MEXEU = 1.5           # px entre quadros da média: "peça mexeu durante a captura"

servidor = MCPServer(
    "estacao-microscopio",
    instructions=(
        "Microscópio USB numa TV box ligada ao PC por ADB, sem rede. Cada trabalho é uma 'placa' com fotos, "
        "vídeos, pinos e notas. Posições e recortes são relativos (0 a 1) à imagem da tela. Ler um chip: "
        "medir (só texto) e ajustar até focar e expor bem; mostrar_regiao/foco_assistido ajudam o usuário a "
        "posicionar; então capturar com recorte, girar, ampliar e realce. A câmera só tem 640x480: para "
        "mais detalhe, super_resolucao (rajada com um toque leve na bancada). "
        "Fale em português."
    ),
)
_hora_acertada = False


# ---------------------------------------------------------------- ADB
def _adb(*args, entrada=None, timeout=20):
    try:
        r = subprocess.run([str(ADB), *args], input=entrada, capture_output=True, timeout=timeout,
                           creationflags=SEM_JANELA)
    except subprocess.TimeoutExpired:
        raise ToolError(f"ADB não respondeu em {timeout} s ({args[0]})") from None
    erro = r.stderr.decode(errors="replace")
    if r.returncode != 0 or "no devices" in erro or "not found" in erro:
        if "no devices" in erro or "device offline" in erro or "unauthorized" in erro:
            raise ToolError("A box não está conectada pelo USB (adb não achou o aparelho).")
        raise ToolError(f"adb {args[0]} falhou: {erro.strip()[:300]}")
    return r.stdout


def _shell(comando, **kw):
    """Comando no shell da box (usuário shell, uid 2000). Só para comandos fixos, sem texto do usuário."""
    return _adb("exec-out", comando, **kw)


def _envia(linha):
    """Uma linha no FIFO da estação. O texto vai pela entrada padrão, sem passar pelo shell da box."""
    global _hora_acertada
    linha = " ".join(linha.split())                   # uma linha só, sem quebras
    if linha.startswith("hora "):
        _hora_acertada = True
    elif not _hora_acertada:
        _envia(f"hora {int(time.time())}")             # a box não tem bateria de relógio
    _adb("shell", "cat > /run/estacao.cmd", entrada=(linha + "\n").encode("utf-8"))


def _estado():
    e = json.loads(_shell("cat /run/estacao.estado").decode("utf-8"))
    if e.get("hora_valida") is False:                 # box religada (ou nenhum comando ainda): acerta já,
        _envia(f"hora {int(time.time())}")             # antes que uma placa nova nasça sem data
    return e


def _galeria():
    return json.loads(_shell("/usr/local/bin/galeria-json", timeout=40).decode("utf-8"))["placas"]


def _mtime(caminho):
    return _shell(f"stat -c %y {caminho} 2>/dev/null").decode().strip()


def _nome_valido(nome):
    """Mesma regra de placas.nome_valido na box."""
    nome = "".join(ch for ch in nome.strip().replace(" ", "-") if ch.isalnum() or ch in "-_.")[:NOME_MAX]
    return nome.strip(".-")


def _acha_placa(nome):
    placas = _galeria()
    for p in placas:
        if p["nome"] == nome:
            return p
    for p in placas:                                  # sem diferenciar maiúsculas
        if p["nome"].lower() == nome.lower():
            return p
    nomes = ", ".join(p["nome"] for p in placas) or "nenhuma"
    raise ToolError(f"Placa '{nome}' não existe. Placas: {nomes}")


def _acha_item(placa, arquivo):
    p = _acha_placa(placa)
    for i in p["itens"]:
        if i["arquivo"] == arquivo or (arquivo.isdigit() and i["num"] == int(arquivo)):
            return p, i
    raise ToolError(f"Item '{arquivo}' não existe na placa {p['nome']}.")


# ---------------------------------------------------------------- imagens
def _abre(caminho):
    with PILImage.open(caminho) as img:
        return img.convert("RGB")


def _desenha_pinos(img, pinos):
    d = ImageDraw.Draw(img)
    try:
        fonte = ImageFont.truetype("arialbd.ttf", 18)
    except OSError:
        fonte = ImageFont.load_default()
    for p in pinos:
        x, y = p["x"] * img.width, p["y"] * img.height
        d.ellipse((x - 11, y - 11, x + 11, y + 11), outline=(255, 210, 0), width=3)
        d.text((x + 13, y - 24), str(p["n"]), fill=(255, 210, 0), font=fonte, stroke_width=2,
               stroke_fill=(0, 0, 0))
    return img


def _png(img):
    """Imagem para o Claude, em PNG (sem perda). Se passar do limite de bytes, reduz até caber."""
    while True:
        buf = io.BytesIO()
        img.save(buf, "PNG")
        if buf.tell() <= LIMITE_PNG or max(img.size) <= 256:
            return Image(data=buf.getvalue(), format="png"), img.size
        img = img.resize((int(img.width * 0.85), int(img.height * 0.85)), PILImage.Resampling.LANCZOS)


def _le_recorte(texto):
    """'x0,y0,x1,y1' relativos (0 a 1) -> tupla, ou None se vazio."""
    if not texto or not str(texto).strip():
        return None
    try:
        r = tuple(float(v) for v in str(texto).replace(";", ",").split(","))
    except ValueError:
        raise ToolError("recorte: use 'x0,y0,x1,y1' com números de 0 a 1, ex.: 0.3,0.4,0.7,0.6") from None
    if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
        raise ToolError("recorte: precisa de 4 valores de 0 a 1, com x0 < x1 e y0 < y1.")
    return r


def _corta(img, r):
    if r is None:
        return img
    caixa = (round(r[0] * img.width), round(r[1] * img.height), round(r[2] * img.width), round(r[3] * img.height))
    if caixa[2] - caixa[0] < 8 or caixa[3] - caixa[1] < 8:
        raise ToolError(f"recorte pequeno demais: {caixa[2] - caixa[0]}x{caixa[3] - caixa[1]} px.")
    return img.crop(caixa)


def _realce(img):
    """CLAHE só na luminância (L do Lab): sobe o contraste local sem mexer na cor."""
    lab = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2LAB)
    lab[..., 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[..., 0])
    return PILImage.fromarray(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB))


def _processa(img, girar=0, recorte=None, ampliar=1.0, realce=False):
    """Ordem: recorte (nas coordenadas do quadro como chega da box) -> realce -> girar -> ampliar.
    Devolve (imagem, fator de ampliação aplicado)."""
    if girar not in GIRO:
        raise ToolError("girar: use 0, 90, 180 ou 270 (sentido horário).")
    if not 0.1 <= ampliar <= 8:
        raise ToolError("ampliar: use um fator de 0.1 a 8.")
    img = _corta(img, recorte)
    if realce:
        img = _realce(img)
    if GIRO[girar] is not None:
        img = img.transpose(GIRO[girar])
    fator = min(ampliar, LADO_MAX / max(img.size))
    if abs(fator - 1) > 0.01:
        img = img.resize((max(1, round(img.width * fator)), max(1, round(img.height * fator))),
                         PILImage.Resampling.LANCZOS)
    return img, fator


def _alinha_media(caminhos):
    """Média dos quadros, cada um alinhado ao primeiro por correlação de fase (subpixel).
    Devolve (imagem, maior deslocamento encontrado em px)."""
    quadros = [np.asarray(_abre(c), dtype=np.float32) for c in caminhos]
    ref = cv2.cvtColor(quadros[0], cv2.COLOR_RGB2GRAY)
    janela = cv2.createHanningWindow(ref.shape[::-1], cv2.CV_32F)
    soma, maior = quadros[0].copy(), 0.0
    h, w = ref.shape
    for q in quadros[1:]:
        (dx, dy), _ = cv2.phaseCorrelate(ref, cv2.cvtColor(q, cv2.COLOR_RGB2GRAY), janela)
        maior = max(maior, math.hypot(dx, dy))
        m = np.float32([[1, 0, -dx], [0, 1, -dy]])
        soma += cv2.warpAffine(q, m, (w, h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REFLECT)
    img = PILImage.fromarray(np.clip(soma / len(quadros) + 0.5, 0, 255).astype(np.uint8))
    return img, maior


def _medidas(img):
    """Nitidez (variância do Laplaciano) e exposição na luminância."""
    y = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
    p5, mediana, p95 = np.percentile(y, (5, 50, 95))
    return {"nitidez": float(cv2.Laplacian(y, cv2.CV_64F).var()), "mediana": float(mediana),
            "p5": float(p5), "p95": float(p95), "saturados": 100.0 * float((y >= 250).mean()),
            "pretos": 100.0 * float((y <= 5).mean()), "tamanho": f"{y.shape[1]}x{y.shape[0]}"}


def _puxa(remoto, local):
    local.parent.mkdir(parents=True, exist_ok=True)
    _adb("pull", remoto, str(local), timeout=120)
    return local


def _descreve_anot(item):
    linhas = []
    for p in item["pinos"]:
        linhas.append(f"  pino {p['n']}: x={p['x']:.2f} y={p['y']:.2f}")
    for k, n in enumerate(item["notas"], 1):
        alvo = f" (pino {n['pino']})" if n.get("pino") else ""
        audio = " [áudio]" if n.get("audio") else ""
        linhas.append(f"  nota {k}{alvo}{audio}: {n['texto']}")
    return "\n".join(linhas)


# ---------------------------------------------------------------- medidas e avisos
_ultima_nitidez = {}         # (recorte, zoom, inteira, média) -> última nitidez medida


def _avisos(m, chave, desloc=None):
    avisos = []
    if m["saturados"] > LIMIAR_SATURADO:
        avisos.append("saturado, baixe a luz")
    anterior = _ultima_nitidez.get(chave)
    if anterior and m["nitidez"] < anterior * (1 - QUEDA_FOCO):
        avisos.append("foco caiu")
    _ultima_nitidez[chave] = m["nitidez"]
    if desloc is not None and desloc > DESLOC_MEXEU:
        avisos.append("peça mexeu durante a captura")
    return avisos


def _texto_medidas(m, avisos):
    t = (f"medidas ({m['tamanho']} px): nitidez {m['nitidez']:.0f}, mediana {m['mediana']:.0f}, "
         f"p5 {m['p5']:.0f}, p95 {m['p95']:.0f}, saturados {m['saturados']:.1f}%, pretos {m['pretos']:.1f}%")
    return t + ("\nAVISO: " + "; ".join(avisos) if avisos else "")


def _chave(r, zoom, inteira, media):
    return (tuple(round(v, 3) for v in r) if r else None, zoom, inteira, media)


def _quadro(inteira, nome, quadros, base=None):
    """Quadro para processar: 'base' (já puxado) ou uma captura nova, mais a média alinhada de
    'quadros' capturas. Devolve (imagem, caminho salvo, texto, deslocamento ou None)."""
    if not 1 <= quadros <= QUADROS_MAX:
        raise ToolError(f"quadros: de 1 a {QUADROS_MAX}.")
    local = base or _captura(inteira, CAPTURAS / f"{nome}.png")
    if quadros == 1:
        return _abre(local), local, f"salva em {local}", None
    extras = [_captura(inteira, CAPTURAS / f".media{k}.png") for k in range(1, quadros)]
    img, desloc = _alinha_media([local, *extras])
    for c in extras:
        c.unlink(missing_ok=True)
    media = CAPTURAS / f"{nome}-media{quadros}.png"
    img.save(media)
    return img, local, f"salva em {local}; média alinhada de {quadros} quadros em {media} " \
                       f"(deslocamento máx. {desloc:.1f} px)", desloc


def _fonte(inteira, e):
    """De onde veio a imagem: muda as medidas (brilho) e, com zoom, o que o recorte enquadra."""
    if inteira:
        return "fonte: quadro inteiro (sem zoom nem brilho)"
    return f"fonte: tela (zoom {e.get('zoom')}x, brilho {e.get('brilho')})"


def _prepara(img, r, girar, ampliar, realce, chave, desloc, fonte):
    """Mede a região (antes do processamento) e processa. Devolve (imagem final, texto)."""
    m = _medidas(_corta(img, r))
    original = img.size
    img, fator = _processa(img, girar, r, ampliar, realce)
    passos = [f"recorte {','.join(f'{v:g}' for v in r)}" if r else "", "realce" if realce else "",
              f"girada {girar}°" if girar else "", f"ampliada {fator:.2f}x" if abs(fator - 1) > 0.01 else ""]
    passos = ", ".join(p for p in passos if p)
    texto = f"{fonte}, quadro {original[0]}x{original[1]}" + (f" -> {passos}" if passos else "")
    return img, texto + "\n" + _texto_medidas(m, _avisos(m, chave, desloc))


def _mostra(img, texto):
    imagem, tam = _png(img)
    reduzida = " (reduzida para caber no limite de bytes)" if tam != img.size else ""
    return [f"{texto}\nmostrada {tam[0]}x{tam[1]} PNG{reduzida}", imagem]


# ---------------------------------------------------------------- ferramentas
@servidor.tool()
def estado() -> str:
    """Estado da estação: placa, zoom, brilho, rotação, quadro, foco assistido, ocultar (0 tudo,
    1 sem dicas/info, 2 só a imagem; ao vivo e item da galeria) etc."""
    return json.dumps(_estado(), ensure_ascii=False, indent=1)


def _captura(inteira, local):
    """Pede um quadro à estação e puxa para 'local' (~1 s, quase tudo é o ffmpeg na box)."""
    antes = _mtime("/run/captura.png")
    _envia("captura " + ("inteira" if inteira else "tela"))
    for _ in range(60):
        time.sleep(0.1)
        agora = _mtime("/run/captura.png")
        if agora and agora != antes:
            break
    else:
        raise ToolError("A estação não gerou a captura (câmera desconectada?).")
    return _puxa("/run/captura.png", local)


@servidor.tool()
def capturar(inteira: bool = False, nome: str = "", recorte: str = "", realce: bool = False, girar: int = 0,
             ampliar: float = 1.0, quadros: int = 1) -> list:
    """Imagem atual do microscópio (fora da galeria), com as medidas da região.

    inteira: sem zoom/brilho da tela. recorte: 'x0,y0,x1,y1' (0 a 1). realce: CLAHE.
    girar: 0/90/180/270 horário. ampliar: fator (lado maior até 1568 px).
    quadros: 1 a 8, média alinhada (~1 s cada, peça parada).
    """
    r = _le_recorte(recorte)
    e = _estado()
    nome = _nome_valido(nome) or time.strftime("%Y%m%d-%H%M%S")
    img, _, texto, desloc = _quadro(inteira, nome, quadros)
    img, processo = _prepara(img, r, girar, ampliar, realce, _chave(r, e.get("zoom"), inteira, quadros > 1),
                             desloc, _fonte(inteira, e))
    return _mostra(img, f"Captura {texto}\n{processo}")


# Super-resolução: tempos medidos na box e no PC (Ryzen 5 5500), para a estimativa antes da rajada
CONTAGEM_S = 1.8             # 3-2-1 na TV antes da coleta
PULL_S_POR_QUADRO = 0.03     # adb pull de um quadro NV12 de 480x640
PROC_S_POR_AMOSTRA = 8e-7    # reconstrução: segundos por (pixel do recorte x fator² x quadro)
DESLOC_ESCORREGOU = 5.0      # px: acima disso, a peça escorregou (a TV também chama de "forte demais")


def _estimativa(caixa_px, fator, quadros, passo):
    w, h = caixa_px[2] - caixa_px[0] + 32, caixa_px[3] - caixa_px[1] + 32      # com a margem do alinhamento
    rajada = CONTAGEM_S + quadros * passo / 30 + quadros * PULL_S_POR_QUADRO
    return rajada, PROC_S_POR_AMOSTRA * w * h * fator * fator * quadros + 0.05 * quadros


ESPERA_CHAMADA_S = 40        # quanto uma chamada espera o OK antes de devolver "armada" (o cliente corta chamadas longas)
_armada = None               # rajada esperando o OK na TV: {"antes": mtime do .json, "chave": (n, passo, regiao)}


def _rajada(n, passo, espera_botao=False, regiao=None):
    """Pede n quadros crus seguidos à estação e devolve (lista RGB do quadro inteiro, info do .json).

    espera_botao: a rajada fica armada na TV, sem prazo, até o usuário apertar OK (VOLTAR cancela). Se o
    OK não vier em ESPERA_CHAMADA_S, devolve (None, None) e a rajada continua armada: a próxima chamada
    com os mesmos parâmetros só busca o resultado, sem armar outra."""
    global _armada
    chave = (n, passo, tuple(regiao or ()))
    if _armada and _armada["chave"] == chave and (
            _mtime("/run/rajada.json") != _armada["antes"] or _estado().get("rajada") == "esperando"):
        antes = _armada["antes"]                      # a mesma rajada: já armada, ou pronta esperando o PC
    else:
        antes = _mtime("/run/rajada.json")
        reg = " " + " ".join(f"{v:.4f}" for v in regiao) if regiao else ""
        _envia(f"rajada {n} {passo} {-1 if espera_botao else 0}{reg}")
        _armada = {"antes": antes, "chave": chave} if espera_botao else None
    t0 = time.monotonic()
    coleta = CONTAGEM_S + n * passo / 25 + 10
    limite = t0 + coleta + (ESPERA_CHAMADA_S if espera_botao else 0)
    estado_t = 0.0
    while True:
        time.sleep(0.3)
        agora = _mtime("/run/rajada.json")
        if agora and agora != antes:
            break
        if espera_botao and time.monotonic() - estado_t > 1.5:
            estado_t = time.monotonic()
            r = _estado().get("rajada")
            if r == "esperando" and estado_t - t0 > ESPERA_CHAMADA_S:
                return None, None                     # continua armada na TV
            if r is None and estado_t - t0 > 3 and _mtime("/run/rajada.json") == antes:
                _armada = None
                raise ToolError("A rajada armada sumiu da estação (estação reiniciada?). Chame de novo.")
            if r in ("contando", "coletando"):
                limite = max(limite, time.monotonic() + coleta)
        if time.monotonic() > limite:
            _armada = None
            raise ToolError("A estação não terminou a rajada (câmera desconectada?).")
    _armada = None
    info = json.loads(_shell("cat /run/rajada.json").decode())
    if info.get("erro"):
        raise ToolError(f"A rajada não aconteceu: {info['erro']}.")
    bruto = _puxa("/run/rajada.raw", CAPTURAS / ".rajada.raw").read_bytes()
    w, h = info["w"], info["h"]
    tam = w * h * 3 // 2
    if len(bruto) != tam * info["n"]:
        raise ToolError("Rajada incompleta.")
    quadros = [cv2.cvtColor(np.frombuffer(bruto, np.uint8, tam, k * tam).reshape(h * 3 // 2, w), cv2.COLOR_YUV2RGB_NV12)
               for k in range(info["n"])]
    return quadros, info


@servidor.tool()
def super_resolucao(recorte: str, fator: int = 2, quadros: int = 24, passo: int = 3, espera_botao: bool = True,
                    comparar: str = "nao", girar: int = 0, realce: bool = False,
                    estimar: bool = False, nome: str = "") -> list:
    """Junta uma rajada numa imagem fator x mais fina da região (detalhe real, sem IA que inventa).
    recorte 'x0,y0,x1,y1' no quadro inteiro (localizar_marcacao dá as linhas). espera_botao: a rajada
    fica armada na TV, sem prazo, até o usuário apertar OK; se a resposta for "armada", chame de novo
    com os mesmos recorte, quadros e passo depois que ele apertar. comparar: nao, faixa (+1/3 de
    Lanczos embaixo) ou lado. estimar: só devolve o tempo previsto."""
    r = _le_recorte(recorte)
    if r is None:
        raise ToolError("Informe o recorte da região (a super-resolução é cara no quadro inteiro).")
    if fator not in (2, 3) or not 6 <= quadros <= 48 or not 1 <= passo <= 10:
        raise ToolError("fator 2 ou 3; quadros de 6 a 48; passo de 1 a 10.")
    comparar = {"true": "lado", "false": "nao", "sim": "lado"}.get(str(comparar).lower(), str(comparar).lower())
    if comparar not in ("nao", "faixa", "lado"):
        raise ToolError("comparar: nao, faixa ou lado.")
    e = _estado()
    w, h = (int(v) for v in e.get("quadro", "480x640").split("x"))
    caixa = (round(r[0] * w), round(r[1] * h), round(r[2] * w), round(r[3] * h))
    if caixa[2] - caixa[0] < 16 or caixa[3] - caixa[1] < 16:
        raise ToolError("Recorte pequeno demais (mínimo 16 px no quadro).")
    if max(caixa[2] - caixa[0], caixa[3] - caixa[1]) * fator > LADO_MAX:
        raise ToolError(f"Recorte grande demais para {fator}x: o lado maior passaria de {LADO_MAX} px.")
    est_raj, est_proc = _estimativa(caixa, fator, quadros, passo)
    previsto = f"previsto: rajada ~{est_raj:.0f} s + processamento ~{est_proc:.0f} s"
    if estimar:
        return [previsto + (" (contados a partir do OK)" if espera_botao else "")]
    t0 = time.monotonic()
    lista, info = _rajada(quadros, passo, espera_botao, r)
    if lista is None:
        return [f"Rajada armada na TV, esperando o OK do usuário (sem prazo; VOLTAR cancela). Depois do OK, "
                f"chame super_resolucao de novo com recorte {recorte}, quadros {quadros} e passo {passo} para "
                f"buscar o resultado ({previsto})."]
    t1 = time.monotonic()
    _envia(f"texto Processando super-resolução (~{est_proc:.0f} s)")
    sr_rgb, si = superres.super_resolve(lista, caixa, fator)
    t2 = time.monotonic()
    _envia("texto Super-resolução pronta")
    corte = lista[si["referencia"]][caixa[1]:caixa[3], caixa[0]:caixa[2]]
    m = _medidas(PILImage.fromarray(corte))
    av = _avisos(m, _chave(r, "sr", True, True))
    if si["desloc_max"] > DESLOC_ESCORREGOU:
        av.append(f"a peça escorregou ({si['desloc_max']:.0f} px): o recorte acompanhou o alinhamento, mas confira "
                  "se a região inteira está na imagem")
    elif si["cobertura"] < 0.5:
        av.append("pouco deslocamento entre quadros: toque um pouco mais forte durante a rajada")
    if si["fora"]:
        av.append(f"{si['fora']} quadros descartados porque a região saiu do quadro")
    if si["usados"] < 0.6 * si["quadros"]:
        av.append("muitos quadros descartados: a peça mexeu demais ou saiu de foco")
    nome = _nome_valido(nome) or time.strftime("%Y%m%d-%H%M%S")
    PILImage.fromarray(lista[si["referencia"]]).save(CAPTURAS / f"{nome}.png")   # referência, sem processamento
    img = PILImage.fromarray(sr_rgb)
    img.save(CAPTURAS / f"{nome}-sr{fator}x.png")
    lan = PILImage.fromarray(corte).resize(img.size, PILImage.Resampling.LANCZOS)
    n_sr = _medidas(img)["nitidez"]
    n_lan = _medidas(lan)["nitidez"]
    img, _ = _processa(img, girar, None, 1.0, realce)
    lan, _ = _processa(lan, girar, None, 1.0, realce)
    if comparar == "lado":
        junta = PILImage.new("RGB", (lan.width + img.width + 8, img.height), (255, 255, 255))
        junta.paste(lan, (0, 0))
        junta.paste(img, (lan.width + 8, 0))
        img = junta
    elif comparar == "faixa":                              # só o terço do meio do Lanczos, embaixo
        faixa = lan.crop((0, lan.height // 3, lan.width, 2 * lan.height // 3))
        junta = PILImage.new("RGB", (img.width, img.height + faixa.height + 6), (255, 255, 255))
        junta.paste(img, (0, 0))
        junta.paste(faixa, (0, img.height + 6))
        img = junta
    toque = info.get("toque", {})
    texto = (f"Super-resolução {fator}x da região {recorte} (fonte: quadro inteiro"
             + (f"; a tela está com zoom {e.get('zoom')}x, o recorte NÃO segue o zoom" if e.get("zoom") != 1.0 else "")
             + f")\nquadros usados {si['usados']} de {si['quadros']}, cobertura de fase {si['cobertura']:.0%}, "
             f"deslocamento máx. {si['desloc_max']:.1f} px, rotação máx. {si['rot_max']:.2f}°"
             + (f"; toque na TV: {toque['veredito']}" if toque else "")
             + f"\nrajada {t1 - t0:.1f} s, processamento {t2 - t1:.1f} s ({previsto}); "
             f"salva em {CAPTURAS / (nome + f'-sr{fator}x.png')}"
             + f"\nnitidez da imagem final: super-resolução {n_sr:.0f}, Lanczos de 1 quadro {n_lan:.0f}"
             + {"lado": "\nà esquerda: Lanczos de 1 quadro; à direita: super-resolução",
                "faixa": "\nembaixo: faixa do meio do Lanczos de 1 quadro, para referência", "nao": ""}[comparar]
             + "\n" + _texto_medidas(m, av))
    return _mostra(img, texto)


@servidor.tool()
def localizar_marcacao() -> str:
    """Acha o chip e as linhas de texto no quadro inteiro e devolve os recortes de cada linha (só texto,
    sem imagem), prontos para super_resolucao ou capturar(inteira=true)."""
    e = _estado()
    rgb = np.asarray(_abre(_captura(True, CAPTURAS / ".localizar.png")))
    h, w = rgb.shape[:2]
    r = marcacao.localiza(rgb)
    rel = lambda c: f"{c[0] / w:.3f},{c[1] / h:.3f},{c[2] / w:.3f},{c[3] / h:.3f}"      # noqa: E731
    c = r["chip"]
    giro = (" (girar 90 ou 270 para ler)" if r["orientacao"] == "vertical" else
            " (se estiver de cabeça para baixo, girar 180)")
    if c is None:
        linhas = ["chip não isolado (ocupa o quadro, ou não há chip): linhas procuradas no quadro inteiro; "
                  f"texto na {r['orientacao']}{giro}"]
    else:
        linhas = [f"chip: {rel(c)} ({c[2] - c[0]}x{c[3] - c[1]} px); texto na {r['orientacao']}{giro}"]
    for k, (l, borda) in enumerate(zip(r["linhas"], r["borda"]), 1):
        alt = (l[3] - l[1]) if r["orientacao"] == "horizontal" else (l[2] - l[0])
        linhas.append(f"linha {k}: {rel(l)} ({l[2] - l[0]}x{l[3] - l[1]} px, letra ~{alt} px)"
                      + ("  [colada na borda: pode ser a fileira de pinos]" if borda else ""))
    if not r["linhas"]:
        linhas.append("nenhuma linha de texto achada no chip (foco, luz ou marcação muito fraca)")
    if e.get("zoom") != 1.0:
        linhas.append(f"coordenadas do quadro inteiro (a tela está com zoom {e.get('zoom')}x)")
    return "\n".join(linhas)


@servidor.tool()
def medir(recorte: str = "", inteira: bool = False) -> str:
    """Só texto (~100 tokens): nitidez (variância do Laplaciano), mediana, p5, p95, % saturados e pretos.
    Use antes de capturar. recorte e inteira como em capturar."""
    r = _le_recorte(recorte)
    e = _estado()
    m = _medidas(_corta(_abre(_captura(inteira, CAPTURAS / ".medir.png")), r))
    return f"{_fonte(inteira, e)}, região {recorte or 'inteira'}\n" + \
        _texto_medidas(m, _avisos(m, _chave(r, e.get("zoom"), inteira, False)))


@servidor.tool()
def ajustar(zoom: float | None = None, brilho: int | None = None, congelar: bool | None = None) -> str:
    """Muda a imagem ao vivo, como o controle. zoom 1 a 4 (1, 1.5, 2, 3, 4); brilho 0 a 100 (só desloca
    o Y depois da câmera: não recupera o que saturou); congelar true/false."""
    if zoom is None and brilho is None and congelar is None:
        raise ToolError("Informe zoom, brilho ou congelar.")
    if zoom is not None:
        if not ZOOM_MIN <= zoom <= ZOOM_MAX:
            raise ToolError(f"zoom: de {ZOOM_MIN:g} a {ZOOM_MAX:g}.")
        _envia(f"zoom {zoom:g}")
    if brilho is not None:
        if not 0 <= brilho <= 100:
            raise ToolError("brilho: de 0 a 100.")
        _envia(f"brilho {int(brilho)}")
    if congelar is not None and bool(_estado().get("congelado")) != congelar:
        _envia("congelar")                            # o comando alterna
    time.sleep(0.4)
    e = _estado()
    texto = f"zoom {e.get('zoom')}x, brilho {e.get('brilho')}, {'congelada' if e.get('congelado') else 'ao vivo'}"
    if brilho is not None and e.get("brilho") != int(brilho):
        texto += f"\nAtenção: o brilho pedido ({int(brilho)}) não foi aplicado."
    return texto


@servidor.tool()
def mostrar_regiao(recorte: str, segundos: float = 5) -> str:
    """Desenha o retângulo do recorte na TV por alguns segundos (1 a 60), para posicionar a peça."""
    r = _le_recorte(recorte)
    if r is None:
        raise ToolError("Informe o recorte 'x0,y0,x1,y1'.")
    seg = min(60.0, max(1.0, float(segundos)))
    _envia("regiao " + " ".join(f"{v:.4f}" for v in r) + f" {seg:g}")
    return f"Retângulo {recorte} na tela por {seg:g} s."


@servidor.tool()
def foco_assistido(ligar: bool = True, recorte: str = "") -> str:
    """Barra de nitidez da região na TV, com marca no máximo alcançado (~4 vezes por segundo).
    recorte vazio = centro (coordenadas da tela). Mesma escala do medir com zoom 1 e sem saturação."""
    if not ligar:
        _envia("foco desligar")
        return "Assistente de foco desligado."
    r = _le_recorte(recorte)
    _envia("foco ligar" + ("".join(f" {v:.4f}" for v in r) if r else ""))
    time.sleep(1.2)
    f = _estado().get("foco")
    if not f:
        raise ToolError("A estação não ligou o assistente de foco.")
    return f"Assistente ligado na região {','.join(f'{v:g}' for v in f['recorte'])}: nitidez {f['atual']} " \
           f"(máx. {f['max']}). O usuário vê a barra na TV; 'estado' traz os valores."


@servidor.tool()
def tirar_foto(inteira: bool = False, recorte: str = "", realce: bool = False, girar: int = 0,
               ampliar: float = 1.0, quadros: int = 1) -> list:
    """Foto na placa aberta, como o botão do microscópio. Com os parâmetros do capturar, a galeria
    guarda a foto processada (o quadro inteiro sem processamento fica em .originais)."""
    r = _le_recorte(recorte)
    e = _estado()
    if not e.get("placa"):
        raise ToolError("Nenhuma placa aberta. Use usar_placa primeiro.")
    antes = e.get("ultima_foto")
    _envia("foto")
    for _ in range(40):
        time.sleep(0.25)
        e = _estado()
        if e.get("ultima_foto") and e["ultima_foto"] != antes:
            break
    else:
        raise ToolError("A foto não foi salva (câmera desconectada?).")
    remoto, nome = e["ultima_foto"], os.path.basename(e["ultima_foto"])
    local = _puxa(remoto, GALERIA / e["placa"] / nome)
    base = local
    if inteira:                                          # o quadro cru que a estação guardou em .originais
        base = _puxa(f"{os.path.dirname(remoto)}/.originais/{nome}", GALERIA / e["placa"] / ".originais" / nome)
    img, _, texto, desloc = _quadro(inteira, f".foto-{nome[:4]}", quadros, base=base)
    img, processo = _prepara(img, r, girar, ampliar, realce, _chave(r, e.get("zoom"), inteira, quadros > 1),
                             desloc, _fonte(inteira, e))
    if desloc is not None:
        processo = f"média alinhada de {quadros} quadros (deslocamento máx. {desloc:.1f} px)\n{processo}"
    if inteira or r or realce or girar or quadros > 1 or abs(ampliar - 1) > 0.01:
        img.save(local)                                  # a cópia no PC fica igual à da galeria
        _adb("push", str(local), FOTO_PC, timeout=60)
        tamanho = local.stat().st_size
        _envia(f"foto_processada {nome}")
        for _ in range(30):
            time.sleep(0.2)
            if _shell(f"stat -c %s {remoto} 2>/dev/null").decode().strip() == str(tamanho):
                break
        else:
            raise ToolError("A estação não trocou a foto pela processada (ver /var/log/microscopio.log).")
        processo += "\nNa galeria: foto processada; quadro inteiro sem processamento em .originais"
    for c in CAPTURAS.glob(f".foto-{nome[:4]}*.png"):
        c.unlink(missing_ok=True)
    return _mostra(img, f"Foto {nome} na placa {e['placa']} (cópia em {local})\n{processo}")


@servidor.tool()
def anotar(placa: str, arquivo: str, texto: str, x: float | None = None, y: float | None = None) -> str:
    """Nota de texto num item da galeria, igual às do controle. Com x e y (0 a 1), cria também um pino
    na foto e liga a nota a ele. arquivo = nome ou número."""
    p, i = _acha_item(placa, arquivo)
    if not ITEM_RE.fullmatch(i["arquivo"]):
        raise ToolError("Nome de item inesperado.")
    texto = " ".join(texto.split())[:500]
    if not texto:
        raise ToolError("Texto vazio.")
    if (x is None) != (y is None):
        raise ToolError("Informe x e y juntos (ou nenhum, para nota sem pino).")
    if x is not None:
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ToolError("x e y: de 0 a 1.")
        if i["tipo"] != "foto":
            raise ToolError("Pino só em foto; em vídeo, use nota sem x e y.")
    pos = f"{x:.4f} {y:.4f}" if x is not None else "- -"
    antes = len(i["notas"])
    _envia(f"anotar {p['nome']}/{i['arquivo']} {pos} {texto}")
    for _ in range(15):
        time.sleep(0.2)
        _, i = _acha_item(p["nome"], i["arquivo"])
        if len(i["notas"]) > antes:
            n = i["notas"][-1]
            return f"Nota {len(i['notas'])} em {p['nome']}/{i['arquivo']}" + \
                (f", no pino {n['pino']}" if n.get("pino") else "") + f": {n['texto']}"
    raise ToolError("A estação não gravou a nota (ver /var/log/microscopio.log).")


def _muda_nota(acao, placa, arquivo, nota, texto=""):
    p, i = _acha_item(placa, arquivo)
    if not ITEM_RE.fullmatch(i["arquivo"]):
        raise ToolError("Nome de item inesperado.")
    if not 1 <= nota <= len(i["notas"]):
        raise ToolError(f"O item tem {len(i['notas'])} notas.")
    antes = json.dumps(i["notas"]), len(i["pinos"])
    _envia(f"{acao} {p['nome']}/{i['arquivo']} {nota} {texto}".rstrip())
    for _ in range(15):
        time.sleep(0.2)
        _, novo = _acha_item(p["nome"], i["arquivo"])
        if (json.dumps(novo["notas"]), len(novo["pinos"])) != antes:
            return p, i, novo
    raise ToolError("A estação não mudou a nota (ver /var/log/microscopio.log).")


@servidor.tool()
def editar_nota(placa: str, arquivo: str, nota: int, texto: str) -> str:
    """Troca o texto da nota (1, 2...) de um item, mantendo o pino e o áudio original."""
    texto = " ".join(texto.split())[:500]
    if not texto:
        raise ToolError("Texto vazio.")
    p, _, novo = _muda_nota("nota_editar", placa, arquivo, nota, texto)
    return f"Nota {nota} de {p['nome']}/{novo['arquivo']}: {novo['notas'][nota - 1]['texto']}"


@servidor.tool()
def apagar_nota(placa: str, arquivo: str, nota: int) -> str:
    """Apaga a nota (1, 2...) e o áudio dela; o pino sai junto se nenhuma outra nota usa ele.
    As notas seguintes sobem um número."""
    p, antes, novo = _muda_nota("nota_apagar", placa, arquivo, nota)
    pinos = {x["n"] for x in antes["pinos"]} - {x["n"] for x in novo["pinos"]}
    return f"Nota {nota} apagada de {p['nome']}/{novo['arquivo']}" + \
        (f", com o pino {pinos.pop()}" if pinos else "") + f". Resta{'' if len(novo['notas']) == 1 else 'm'} {len(novo['notas'])} nota{'' if len(novo['notas']) == 1 else 's'}."


@servidor.tool()
def escrever_na_tv(mensagem: str) -> str:
    """Aviso na tela da estação por alguns segundos (até 80 caracteres)."""
    _envia("texto " + mensagem[:80])
    return "Mensagem enviada para a tela."


@servidor.tool()
def usar_placa(nome: str) -> str:
    """Abre a placa para as próximas fotos; cria se não existir."""
    valido = _nome_valido(nome)
    if not valido:
        raise ToolError("Nome inválido: use letras, números, '-', '_' ou '.'.")
    _envia(f"placa {valido}")
    time.sleep(0.5)
    return f"Placa aberta: {_estado().get('placa')}" + (f" (nome ajustado de '{nome}')" if valido != nome else "")


@servidor.tool()
def listar_placas() -> str:
    """Placas da mais recente para a mais antiga, com fotos, vídeos e anotações."""
    linhas = []
    for p in _galeria():
        fotos = sum(i["tipo"] == "foto" for i in p["itens"])
        videos = len(p["itens"]) - fotos
        anot = sum(bool(i["pinos"] or i["notas"]) for i in p["itens"])
        linhas.append(f"{p['nome']}: {fotos} fotos, {videos} vídeos, {anot} com anotações")
    atual = _estado().get("placa")
    return "\n".join(linhas or ["Nenhuma placa."]) + f"\n\nPlaca aberta na estação: {atual or 'nenhuma'}"


@servidor.tool()
def itens_da_placa(placa: str) -> str:
    """Itens de uma placa, com pinos e notas."""
    p = _acha_placa(placa)
    criada = p.get("criada")
    if not criada or criada < "2025":                 # criada antes de a hora da box ser acertada
        criada = "data desconhecida"
    linhas = [f"Placa {p['nome']} (criada {criada}), {len(p['itens'])} itens:"]
    for i in p["itens"]:
        linhas.append(f"- {i['arquivo']} ({i['tipo']}, {i['bytes'] // 1024} KB)")
        if i["pinos"] or i["notas"]:
            linhas.append(_descreve_anot(i))
    return "\n".join(linhas)


@servidor.tool()
def registro_da_placa(placa: str) -> str:
    """README da placa: itens com notas e leituras com IA, e o registro de tudo, inclusive o que foi apagado."""
    p = _acha_placa(placa)
    if not re.fullmatch(r"[\w.-]+", p["nome"]):
        raise ToolError("Nome de placa inesperado.")
    texto = _shell(f"cat /mnt/fotos/{p['nome']}/README.md 2>/dev/null").decode("utf-8", errors="replace")
    return texto or f"A placa {p['nome']} ainda não tem README (a estação cria ao iniciar ou no próximo evento)."


@servidor.tool()
def ver_item(placa: str, arquivo: str, original: bool = False, mostrar_pinos: bool = True) -> list:
    """Mostra uma foto da galeria (arquivo = nome ou número), com os pinos desenhados.
    original: quadro inteiro sem processamento. Vídeos só são baixados."""
    p, i = _acha_item(placa, arquivo)
    if not ITEM_RE.fullmatch(i["arquivo"]):
        raise ToolError("Nome de item inesperado.")
    sub = ".originais/" if original and i["original"] else ""
    remoto = f"/mnt/fotos/{p['nome']}/{sub}{i['arquivo']}"
    local = _puxa(remoto, GALERIA / p["nome"] / sub / i["arquivo"])
    texto = f"{p['nome']}/{sub}{i['arquivo']} salvo em {local}"
    anot = _descreve_anot(i)
    if anot:
        texto += "\nAnotações:\n" + anot
    if i["tipo"] == "video":
        return [texto]
    img = _abre(local)
    if mostrar_pinos and not sub and i["pinos"]:
        img = _desenha_pinos(img, i["pinos"])
    return [texto, _png(img)[0]]


@servidor.tool()
def baixar_nota(placa: str, arquivo: str, nota: int) -> str:
    """Baixa o WAV de uma nota de voz (nota = 1, 2...)."""
    p, i = _acha_item(placa, arquivo)
    if not 1 <= nota <= len(i["notas"]):
        raise ToolError(f"O item tem {len(i['notas'])} notas.")
    n = i["notas"][nota - 1]
    if not n.get("audio") or not re.fullmatch(r"[\w-]+_nota\d+\.wav", n["audio"]):
        return f"A nota {nota} não tem áudio. Texto: {n['texto']}"
    local = _puxa(f"/mnt/fotos/{p['nome']}/{n['audio']}", GALERIA / p["nome"] / n["audio"])
    return f"Áudio salvo em {local}\nTranscrição: {n['texto']}"


# ---------------------------------------------------------------- teste
def _teste():
    """Sem cliente MCP. Primeiro o processamento (imagens sintéticas), depois a box de verdade.
    Não muda nada na estação: só lê o estado e pede capturas (fora da galeria)."""
    base = PILImage.new("RGB", (480, 640), (20, 20, 20))
    ImageDraw.Draw(base).rectangle((0, 0, 47, 63), fill=(255, 0, 0))      # canto superior esquerdo
    img, _ = _processa(base, recorte=_le_recorte("0,0,0.5,0.25"))
    assert img.size == (240, 160), img.size
    img, _ = _processa(base, girar=90)
    assert img.size == (640, 480) and img.getpixel((630, 5)) == (255, 0, 0), "girar 90 = sentido horário"
    img, _ = _processa(base, girar=270)
    assert img.size == (640, 480) and img.getpixel((5, 475)) == (255, 0, 0)
    img, f = _processa(base, ampliar=4)
    assert max(img.size) == LADO_MAX and f < 4, (img.size, f)
    img, _ = _processa(base, recorte=_le_recorte("0.25,0.25,0.75,0.5"), girar=90, ampliar=2, realce=True)
    assert img.size == (320, 480), img.size
    imagem, _ = _png(img)
    assert imagem.data[:8] == b"\x89PNG\r\n\x1a\n"
    for ruim in ("1,2,3", "0.5,0,0.4,1", "a,b,c,d"):
        try:
            _le_recorte(ruim)
            raise AssertionError(ruim)
        except ToolError:
            pass
    # alinhamento: o mesmo padrão deslocado (3, -2) px tem que voltar ao lugar
    pasta = CAPTURAS / ".teste-alinha"
    pasta.mkdir(parents=True, exist_ok=True)
    ruido = cv2.GaussianBlur(np.random.default_rng(1).integers(0, 256, (640, 480, 3), dtype=np.uint8), (5, 5), 1.5)
    caminhos = [pasta / "a.png", pasta / "b.png"]
    PILImage.fromarray(ruido).save(caminhos[0])
    PILImage.fromarray(np.roll(ruido, (-2, 3), axis=(0, 1))).save(caminhos[1])
    media, desloc = _alinha_media(caminhos)
    erro = np.abs(np.asarray(media, np.float32) - ruido)[20:-20, 20:-20].mean()
    assert abs(desloc - math.hypot(3, 2)) < 0.2 and erro < 3, (desloc, erro)
    for c in caminhos:
        c.unlink()
    pasta.rmdir()
    # avisos
    _ultima_nitidez.clear()
    m = {"nitidez": 100.0, "saturados": 6.0}
    assert _avisos(m, "k") == ["saturado, baixe a luz"]
    assert _avisos({"nitidez": 50.0, "saturados": 0}, "k", desloc=2.0) == ["foco caiu", "peça mexeu durante a captura"]
    _ultima_nitidez.clear()
    print(f"processamento: ok (alinhamento achou {desloc:.2f} px, erro médio {erro:.2f})")
    # super-resolução: verdade conhecida, quadros simulados com e sem tremor
    verdade = PILImage.new("L", (240, 140), 30)
    dv = ImageDraw.Draw(verdade)
    dv.text((10, 10), "IP101GR", fill=200, font=ImageFont.truetype("arialbd.ttf", 22))
    dv.text((10, 50), "2115H31 PD3650", fill=190, font=ImageFont.truetype("arial.ttf", 15))
    dv.text((10, 85), "0123456789 BB8", fill=190, font=ImageFont.truetype("arial.ttf", 15))
    verdade = np.asarray(verdade, np.float32)
    ganhos = {}
    for caso, des in (("tremor", 1.5), ("parado", 0.0)):
        lr = superres.simula(verdade, 12, 2, desloc=des, rot=0.3 if des else 0.0)
        h, w = lr[0].shape
        cx = (4, 4, w - 4, h - 4)
        _, rec, al, _ = superres.registra(lr, cx)
        rx0, ry0 = rec[:2]
        y, _ = superres.reconstroi(superres.recortes(lr, rec, al), al, 2)
        y = y[(cx[1] - ry0) * 2:(cx[3] - ry0) * 2, (cx[0] - rx0) * 2:(cx[2] - rx0) * 2]
        alvo = verdade[cx[1] * 2:cx[3] * 2, cx[0] * 2:cx[2] * 2]
        lan = cv2.resize(lr[0], (w * 2, h * 2), interpolation=cv2.INTER_LANCZOS4)[cx[1] * 2:cx[3] * 2, cx[0] * 2:cx[2] * 2]
        ganhos[caso] = (superres.psnr(y, alvo) - superres.psnr(lan, alvo), superres.cobertura(al, 2))
    assert ganhos["tremor"][0] > 2.5 and ganhos["tremor"][0] > ganhos["parado"][0] + 0.5, ganhos
    assert ganhos["tremor"][1] == 1.0 and ganhos["parado"][1] == 0.25, ganhos
    print("super-resolução: ok (ganho sobre o Lanczos: com tremor {:+.1f} dB, parado {:+.1f} dB)".format(
        ganhos["tremor"][0], ganhos["parado"][0]))
    # peça escorregando até 16 px: a janela acompanha e nenhum quadro cai
    base = cv2.GaussianBlur(np.random.default_rng(3).integers(0, 256, (640, 480)).astype(np.float32), (0, 0), 2)
    qs = [np.roll(base, (int(k * 1.5), int(k * 1.2)), axis=(0, 1)) for k in range(10)]
    _, _, al, fora = superres.registra(qs, (200, 250, 280, 330))
    dmax = max(math.hypot(ox + W[0, 2], oy + W[1, 2]) for _, W, _, (ox, oy) in al)
    assert len(al) == 10 and not fora and abs(dmax - math.hypot(13, 10)) < 0.3, (len(al), fora, dmax)
    print(f"escorregão: ok (10 de 10 quadros, deslocamento máx. {dmax:.1f} px)")
    # linhas de texto num chip sintético
    cena = np.full((640, 480, 3), (40, 110, 60), np.uint8)
    cv2.rectangle(cena, (140, 220), (340, 420), (25, 25, 28), -1)
    for k, y in enumerate((270, 320, 370)):
        cv2.putText(cena, ("IP101GR", "2115H31", "PD3650")[k], (160, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (170, 170, 170), 2)
    m = marcacao.localiza(cena)
    assert m["chip"] is not None and len(m["linhas"]) == 3 and m["orientacao"] == "horizontal", m
    print(f"localizar_marcacao: ok (chip {m['chip']}, {len(m['linhas'])} linhas)")
    # --- na box
    print(estado())
    print(listar_placas())
    r = capturar(nome="teste-mcp")
    assert r[1].data[:8] == b"\x89PNG\r\n\x1a\n" and "medidas" in r[0]
    print(r[0])
    r = capturar(nome="teste-mcp-girar", girar=90, recorte="0.25,0.25,0.75,0.75", ampliar=3, realce=True)
    w, h = PILImage.open(io.BytesIO(r[1].data)).size
    qw, qh = map(int, _estado()["quadro"].split("x"))       # metade do quadro, girada 90° e ampliada 3x
    assert max(w, h) <= LADO_MAX and (w, h) == (qh // 2 * 3, qw // 2 * 3), (w, h)
    print(r[0])
    print(medir("0.25,0.25,0.75,0.75"))
    t = time.monotonic()
    r = capturar(nome="teste-mcp-media", quadros=3, recorte="0.25,0.25,0.75,0.75")
    print(r[0], f"\n({time.monotonic() - t:.1f} s)")
    assert "deslocamento" in r[0]
    t = time.monotonic()
    lista, info = _rajada(6, 1)
    assert len(lista) == 6 and lista[0].shape == (info["h"], info["w"], 3), (len(lista), info)
    print(f"rajada: 6 quadros {info['w']}x{info['h']} em {time.monotonic() - t:.1f} s")
    print("box: ok")


if __name__ == "__main__":
    if "--teste" in sys.argv:
        _teste()
    else:
        servidor.run()
