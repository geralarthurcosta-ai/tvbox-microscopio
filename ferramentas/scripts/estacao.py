"""Estação de microscópio "Lab Arthur": vídeo, controle remoto, fotos, display frontal e camada de avisos.

Roda no Alpine da TV box (kernel BSP 4.9 da Allwinner), como root, chamado por /root/microscopio.sh.

Vídeo: o ffmpeg lê a câmera UVC (YUYV 640x480) e converte para NV12. Cada quadro é copiado para a
memória do fb0, e a camada 0 do canal 0 do display engine mostra esse buffer, escalado pelo hardware.
Zoom e deslocamento mudam só o recorte (crop) da camada, e essa reconfiguração só acontece quando
um botão é apertado.

Camada de avisos: ARGB 1280x720 no canal 2, escalada para 1920x1080 e configurada uma única vez.
Depois só o conteúdo da memória muda. (Reconfigurar camadas a cada quadro travou a saída HDMI.)

Comandos externos (ADB, integração com o PC): uma linha por vez no FIFO /run/estacao.cmd, por exemplo
  foto | placa <nome> | nova_placa | nomear_placa | texto <mensagem> | aprender | zoom <fator> | reticula | congelar
  gravar | comparar | galeria | tela_limpa | hora <epoch> | captura [tela|inteira] (-> /run/captura.png)
  brilho <0..100> | girar [graus] | foco [ligar x0 y0 x1 y1 | desligar] | regiao x0 y0 x1 y1 [segundos]
  anotar <placa>/<arquivo> <x|-> <y|-> <texto> | foto_processada <arquivo> (troca pela /data/mcp-foto.png)
  nota_editar <placa>/<arquivo> <k> <texto> | nota_apagar <placa>/<arquivo> <k>
  rajada <n> [passo] [espera_s] [x0 y0 x1 y1] (-> /run/rajada.raw + .json; espera_s > 0 espera o OK)
  ordem_pega <id> | ordem_pronta <id> (aumento: /data/oficina-resultado.png + .json; análise:
  /data/oficina-analise.json) | ordem_erro <id> <motivo> | oficina_viva claude=0|1 (sinal de vida da Oficina)
Regiões (x0 y0 x1 y1) são relativas (0 a 1) à imagem como está na tela, com o zoom atual.
O estado atual vai para /run/estacao.estado (JSON).
"""
import json
import math
import mmap
import os
import queue
import re
import select
import shutil
import struct
import subprocess
import sys
import threading
import time
import unicodedata

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageStat

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disp_layer import LayerConfig, Rect, Rect64, RectSz, aplica, fb_info  # noqa: E402
import placas  # noqa: E402
import fila  # noqa: E402
import rajadas  # noqa: E402
import mapa_botoes  # noqa: E402
import teclado  # noqa: E402
import disp_layer  # noqa: E402
import tela  # noqa: E402

# ---------------------------------------------------------------- constantes
CAM_W, CAM_H = 640, 480
QUADRO = CAM_W * CAM_H * 3 // 2            # NV12
OV_W, OV_H = 1280, 720                      # interface no tamanho lógico (720x1280 com o monitor em pé)
TELA_PADRAO = {"orientacao": 0, "modo": "auto", "cor": "auto", "faixa": "auto"}
CONFIRMA_TELA_S = 15
OFF_VIDEO = 0
OFF_OVERLAY = 1 << 20                       # 1 MiB, depois do buffer de vídeo
DEV_CAM = "/dev/video0"
DEV_IR = "/dev/input/event1"
DEV_BOTAO_CAM = "/dev/input/event2"
FB = "/dev/graphics/fb0"
PAINEL = "/sys/class/fd655/panel"
ENH = "/sys/class/disp/disp/attr"
FOTOS = "/mnt/fotos"
CONF_DIR = "/etc/estacao"
CONF = f"{CONF_DIR}/config.json"
CONTROLE = f"{CONF_DIR}/controle.json"
FIFO = "/run/estacao.cmd"
CAPTURA = "/run/captura.png"           # comando "captura": quadro para o PC, fora da galeria
RAJADA = "/run/rajada"                  # comando "rajada": .raw (quadros NV12 seguidos) + .json
RAJADA_MAX = 48
ESTADO = "/run/estacao.estado"
FONTE = "/usr/share/fonts/dejavu/DejaVuSans.ttf"
FONTE_B = "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"
WHISPER = "/usr/local/bin/whisper-cli"
VOZD = "/usr/local/bin/vozd"                # whisper.cpp como biblioteca, modelo sempre carregado
MODELO_VOZ = "/mnt/fotos/.oficina/whisper/ggml-base-q5_1.bin"       # comandos: rápido (~3 s)
MODELO_PRECISO = "/mnt/fotos/.oficina/whisper/ggml-small-q5_1.bin"  # texto livre: bem melhor em PT (~10 s)
# Intenções cujo texto importa (nome, nota): a fala é transcrita de novo com o modelo preciso
TEXTO_LIVRE = {"nota", "nova_placa", "renomear_placa", "abrir_placa"}
# Palavras que ajudam o whisper a acertar os comandos (vão como "prompt" inicial)
VOCABULARIO_VOZ = ("Comandos do microscópio: foto, gravar, parar, zoom, mais zoom, menos zoom, congela, "
                   "retícula, mais claro, mais escuro, galeria, compara, nova placa, placa, ajuda.")

COR_FUNDO = (20, 23, 27, 200)
COR_TEXTO = (236, 239, 242, 255)
COR_ACENTO = (64, 196, 170, 255)
COR_ALERTA = (240, 170, 60, 255)

ZOOMS = [1.0, 1.5, 2.0, 3.0, 4.0]

# Códigos IR confirmados (endereço 0xfe01, só o byte baixo), conferidos pelo assistente na TV.
CONTROLE_PADRAO = {
    "ok": 0x13, "cima": 0x16, "baixo": 0x1a, "esquerda": 0x51, "direita": 0x50,
    "voltar": 0x19, "home": 0x11, "menu": 0x4c, "vol+": 0x18, "vol-": 0x10,
    "mouse": 0x00, "power": 0x40, "pg+": 0x06, "pg-": 0x07,
    "1": 0x4e, "2": 0x0d, "3": 0x0c, "4": 0x4a, "5": 0x09, "6": 0x08, "7": 0x46,
    "8": 0x05, "9": 0x04, "0": 0x01, "tvzinha": 0x0b, "del": 0x42,
    "vermelho": 0x5a, "verde": 0x5b, "amarelo": 0x5c, "azul": 0x5d,
}
# Não chegam ao receptor: TV, lâmpada e microfone (o sunxi-ir descarta o endereço deles).
# Ordem do assistente de aprendizado, para reaprender um controle diferente (comando "aprender")
APRENDER = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "tvzinha", "del",
            "verde", "amarelo", "azul", "pg+", "pg-"]

# O que cada botão faz em cada tela está em mapa_botoes.py (padrão) e /etc/estacao/botoes.json (planilha).
BOTOES_JSON = f"{CONF_DIR}/botoes.json"
CONFIRMA_S = 4                # DEL na galeria: segundo toque dentro desse tempo confirma
# Teclado na tela (nome da placa). Teclas especiais: SHIFT, ESPACO, APAGA, SALVAR.
NOME_MAX = 32
COR_VERMELHO, COR_VERDE = (230, 72, 66, 255), (76, 190, 96, 255)
COR_AMARELO, COR_AZUL = (236, 200, 60, 255), (70, 130, 230, 255)
COR_CINZA = (170, 178, 186, 255)
GRAVACAO_MAX_S = 30 * 60      # para sozinha depois de 30 min
FFMPEG = "/usr/bin/ffmpeg"


def log(msg: str) -> None:
    print(f"{time.strftime('%F %T')} {msg}", flush=True)


def hora_valida() -> bool:
    return time.localtime().tm_year >= 2025


# ---------------------------------------------------------------- gravação de vídeo
class Gravacao:
    """Grava os quadros crus da câmera (NV12) em H.264, num MP4 fragmentado.

    Os quadros chegam pelo loop de vídeo e passam por uma fila curta: se o codificador atrasar,
    o quadro é descartado em vez de travar a imagem ao vivo. O tempo de cada quadro vem do relógio
    (use_wallclock_as_timestamps), então o vídeo fica na velocidade real mesmo se a câmera variar
    o fps. O MP4 fragmentado continua legível se a energia cair no meio da gravação.
    """

    def __init__(self, destino, filtro=None, tam=(CAM_W, CAM_H)):
        self.destino = destino
        self.inicio = time.monotonic()
        self.fila = queue.Queue(maxsize=8)
        self.quadros = 0
        self.perdidos = 0
        self.p = subprocess.Popen(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-use_wallclock_as_timestamps", "1",
             "-f", "rawvideo", "-pix_fmt", "nv12", "-video_size", f"{tam[0]}x{tam[1]}", "-i", "-",
             "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "23",
             "-threads", "2", "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
             *(["-vf", filtro] if filtro else []),
             "-movflags", "+frag_keyframe+empty_moov+default_base_moof", "-y", destino],
            stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.fio = threading.Thread(target=self._escreve, daemon=True)
        self.fio.start()

    def segundos(self):
        return time.monotonic() - self.inicio

    def envia(self, quadro):
        try:
            self.fila.put_nowait(quadro)
        except queue.Full:
            self.perdidos += 1

    def _escreve(self):
        while True:
            q = self.fila.get()
            if q is None:
                break
            try:
                self.p.stdin.write(q)
                self.quadros += 1
            except (BrokenPipeError, OSError):
                break
        try:
            self.p.stdin.close()
        except OSError:
            pass
        self.p.wait()

    def para(self):
        """Fecha o arquivo. Bloqueia até o ffmpeg terminar (normalmente menos de 1 s)."""
        self.fila.put(None)
        self.fio.join(timeout=15)
        return self.p.returncode == 0


class _Desenho(ImageDraw.ImageDraw):
    """ImageDraw que anota as caixas desenhadas, para contar as que saem da tela (estado "fora_da_tela")."""

    def __init__(self, img):
        super().__init__(img)
        self.caixas = []

    def rounded_rectangle(self, xy, *args, **kw):
        self.caixas.append(tuple(xy))
        return super().rounded_rectangle(xy, *args, **kw)


# ---------------------------------------------------------------- estação
class Estacao:
    def __init__(self) -> None:
        self.trava = threading.RLock()
        self.conf = self._carrega(CONF, {"reticula": False, "brilho": 50, "placa": None})
        self.conf["tela"] = {**TELA_PADRAO, **self.conf.get("tela", {})}
        self.tela_atual = dict(self.conf["tela"])   # o que está aplicado (difere do gravado na confirmação)
        self.pendente_tela = None                    # {"anterior": dict, "expira": monotônico}
        self._aplica_dims()
        if self.conf.get("placa") and not placas.existe(self.conf["placa"]):
            self.conf["placa"] = None          # a câmera espera o nome de uma placa
        self._miniaturas = {}                  # caminho -> (mtime, imagem PIL) da galeria
        self.controle = {**CONTROLE_PADRAO, **self._carrega(CONTROLE, {})}
        self.mapa, self.opcoes_cfg = mapa_botoes.carrega(BOTOES_JSON)   # planilha do controle
        self.opcoes = None                                              # menu de opções aberto (MENU)
        self.regiao = None        # ([x0, y0, x1, y1], expira): retângulo pedido pelo PC
        self._rajada = None       # rajada em coleta: {"n", "passo", "cont", "quadros", "t", "fim"}
        self._coleta = None       # rajada da última foto: {"n", "quadros", "t", "fim"}
        self._avisou_espaco = False
        self._oficina_visto = None   # hora (monotônica) do último sinal de vida da Oficina (PC)
        self._oficina_claude = False
        self._ia_armado = None       # Ferramentas de IA no ao vivo: foco ligado, esperando o OK para fotografar
        self.foco = None          # assistente de foco: {"r", "atual", "max", "vista"}
        self.zoom_i = 0
        self.centro = [0.5, 0.5]
        self.congelado = False
        self.tela_ligada = True
        self.ajuda = False
        self.camera_ok = False
        self.fps = 0.0
        self.ultimo_quadro = None
        self.avisos = []          # (texto, cor, expira)
        self.painel_msg = None    # (texto, expira)
        self.aprendendo = None    # {"i": índice, "novos": {}, "msg": str}
        self.ultima_foto = None
        self.lut_brilho = None
        self.rodando = True
        self.trava_buf = threading.Lock()   # escrita no buffer de vídeo (ao vivo x foto exibida)
        self.comparar = 0         # 0 = desligado, 1 = última foto translúcida por cima, 2 = só a foto
        self.galeria = None       # {"lista": [caminhos .png e .mp4], "i": índice}
        self.reproducao = None    # ffmpeg tocando um vídeo da galeria
        self.teclado = None       # {"txt", "lin", "col", "maius", "padrao"}: teclado na tela aberto
        self.bt_conectado = self._carrega("/run/btrc.estado", {}).get("conectado", False)
        self.trava_voz = threading.Lock()   # uma transcrição por vez
        self.ocultar = 0          # ao vivo: 0 tudo, 1 sem info da placa, 2 tela limpa (só a imagem)
        self.gravacao = None      # Gravacao em andamento
        self._fantasma = None     # (chave, imagem RGBA) da comparação translúcida

        self.phys = fb_info(FB)[0]
        self.fd_fb = os.open(FB, os.O_RDWR)
        self.mem = mmap.mmap(self.fd_fb, OFF_OVERLAY + OV_W * OV_H * 4,
                             mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
        self.f_txt = ImageFont.truetype(FONTE, 26)
        self.f_txt_b = ImageFont.truetype(FONTE_B, 28)
        self.f_grande = ImageFont.truetype(FONTE_B, 44)
        self.f_peq = ImageFont.truetype(FONTE, 20)
        self.f_cap = ImageFont.truetype(FONTE_B, 17)

    # ---------- persistência
    @staticmethod
    def _carrega(caminho, padrao):
        try:
            with open(caminho) as f:
                return {**padrao, **json.load(f)}
        except (OSError, ValueError):
            return dict(padrao)

    def _salva(self, caminho, dados):
        os.makedirs(CONF_DIR, exist_ok=True)
        tmp = caminho + ".tmp"
        with open(tmp, "w") as f:
            json.dump(dados, f, indent=2, ensure_ascii=False)
        os.replace(tmp, caminho)

    def salva_conf(self):
        self._salva(CONF, self.conf)

    # ---------- camadas do display engine
    def _desliga_outras_camadas(self):
        for canal in range(4):
            for camada in range(4):
                if (canal, camada) in ((0, 0), (2, 0)):
                    continue
                c = LayerConfig()
                c.channel, c.layer_id, c.enable = canal, camada, False
                try:
                    aplica(c)
                except OSError:
                    pass

    # Rotação: o ffmpeg que lê a câmera já entrega o quadro girado (foto, vídeo e original saem
    # como na tela). Em 90°/270° o quadro fica em pé (480x640).
    FILTRO_ROT = {0: None, 90: "transpose=1", 180: "hflip,vflip", 270: "transpose=2"}

    def _dims(self):
        return (CAM_H, CAM_W) if self.conf.get("rotacao", 0) in (90, 270) else (CAM_W, CAM_H)

    def _area_video(self):
        """(x, y, largura, altura) da área do vídeo na interface (tamanho lógico)."""
        return tela.area_video_logica(*self._dims(), self.tela_atual["orientacao"])

    def _aplica_dims(self):
        global OV_W, OV_H
        OV_W, OV_H = tela.dims_logicas(self.tela_atual["orientacao"])

    @staticmethod
    def _tela_fisica():
        """Resolução da saída (muda com o formato de vídeo); 1920x1080 se o driver não disser."""
        try:
            with open(f"{ENH}/xres") as fx, open(f"{ENH}/yres") as fy:
                return int(fx.read()), int(fy.read())
        except (OSError, ValueError):
            return 1920, 1080

    def _recorte(self):
        """Recorte (x0, y0, largura, altura) do quadro da câmera para o zoom e o centro atuais."""
        W, H = self._dims()
        z = ZOOMS[self.zoom_i]
        cw, ch = W / z, H / z
        cx = min(max(self.centro[0] * W, cw / 2), W - cw / 2)
        cy = min(max(self.centro[1] * H, ch / 2), H - ch / 2)
        self.centro = [cx / W, cy / H]
        return int(cx - cw / 2) & ~1, int(cy - ch / 2) & ~1, cw, ch

    # ---------- tela: orientação do monitor (o formato de vídeo vem em aplica_formato)
    def aplica_orientacao(self, graus, confirmar=True):
        graus = int(graus) % 360
        if graus not in tela.ORIENTACOES:
            return self.aviso("Orientação: 0, 90, 180 ou 270", COR_CINZA)
        if graus == self.tela_atual["orientacao"]:
            return self.aviso(f"A tela já está {tela.NOMES[graus]}", COR_CINZA)
        if self.gravacao is not None or self._rajada is not None or self._ia_armado is not None:
            return self.aviso("Termine a gravação, a rajada ou a foto com IA antes de girar a tela", COR_ALERTA, 4)
        anterior = dict(self.tela_atual)
        self._muda_orientacao(graus)
        log(f"tela: orientação {graus} ({tela.NOMES[graus]})")
        if confirmar:
            self.pede_confirmacao_tela(anterior)

    def _muda_orientacao(self, graus):
        with self.trava:
            self.tela_atual["orientacao"] = graus
            self._aplica_dims()
            self._fantasma = None
            exibido = getattr(self, "_exibido", None)
            with self.trava_buf:                      # o quadro que estava na tela, regravado já girado
                if exibido is not None:                # (congelado, comparação e vídeo pausado não recebem outro)
                    self._escreve_video(*exibido)
            self.configura_video()
            self.configura_overlay()
            g = self.galeria
            if g is not None and g.get("nivel") == "item" and g.get("lista"):
                self._mostra_foto(g["lista"][g["i"]])
            self.desenha()

    def pede_confirmacao_tela(self, anterior):
        self.pendente_tela = {"anterior": anterior, "expira": time.monotonic() + CONFIRMA_TELA_S}
        self.desenha()

    def confirma_tela(self):
        if self.pendente_tela is None:
            return
        self.pendente_tela = None
        self.conf["tela"] = dict(self.tela_atual)
        self.salva_conf()
        log(f"tela salva: {self.conf['tela']}")
        self.aviso("Tela salva", COR_ACENTO)

    def reverte_tela(self, motivo="Tela anterior de volta"):
        p, self.pendente_tela = self.pendente_tela, None
        if p is None:
            return
        anterior = p["anterior"]
        if anterior["orientacao"] != self.tela_atual["orientacao"]:
            self._muda_orientacao(anterior["orientacao"])
        self._volta_formato(anterior)
        self.tela_atual = dict(anterior)
        log(f"tela: {motivo.lower()} ({anterior})")
        self.aviso(motivo, COR_ALERTA, 4)

    def _volta_formato(self, anterior):
        self._aplica_disp(anterior)

    # ---------- tela: formato de vídeo (modo, cor e faixa do HDMI) e monitor (EDID)
    EDID = "/sys/class/hdmi/hdmi/attr/edid"
    RXSENSE = "/sys/class/hdmi/hdmi/attr/rxsense"

    def inicia_saida(self):
        """Na partida: guarda o que o boot configurou, lê o monitor e aplica o formato gravado (sem
        confirmação: já foi confirmado antes). Se a leitura do driver não servir, só a orientação funciona."""
        try:
            c = disp_layer.le_dispositivo()
            self._boot_disp = {"modo": c.mode, "cor": c.format, "faixa": c.range}
            self._disp_ok = c.type == disp_layer.SAIDA_HDMI
        except OSError as e:
            log(f"tela: não li o dispositivo de saída ({e}); formato de vídeo desativado")
            self._boot_disp, self._disp_ok = None, False
        self.detecta_monitor()
        self._rxsense = self._le_rxsense()
        if self._disp_ok:
            self._aplica_disp(self.tela_atual)
        self._atualiza_saida()

    def _le_rxsense(self):
        try:
            with open(self.RXSENSE) as f:
                return f.read().strip()
        except OSError:
            return None

    def detecta_monitor(self):
        try:
            with open(self.EDID, "rb") as f:
                self.edid = tela.le_edid(f.read())
        except OSError:
            self.edid = None
        log(f"tela: monitor {self.edid['nome'] if self.edid else 'sem EDID'}")
        return self.edid

    def _alvo_disp(self, cfg):
        """(modo, cor, faixa) do driver para uma configuração de tela ("auto" = o do boot ou o do EDID)."""
        b = self._boot_disp
        modo = tela.escolhe_modo(self.edid, b["modo"]) if cfg["modo"] == "auto" else int(cfg["modo"])
        if cfg["cor"] == "auto":                          # pelo EDID: RGB se o monitor não declara YUV444
            c = tela.cor_auto(self.edid, None)
            cor = b["cor"] if c is None else disp_layer.COR[c]
        else:
            cor = disp_layer.COR[cfg["cor"]]
        faixa = b["faixa"] if cfg["faixa"] == "auto" else disp_layer.FAIXA[cfg["faixa"]]
        return modo, cor, faixa

    def _aplica_disp(self, cfg):
        if not getattr(self, "_disp_ok", False):
            return False
        c = disp_layer.le_dispositivo()
        alvo = self._alvo_disp(cfg)
        if (c.mode, c.format, c.range) == alvo:
            return False
        c.mode, c.format, c.range = alvo
        with self.trava:
            disp_layer.aplica_dispositivo(c)
            time.sleep(0.5)                           # o driver troca o modo e atualiza xres/yres
            self.configura_video()
            self.configura_overlay()
            self._atualiza_saida()
            log(f"tela: saída modo {alvo[0]} cor {alvo[1]} faixa {alvo[2]} -> {self._tela_fisica()}")
            self.desenha()
        return True

    def _atualiza_saida(self):
        try:
            c = disp_layer.le_dispositivo()
            m = tela.modo(c.mode)
            inv = {v: k for k, v in disp_layer.COR.items()}
            self._saida = {"modo": c.mode, "nome": m[1] if m else str(c.mode), "w": m[2] if m else None,
                           "h": m[3] if m else None, "hz": m[4] if m else None, "cor": inv.get(c.format, c.format),
                           "faixa": {v: k for k, v in disp_layer.FAIXA.items()}.get(c.range, c.range)}
        except OSError:
            self._saida = None

    def aplica_formato(self, modo=None, cor=None, faixa=None, confirmar=True, anterior=None):
        if not getattr(self, "_disp_ok", False):
            return self.aviso("Formato de vídeo indisponível neste driver", COR_CINZA, 4)
        anterior = anterior or dict(self.tela_atual)
        novo = dict(self.tela_atual)
        for k, v in (("modo", modo), ("cor", cor), ("faixa", faixa)):
            if v is not None:
                novo[k] = v
        try:
            mudou = self._aplica_disp(novo)
        except (OSError, KeyError, ValueError) as e:
            log(f"tela: formato {novo} recusado ({e})")
            return self.aviso("Esse formato não foi aceito", COR_ALERTA, 4)
        self.tela_atual = novo
        if mudou and confirmar:
            self.pede_confirmacao_tela(anterior)
        elif not mudou:
            self.aviso("A tela já está nesse formato", COR_CINZA)

    def _confere_cabo_hdmi(self):
        """A cada 2 s: monitor ligado de novo (rxsense 0 -> 1) relê o EDID; com o modo em auto e um modo
        melhor para o monitor novo, troca e pede a confirmação."""
        r = self._le_rxsense()
        antes, self._rxsense = getattr(self, "_rxsense", None), r
        if r != "1" or antes == "1":
            return
        self.detecta_monitor()
        if self.tela_atual["modo"] != "auto" or not getattr(self, "_disp_ok", False) or self.pendente_tela:
            return
        atual = (self._saida or {}).get("modo")
        if self._alvo_disp(self.tela_atual)[0] != atual:
            log("tela: monitor novo, modo automático diferente")
            self.aplica_formato(modo="auto", anterior={**self.tela_atual, "modo": atual})

    def _botao_emergencia(self, nome):
        """HOME 5 vezes em 3 s: formato de vídeo de volta ao automático (com a confirmação de sempre)."""
        if nome != "home":
            return False
        agora = time.monotonic()
        self._homes = [h for h in getattr(self, "_homes", []) if agora - h < 3] + [agora]
        if len(self._homes) >= 5:
            self._homes = []
            if self.edid:
                log("tela: emergência (HOME 5x) -> formato automático")
                self.aplica_formato("auto", "auto", "auto")
            else:                                         # sem EDID o automático é o boot: tenta outro modo
                modo = tela.proximo_modo_emergencia((getattr(self, "_saida", None) or {}).get("modo"))
                log(f"tela: emergência (HOME 5x) sem EDID -> modo {modo}")
                self.aplica_formato(modo=modo, cor="auto", faixa="auto")
            return True                               # este HOME não vai adiante (desfaria a troca)
        return False

    def _botao_confirma_tela(self, nome):
        """Com a confirmação de tela na frente: OK/VERDE mantêm, VOLTAR/HOME/VERMELHO voltam, o resto espera."""
        if self.pendente_tela is None:
            return False
        if nome in ("ok", "verde"):
            self.confirma_tela()
        elif nome in ("voltar", "home", "vermelho"):
            self.reverte_tela("Voltou à tela anterior")
        self.desenha()
        return True

    @staticmethod
    def _texto_monitor(e):
        if not e:
            return "O monitor não informou resoluções (EDID vazio)"
        w, h, hz = e["nativo"] or (0, 0, 0)
        return f"{e['nome'] or e['fabricante']}  ·  nativo {w}×{h} {hz} Hz"

    def _desenha_confirmacao_tela(self, d):
        p = self.pendente_tela
        falta = max(0, int(p["expira"] - time.monotonic() + 0.99))
        w = min(640, OV_W - 40)
        x0, y0 = (OV_W - w) // 2, OV_H // 2 - 110
        d.rounded_rectangle([x0, y0, x0 + w, y0 + 220], radius=20, fill=(16, 19, 23, 245), outline=COR_ACENTO, width=3)
        d.text((OV_W // 2, y0 + 50), "Manter esta tela?", font=self.f_grande, fill=COR_TEXTO, anchor="mm")
        d.text((OV_W // 2, y0 + 112), "OK mantém  ·  VOLTAR volta", font=self.f_txt_b, fill=COR_ACENTO, anchor="mm")
        d.text((OV_W // 2, y0 + 168), f"volta sozinha em {falta} s", font=self.f_txt, fill=COR_CINZA, anchor="mm")

    def comando_tela(self, arg):
        """FIFO 'monitor orientacao <0|90|180|270>' | 'monitor confirma' | 'monitor reverte' e os do formato.
        (O nome 'tela' já é ligar/desligar a tela.)"""
        p = arg.split()
        if p[:1] == ["orientacao"] and len(p) == 2 and p[1].lstrip("-").isdigit():
            self.aplica_orientacao(int(p[1]))
        elif p[:1] == ["modo"] and len(p) == 2 and (p[1] == "auto" or (p[1].isdigit() and tela.modo(int(p[1])))):
            self.aplica_formato(modo=p[1] if p[1] == "auto" else int(p[1]))
        elif p[:1] == ["cor"] and len(p) == 2 and p[1] in ("auto", "rgb", "yuv444"):
            self.aplica_formato(cor=p[1])
        elif p[:1] == ["faixa"] and len(p) == 2 and p[1] in ("auto", "limitada", "completa"):
            self.aplica_formato(faixa=p[1])
        elif p[:1] == ["detecta"]:
            e = self.detecta_monitor()
            self.aviso(self._texto_monitor(e), COR_ACENTO if e else COR_CINZA, 6)
        elif p[:1] == ["redetecta"]:              # testes: simula o cabo HDMI ligado de novo
            self._rxsense = "0"
        elif p[:1] == ["confirma"]:
            self.confirma_tela()
        elif p[:1] == ["reverte"]:
            self.reverte_tela("Voltou à tela anterior")
        else:
            log(f"tela: comando desconhecido {arg!r}")

    def gira(self, graus=None):
        """Gira a imagem ao vivo (passo de 90°). Fotos e vídeos saem girados como na tela."""
        if self.gravacao is not None:
            return self.aviso("Pare a gravação para girar", COR_ALERTA)
        atual = self.conf.get("rotacao", 0)
        graus = (atual + 90) % 360 if graus is None else int(graus) // 90 * 90 % 360
        if graus == atual:
            return self.aviso(f"A imagem já está em {graus}°", COR_CINZA)
        self.conf["rotacao"] = graus
        self.salva_conf()
        self.zoom_i, self.centro = 0, [0.5, 0.5]
        with self.trava_buf:                       # preto enquanto a câmera reinicia girada
            self.mem[OFF_VIDEO:OFF_VIDEO + CAM_W * CAM_H] = b"\x10" * (CAM_W * CAM_H)
            self.mem[OFF_VIDEO + CAM_W * CAM_H:OFF_VIDEO + QUADRO] = b"\x80" * (QUADRO - CAM_W * CAM_H)
        self._girando = True
        self._girado_t = time.monotonic()
        p = getattr(self, "_cap", None)
        if p is not None:
            p.kill()                               # o loop de vídeo reabre a câmera com o novo giro
        self.configura_video()
        self._fantasma = None
        log(f"imagem girada para {graus}°")
        self.aviso(f"Imagem girada: {graus}°", COR_ACENTO)
        self.desenha()

    def configura_video(self):
        x0, y0, cw, ch = self._recorte()
        W, H = self._dims()
        o = self.tela_atual["orientacao"]
        qw, qh = tela.quadro_tela(W, H, o)          # o buffer já vem girado para a tela (_escreve_video)
        janela, rec = tela.janela_video(W, H, (x0, y0, cw, ch), o, *self._tela_fisica())
        c = LayerConfig()
        c.channel, c.layer_id, c.enable = 0, 0, self.tela_ligada
        i = c.info
        i.mode = 0
        i.zorder, i.alpha_mode, i.alpha_value = 0, 1, 255
        i.screen_win = Rect(*janela)
        i.fb.addr[0] = self.phys + OFF_VIDEO
        i.fb.addr[1] = self.phys + OFF_VIDEO + W * H
        i.fb.size[0] = RectSz(qw, qh)
        i.fb.size[1] = RectSz(qw // 2, qh // 2)
        i.fb.align[0] = i.fb.align[1] = 4
        i.fb.format = 0x4c                       # NV12
        i.fb.color_space = 0x104                 # BT601
        i.fb.crop = Rect64(rec[0] << 32, rec[1] << 32, rec[2] << 32, rec[3] << 32)
        aplica(c)

    def configura_overlay(self):
        c = LayerConfig()
        c.channel, c.layer_id, c.enable = 2, 0, self.tela_ligada
        i = c.info
        i.mode = 0
        i.zorder, i.alpha_mode, i.alpha_value = 1, 0, 255   # alfa por pixel
        fw, fh = tela.FISICO                     # o buffer é sempre 1280x720; o conteúdo vem girado
        i.screen_win = Rect(0, 0, *self._tela_fisica())
        i.fb.addr[0] = self.phys + OFF_OVERLAY
        i.fb.size[0] = RectSz(fw, fh)
        i.fb.align[0] = 4
        i.fb.format = 0x00                       # ARGB8888
        i.fb.color_space = 0x101
        i.fb.crop = Rect64(0, 0, fw << 32, fh << 32)
        aplica(c)

    # ---------- avisos
    def aviso(self, texto, cor=COR_TEXTO, seg=2.5):
        with self.trava:
            self.avisos = [a for a in self.avisos if a[0] != texto][-2:] + [(texto, cor, time.monotonic() + seg)]
        self.desenha()

    def painel(self, texto, seg=3.0):
        if not self.tela_ligada:                    # desligada: o display da frente fica apagado
            return
        self.painel_msg = (texto, time.monotonic() + seg)
        self._escreve_painel(texto)

    # LED RGB de cima: o driver (rgbled_ctl) aceita 8 bytes com "modo,brilho,velocidade" (modo 0-23,
    # brilho 0-3, velocidade 0-5). "0,0,0" apaga; "0,3,0" é o efeito de fábrica.
    LED = "/dev/rgbled_ctl_dev"
    LED_APAGADO = "0,0,0"
    LED_PADRAO = "0,3,0"

    def _led(self, valor):
        """O driver leva ~0,94 s por escrita (bit-bang): escreve numa thread própria, sem segurar a estação.
        Vários pedidos seguidos valem pelo último."""
        if getattr(self, "_led_fila", None) is None:
            self._led_fila = queue.Queue()
            threading.Thread(target=self._led_laco, daemon=True).start()
        self._led_fila.put(valor)

    def _led_laco(self):
        while True:
            valor = self._led_fila.get()
            while not self._led_fila.empty():
                valor = self._led_fila.get_nowait()
            try:
                with open(self.LED, "w") as f:
                    f.write(f"{valor:<8}"[:8])
            except OSError as e:
                log(f"LED: {e}")

    def _frente(self, ligada):
        """Display da frente e LED de cima acompanham a tela: apagados com ela, de volta quando ela liga."""
        if ligada:
            self._painel_atual = None                 # o laço periódico reescreve o relógio na hora
            self._led(self.conf.get("led", self.LED_PADRAO))
        else:
            self._escreve_painel("----")
            self._led(self.LED_APAGADO)

    @staticmethod
    def _escreve_painel(texto):
        try:
            with open(PAINEL, "w") as f:
                f.write(texto)
        except OSError:
            pass

    @staticmethod
    def _linhas(d, texto, fonte, largura):
        """Quebra o texto em linhas que cabem na largura (de preferência nos "  ·  ")."""
        return tela.quebra_linhas(texto, lambda s: d.textlength(s, font=fonte), largura)

    def _caixa_quebra(self, d, xy, texto, fonte, cor=COR_TEXTO, fundo=COR_FUNDO):
        """Caixa(s) de texto ancoradas embaixo no centro (como os avisos), quebrando quando não cabem na
        largura. Devolve quanto subiu (a próxima caixa vai acima)."""
        x, y = xy
        passo = fonte.size + 22
        linhas = self._linhas(d, texto, fonte, OV_W - 60)
        for k, linha in enumerate(reversed(linhas)):
            self._caixa(d, (x, y - k * passo), linha, fonte, cor, fundo, ancora="mb")
        return len(linhas) * passo + 9

    def _caixa(self, d, xy, texto, fonte, cor=COR_TEXTO, fundo=COR_FUNDO, pad=12, ancora="la"):
        x0, y0, x1, y1 = d.textbbox(xy, texto, font=fonte, anchor=ancora)
        d.rounded_rectangle([x0 - pad, y0 - pad // 2 - 2, x1 + pad, y1 + pad // 2 + 2], radius=10, fill=fundo)
        d.text(xy, texto, font=fonte, fill=cor, anchor=ancora)

    def desenha(self):
        with self.trava:
            img = Image.new("RGBA", (OV_W, OV_H), (0, 0, 0, 0))
            d = _Desenho(img)
            agora = time.monotonic()
            self.avisos = [a for a in self.avisos if a[2] > agora]
            cx, cy = OV_W // 2, OV_H // 2

            if self.comparar == 1:
                fantasma = self._imagem_fantasma()
                if fantasma is not None:
                    img.paste(fantasma, self._area_video()[:2])
                    d = _Desenho(img)
            self._desenha_regioes(img, d)
            if self.galeria is None and self.ocultar >= 2:
                limpo = getattr(self, "_aviso_limpo", None)
                if limpo and limpo[1] > agora:
                    self._caixa(d, (cx, OV_H - 40), limpo[0], self.f_peq, COR_CINZA, ancora="mb")
                self._desenha_paineis(d, cx, cy)
                self._publica_interface(img)
                return

            if self.conf.get("reticula") and self.camera_ok and self.galeria is None:
                r, g = 11, 55
                for (a, b) in [((cx - g, cy), (cx - r, cy)), ((cx + r, cy), (cx + g, cy)),
                               ((cx, cy - g), (cx, cy - r)), ((cx, cy + r), (cx, cy + g))]:
                    d.line([a, b], fill=COR_ACENTO, width=3)
                d.ellipse([cx - 140, cy - 140, cx + 140, cy + 140], outline=(236, 239, 242, 150), width=2)

            # Indicadores no canto superior esquerdo da área do vídeo
            x = 180
            if ZOOMS[self.zoom_i] > 1:
                self._caixa(d, (x, 24), f"{ZOOMS[self.zoom_i]:.1f}x", self.f_txt_b, COR_ACENTO)
                x += 130
            if self.congelado:
                self._caixa(d, (x, 24), "CONGELADO", self.f_txt_b, COR_ALERTA)
                x += 215
            if self.comparar:
                self._caixa(d, (x, 24), "COMPARANDO" if self.comparar == 1 else "ÚLTIMA FOTO",
                            self.f_txt_b, COR_ALERTA)
            if self.gravacao:
                s = int(self.gravacao.segundos())
                self._caixa(d, (cx, 24), f"● REC {s // 60:02d}:{s % 60:02d}", self.f_txt_b,
                            (240, 80, 70, 255), ancora="ma")
            # Placa atual no canto superior direito (some no 1º nível do ciclo de ocultar e na galeria,
            # quando é a mesma placa do cabeçalho do item)
            placa = self.conf.get("placa")
            repetida = self.galeria is not None and self.galeria.get("nivel") == "item" and self.galeria.get("placa") == placa
            if self._nivel_ocultar() < 1 and not repetida:
                self._caixa(d, (OV_W - (180 if OV_W > OV_H else 24), 24), f"placa: {placa}" if placa else "sem placa", self.f_peq,
                            COR_TEXTO if placa else COR_ALERTA, ancora="ra")

            # Avisos temporários, de baixo para cima
            y = OV_H - 40
            if self._ia_armado and self.galeria is None:
                y -= self._caixa_quebra(d, (cx, y), self._ia_armado["msg"], self.f_txt_b, COR_ACENTO)
            if self.galeria is not None:
                y = self._desenha_galeria(img, d, cx, y)
                limpo = getattr(self, "_aviso_limpo", None)
                if limpo and limpo[1] > agora and self._nivel_ocultar() == 2:
                    self._caixa(d, (cx, y), limpo[0], self.f_peq, COR_CINZA, ancora="mb")
                    y -= 50
            elif not self.conf.get("placa") and self.teclado is None:
                y -= self._caixa_quebra(d, (cx, y), "Iniciar placa: aperte VERMELHO ou diga “nova placa” e o nome",
                                        self.f_txt_b, COR_ALERTA)
            for texto, cor, _ in reversed(self.avisos):
                y -= self._caixa_quebra(d, (cx, y), texto, self.f_txt_b, cor)

            self._desenha_paineis(d, cx, cy)
            self._fora_da_tela = sum(1 for c in d.caixas
                                     if c[0] < -1 or c[1] < -1 or c[2] > OV_W + 1 or c[3] > OV_H + 1)
            self._publica_interface(img)

    def _publica_interface(self, img):
        """Copia a interface desenhada (tamanho lógico) para a memória da camada de avisos."""
        self._ultima_interface = img
        fis = tela.para_fisico(img, self.tela_atual["orientacao"])
        self.mem[OFF_OVERLAY:OFF_OVERLAY + fis.width * fis.height * 4] = fis.tobytes("raw", "BGRA")

    def _nivel_ocultar(self):
        """Nível do ciclo de ocultar da tela atual: 0 tudo, 1 sem dicas e info da placa, 2 só a imagem."""
        g = self.galeria
        if g is None:
            return self.ocultar
        return g.get("ocultar", 0) if g["nivel"] == "item" else 0

    def _aviso_ocultar(self, nivel, ctx, acao):
        """Só avisa ao chegar em "só a imagem", como a tela cheia de um player de vídeo: diz qual
        botão traz tudo de volta. Nos outros níveis a mudança já é visível e não há aviso."""
        self._aviso_limpo = None
        if nivel != 2:
            return
        tecla = self._teclas_de(ctx, acao)[:1]
        nome = mapa_botoes.NOME_TELA.get(tecla[0], tecla[0]) if tecla else "o mesmo botão"
        # Desenho próprio, discreto, na base: no ao vivo o nível 2 esconde os avisos comuns
        self._aviso_limpo = (f"Só a imagem  ·  {nome} mostra tudo", time.monotonic() + 2.5)

    def _desenha_paineis(self, d, cx, cy):
        """O que aparece mesmo com a tela limpa: câmera desconectada, assistente e ajuda."""
        if not self.camera_ok and self.galeria is None and self.comparar != 2:
            self._caixa(d, (cx, cy), "Microscópio desconectado", self.f_grande, COR_ALERTA, ancora="mm")
        if self.aprendendo is not None:
            self._desenha_aprendizado(d)
        elif self.teclado is not None:
            self._desenha_teclado(d)
        elif self.opcoes:
            self._desenha_opcoes(d)
        elif self.ajuda:
            self._desenha_ajuda(d)
        if self.pendente_tela is not None:          # sempre por cima: a pessoa precisa ver para confirmar
            self._desenha_confirmacao_tela(d)

    MENU_VISIVEIS = 8

    def _rotulo_tecla(self, b):
        return f"@{b}" if b in ("vermelho", "verde", "amarelo", "azul") else \
            self._SETAS.get(b, mapa_botoes.NOME_TELA.get(b, b))

    def _desenha_opcoes(self, d):
        """MENU: lista das opções da tela atual, cada uma com o atalho direto dela (se houver)."""
        o = self.opcoes
        titulos = {"ao_vivo": "Opções", "galeria_placas": "Opções · placas", "galeria_grade": "Opções · galeria",
                   "ferramentas_ia": "Ferramentas de IA", "monitor": "Tela", "monitor_formato": "Tela · formato",
                   "galeria_item": "Opções · foto" if self.galeria and
                   not self.galeria["lista"][self.galeria["i"]].endswith(".mp4") else "Opções · vídeo"}
        n = len(o["lista"])
        vis = self.MENU_VISIVEIS if OV_W > OV_H else 12          # em pé cabem mais opções
        o["topo"] = mapa_botoes.janela_menu(n, o["sel"], o.get("topo", 0), vis)
        nv = min(n, vis)
        x0, x1 = OV_W // 2 - 300, OV_W // 2 + 300
        y0 = max(40, (OV_H - (110 + 52 * nv)) // 2)
        y1 = y0 + 110 + 52 * nv
        d.rounded_rectangle([x0, y0, x1, y1], radius=18, fill=(16, 19, 23, 240), outline=(64, 72, 82, 255))
        d.text((x0 + 30, y0 + 20), titulos.get(o["ctx"], "Opções") + (f"  ·  {o['sel'] + 1}/{n}" if n > nv else ""),
               font=self.f_txt_b, fill=COR_ACENTO)
        motivos = o.get("motivos", {})
        if o["ctx"] not in ("ferramentas_ia", "monitor", "monitor_formato"):
            d.text((x1 - 30, y0 + 26), "atalho", font=self.f_peq, fill=COR_CINZA, anchor="ra")
        sem_bt = not getattr(self, "bt_conectado", False)
        for j, a in enumerate(o["lista"][o["topo"]:o["topo"] + nv]):
            k, yy = o["topo"] + j, y0 + 70 + 52 * j
            sel = k == o["sel"]
            if (j == 0 and o["topo"] > 0) or (j == nv - 1 and o["topo"] + nv < n):
                d.text((x0 + 3, yy + 22), "▲" if j == 0 else "▼", font=self.f_cap, fill=COR_CINZA, anchor="lm")
            d.rounded_rectangle([x0 + 20, yy, x1 - 20, yy + 44], radius=10,
                                fill=COR_ACENTO if sel else (36, 41, 48, 255))
            apagada = (a == "ajuda" and sem_bt) or a in motivos
            cor = (16, 19, 23, 255) if sel else ((120, 126, 134, 255) if apagada else COR_TEXTO)
            texto = self._rotulo_opcao(o["ctx"], a) + (" (conecte o controle)" if a == "ajuda" and sem_bt else "")
            d.text((x0 + 40, yy + 22), texto[:1].upper() + texto[1:], font=self.f_txt, fill=cor, anchor="lm")
            if a in motivos:
                d.text((x1 - 36, yy + 22), motivos[a], font=self.f_peq,
                       fill=(16, 19, 23, 255) if sel else COR_ALERTA, anchor="rm")
                continue
            atalhos = [t for t in self._teclas_de(o["ctx"], a) if t not in ("menu", "mouse")][:2]
            x = x1 - 36
            for t in reversed(atalhos):
                rot = self._rotulo_tecla(t)
                w = 22 if rot.startswith("@") else max(30, int(d.textlength(rot, font=self.f_cap)) + 18)
                x -= w
                self._tecla(d, x, yy + 7, rot)
                x -= 8
        d.text(((x0 + x1) // 2, y1 - 18), self._dica("opcoes"), font=self.f_peq, fill=COR_CINZA, anchor="mm")

    def _tecla(self, d, x, y, rotulo):
        """Desenha um botão do controle como uma tecla. Rótulo "@cor" vira uma bolinha colorida."""
        cores = {"@vermelho": COR_VERMELHO, "@verde": COR_VERDE, "@amarelo": COR_AMARELO, "@azul": COR_AZUL}
        if rotulo in cores:
            d.ellipse([x, y + 4, x + 22, y + 26], fill=cores[rotulo], outline=(255, 255, 255, 90))
            return 22
        w = max(30, int(d.textlength(rotulo, font=self.f_cap)) + 18)
        d.rounded_rectangle([x, y, x + w, y + 30], radius=8, fill=(50, 56, 64, 255), outline=(96, 104, 114, 255))
        d.text((x + w / 2, y + 15), rotulo, font=self.f_cap, fill=COR_TEXTO, anchor="mm")
        return w

    PAGINAS_AJUDA = ("Controle remoto", "Galeria e anotações", "Comandos de voz")

    def _desenha_ajuda(self, d):
        """Ajuda em 3 páginas (◀ ▶ ou PG trocam; VOLTAR, OK ou MENU fecham) + rodapé com o estado."""
        pag = min(len(self.PAGINAS_AJUDA), max(1, int(self.ajuda)))
        em_pe = OV_W < OV_H
        x0, y0, x1, y1 = (16, 24, OV_W - 16, OV_H - 16) if em_pe else (50, 68, OV_W - 50, OV_H - 22)
        d.rounded_rectangle([x0, y0, x1, y1], radius=20, fill=(16, 19, 23, 240), outline=(64, 72, 82, 255))
        d.text((x0 + 36, y0 + 22), self.PAGINAS_AJUDA[pag - 1], font=self.f_txt_b if em_pe else self.f_grande, fill=COR_TEXTO)
        d.text((x1 - 36, y0 + 30), f"◀  {pag} de {len(self.PAGINAS_AJUDA)}  ▶", font=self.f_txt, fill=COR_ACENTO, anchor="ra")
        d.line([x0 + 36, y0 + 86, x1 - 36, y0 + 86], fill=(64, 72, 82, 255), width=1)
        if pag == 1:
            grupos = [
                ("Imagem", [(["▲", "▼", "PG+", "PG−"], "zoom"), (["1", "3"], "zoom 1x / 4x"),
                            (["◀", "▶", "2 4 6 8"], "mover"), (["5"], "centralizar"), (["VOL+", "VOL−"], "brilho"),
                            (["@azul"], "retícula"), (["@amarelo"], "congelar"),
                            (["0"], "ocultar: info → tudo → volta"), (["POWER"], "apagar a tela")]),
                ("Fotos e vídeos", [(["OK", "@verde", "SNAP"], "foto"), (["9"], "gravar / parar"),
                                    (["7"], "comparar"), (["TV"], "galeria"), (["DEL"], "apagar última")]),
                ("Placa e controle", [(["@vermelho"], "nome / nova placa"), (["MIC"], "segure e fale"),
                                      (["MENU"], "opções: girar, ajuda…"), (["VOLTAR"], "volta ao normal"),
                                      (["HOME"], "início, de qualquer tela")]),
            ]
        elif pag == 2:
            grupos = [
                ("Galeria", [(["TV"], "abre / fecha"), (["VOLTAR"], "sobe um nível"), (["▲", "▼"], "escolher placa"),
                             (["OK"], "abrir"), (["setas"], "andar na grade"), (["◀", "▶", "PG"], "item: trocar"),
                             (["OK"], "item: toca vídeo"), (["@vermelho"], "nova placa"), (["DEL"], "apagar (confirma)")]),
                ("Anotações (item)", [(["@azul"], "marcar pino"), (["setas", "OK"], "mira / fixar"),
                                      (["DEL"], "desfazer pino"), (["MIC"], "“anota …”"),
                                      (["@amarelo"], "ocultar: dicas → tudo → volta"),
                                      (["@verde"], "notas:"), (["OK"], "  ouvir (P2)"),
                                      (["@amarelo"], "  editar (teclado)"), (["@vermelho"], "  regravar (MIC)"),
                                      (["DEL"], "  apagar (DEL 2x)")]),
                ("Teclado do nome", [(["▲"], "do topo: vai ao nome"), (["◀", "▶"], "escolhe a letra"),
                                     (["▼", "OK"], "a tecla troca ela"), (["DEL"], "apaga a letra"),
                                     (["@verde"], "salvar"), (["VOLTAR"], "cancelar")]),
            ]
        else:
            grupos = None
            exemplos = [("“tira uma foto”", "foto"), ("“zoom dois” · “zoom máximo”", "zoom"),
                        ("“mais claro” · “brilho cinquenta”", "brilho"), ("“vai pra esquerda” · “centraliza”", "mover"),
                        ("“grava” · “para”", "vídeo"), ("“gira” · “de cabeça pra baixo”", "girar"),
                        ("“congela”", "congelar"), ("“abre a galeria” · “mostra as placas”", "galeria"),
                        ("“próxima” · “abre essa” · “volta”", "navegar"), ("“nova placa fonte ATX”", "criar placa"),
                        ("“abre a placa monitor LG”", "trocar placa"), ("“muda o nome da placa pra …”", "renomear"),
                        ("“apaga essa placa”", "apagar (confirma)"), ("“anota solda fria no C12”", "nota de voz"),
                        ("“marca” · “desfaz” · “pronto”", "pinos"), ("“sim” · “não”", "confirmar")]
            intro = self._linhas(d, "Segure o MICROFONE do controle, fale e solte. Pode falar do seu jeito: "
                                 "a rede neural entende variações.", self.f_peq, x1 - x0 - 72)
            for k, linha in enumerate(intro):
                d.text((x0 + 36, y0 + 104 + k * 28), linha, font=self.f_peq, fill=COR_CINZA)
            topo = y0 + 118 + 28 * len(intro)
            metade = len(exemplos) if em_pe else (len(exemplos) + 1) // 2
            larg = x1 - x0 - 72 if em_pe else (x1 - x0 - 72 - 40) // 2
            passo = min(50, (y1 - 130 - topo) // metade)
            for k, (frase, acao) in enumerate(exemplos):
                col, lin = divmod(k, metade)
                xa, yy = x0 + 36 + col * (larg + 40), topo + lin * passo
                d.text((xa, yy), frase, font=self.f_txt, fill=COR_TEXTO)
                d.text((xa + larg, yy + 4), acao, font=self.f_peq, fill=COR_ACENTO, anchor="ra")
            d.text((x0 + 36, y1 - (130 if em_pe else 96)), "Frases novas: acrescente em /etc/estacao/intencoes.yaml", font=self.f_peq,
                   fill=COR_CINZA)
        if grupos:
            larg = x1 - x0 - 72 if em_pe else (x1 - x0 - 72 - 2 * 30) // 3
            total = sum(len(linhas) for _, linhas in grupos)      # em pé, uma coluna: o passo encolhe se precisar
            passo = min(42, (y1 - 90 - (y0 + 104) - 44 * len(grupos)) // total) if em_pe else 42
            yy = y0 + 104
            for k, (titulo, linhas) in enumerate(grupos):
                cx0 = x0 + 36 + (0 if em_pe else k * (larg + 30))
                if not em_pe:
                    yy = y0 + 104
                d.text((cx0, yy), titulo.upper(), font=self.f_cap, fill=COR_ACENTO)
                yy += 34
                for teclas, desc in linhas:
                    x = cx0
                    for t in teclas:
                        x += self._tecla(d, x, yy, t) + 6
                    d.text((cx0 + larg, yy + 15), desc, font=self.f_peq, fill=COR_TEXTO, anchor="rm")
                    yy += passo
                yy += 10
        # Rodapé com o estado atual, incluindo o controle Bluetooth
        bt = self._carrega("/run/btrc.estado", {})
        if bt.get("conectado"):
            ctrl = "controle: Bluetooth" + (f" (bateria {bt['bateria']}%)" if bt.get("bateria") is not None else "")
        else:
            ctrl = "controle: IR (Bluetooth aguardando)"
        placa = self.conf.get("placa") or "sem placa"
        hora = time.strftime("%H:%M") if hora_valida() else "relógio não acertado"
        rod = (f"placa {placa}  ·  {len(self._midias_placa())} itens  ·  brilho {self.conf.get('brilho', 50)}"
               f"  ·  {hora}  ·  {ctrl}")
        linhas = self._linhas(d, rod, self.f_peq, x1 - x0 - 72)
        d.line([x0 + 36, y1 - 30 - 28 * len(linhas), x1 - 36, y1 - 30 - 28 * len(linhas)], fill=(64, 72, 82, 255), width=1)
        for k, linha in enumerate(reversed(linhas)):
            d.text(((x0 + x1) // 2, y1 - 30 - 28 * k), linha, font=self.f_peq, fill=COR_CINZA, anchor="mm")

    def _desenha_teclado(self, d):
        t = self.teclado
        nota = t.get("layout") == "nota"
        lay = teclado.LAYOUT[t.get("layout", "nome")]
        kh, gap = (46, 6) if nota else (54, 8)
        if OV_W < OV_H:                                   # tela em pé: painel na largura toda, no meio da altura
            altura = 72 + (74 if nota else 84) + len(lay) * (kh + gap) + 84
            x0, x1 = 16, OV_W - 16
            y0 = max(16, (OV_H - altura) // 2)
            y1 = y0 + altura
        else:
            x0, y0, x1, y1 = (110, 20, OV_W - 110, OV_H - 16) if nota else (150, 100, OV_W - 150, OV_H - 100)
        d.rounded_rectangle([x0, y0, x1, y1], radius=20, fill=(16, 19, 23, 240), outline=(64, 72, 82, 255))
        d.text((x0 + 36, y0 + 24), t.get("titulo", "Nome da placa"), font=self.f_txt_b, fill=COR_ACENTO)
        # Campo de texto
        fy = y0 + 72
        d.rounded_rectangle([x0 + 36, fy, x1 - 36, fy + 60], radius=10, fill=(36, 41, 48, 255),
                            outline=COR_ACENTO, width=2)
        no_campo = t.get("foco") == "campo"
        aceso = int(time.monotonic() * 2) % 2 == 0          # pisca 2x por segundo
        alvo = t.get("alvo", len(t["txt"]))
        if no_campo:
            d.rounded_rectangle([x0 + 36, fy, x1 - 36, fy + 60], radius=10, outline=(255, 220, 60, 255), width=3)
        cel = 27                                             # células de largura fixa: realce do tamanho da letra
        x = x0 + 50
        vis = (x1 - 36 - x - 10) // cel                      # o campo rola para o cursor ficar à vista
        ini = teclado.janela_campo(len(t["txt"]), alvo, vis)
        for i, ch in enumerate((t["txt"] + " ")[ini:ini + vis], ini):   # a célula final é "acrescentar no fim"
            realce = i == alvo and (aceso or not no_campo)
            if realce:
                cor_caixa = (255, 220, 60, 255) if no_campo else COR_ACENTO
                if i < len(t["txt"]):
                    d.rounded_rectangle([x + 1, fy + 10, x + cel - 1, fy + 50], radius=5, fill=cor_caixa)
                else:
                    d.rectangle([x + 3, fy + 44, x + cel - 3, fy + 49], fill=cor_caixa)   # sublinhado: fim
            if i < len(t["txt"]):
                d.text((x + cel / 2, fy + 30), ch, font=self.f_txt_b,
                       fill=(16, 19, 23, 255) if realce else COR_TEXTO, anchor="mm")
            x += cel
        if not t["txt"] and t.get("padrao"):
            d.text((x0 + 76, fy + 30), f"vazio = {t['padrao']}", font=self.f_txt, fill=(120, 128, 138, 255), anchor="lm")
        if nota:
            d.text((x1 - 40, y0 + 30), f"{len(t['txt'])}/{teclado.MAXIMO['nota']}", font=self.f_peq, fill=COR_CINZA, anchor="ra")
        # Teclas
        ky = fy + (74 if nota else 84)
        especiais = {"SHIFT": ("⇧ maiúsc." if not t["maius"] else "⇧ MAIÚSC.", 2), "APAGA": ("⌫", 1),
                     "ESPACO": ("espaço", 5), "SALVAR": ("salvar", 3)}
        unid = max(sum(especiais.get(k, ("", 1))[1] for k in linha) for linha in lay)
        kw = min(76, (x1 - x0 - 40 - (unid - 1) * gap) // unid)
        for li, linha in enumerate(lay):
            unidades = sum(especiais.get(k, ("", 1))[1] for k in linha)
            largura = unidades * kw + (unidades - 1) * gap
            x = (OV_W - largura) // 2
            for ci, k in enumerate(linha):
                rot, u = especiais.get(k, (k.upper() if t["maius"] else k, 1))
                w = u * kw + (u - 1) * gap
                sel = (li, ci) == (t["lin"], t["col"])
                fundo = COR_ACENTO if sel else ((40, 110, 70, 255) if k == "SALVAR" else (50, 56, 64, 255))
                d.rounded_rectangle([x, ky, x + w, ky + kh], radius=10, fill=fundo,
                                    outline=(255, 255, 255, 200) if sel else (96, 104, 114, 255))
                d.text((x + w / 2, ky + kh / 2), rot, font=self.f_txt_b if u == 1 else self.f_txt,
                       fill=(16, 19, 23, 255) if sel else COR_TEXTO, anchor="mm")
                x += w + gap
            ky += kh + gap
        if nota:
            dica = ("◀ ▶ movem o cursor (pisca)  ·  ▼ ou OK: volta às teclas  ·  DEL apaga antes do cursor" if no_campo else
                    "▲ no topo entra no texto para mover o cursor  ·  DEL apaga  ·  VERDE salva  ·  VOLTAR/HOME cancela")
        else:
            dica = ("◀ ▶ escolhem a letra (pisca)  ·  ▼ ou OK: a próxima tecla troca ela  ·  DEL apaga" if no_campo else
                    "▲ no topo entra no nome para trocar uma letra  ·  DEL apaga  ·  VERDE salva  ·  VOLTAR/HOME cancela")
        linhas = self._linhas(d, dica, self.f_peq, x1 - x0 - 40)
        for k, linha in enumerate(reversed(linhas)):
            d.text((OV_W // 2, y1 - 30 - k * 28), linha, font=self.f_peq, fill=COR_CINZA, anchor="mm")

    def _imagem_fantasma(self):
        """Última foto da placa, no mesmo recorte do zoom atual, com 50% de transparência."""
        foto = self._foto_referencia()
        if foto is None:
            return None
        if os.path.exists(self._original_de(foto)):
            foto = self._original_de(foto)
        x0, y0, cw, ch = self._recorte()
        chave = (foto, x0, y0, int(cw), int(ch))
        if self._fantasma is None or self._fantasma[0] != chave:
            try:
                im = Image.open(foto).convert("RGB").crop((x0, y0, x0 + int(cw), y0 + int(ch)))
            except OSError:
                return None
            im = im.resize(self._area_video()[2:], Image.BILINEAR).convert("RGBA")
            im.putalpha(128)
            self._fantasma = (chave, im)
        return self._fantasma[1]

    def _desenha_aprendizado(self, d):
        a = self.aprendendo
        nome = APRENDER[a["i"]] if a["i"] < len(APRENDER) else None
        x0, y0 = max(20, (OV_W - 760) // 2), (OV_H - 380) // 2
        x1, y1 = OV_W - x0, y0 + 380
        d.rounded_rectangle([x0, y0, x1, y1], radius=18, fill=(20, 23, 27, 235))
        d.text((OV_W // 2, y0 + 40), "Aprender o controle remoto", font=self.f_txt_b, fill=COR_ACENTO, anchor="mm")
        if nome:
            d.text((OV_W // 2, y0 + 130), f"Aperte:  {nome.upper()}", font=self.f_grande, fill=COR_TEXTO, anchor="mm")
            d.text((OV_W // 2, y0 + 200), f"{a['i'] + 1} de {len(APRENDER)}   ·   VOLTAR pula este botão",
                   font=self.f_peq, fill=(170, 178, 186, 255), anchor="mm")
        if a.get("msg"):
            d.text((OV_W // 2, y1 - 50), a["msg"], font=self.f_txt, fill=a.get("cor", COR_TEXTO), anchor="mm")

    # ---------- vídeo
    def loop_video(self):
        while self.rodando:
            if not os.path.exists(DEV_CAM):
                self._estado_camera(False)
                time.sleep(1)
                continue
            W, H = self._dims()
            giro = self.FILTRO_ROT.get(self.conf.get("rotacao", 0))
            p = subprocess.Popen(
                ["/usr/bin/ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "v4l2",
                 "-input_format", "yuyv422", "-video_size", f"{CAM_W}x{CAM_H}", "-framerate", "30",
                 "-i", DEV_CAM, *(["-vf", giro] if giro else []), "-pix_fmt", "nv12", "-f", "rawvideo", "-"],
                stdout=subprocess.PIPE, bufsize=QUADRO * 2)
            self._cap = p
            n, t0 = 0, time.monotonic()
            try:
                while True:
                    q = p.stdout.read(QUADRO)
                    if len(q) < QUADRO:
                        break
                    if n == 0:
                        self._estado_camera(True)
                    self.ultimo_quadro = q           # cru: é o que vai para as fotos e vídeos
                    r = self._rajada
                    if r is not None and r["coletando"] and not r["fim"].is_set():
                        r["cont"] += 1
                        if r["cont"] % r["passo"] == 0:
                            r["quadros"].append(q)
                            r["t"].append(time.monotonic())
                            if len(r["quadros"]) >= r["n"]:
                                r["fim"].set()
                    c = self._coleta
                    if c is not None and not c["fim"].is_set():
                        c["quadros"].append(q)
                        c["t"].append(time.monotonic())
                        if len(c["quadros"]) >= c["n"]:
                            c["fim"].set()
                    g = self.gravacao
                    if g is not None:
                        g.envia(q)
                    with self.trava_buf:
                        if not self.video_parado():
                            self._escreve_video(q, self.lut_brilho)
                    n += 1
                    if n % 150 == 0:
                        self.fps = 150 / (time.monotonic() - t0)
                        t0 = time.monotonic()
            finally:
                p.kill()
                p.wait()
            if getattr(self, "_girando", False) or time.monotonic() - getattr(self, "_girado_t", -99) < 5:
                # Reinício pedido pelo giro: a câmera pode ainda estar sendo liberada pelo processo
                # anterior ("Resource busy"); tenta de novo logo, sem avisar "desconectado".
                self._girando = False
                time.sleep(0.5)
                continue
            self._estado_camera(False)
            log("câmera parou; tentando de novo")
            time.sleep(2)

    def _escreve_video(self, q, lut=None):
        """Quadro NV12 (orientação da imagem) para o buffer da camada de vídeo, girado para a tela.
        lut: brilho só na luminância (plano Y). Chamar com trava_buf."""
        W, H = self._dims()
        self._exibido = (q, lut)                  # para regravar girado quando a orientação muda
        y, uv = q[:W * H], q[W * H:QUADRO]
        if lut is not None:
            y = Image.frombytes("L", (W, H), y).point(lut).tobytes()
        y, uv = tela.gira_nv12(y, uv, W, H, self.tela_atual["orientacao"])
        self.mem[OFF_VIDEO:OFF_VIDEO + W * H] = y
        self.mem[OFF_VIDEO + W * H:OFF_VIDEO + QUADRO] = uv

    def video_parado(self):
        """True quando o buffer de vídeo mostra outra coisa que não a câmera ao vivo."""
        return self.congelado or self.galeria is not None or self.comparar == 2

    def _filtro_caber(self):
        """Cabe a imagem no quadro atual sem esticar (barras pretas se a orientação for outra)."""
        W, H = self._dims()
        return f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"

    def _mostra_foto(self, caminho):
        """Põe uma foto (ou o primeiro quadro de um vídeo) no buffer de vídeo, no lugar do ao vivo."""
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", caminho, "-frames:v", "1",
                            "-vf", self._filtro_caber(), "-pix_fmt", "nv12", "-f", "rawvideo", "-"],
                           capture_output=True)
        if r.returncode != 0 or len(r.stdout) != QUADRO:
            log(f"não consegui abrir {caminho}")
            self.aviso("Não consegui abrir a foto", COR_ALERTA)
            return False
        with self.trava_buf:
            self._escreve_video(r.stdout)
        return True

    def _estado_camera(self, ok):
        if ok != self.camera_ok:
            self.camera_ok = ok
            log(f"câmera {'conectada' if ok else 'desconectada'}")
            self.desenha()

    # ---------- entradas (controle IR e botão do microscópio)
    def loop_entradas(self):
        fmt = "llHHi"
        tam = struct.calcsize(fmt)
        abertos = {}
        while self.rodando:
            for dev in (DEV_IR, DEV_BOTAO_CAM):
                if dev not in abertos.values() and os.path.exists(dev):
                    try:
                        abertos[os.open(dev, os.O_RDONLY | os.O_NONBLOCK)] = dev
                    except OSError:
                        pass
            if not abertos:
                time.sleep(1)
                continue
            prontos, _, _ = select.select(list(abertos), [], [], 1.0)
            for fd in prontos:
                try:
                    dados = os.read(fd, tam * 64)
                except OSError:
                    dados = b""
                if not dados:
                    os.close(fd)
                    abertos.pop(fd, None)
                    continue
                for k in range(0, len(dados) - tam + 1, tam):
                    _s, _us, tipo, cod, val = struct.unpack_from(fmt, dados, k)
                    if abertos.get(fd) == DEV_IR and tipo == 4 and cod == 4:
                        # MSC_SCAN: 0x01AAAACC ao apertar (0x00AAAACC logo depois). AAAA = endereço.
                        if (val >> 24) & 0xff == 1 and (val >> 8) & 0xffff == 0xfe01:
                            self.botao_ir(val & 0xff)
                    elif abertos.get(fd) == DEV_BOTAO_CAM and tipo == 1 and cod == 212 and val == 1:
                        self.botao("camera", "SNAP")

    def botao_ir(self, codigo):
        agora = time.monotonic()
        if codigo == getattr(self, "_ir_ultimo", None) and agora - getattr(self, "_ir_t", 0) < 0.3:
            return  # mesmo botão repetido rápido demais: um toque só
        self._ir_ultimo, self._ir_t = codigo, agora
        if self.aprendendo is not None:
            self._aprende(codigo)
            return
        nomes = [n for n, c in self.controle.items() if c == codigo]
        if not nomes:
            log(f"IR 0x{codigo:02x} sem botão associado")
            return
        if getattr(self, "bt_conectado", False):
            log(f"IR 0x{codigo:02x} = {nomes[0]} ignorado (controle no Bluetooth)")
            return
        self.botao(nomes[0], f"IR 0x{codigo:02x}")

    def botao(self, nome, origem="BT"):
        """Um botão do controle, pelo nome, venha do IR ou do Bluetooth (comando 'botao <nome>')."""
        if origem == "BT" and time.monotonic() < getattr(self, "_bt_carencia_ate", 0):
            return log(f"BT = {nome} ignorado (toque do despertar já tratado pelo IR)")
        if self._botao_emergencia(nome):
            return log(f"{origem} = {nome} (emergência da tela)")
        if self._botao_confirma_tela(nome):
            return log(f"{origem} = {nome} (confirmação da tela)")
        if self._botao_ia(nome):
            return log(f"{origem} = {nome} (ferramentas de IA)")
        if self._botao_rajada(nome):
            return log(f"{origem} = {nome} (rajada)")
        pend = getattr(self, "pendente", None)
        resposta = self.mapa["confirmacao"].get(nome) if pend is not None else None
        if resposta in ("sim", "nao"):                       # resposta a uma pergunta de confirmação
            self.pendente = None
            self.avisos = [a for a in self.avisos if "diga SIM" not in a[0]]
            if resposta == "sim" and time.monotonic() < pend["expira"]:
                log(f"{origem} = {nome} (confirmou)")
                return pend["acao"]()
            log(f"{origem} = {nome} (cancelou)")
            return self.aviso("Cancelado", COR_CINZA)
        ctx = self._contexto()
        acao = mapa_botoes.acao(self.mapa, ctx, nome)
        if ctx == "teclado" and acao is None and nome in mapa_botoes.TECLADO_EDITOR:
            log(f"{origem} = {nome} (teclado)")
            return self.tecla_teclado(nome)
        log(f"{origem} = {nome} [{ctx}] -> {acao}")
        if acao:
            self.faz(ctx, acao)

    def _contexto(self):
        """Tela atual, no vocabulário da planilha do controle (colunas de mapa_botoes.CONTEXTOS)."""
        if self.teclado is not None:
            return "teclado"
        if getattr(self, "opcoes", None):
            return "opcoes"
        if self.ajuda:
            return "ajuda"
        g = self.galeria
        if g is None:
            return "ao_vivo"
        if g["nivel"] == "placas":
            return "galeria_placas"
        if g["nivel"] == "itens":
            return "galeria_grade"
        if g.get("notas_menu") is not None:
            return "notas"
        return "marcacao" if g.get("marcando") else "galeria_item"

    def faz(self, ctx, a):
        """Executa a ação 'a' da tela 'ctx'. Vem de um botão (pela planilha), do MENU ou da voz."""
        with self.trava:
            if a == "inicio":
                return self.vai_inicio()
            if a == "opcoes":
                return self.abre_opcoes(ctx)
            if a == "ajuda":
                return self.abre_ajuda(ctx)
            if a == "galeria":
                if self.galeria is None:
                    return self.executa("galeria")
                self._sai_galeria()
                return self.desenha()
            if a == "tela" or ctx == "ao_vivo":
                return self.executa(a)
            tratador = {"teclado": self._faz_teclado, "opcoes": self._faz_opcoes, "ajuda": self._faz_ajuda,
                        "notas": self._faz_notas, "marcacao": self._faz_marcacao}.get(ctx, self._faz_galeria)
            if tratador(ctx, a) is not False:
                self.desenha()

    def vai_inicio(self):
        """HOME: fecha o que estiver aberto e volta ao ao vivo."""
        if self.teclado is not None:
            return self.fecha_teclado(False)
        self.opcoes, self.ajuda = None, 0
        if self.galeria is not None:
            self._sai_galeria()
        self.desenha()

    def abre_ajuda(self, ctx=None):
        """Ajuda da tela atual. Acompanha o microfone: só abre com o controle no Bluetooth."""
        ctx = ctx or self._contexto()
        self.opcoes = None
        if self.ajuda:
            self.ajuda = 0
        elif not getattr(self, "bt_conectado", False):
            self.aviso("A ajuda abre com o controle conectado: aperte um botão para acordá-lo", COR_CINZA, 4)
        else:
            self.ajuda = 2 if ctx.startswith("galeria") or ctx in ("marcacao", "notas") else 1
        self.desenha()

    # ---------- MENU: opções da tela atual
    def _opcao_vale(self, ctx, a):
        g = self.galeria
        if ctx == "galeria_item":
            midia = g["lista"][g["i"]]
            video = midia.endswith(".mp4")
            if a == "ferramentas_ia":
                return not video
            if a == "apagar_rajada":
                if video or not rajadas.tem(midia):
                    return False
                o = self._ordem_de(midia)
                return not (o and o["estado"] == "processando")
            return (a == "tocar") == video if a in ("tocar", "girar_foto", "marcar", "ouvir_notas") else True
        if ctx in ("galeria_placas", "galeria_grade") and a in ("abrir", "apagar"):
            return bool(g["placas"] if ctx == "galeria_placas" else g["lista"])
        if a in ("renomear_placa", "apagar_placa"):
            return bool(self.conf.get("placa"))
        return True

    def abre_opcoes(self, ctx):
        lista = [a for a in self.opcoes_cfg.get(ctx, []) if self._opcao_vale(ctx, a)]
        if not lista:
            return self.aviso("Esta tela não tem opções", COR_CINZA)
        self.opcoes = {"ctx": ctx, "lista": lista, "sel": 0}
        self.desenha()

    def _faz_opcoes(self, ctx, a):
        o = self.opcoes
        if a in ("sel_cima", "sel_baixo"):
            o["sel"] = (o["sel"] + (1 if a == "sel_baixo" else -1)) % len(o["lista"])
        elif a == "executar":
            escolha = o["lista"][o["sel"]]
            if escolha == "ferramentas_ia":
                return self.abre_ferramentas_ia(o["ctx"])
            if escolha == "monitor" or o["ctx"] in ("monitor", "monitor_formato"):
                return self._faz_menu_tela(o, escolha)
            if o["ctx"] == "ferramentas_ia":
                motivo = o["motivos"].get(escolha)
                if motivo:
                    self.aviso(f"{mapa_botoes.rotulo('ferramentas_ia', escolha).capitalize()}: {motivo}", COR_ALERTA, 5)
                    return
                self.opcoes = None
                self.faz(o["pai"], escolha)
                return False
            self.opcoes = None
            self.faz(o["ctx"], escolha)
            return False                               # a ação já redesenhou
        elif a == "fechar":
            if o["ctx"] in ("monitor", "monitor_formato"):
                return self.abre_menu_tela(o["pai"], volta=o["ctx"])
            if o["ctx"] == "ferramentas_ia":           # VOLTAR no submenu: volta ao MENU de cima
                self.abre_opcoes(o["pai"])
                if self.opcoes and "ferramentas_ia" in self.opcoes["lista"]:
                    self.opcoes["sel"] = self.opcoes["lista"].index("ferramentas_ia")
                return
            self.opcoes = None

    # ---------- MENU > Tela (submenu "monitor"; "tela" é a ação de ligar/desligar a tela)
    def abre_menu_tela(self, pai, nivel="monitor", volta=None):
        """Submenu Tela, ou a lista de formatos (nivel "monitor_formato"). volta: de qual nível se voltou."""
        if volta == "monitor_formato":
            nivel = "monitor"
        elif volta == "monitor":
            self.abre_opcoes(pai)
            if self.opcoes and "monitor" in self.opcoes["lista"]:
                self.opcoes["sel"] = self.opcoes["lista"].index("monitor")
            return
        motivos = {}
        if not getattr(self, "_disp_ok", False):
            motivos = {a: "indisponível neste driver" for a in ("tela_formato", "tela_cor", "tela_faixa")}
        if nivel == "monitor_formato":
            lista = ["auto"] + [str(m[0]) for m in tela.MODOS]
        else:
            lista = list(self.opcoes_cfg.get("monitor", mapa_botoes.OPCOES["monitor"]))
        sel = lista.index("tela_formato") if volta == "monitor_formato" and "tela_formato" in lista else 0
        if nivel == "monitor_formato":
            atual = self.tela_atual["modo"]
            sel = lista.index(str(atual)) if str(atual) in lista else 0
        self.opcoes = {"ctx": nivel, "pai": pai, "lista": lista, "sel": sel, "motivos": motivos}
        self.desenha()

    def _faz_menu_tela(self, o, escolha):
        if escolha == "monitor":
            return self.abre_menu_tela(o["ctx"])
        if o["motivos"].get(escolha):
            self.aviso(f"{self._rotulo_opcao(o['ctx'], escolha)}: {o['motivos'][escolha]}", COR_ALERTA, 4)
            return
        if o["ctx"] == "monitor_formato":
            self.opcoes = None
            return self.aplica_formato(modo="auto" if escolha == "auto" else int(escolha))
        if escolha == "tela_formato":
            return self.abre_menu_tela(o["pai"], "monitor_formato")
        self.opcoes = None
        s = getattr(self, "_saida", None) or {}
        if escolha == "tela_orientacao":
            o_atual = self.tela_atual["orientacao"]
            self.aplica_orientacao(tela.ORIENTACOES[(tela.ORIENTACOES.index(o_atual) + 1) % 4])
        elif escolha == "tela_cor":
            self.aplica_formato(cor="yuv444" if s.get("cor") == "rgb" else "rgb")
        elif escolha == "tela_faixa":
            self.aplica_formato(faixa="completa" if s.get("faixa") == "limitada" else "limitada")
        elif escolha == "tela_detectar":
            e = self.detecta_monitor()
            self.aviso(self._texto_monitor(e), COR_ACENTO if e else COR_CINZA, 6)
        self.desenha()

    def _rotulo_opcao(self, ctx, a):
        """Rótulo de uma opção do MENU; no submenu Tela, com o valor atual."""
        s = getattr(self, "_saida", None) or {}
        auto = self.tela_atual["modo"] == "auto"
        if ctx == "monitor_formato":
            if a == "auto":
                alvo = tela.modo(self._alvo_disp(self.tela_atual)[0]) if getattr(self, "_disp_ok", False) else None
                return "automático" + (f" ({alvo[2]}×{alvo[3]} {alvo[4]} Hz)" if alvo else "")
            m = tela.modo(int(a))
            aceito = self.edid and any(tela.VIC_PARA_MODO.get(v) == m[0] for v in self.edid["vics"])
            return f"{m[2]}×{m[3]}{'i' if m[5] else ''} {m[4]} Hz" + ("  ✓" if aceito else "")
        if ctx == "monitor":
            if a == "tela_orientacao":
                return f"orientação: {tela.NOMES[self.tela_atual['orientacao']]}"
            if a == "tela_formato":
                return (f"formato: {s['w']}×{s['h']} {s['hz']} Hz" if s.get("w") else "formato") + ("  ·  auto" if auto else "")
            if a == "tela_cor":
                return f"cor: {str(s.get('cor', '?')).upper()}"
            if a == "tela_faixa":
                return f"faixa: {s.get('faixa', '?')}"
        return mapa_botoes.rotulo(ctx, a)

    def abre_ferramentas_ia(self, pai):
        """MENU > Ferramentas de IA: submenu com as opções e, nas indisponíveis, o motivo."""
        motivos = {}
        pc = self._motivo_pc(precisa_claude=True)
        if pc:
            motivos["analisar_ia"] = pc
        if pai == "galeria_item":
            midia = self.galeria["lista"][self.galeria["i"]]
            m = self._motivo_aumento(midia)
            if m:
                motivos["aumentar_resolucao"] = m
            o = self._ordem_de(midia, "analise")
            if not pc and o and o["estado"] in fila.VIVOS:
                motivos["analisar_ia"] = "já está na fila de leitura"
        elif not self.conf.get("placa"):
            motivos = {a: "abra uma placa antes" for a in ("aumentar_resolucao", "analisar_ia")}
        self.opcoes = {"ctx": "ferramentas_ia", "pai": pai, "sel": 0, "motivos": motivos,
                       "lista": list(self.opcoes_cfg.get("ferramentas_ia", ["aumentar_resolucao", "analisar_ia"]))}

    def _faz_ajuda(self, ctx, a):
        if a in ("pagina_ant", "pagina_prox"):
            n = len(self.PAGINAS_AJUDA)
            self.ajuda = (int(self.ajuda) - 1 + (1 if a == "pagina_prox" else -1)) % n + 1
        elif a == "fechar":
            self.ajuda = 0

    def _faz_teclado(self, ctx, a):
        if a in ("salvar", "cancelar"):
            self.fecha_teclado(a == "salvar")
            return False
        if a == "apagar_letra":
            self._teclado_apaga(self.teclado)

    def _faz_notas(self, ctx, a):
        g = self.galeria
        m = g["notas_menu"]
        if a in ("sel_cima", "sel_baixo"):
            m["sel"] = (m["sel"] + (1 if a == "sel_baixo" else -1)) % len(m["lista"])
        elif a == "tocar_nota":
            self.toca_nota()
        elif a in ("volume+", "volume-"):
            self._volume_p2(3 if a == "volume+" else -3)
        elif a == "apagar_nota":                   # como apagar foto: DEL duas vezes
            k, nota = m["lista"][m["sel"]]
            midia = g["lista"][g["i"]]
            pend = g.get("confirma_nota")
            if not pend or pend[:2] != (midia, k) or time.monotonic() > pend[2]:
                g["confirma_nota"] = (midia, k, time.monotonic() + CONFIRMA_S)
                p = nota.get("pino")
                sai_pino = p and not any(n.get("pino") == p for j, n in m["lista"] if j != k)
                self.aviso(f"Aperte DEL de novo para apagar a nota {k}" + (f" e o pino {p}" if sai_pino else ""),
                           COR_ALERTA, CONFIRMA_S)
            else:
                g.pop("confirma_nota", None)
                self.avisos = [x for x in self.avisos if not x[0].startswith("Aperte DEL de novo para apagar a nota")]
                self._apaga_nota(midia, k)
        elif a == "editar_nota":
            self._para_audio()
            k, nota = m["lista"][m["sel"]]
            return self.abre_teclado("nota", midia=g["lista"][g["i"]], k=k, texto=nota.get("texto", ""))
        elif a == "regravar_nota":
            self._para_audio()
            k, _ = m["lista"][m["sel"]]
            g["regravar"] = {"midia": g["lista"][g["i"]], "k": k, "expira": time.monotonic() + 30}
            self.aviso(f"Segure o MIC e fale o texto novo da nota {k}", COR_ACENTO, 8)
        elif a == "fechar":
            self._para_audio()
            g["notas_menu"] = g["regravar"] = None

    def _apaga_nota(self, midia, k):
        pino = placas.apaga_nota(midia, k)
        log(f"nota {k} apagada em {midia}" + (f", pino {pino} junto" if pino else ""))
        self.aviso(f"Nota {k} apagada" + (f" · pino {pino} também" if pino else ""), COR_ALERTA, 3)
        self._atualiza_menu_notas(midia)

    def _regrava_nota(self, texto):
        """Fala depois do 'regravar': pergunta antes de trocar o texto (e o áudio) da nota."""
        g = self.galeria
        r, g["regravar"] = g["regravar"], None
        self.avisos = [a for a in self.avisos if not a[0].startswith("Segure o MIC")]
        if time.monotonic() > r["expira"]:
            return self.aviso("Regravação expirou · aperte de novo", COR_CINZA)
        if self._normaliza(texto) in ("cancela", "cancelar", "deixa", "sai", "sair"):
            return self.aviso("Regravação cancelada", COR_CINZA)
        wav = getattr(self, "_wav_da_fala", None)

        def troca():
            placas.edita_nota(r["midia"], r["k"], texto, wav)
            log(f"nota {r['k']} regravada em {r['midia']}: {texto!r}")
            self.aviso(f"Nota {r['k']} regravada", COR_ACENTO, 3)
            self._atualiza_menu_notas(r["midia"])
        self.aviso(f"Novo texto: {texto[:60]}" + ("…" if len(texto) > 60 else ""), COR_TEXTO, 15)
        self.confirma(f"Trocar a nota {r['k']} pelo texto acima?", troca, 15)

    def _atualiza_menu_notas(self, midia):
        """Depois de mudar as notas: refaz a lista do menu, se ele estiver aberto nesse item."""
        g = self.galeria
        if g is not None and g.get("notas_menu") is not None and g["lista"][g["i"]] == midia:
            lista = list(enumerate(placas.anotacoes(midia)["notas"], 1))
            if lista:
                g["notas_menu"].update(lista=lista, sel=min(g["notas_menu"]["sel"], len(lista) - 1))
            else:
                g["notas_menu"] = None
        self.desenha()

    def _faz_marcacao(self, ctx, a):
        g = self.galeria
        midia = g["lista"][g["i"]]
        passo = 0.03 / ZOOMS[self.zoom_i]
        movimentos = {"mira_esq": (-passo, 0), "mira_dir": (passo, 0), "mira_cima": (0, -passo),
                      "mira_baixo": (0, passo)}
        if a in movimentos:
            dx, dy = movimentos[a]
            c = g.get("cursor", [0.5, 0.5])
            g["cursor"] = [min(1, max(0, c[0] + dx)), min(1, max(0, c[1] + dy))]
        elif a == "pino":
            n = placas.adiciona_pino(midia, *g["cursor"])
            g["ultimo_pino"] = n
            self.aviso(f"Pino {n} marcado · diga “anota …” para descrever", COR_ACENTO, 4)
        elif a == "desfaz_pino":
            n = placas.remove_ultimo_pino(midia)
            self.aviso(f"Pino {n} removido" if n else "Sem pinos para remover", COR_CINZA)
        elif a == "fim_marcacao":
            g["marcando"] = False

    def _faz_galeria(self, ctx, a):
        g = self.galeria
        if ctx == "galeria_placas":
            n = len(g["placas"])
            if a in ("sel_cima", "sel_baixo") and n:
                g["sel"] = (g["sel"] + (1 if a == "sel_baixo" else -1)) % n
            elif a in ("pagina_ant", "pagina_prox") and n:
                g["sel"] = max(0, min(n - 1, g["sel"] + (6 if a == "pagina_prox" else -6)))
            elif a == "abrir" and n:
                self._galeria_abre_placa(g["placas"][g["sel"]]["nome"])
            elif a == "subir":
                self._sai_galeria()
            elif a == "nomear_placa":
                self.abre_teclado()
                return False
            elif a == "apagar" and n:
                alvo = g["placas"][g["sel"]]["nome"]
                self.confirma(f"Apagar a placa {alvo} e tudo dela?", lambda: self.apaga_placa(alvo))
            return None
        if ctx == "galeria_grade":
            n, (cols, rows) = len(g["lista"]), self._grade_geom()[:2]
            passos = {"cursor_esq": -1, "cursor_dir": 1, "cursor_cima": -cols, "cursor_baixo": cols,
                      "pagina_ant": -cols * rows, "pagina_prox": cols * rows}
            if a in passos and n:
                novo = g["i"] + passos[a]
                if a == "cursor_cima" and novo < 0:
                    novo = g["i"]
                g["i"] = max(0, min(n - 1, novo))
            elif a == "abrir" and n:
                self._galeria_abre_item()
            elif a == "subir":
                self._galeria_nivel_placas()
            elif a == "apagar" and n:
                self.galeria_apaga()
            elif a == "nomear_placa":
                self.abre_teclado()
                return False
            return None
        # galeria_item: uma foto ou vídeo aberto
        midia = g["lista"][g["i"]]
        if a in ("anterior", "proximo"):
            self._galeria_vai(1 if a == "proximo" else -1)
        elif a == "tocar":
            self.galeria_toca()
        elif a == "subir":
            self._galeria_nivel_itens()
        elif a == "marcar":
            if midia.endswith(".mp4"):
                self.aviso("Marcação é só em fotos", COR_CINZA)
            else:
                g.update(marcando=True, cursor=[0.5, 0.5], ocultar=0)
                self.aviso("Marcação: " + self._dica("marcacao"), COR_ACENTO, 5)
        elif a == "anotacoes":                     # ciclo: dicas e info -> pinos e notas -> tudo de volta
            g["ocultar"] = (g.get("ocultar", 0) + 1) % 3
            self._aviso_ocultar(g["ocultar"], "galeria_item", "anotacoes")
        elif a == "girar_foto":
            self.gira_foto_galeria()
        elif a == "aumentar_resolucao":
            self._pede_aumento(midia)
        elif a == "analisar_ia":
            self._pede_analise(midia)
        elif a == "nova_nota":
            return self.abre_teclado("nota_nova", midia=midia)
        elif a == "apagar_rajada":
            self._apaga_rajada(midia)
        elif a == "ouvir_notas":
            self.abre_menu_notas()
        elif a == "apagar":
            self.galeria_apaga()
        elif ("galeria_item", a) in mapa_botoes.ACOES:   # zoom e mover a foto: o mesmo do ao vivo
            self.executa(a)
            return False

    def _volume_p2(self, passo):
        v = max(0, min(31, int(self.conf.get("volume_p2", 26)) + passo))
        self.conf["volume_p2"] = v
        self.salva_conf()
        subprocess.run(["amixer", "-q", "-c", "0", "cset", "name=LINEOUT volume", str(v)], capture_output=True)
        self.aviso(f"Volume {v * 100 // 31}%", COR_CINZA, 2)

    # ---------- dicas na base da tela, tiradas do mapa (mudou na planilha, muda aqui)
    _SETAS = {"cima": "▲", "baixo": "▼", "esquerda": "◀", "direita": "▶"}
    _PREFERIDAS = ("cima", "baixo", "esquerda", "direita", "ok", "voltar", "vermelho", "verde", "amarelo", "azul",
                   "del", "menu", "home", "tvzinha", "vol+", "vol-")

    def _teclas_de(self, ctx, a):
        teclas = mapa_botoes.teclas_de(self.mapa, ctx, a)
        boas = [t for t in teclas if t in self._PREFERIDAS]
        return boas or teclas

    def _dica(self, chave):
        ctx = "galeria_item" if chave == "galeria_video" else chave
        partes = []
        for item in mapa_botoes.DICAS.get(chave, []):
            if isinstance(item, tuple):
                acoes, rot = item
                teclas = []
                for a in acoes:
                    teclas += [t for t in self._teclas_de(ctx, a)[:1] if t not in teclas]
                if not teclas:
                    continue
                if set(teclas) == set(self._SETAS):
                    nome = "setas"
                else:
                    nome = " ".join(self._SETAS.get(t, mapa_botoes.NOME_TELA.get(t, t)) for t in teclas)
            else:
                rot = mapa_botoes.rotulo(ctx, item)
                if item == "tocar" and self.reproducao:
                    rot = "para"
                teclas = self._teclas_de(ctx, item)[:1]
                if not teclas:
                    continue
                nome = self._SETAS.get(teclas[0], mapa_botoes.NOME_TELA.get(teclas[0], teclas[0]))
            partes.append(f"{nome} {rot}")
        return "  ·  ".join(partes)

    # ---------- aprendizado do controle
    def inicia_aprendizado(self):
        self.ajuda = False
        self.aprendendo = {"i": 0, "novos": {}, "msg": ""}
        self.desenha()

    def _aprende(self, codigo):
        a = self.aprendendo
        nome = APRENDER[a["i"]]
        if codigo == self.controle.get("voltar"):
            a["msg"], a["cor"] = f"{nome}: pulado", (170, 178, 186, 255)
        else:
            conhecido = {c: n for n, c in {**self.controle, **a["novos"]}.items() if n != nome}
            if codigo in conhecido:
                a["msg"], a["cor"] = f"0x{codigo:02x} já é \"{conhecido[codigo]}\". Aperte {nome} de novo.", COR_ALERTA
                self.desenha()
                return
            a["novos"][nome] = codigo
            a["msg"], a["cor"] = f"{nome} = 0x{codigo:02x}  ✓", COR_ACENTO
        a["i"] += 1
        if a["i"] >= len(APRENDER):
            self.controle.update(a["novos"])
            salvar = {n: c for n, c in self.controle.items() if CONTROLE_PADRAO.get(n) != c}
            self._salva(CONTROLE, salvar)
            log(f"controle aprendido: {a['novos']}")
            self.aprendendo = None
            self.aviso(f"Controle salvo: {len(a['novos'])} botões novos", COR_ACENTO, 4)
            return
        self.desenha()

    # ---------- ações
    def executa(self, acao, arg=None):
        with self.trava:
            if acao == "foto":
                if self._tem_placa():
                    self.foto()
            elif acao in ("zoom+", "zoom-"):
                novo = max(0, min(len(ZOOMS) - 1, self.zoom_i + (1 if acao == "zoom+" else -1)))
                if novo != self.zoom_i:
                    self.zoom_i = novo
                    self.configura_video()
                self.painel(f"-{int(ZOOMS[self.zoom_i] * 10):02d}-")
                self.desenha()
            elif acao in ("zoom_min", "zoom_max"):
                self.zoom_i = 0 if acao == "zoom_min" else len(ZOOMS) - 1
                self.configura_video()
                self.painel(f"-{int(ZOOMS[self.zoom_i] * 10):02d}-")
                self.desenha()
            elif acao == "zoom" and arg:
                z = float(arg)
                self.zoom_i = min(range(len(ZOOMS)), key=lambda k: abs(ZOOMS[k] - z))
                self.configura_video()
                self.desenha()
            elif acao.startswith("mover_") or acao == "centralizar":
                if ZOOMS[self.zoom_i] > 1:
                    passo = 0.15 / ZOOMS[self.zoom_i]
                    dx = {"mover_esq": -passo, "mover_dir": passo}.get(acao, 0)
                    dy = {"mover_cima": -passo, "mover_baixo": passo}.get(acao, 0)
                    self.centro = [0.5, 0.5] if acao == "centralizar" else [self.centro[0] + dx, self.centro[1] + dy]
                    self.configura_video()
            elif acao == "reset":
                self.zoom_i, self.centro, self.congelado, self.ajuda = 0, [0.5, 0.5], False, False
                self.comparar = 0
                self._sai_galeria()
                self.configura_video()
                self.desenha()
            elif acao == "comparar":
                self.alterna_comparar()
            elif acao == "galeria":
                self.abre_galeria()
            elif acao in ("gal_ant", "gal_prox") and self.galeria is not None:
                ctx = self._contexto()
                par = {"galeria_item": ("proximo", "anterior"), "galeria_grade": ("cursor_dir", "cursor_esq"),
                       "galeria_placas": ("sel_baixo", "sel_cima")}.get(ctx)
                if par:
                    self.faz(ctx, par[0 if acao == "gal_prox" else 1])
            elif acao == "gal_play" and self.galeria is not None:
                if self.galeria["nivel"] == "item":
                    self.galeria_toca()
            elif acao == "gal_apagar" and self.galeria is not None:
                self.galeria_apaga()
            elif acao == "gal_sair":
                self._sai_galeria()
                self.desenha()
            elif acao == "gravar":
                if self.gravacao is not None or self._tem_placa():
                    self.alterna_gravacao()
            elif acao == "tela_limpa":                # ciclo: info oculta -> tela limpa -> tudo
                self.ocultar = (self.ocultar + 1) % 3
                self._aviso_ocultar(self.ocultar, "ao_vivo", "tela_limpa")
                self.desenha()
            elif acao == "congelar":
                self.congelado = not self.congelado
                self.desenha()
            elif acao == "girar":
                self.gira(int(float(arg)) if arg else None)
            elif acao == "reticula":
                self.conf["reticula"] = not self.conf.get("reticula")
                self.salva_conf()
                self.desenha()
            elif acao in ("brilho+", "brilho-"):
                b = max(0, min(100, self.conf.get("brilho", 50) + (5 if acao == "brilho+" else -5)))
                self.conf["brilho"] = b
                self.salva_conf()
                self.aplica_brilho()
                self.aviso(f"Brilho {b}")
                self.painel(f"b-{b:02d}" if b < 100 else "b100")
            elif acao == "brilho" and arg:           # valor absoluto 0..100 (PC / MCP), como na voz
                b = max(0, min(100, int(float(arg))))
                self.conf["brilho"] = b
                self.salva_conf()
                self.aplica_brilho()
                self.aviso(f"Brilho {b}")
                self.painel(f"b-{b:02d}" if b < 100 else "b100")
            elif acao == "tela" and not arg:          # POWER: imagem, display da frente e LED juntos
                self.tela_ligada = not self.tela_ligada
                self.configura_video()
                self.configura_overlay()
                self._frente(self.tela_ligada)
                log(f"tela {'ligada' if self.tela_ligada else 'desligada'} (com o display da frente e o LED)")
            elif acao == "ajuda":
                self.abre_ajuda()
            elif acao == "apagar_ultima":
                if self.comparar:
                    self.aviso("Saia da comparação para apagar", COR_ALERTA)
                else:
                    self.apaga_ultima()
            elif acao == "placa" and arg:
                self.usa_placa(arg)
            elif acao == "nova_placa":
                self.nova_placa()
            elif acao == "nomear_placa":
                self.abre_teclado()
            elif acao == "renomear_placa":
                self.abre_teclado("renomear")
            elif acao == "apagar_placa" and self.conf.get("placa"):
                p = self.conf["placa"]
                self.confirma(f"Apagar a placa {p} e tudo dela?", lambda: self.apaga_placa(p))
            elif acao == "texto" and arg:
                self.aviso(arg[:80], COR_TEXTO, 8)
            elif acao == "monitor" and arg:          # orientação e formato de vídeo (com confirmação)
                self.comando_tela(arg)
            elif acao == "captura_tela":             # print: vídeo + interface, como a pessoa vê
                self.captura_tela()
            elif acao == "captura":                  # quadro para o PC, fora da galeria
                self.captura(arg or "tela")
            elif acao == "rajada":                   # quadros crus seguidos para a super-resolução no PC
                self.inicia_rajada(arg)
            elif acao in ("ordem_pega", "ordem_pronta", "ordem_erro") and arg:   # Oficina (PC): ferramentas de IA
                self.ordem_externa(acao, arg)
            elif acao in ("aumentar_resolucao", "analisar_ia"):  # MENU > Ferramentas de IA, no ao vivo
                self.foto_com_ia(acao)
            elif acao == "oficina_viva":
                self.sinal_oficina(arg or "")
            elif acao == "foto_processada" and arg:  # PC: troca a última foto pela versão processada
                self.troca_foto_processada(arg.strip())
            elif acao == "anotar" and arg:           # PC: pino e/ou nota de texto num item da galeria
                self.anota_externo(arg)
            elif acao in ("nota_editar", "nota_apagar") and arg:   # PC: corrige ou apaga uma nota
                self.nota_externa(acao, arg)
            elif acao == "regiao" and arg:           # PC: mostra um retângulo na tela por alguns segundos
                self.mostra_regiao(arg)
            elif acao == "foco":                     # MENU alterna; PC: "ligar [x0 y0 x1 y1]" ou "desligar"
                self.alterna_foco(arg)
            elif acao == "botao" and arg:            # botão vindo do serviço Bluetooth (btrc)
                self.botao(arg.strip(), "BT")
            elif acao == "controle" and arg:         # estado do controle Bluetooth: conectado/desconectado
                # Com o Bluetooth ativo o IR é ignorado, para um toque não valer duas vezes
                self.bt_conectado = arg.split()[0] == "conectado"
                if self.bt_conectado:
                    # O toque que acorda o controle chega pelo IR; o mesmo toque pode chegar de novo pelo
                    # Bluetooth logo após conectar. Ignora o Bluetooth por um instante.
                    self._bt_carencia_ate = time.monotonic() + 1.5
                elif self.ajuda:
                    self.ajuda = 0                            # a ajuda acompanha o microfone
                self.aviso(f"Controle Bluetooth {arg}", COR_ACENTO if self.bt_conectado else COR_CINZA, 3)
            elif acao == "ouvindo":                  # MIC apertado: avisa para falar
                if arg == "fim":
                    self.avisos = [a for a in self.avisos if not a[0].startswith("● Fale agora")]
                    self.desenha()
                else:
                    self.aviso("● Fale agora…", (240, 80, 70, 255), 12)
            elif acao == "voz" and arg:              # áudio do microfone pronto: transcreve em segundo plano
                self.avisos = [a for a in self.avisos if not a[0].startswith("● Fale agora")]
                partes = arg.split()
                dur = float(partes[1]) if len(partes) > 1 else 10.0
                threading.Thread(target=self.transcreve, args=(partes[0], dur), daemon=True).start()
            elif acao == "ouvi" and arg:             # texto já transcrito (também serve para testar pelo ADB)
                self._wav_da_fala = None             # sem áudio: a nota não leva o WAV de outra fala
                self.interpreta_voz(arg)
            elif acao == "aprender":
                self.inicia_aprendizado()
            elif acao == "hora" and arg:
                # arg = segundos desde 1970 (UTC). O relógio do sistema fica em UTC e o fuso entra pelo TZ.
                certa = int(float(arg))
                estava_errado, desloc = not hora_valida(), certa - time.time()
                utc = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(certa))
                subprocess.run(["date", "-u", "-s", utc], capture_output=True)
                subprocess.run(["hwclock", "-u", "-w"], capture_output=True)   # vale até faltar energia
                if estava_errado:                    # placas criadas antes da hora chegar
                    for n in placas.corrige_datas(desloc):
                        log(f"placa {n}: data de criação corrigida")
                self.aviso(f"Relógio acertado: {time.strftime('%d/%m/%Y %H:%M')}", COR_ACENTO)
            self.grava_estado()

    def aplica_brilho(self):
        """Brilho em software, por tabela (LUT) no plano Y.

        O realce do display engine não serve: no modo 0 ("padrão") ele ignora o brilho, e no modo 1
        ("vivid") também satura e aumenta o contraste. Por isso o realce do hardware fica desligado
        (modo 0, brilho 50) e o ajuste é feito aqui: brilho 50 = sem alteração, ±5 = ±12 níveis de Y.
        """
        b = self.conf.get("brilho", 50)
        desloc = (b - 50) * 12 // 5
        self.lut_brilho = None if desloc == 0 else [max(0, min(255, v + desloc)) for v in range(256)]
        try:
            for f, v in (("enhance_mode", "0"), ("enhance_bright", "50")):
                with open(f"{ENH}/{f}", "w") as fh:
                    fh.write(v)
        except OSError as e:
            log(f"realce do hardware: {e}")

    # ---------- voz (microfone do controle Bluetooth -> whisper.cpp -> comandos)
    def _vozd(self, modelo=MODELO_VOZ):
        """Processo vozd (whisper.cpp como biblioteca) com o modelo carregado; um por modelo."""
        procs = self.__dict__.setdefault("_vozd_procs", {})
        p = procs.get(modelo)
        if p is not None and p.poll() is None:
            return p
        p = subprocess.Popen([VOZD, modelo], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=open("/var/log/vozd.log", "a"), text=True, bufsize=1)
        if p.stdout.readline().strip() != "pronto":
            p.kill()
            raise RuntimeError("vozd não subiu")
        procs[modelo] = p
        return p

    def _transcreve_com(self, modelo, wav, max_tok):
        p = self._vozd(modelo)
        p.stdin.write(f"{wav} {max_tok} 0\n")
        return self._sem_repeticao(" ".join(p.stdout.readline().split()).strip())

    def _aquece_voz(self):
        """Carrega o modelo de voz já na partida, para a primeira fala não esperar o carregamento."""
        if os.path.exists(VOZD) and os.path.exists(MODELO_VOZ):
            with self.trava_voz:
                try:
                    self._vozd()
                    log("voz: modelo carregado")
                except Exception as e:  # noqa: BLE001
                    log(f"voz: não consegui carregar o modelo: {e!r}")
                if os.path.exists(MODELO_PRECISO):
                    try:
                        self._vozd(MODELO_PRECISO)
                        log("voz: modelo preciso carregado")
                    except Exception as e:  # noqa: BLE001
                        log(f"voz: não consegui carregar o modelo preciso: {e!r}")
                try:
                    self._entendimento()
                    log("voz: entendimento carregado (hassil + rede neural)")
                except Exception as e:  # noqa: BLE001
                    log(f"voz: não consegui carregar o entendimento: {e!r}")

    @staticmethod
    def _sem_repeticao(texto):
        """Tira a repetição que o whisper gera no silêncio ("Zoom! Zoom! Zoom!" -> "Zoom!")."""
        palavras = texto.split()
        chave = lambda w: re.sub(r"\W", "", w.lower())
        for n in (4, 3, 2, 1):                                 # sequências repetidas de n palavras
            i, saida = 0, []
            while i < len(palavras):
                bloco = [chave(w) for w in palavras[i:i + n]]
                saida.extend(palavras[i:i + n])
                j = i + n
                while j + n <= len(palavras) and [chave(w) for w in palavras[j:j + n]] == bloco:
                    j += n
                i = j
            palavras = saida
        return " ".join(palavras)

    def transcreve(self, wav, dur=10.0):
        """Transcreve uma fala com o whisper.cpp (offline, na própria box) e interpreta."""
        if not (os.path.exists(VOZD) and os.path.exists(MODELO_VOZ)):
            self.aviso("Transcrição de voz ainda não instalada", COR_ALERTA)
            return
        if not self.trava_voz.acquire(blocking=False):
            self.aviso("Ainda transcrevendo a fala anterior…", COR_CINZA)
            return
        try:
            self.aviso("Ouvindo…", COR_CINZA, 60)
            t0 = time.monotonic()
            # Teto de palavras proporcional à fala: menos espaço para o modelo repetir no silêncio
            texto = self._transcreve_com(MODELO_VOZ, wav, min(48, int(dur * 4) + 8))
            log(f"voz: {time.monotonic() - t0:.1f} s para transcrever: {texto!r}")
            # Texto livre (nota, nome de placa, ditado no teclado): refaz com o modelo preciso
            precisa = self.teclado is not None or bool(self.galeria and self.galeria.get("regravar"))
            if not precisa and texto and os.path.exists(MODELO_PRECISO):
                try:
                    precisa = self._entendimento().entende(texto)["intencao"] in TEXTO_LIVRE
                except Exception:  # noqa: BLE001
                    pass
            if precisa and os.path.exists(MODELO_PRECISO):
                self.avisos = [a for a in self.avisos if a[0] != "Ouvindo…"]
                self.aviso("Transcrevendo com precisão…", COR_CINZA, 60)
                t1 = time.monotonic()
                melhor = self._transcreve_com(MODELO_PRECISO, wav, min(64, int(dur * 6) + 10))
                log(f"voz: modelo preciso em {time.monotonic() - t1:.1f} s: {melhor!r}")
                texto = melhor or texto
                self.avisos = [a for a in self.avisos if a[0] != "Transcrevendo com precisão…"]
            self.avisos = [a for a in self.avisos if a[0] != "Ouvindo…"]
            try:
                with open("/run/voz/transcricoes.txt", "a") as f:
                    f.write(f"{time.strftime('%F %T')}\t{texto}\n")
            except OSError:
                pass
            if texto:
                self._wav_da_fala = wav
                self.interpreta_voz(texto)
            else:
                self.aviso("Não entendi a fala", COR_ALERTA)
        except Exception as e:  # noqa: BLE001
            log(f"voz: falha na transcrição: {e!r}")
            self.aviso("Falha na transcrição de voz", COR_ALERTA)
            for p in self.__dict__.pop("_vozd_procs", {}).values():
                p.kill()
        finally:
            self.trava_voz.release()

    @staticmethod
    def _normaliza(texto):
        t = unicodedata.normalize("NFKD", texto.lower())
        t = "".join(c for c in t if not unicodedata.combining(c))
        return " ".join(re.sub(r"[^a-z0-9 ]", " ", t).split())

    # Intenção (nlu.py) -> ação da estação. As que precisam de algo mais ficam em _intencao_especial.
    ACOES_VOZ = {"foto": "foto", "zoom_mais": "zoom+", "zoom_menos": "zoom-", "mover_esq": "mover_esq",
                 "mover_dir": "mover_dir", "mover_cima": "mover_cima", "mover_baixo": "mover_baixo",
                 "centralizar": "centralizar", "congelar": "congelar", "reticula": "reticula",
                 "brilho_mais": "brilho+", "brilho_menos": "brilho-", "comparar": "comparar",
                 "tela_limpa": "tela_limpa", "tela": "tela", "ajuda": "ajuda", "voltar": "reset",
                 "zoom_max": "zoom_max", "zoom_min": "zoom_min"}

    def _entendimento(self):
        e = getattr(self, "_nlu", None)
        if e is None:
            import nlu                                       # hassil + rede neural
            e = self._nlu = nlu.Entendimento()
        return e

    def interpreta_voz(self, texto):
        """Fala -> intenção (modelos de frase do hassil + rede neural) -> ação, com diálogo:
        confirma o que apaga, pede o que falta e respeita o contexto (galeria, ditado)."""
        if self.teclado is not None:                                 # ditando o nome da placa
            t = self._normaliza(texto)
            if t in ("salva", "salvar", "pronto", "confirma", "confirmar", "ok", "isso"):
                return self.fecha_teclado(True)
            if t in ("cancela", "cancelar", "sai", "sair", "deixa"):
                return self.fecha_teclado(False)
            self.teclado["txt"] = "".join(c for c in texto.strip(" .,!?").replace(" ", "-")
                                          if c.isalnum() or c in "-_.")[:NOME_MAX]
            self.teclado["alvo"] = len(self.teclado["txt"])
            self.desenha()
            self.aviso("VERDE salva o nome ditado", COR_ACENTO, 4)
            return
        if self.galeria is not None and self.galeria.get("regravar"):   # ditando o texto novo de uma nota
            return self._regrava_nota(texto.strip())
        try:
            r = self._entendimento().entende(texto)
        except Exception as e:  # noqa: BLE001
            log(f"voz: falha no entendimento: {e!r}")
            self.aviso(f"Ouvi: “{texto[:60]}”", COR_TEXTO, 4)
            return
        intencao, campos = r["intencao"], r["campos"]
        log(f"voz: {texto!r} -> {intencao} ({r['fonte']}, {r['confianca']}) {campos}")
        self.aviso(f"Ouvi: “{texto[:50]}”", COR_TEXTO, 4)

        pend = getattr(self, "pendente", None)                    # confirmação esperando resposta
        if pend is not None:
            self.pendente = None
            if intencao == "sim" and time.monotonic() < pend["expira"]:
                return pend["acao"]()
            return self.aviso("Cancelado", COR_CINZA)
        if intencao in ("sim", "nao"):
            return                                                # nada pendente: ignora
        if intencao == "pergunta":
            return log(f"voz sem comando: {texto!r}")             # fica para a integração com o Claude
        if self._voz_no_contexto(intencao):
            return
        if intencao in self.ACOES_VOZ:
            return self.executa(self.ACOES_VOZ[intencao])
        return self._intencao_especial(intencao, campos)

    def _voz_no_contexto(self, intencao):
        """A mesma palavra muda de efeito conforme a tela aberta (ajuda, galeria, marcação),
        do mesmo jeito que os botões. Devolve True se tratou."""
        ctx = self._contexto()
        por_tela = {
            "ajuda": {"pagina_proxima": "pagina_prox", "proxima": "pagina_prox", "pagina_anterior": "pagina_ant",
                      "anterior": "pagina_ant", "fechar_ajuda": "fechar", "sair": "fechar", "voltar": "fechar",
                      "pronto": "fechar", "ajuda": "fechar"},
            "opcoes": {"proxima": "sel_baixo", "anterior": "sel_cima", "abrir": "executar", "voltar": "fechar",
                       "sair": "fechar", "pronto": "fechar"},
            "galeria_placas": {"proxima": "sel_baixo", "anterior": "sel_cima", "abrir": "abrir", "voltar": "subir",
                               "sair": "subir"},
            "galeria_grade": {"proxima": "cursor_dir", "anterior": "cursor_esq", "abrir": "abrir", "voltar": "subir"},
            "marcacao": {"pronto": "fim_marcacao", "voltar": "fim_marcacao", "desfazer_pino": "desfaz_pino"},
            "notas": {"proxima": "sel_baixo", "anterior": "sel_cima", "ouvir_notas": "tocar_nota",
                      "abrir": "tocar_nota", "voltar": "fechar", "sair": "fechar", "pronto": "fechar"},
            "galeria_item": {"proxima": "proximo", "anterior": "anterior", "voltar": "subir",
                             "mostrar_anotacoes": "anotacoes", "tela_limpa": "anotacoes", "abrir": "tocar",
                             "girar": "girar_foto",
                             "ouvir_notas": "ouvir_notas", "desfazer_pino": ("marcacao", "desfaz_pino")},
        }
        alvo = por_tela.get(ctx, {}).get(intencao)
        if alvo:
            c, a = alvo if isinstance(alvo, tuple) else (ctx, alvo)
            self.faz(c, a)
            return True
        if intencao in ("abrir", "pronto", "desfazer_pino", "mostrar_anotacoes", "pagina_proxima", "pagina_anterior",
                        "fechar_ajuda", "ouvir_notas"):
            self.aviso("Esse comando funciona dentro da galeria ou da ajuda", COR_CINZA)
            return True
        return False

    def abre_placa_por_nome(self, nome):
        """'abre a placa X': troca para uma placa que JÁ existe (nunca cria). Nome parecido -> pergunta."""
        import difflib
        nomes = [p["nome"] for p in placas.lista()]
        chave = {self._normaliza(n).replace(" ", ""): n for n in nomes}
        alvo = self._normaliza(nome).replace(" ", "")
        if alvo in chave:
            return self.usa_placa(chave[alvo])
        parecido = difflib.get_close_matches(alvo, list(chave), n=1, cutoff=0.6)
        if parecido:
            n = chave[parecido[0]]
            return self.confirma(f"Não achei “{nome}”. Abrir a placa {n}?", lambda: self.usa_placa(n))
        self.aviso(f"Não achei a placa “{nome}”. Para criar: “nova placa {nome}”", COR_ALERTA, 5)

    def confirma(self, pergunta, acao, seg=12):
        """Pede confirmação (voz: "sim"/"não"; controle: OK/VOLTAR) antes de algo que apaga."""
        self.pendente = {"acao": acao, "expira": time.monotonic() + seg}
        self.aviso(f"{pergunta}  ·  diga SIM ou aperte OK", COR_ALERTA, seg)

    def _intencao_especial(self, intencao, campos):
        if intencao == "zoom_valor":
            return self.executa("zoom", str(campos.get("n", 1)))
        if intencao == "gravar":
            return None if self.gravacao is not None else self.executa("gravar")
        if intencao == "parar":
            if self.gravacao is not None:
                return self.executa("gravar")
            if self.reproducao is not None:
                return self.executa("gal_play")
            return self.aviso("Nada para parar", COR_CINZA)
        if intencao == "galeria":
            return self.executa("galeria") if self.galeria is None else None
        if intencao in ("proxima", "anterior", "sair", "tocar"):
            if self.galeria is None:
                return self.aviso("Isso funciona dentro da galeria", COR_CINZA)
            return self.executa({"proxima": "gal_prox", "anterior": "gal_ant", "sair": "gal_sair",
                                 "tocar": "gal_play"}[intencao])
        if intencao == "apagar_foto":
            if self.galeria is not None:
                g = self.galeria
                nome = os.path.basename(g["lista"][g["i"]])[:4]
                return self.confirma(f"Apagar {nome}?", lambda: self._apaga_na_galeria_confirmado())
            if not self.ultima_foto:
                return self.aviso("Nenhuma foto recente para apagar", COR_CINZA)
            return self.confirma(f"Apagar {os.path.basename(self.ultima_foto)[:4]}?", lambda: self.executa("apagar_ultima"))
        if intencao == "nova_placa":
            nome = campos.get("nome", "")
            return self.usa_placa(nome) if nome else self.abre_teclado()
        if intencao == "renomear_placa":
            nome = campos.get("nome", "")
            return self.renomeia_placa(nome) if nome else self.abre_teclado("renomear")
        if intencao == "apagar_placa":
            if not self.conf.get("placa"):
                return self.aviso("Nenhuma placa aberta", COR_CINZA)
            p = self.conf["placa"]
            return self.confirma(f"Apagar a placa {p} e tudo dela?", lambda: self.apaga_placa(p))
        if intencao == "nota":
            return self.anota(campos.get("nota", ""))
        if intencao == "girar":
            return self.gira(campos.get("graus"))
        if intencao == "brilho_valor":
            if "pct" not in campos:
                return self.aviso("Diga o brilho de 0 a 100, ex.: “brilho cinquenta”", COR_CINZA)
            b = int(campos["pct"]) // 5 * 5
            self.conf["brilho"] = max(0, min(100, b))
            self.salva_conf()
            self.aplica_brilho()
            return self.aviso(f"Brilho {self.conf['brilho']}")
        if intencao == "abrir_placa":
            return self.abre_placa_por_nome(campos["nome"]) if campos.get("nome") else self.executa("galeria")
        if intencao == "listar_placas":
            if self.galeria is None:
                self.abre_galeria()
            self._galeria_nivel_placas()
            return self.desenha()
        if intencao == "nomear_placa":
            return self.abre_teclado()
        if intencao == "marcar":
            g = self.galeria
            if g is None or g["nivel"] != "item":
                return self.aviso("Abra uma foto na galeria para marcar", COR_CINZA)
            return self.faz("galeria_item", "marcar")
        log(f"voz: intenção sem ação: {intencao}")

    def _apaga_na_galeria_confirmado(self):
        g = self.galeria
        if g is None:
            return
        g["confirma"] = (g["lista"][g["i"]], time.monotonic() + CONFIRMA_S)   # já confirmado por voz
        self.galeria_apaga()

    # ---------- teclado na tela (nome da placa)
    def _proximo_numerado(self):
        nums = [int(m.group(1)) for n in (os.listdir(FOTOS) if os.path.isdir(FOTOS) else [])
                if (m := re.fullmatch(r"placa-(\d{3})", n))]
        return f"placa-{max(nums, default=0) + 1:03d}"

    def abre_teclado(self, modo="nome", midia=None, k=None, texto=""):
        """Teclado na tela. modo "nome": iniciar/trocar de placa; "renomear": muda o nome da atual;
        "nota": edita o texto da nota k do item; "nota_nova": nota nova de texto. As notas abrem por cima
        da foto, sem sair da galeria."""
        if modo in ("nota", "nota_nova"):
            self.opcoes, self.ajuda = None, 0
            self.teclado = {"txt": texto, "alvo": len(texto), "foco": "teclas", "lin": 1, "col": 0, "maius": False,
                            "padrao": "", "modo": modo, "layout": "nota", "midia": midia, "k": k,
                            "titulo": f"Editar a nota {k}" if modo == "nota" else "Nova nota de texto"}
            return self.desenha()
        if modo == "renomear" and not self.conf.get("placa"):
            self.aviso("Ainda não há placa para renomear", COR_CINZA)
            modo = "nome"
        self._sai_galeria()
        self.ajuda, self.comparar = False, 0
        txt = self.conf["placa"] if modo == "renomear" else ""
        self.teclado = {"txt": txt, "alvo": len(txt), "foco": "teclas", "lin": 1, "col": 0, "maius": False, "padrao": self._proximo_numerado(),
                        "modo": modo, "titulo": "Renomear a placa" if modo == "renomear" else "Nome da placa"}
        self.desenha()

    def tecla_teclado(self, botao):
        t = self.teclado
        lay = teclado.LAYOUT[t.get("layout", "nome")]
        linha = lay[t["lin"]]
        t.setdefault("alvo", len(t["txt"]))
        if t.get("foco") == "campo":                       # escolhendo a letra no próprio nome
            if botao in ("esquerda", "direita"):
                t["alvo"] = max(0, min(len(t["txt"]), t["alvo"] + (1 if botao == "direita" else -1)))
            elif botao in ("baixo", "ok"):
                t["foco"] = "teclas"
            return self.desenha()
        if botao == "cima" and t["lin"] == 0:              # do topo do teclado sobe para o nome
            t["foco"] = "campo"
        elif botao in ("cima", "baixo"):
            # Mantém a posição horizontal aproximada ao trocar de linha (as linhas têm larguras diferentes)
            frac = (t["col"] + 0.5) / len(linha)
            t["lin"] = (t["lin"] + (1 if botao == "baixo" else -1)) % len(lay)
            t["col"] = min(int(frac * len(lay[t["lin"]])), len(lay[t["lin"]]) - 1)
        elif botao in ("esquerda", "direita"):
            t["col"] = (t["col"] + (1 if botao == "direita" else -1)) % len(linha)
        elif botao == "ok":
            k = linha[t["col"]]
            if k == "SALVAR":
                return self.fecha_teclado(True)
            if k == "SHIFT":
                t["maius"] = not t["maius"]
            elif k == "APAGA":
                self._teclado_apaga(t)
            else:
                espaco = teclado.ESPACO[t.get("layout", "nome")]
                self._teclado_digita(t, espaco if k == "ESPACO" else (k.upper() if t["maius"] else k))
        elif botao.isdigit() and len(botao) == 1:
            self._teclado_digita(t, botao)
        self.desenha()

    @staticmethod
    def _teclado_digita(t, ch):
        """Nome: a tecla troca a letra escolhida (no fim, acrescenta). Nota: insere no cursor (teclado.py)."""
        modo = t.get("layout", "nome")
        teclado.digita(t, ch, teclado.MAXIMO[modo], insere=modo == "nota")

    @staticmethod
    def _teclado_apaga(t):
        """Nome: apaga a letra escolhida (no fim, a última). Nota: apaga a letra antes do cursor."""
        teclado.apaga(t, antes=t.get("layout") == "nota")

    def fecha_teclado(self, salvar):
        t, self.teclado = self.teclado, None
        if not salvar:
            self.aviso("Cancelado", COR_CINZA)
        elif t.get("modo") in ("nota", "nota_nova"):
            self._salva_nota_teclado(t)
        elif t.get("modo") == "renomear":
            self.renomeia_placa(t["txt"])
        else:
            self.usa_placa(t["txt"] or t["padrao"])
        self.desenha()

    def _salva_nota_teclado(self, t):
        texto = " ".join(t["txt"].split())
        if not texto:
            self.aviso("Nota vazia: para apagar, use DEL no menu de notas", COR_CINZA, 4)
        else:
            try:
                if t["modo"] == "nota":
                    placas.edita_nota(t["midia"], t["k"], texto)
                    k = t["k"]
                else:
                    k = placas.adiciona_nota(t["midia"], texto)
                log(f"nota {k} pelo teclado: {t['midia']}: {texto}")
                self.aviso(f"Nota {k} salva", COR_ACENTO)
            except (OSError, ValueError) as e:
                log(f"nota pelo teclado: {e}")
                self.aviso("Não deu para salvar a nota", COR_ALERTA)
        g = self.galeria
        if g is not None and g.get("notas_menu") is not None and g.get("lista") and g["lista"][g["i"]] == t["midia"]:
            sel = g["notas_menu"]["sel"]
            self.abre_menu_notas()                      # relê as notas; a seleção fica onde estava
            if g.get("notas_menu"):
                g["notas_menu"]["sel"] = min(sel, len(g["notas_menu"]["lista"]) - 1)

    def _tem_placa(self):
        """Foto e vídeo só com placa: sem nome, pede o nome (a câmera espera)."""
        if self.conf.get("placa"):
            return True
        self.aviso("Dê um nome à placa antes de fotografar", COR_ALERTA, 4)
        if self.teclado is None:
            self.abre_teclado()
        return False

    def usa_placa(self, nome):
        """Passa a fotografar na placa com esse nome: cria a pasta, ou continua numa que já existe."""
        nome = placas.nome_valido(nome) or self._proximo_numerado()
        anterior = self.conf.get("placa")
        if anterior and anterior != nome and placas.existe(anterior) and not placas.midias(anterior) \
                and not os.path.exists(placas.LIXEIRA + "/" + anterior):
            shutil.rmtree(placas.pasta(anterior), ignore_errors=True)   # não deixa placa vazia para trás
        nova = placas.cria(nome)
        self.conf["placa"] = nome
        self.salva_conf()
        n = len(self._midias_placa())
        log(f"placa: {nome} ({'nova' if nova else f'existente, {n} itens'})")
        self.aviso(f"Placa: {nome}  ·  " + ("nova" if nova or not n else f"continuando ({n} itens)"), COR_ACENTO, 3)
        self.desenha()

    def renomeia_placa(self, novo):
        atual = self.conf.get("placa")
        if not atual:
            return self.aviso("Ainda não há placa para renomear", COR_CINZA)
        try:
            nome = placas.renomeia(atual, novo)
        except FileExistsError:
            return self.aviso(f"Já existe uma placa chamada {placas.nome_valido(novo)}", COR_ALERTA, 4)
        if not nome:
            return self.aviso("Nome inválido ou igual ao atual", COR_CINZA)
        self.conf["placa"] = nome
        self.salva_conf()
        if self.ultima_foto:
            self.ultima_foto = os.path.join(placas.pasta(nome), os.path.basename(self.ultima_foto))
        log(f"placa renomeada: {atual} -> {nome}")
        self.aviso(f"Placa renomeada: {nome}", COR_ACENTO, 3)
        self.desenha()

    def apaga_placa(self, nome):
        """Move a placa inteira (fotos, vídeos, anotações, notas) para a lixeira de 2 dias."""
        if self.gravacao is not None and nome == self.conf.get("placa"):
            return self.aviso("Pare a gravação antes de apagar a placa", COR_ALERTA)
        destino = placas.apaga(nome)
        log(f"placa {nome} movida para {destino}")
        if nome == self.conf.get("placa"):
            self.conf["placa"] = None
            self.salva_conf()
            self.ultima_foto = None
            self.aviso(f"Placa {nome} foi para a lixeira (2 dias)", COR_ALERTA, 5)
            self.abre_teclado()                       # volta a "iniciar placa"
        else:
            self.aviso(f"Placa {nome} foi para a lixeira (2 dias)", COR_ALERTA, 5)
            if self.galeria is not None:
                self._galeria_nivel_placas()
                self.desenha()

    def nova_placa(self):
        """Comando 'nova_placa' sem nome (ADB): placa-001, placa-002..."""
        self.usa_placa(self._proximo_numerado())

    # ---------- comparar, galeria e vídeo
    def _fotos_placa(self):
        return [m for m in self._midias_placa() if m.endswith(".png")]

    def _midias_placa(self, nome=None):
        """Fotos e vídeos da placa, em ordem de número (o vídeo sendo gravado fica de fora)."""
        nome = nome or self.conf.get("placa")
        if not nome:
            return []
        return placas.midias(nome, excluir=self.gravacao.destino if self.gravacao else None)

    def _sai_galeria(self):
        self._para_reproducao()
        self._para_audio()
        if self.galeria is not None and getattr(self, "_zoom_vivo", None):
            self.zoom_i, self.centro = self._zoom_vivo[0], list(self._zoom_vivo[1])
            self._zoom_vivo = None
            self.configura_video()
        self.galeria = None

    def _para_reproducao(self):
        p, self.reproducao = self.reproducao, None
        if p is not None:
            p.kill()

    def galeria_toca(self):
        """OK num vídeo da galeria: toca no buffer de vídeo, na velocidade real. OK de novo para."""
        g = self.galeria
        caminho = g["lista"][g["i"]]
        if not caminho.endswith(".mp4"):
            return
        if self.reproducao is not None:
            self._para_reproducao()
            self.desenha()
            return
        p = subprocess.Popen([FFMPEG, "-hide_banner", "-loglevel", "error", "-re", "-i", caminho,
                              "-vf", self._filtro_caber(), "-pix_fmt", "nv12", "-f", "rawvideo", "-"],
                             stdout=subprocess.PIPE, bufsize=QUADRO * 2)
        self.reproducao = p
        threading.Thread(target=self._loop_reproducao, args=(p,), daemon=True).start()
        self.desenha()

    def _loop_reproducao(self, p):
        try:
            while self.reproducao is p:
                q = p.stdout.read(QUADRO)
                if len(q) < QUADRO:
                    break
                with self.trava_buf:
                    if self.reproducao is p:
                        self._escreve_video(q)
        finally:
            p.kill()
            p.wait()
        with self.trava:
            if self.reproducao is p:      # chegou ao fim sozinho: fica no último quadro
                self.reproducao = None
                self.desenha()

    def _foto_referencia(self):
        """Foto usada na comparação: a última tirada nesta sessão, ou a mais recente da placa."""
        if not self.conf.get("placa"):
            return None
        if self.ultima_foto and os.path.exists(self.ultima_foto) \
                and os.path.dirname(self.ultima_foto) == placas.pasta(self.conf["placa"]):
            return self.ultima_foto
        fotos = self._fotos_placa()
        return fotos[-1] if fotos else None

    def alterna_comparar(self):
        """7: desligado -> última foto translúcida sobre o ao vivo -> só a foto -> desligado."""
        foto = self._foto_referencia()
        if foto is None and self.comparar == 0:
            self.aviso("Nenhuma foto nesta placa para comparar", COR_ALERTA)
            return
        self._sai_galeria()
        self.congelado = False
        self.comparar = (self.comparar + 1) % 3
        if self.comparar == 2 and not self._mostra_foto(foto):
            self.comparar = 0
        textos = {0: "Comparação desligada", 1: f"Comparando com {os.path.basename(foto or '')}",
                  2: "Mostrando só a última foto"}
        self.aviso(textos[self.comparar], COR_ACENTO)

    # ---------- galeria em três níveis: placas -> itens da placa -> item (com anotações)
    def abre_galeria(self):
        if self.galeria is not None:
            self._sai_galeria()
            self.desenha()
            return
        self.comparar, self.congelado, self.ajuda = 0, False, False
        self._zoom_vivo = (self.zoom_i, list(self.centro))       # as fotos já têm o zoom delas
        self.zoom_i, self.centro = 0, [0.5, 0.5]
        self.configura_video()
        self.galeria = {"nivel": "placas", "placas": [], "sel": 0, "lista": [], "i": 0, "placa": None}
        if self.conf.get("placa"):
            self._galeria_abre_placa(self.conf["placa"], trocar=False)
        else:
            self._galeria_nivel_placas()
        self.desenha()

    def _galeria_nivel_placas(self):
        self._para_reproducao()
        g = self.galeria
        g.update(nivel="placas", placas=placas.lista(), marcando=False)
        nomes = [p["nome"] for p in g["placas"]]
        g["sel"] = nomes.index(self.conf["placa"]) if self.conf.get("placa") in nomes else 0

    def _galeria_abre_placa(self, nome, trocar=True):
        if trocar and nome != self.conf.get("placa"):
            self.usa_placa(nome)                  # escolher na lista = passar a trabalhar nela
        g = self.galeria
        g.update(nivel="itens", placa=nome, lista=self._midias_placa(nome), marcando=False)
        g["i"] = max(0, len(g["lista"]) - 1)
        self._prepara_miniaturas(list(g["lista"]))

    def _galeria_nivel_itens(self):
        self._para_reproducao()
        g = self.galeria
        g.update(nivel="itens", marcando=False, lista=self._midias_placa(g["placa"]))
        g["i"] = min(g["i"], max(0, len(g["lista"]) - 1))
        if self.zoom_i:                           # zoom dado dentro do item não vale para a grade
            self.zoom_i, self.centro = 0, [0.5, 0.5]
            self.configura_video()

    def _galeria_abre_item(self):
        g = self.galeria
        g.update(nivel="item", marcando=False, ocultar=0, ultimo_pino=None, notas_menu=None, regravar=None)
        g["dims"] = self._dims_de(g["lista"][g["i"]])
        self._mostra_foto(g["lista"][g["i"]])

    @staticmethod
    def _dims_de(midia):
        try:
            with Image.open(midia) as im:
                return im.size
        except OSError:
            return None                           # vídeo: sem pinos

    def _galeria_vai(self, passo):
        self._para_reproducao()
        self._para_audio()
        g = self.galeria
        g["i"] = (g["i"] + passo) % len(g["lista"])
        g.update(marcando=False, ultimo_pino=None, notas_menu=None)
        g["dims"] = self._dims_de(g["lista"][g["i"]])
        self._mostra_foto(g["lista"][g["i"]])

    # ---------- notas de voz: ouvir só o áudio (pela P2 da box)
    def abre_menu_notas(self):
        g = self.galeria
        midia = g["lista"][g["i"]]
        notas = list(enumerate(placas.anotacoes(midia)["notas"], 1))
        if not notas:
            return self.aviso("Esta foto não tem notas", COR_CINZA)
        g["notas_menu"] = {"lista": notas, "sel": len(notas) - 1, "pasta": os.path.dirname(midia)}
        self.desenha()

    def toca_nota(self):
        """OK no menu: toca a nota escolhida pela saída P2 da box; OK de novo para."""
        m = self.galeria["notas_menu"]
        if self._para_audio():
            return
        k, nota = m["lista"][m["sel"]]
        if not nota.get("audio"):
            return self.aviso(f"A nota {k} não tem áudio (veio do PC)", COR_CINZA)
        wav = os.path.join(m["pasta"], nota["audio"])
        self._prepara_saida_p2()
        dec = subprocess.Popen([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", wav, "-ac", "2", "-ar", "48000",
                                "-f", "s16le", "-"], stdout=subprocess.PIPE)
        play = subprocess.Popen(["aplay", "-q", "-D", "hw:0,0", "-f", "S16_LE", "-r", "48000", "-c", "2",
                                 "--period-size=1024", "--buffer-size=2048", "-"], stdin=dec.stdout,
                                stderr=subprocess.DEVNULL)
        dec.stdout.close()
        self._audio = (dec, play, k)
        log(f"tocando nota {k}: {wav}")

        def espera():
            play.wait()
            if getattr(self, "_audio", None) and self._audio[1] is play:
                self._audio = None
                self.desenha()
        threading.Thread(target=espera, daemon=True).start()

    def _para_audio(self):
        a = getattr(self, "_audio", None)
        if not a:
            return False
        for p in a[:2]:
            p.kill()
        self._audio = None
        return True

    def _prepara_saida_p2(self):
        """Liga a saída de linha (P2/AV) do codec analógico, uma vez."""
        if getattr(self, "_p2_pronta", False):
            return
        for args in (["sset", "LINEOUT", "on"], ["sset", "Left Output Mixer DACL", "on"],
                     ["sset", "Right Output Mixer DACR", "on"], ["cset", "name=LINEOUT volume", str(self.conf.get("volume_p2", 26))]):
            subprocess.run(["amixer", "-q", "-c", "0", *args], capture_output=True)
        self._p2_pronta = True

    def gira_foto_galeria(self, graus=90):
        """MENU (ou "gira") dentro de uma foto da galeria: gira o arquivo, com pinos e original."""
        g = self.galeria
        midia = g["lista"][g["i"]]
        if not midia.endswith(".png"):
            return self.aviso("Girar funciona em fotos (não em vídeos)", COR_CINZA)
        placas.gira_foto(midia, graus)
        self._miniaturas.pop(midia, None)
        g["dims"] = self._dims_de(midia)
        self._mostra_foto(midia)
        log(f"foto girada {graus}°: {midia}")
        self.aviso(f"Foto girada {graus}°", COR_ACENTO)
        self.desenha()

    def galeria_apaga(self):
        """DEL no item (ou na grade): o primeiro toque pede confirmação, o segundo apaga o item e
        tudo dele (original, anotações, notas). Por voz a confirmação é "sim"."""
        self._para_reproducao()
        g = self.galeria
        if not g["lista"]:
            return
        atual = g["lista"][g["i"]]
        nome = os.path.basename(atual)
        pend = g.get("confirma")
        if not pend or pend[0] != atual or time.monotonic() > pend[1]:
            g["confirma"] = (atual, time.monotonic() + CONFIRMA_S)
            self.aviso(f"Aperte DEL de novo para apagar {nome[:4]}", COR_ALERTA, CONFIRMA_S)
            return
        g.pop("confirma", None)
        try:
            self._remove_midia(atual)
            os.sync()
        except OSError as e:
            log(f"apagar {atual} falhou: {e}")
            self.aviso("Erro ao apagar", COR_ALERTA)
            return
        log(f"apagado na galeria: {atual}")
        if self.ultima_foto == atual:
            self.ultima_foto = None
        self.avisos = [a for a in self.avisos if not a[0].startswith("Aperte DEL")]
        del g["lista"][g["i"]]
        self._miniaturas.pop(atual, None)
        if not g["lista"]:
            self._galeria_nivel_itens()
            self.aviso(f"Apagado: {nome[:4]}  ·  placa sem itens", COR_ALERTA)
            return
        g["i"] = min(g["i"], len(g["lista"]) - 1)
        if g["nivel"] == "item":
            self._mostra_foto(g["lista"][g["i"]])
        self.aviso(f"Apagado: {nome[:4]}", COR_ALERTA)

    def anota(self, texto):
        """Nota de voz: guarda o texto e o áudio da fala no item aberto na galeria (preso ao último
        pino, se houver) ou, fora da galeria, na última foto tirada."""
        g = self.galeria
        if g is not None and g["nivel"] == "item":
            alvo, pino = g["lista"][g["i"]], g.get("ultimo_pino")
        elif self.ultima_foto and os.path.exists(self.ultima_foto):
            alvo, pino = self.ultima_foto, None
        else:
            return self.aviso("Tire uma foto ou abra uma na galeria para anotar", COR_CINZA, 4)
        if not texto:
            return self.aviso("Diga o texto depois de “anota”", COR_CINZA)
        k = placas.adiciona_nota(alvo, texto, getattr(self, "_wav_da_fala", None), pino)
        log(f"nota {k} em {alvo} (pino {pino}): {texto!r}")
        self.aviso(f"Nota salva em {os.path.basename(alvo)[:4]}" + (f" (pino {pino})" if pino else "") + f": {texto[:40]}",
                   COR_ACENTO, 4)
        self.desenha()

    # ---------- miniaturas e desenho da galeria
    def _prepara_miniaturas(self, lista):
        """Gera em segundo plano as miniaturas que faltam e redesenha quando ficarem prontas."""
        faltam = [m for m in lista if m not in self._miniaturas]
        if not faltam or getattr(self, "_mini_ocupado", False):
            return
        self._mini_ocupado = True

        def trabalho():
            try:
                for m in faltam:
                    c = placas.miniatura(m)
                    if c:
                        try:
                            self._miniaturas[m] = Image.open(c).convert("RGB").resize((248, 186))
                        except OSError:
                            pass
            finally:
                self._mini_ocupado = False
            if self.galeria is not None:
                self.desenha()
        threading.Thread(target=trabalho, daemon=True).start()

    def _ponto_tela(self, x, y, dims_foto=None):
        """Posição relativa (0..1) na foto -> coordenadas da camada de avisos, com o zoom atual e
        as barras de quando a foto tem orientação diferente da tela."""
        W, H = self._dims()
        pw, ph = dims_foto or (W, H)
        s = min(W / pw, H / ph)
        bx, by = (W - pw * s) / 2 + x * pw * s, (H - ph * s) / 2 + y * ph * s
        x0, y0, cw, ch = self._recorte()
        vx, vy, vw, vh = self._area_video()
        return vx + (bx - x0) / cw * vw, vy + (by - y0) / ch * vh

    def _desenha_galeria(self, img, d, cx, y):
        g = self.galeria
        if g["nivel"] == "placas":
            self._desenha_nivel_placas(d)
            dica = self._dica("galeria_placas")
        elif g["nivel"] == "itens":
            self._desenha_nivel_itens(img, d)
            dica = self._dica("galeria_grade")
        else:
            midia = g["lista"][g["i"]]
            if g.get("marcando"):
                dica = "MARCAÇÃO: " + self._dica("marcacao")
            elif midia.endswith(".mp4"):
                dica = self._dica("galeria_video")
            else:
                dica = self._dica("galeria_item")
            if g.get("ocultar", 0) < 1:
                y -= self._caixa_quebra(d, (cx, y), dica, self.f_peq)  # dicas na base,
            return self._desenha_nivel_item(d, cx, y)                 # notas logo acima
        return y - self._caixa_quebra(d, (cx, y), dica, self.f_peq)

    def _desenha_menu_notas(self, d):
        m = self.galeria["notas_menu"]
        tocando = getattr(self, "_audio", None)
        x0, y0 = max(20, (OV_W - 800) // 2), 130
        x1 = OV_W - x0
        dica = self._linhas(d, self._dica("notas"), self.f_peq, x1 - x0 - 40)
        y1 = y0 + 136 + 56 * len(m["lista"][:6]) + 26 * max(0, len(dica) - 2)
        d.rounded_rectangle([x0, y0, x1, y1], radius=18, fill=(16, 19, 23, 240), outline=(64, 72, 82, 255))
        d.text((x0 + 30, y0 + 22), "Notas", font=self.f_txt_b, fill=COR_ACENTO)
        d.text((x1 - 30, y0 + 28), "saída: P2 da box", font=self.f_peq, fill=COR_CINZA, anchor="ra")
        ini = max(0, m["sel"] - 5)
        for j, (k, nota) in enumerate(m["lista"][ini:ini + 6]):
            i, yy = ini + j, y0 + 76 + 56 * j
            sel = i == m["sel"]
            d.rounded_rectangle([x0 + 24, yy, x1 - 24, yy + 46], radius=10, fill=COR_ACENTO if sel else (36, 41, 48, 255))
            cor = (16, 19, 23, 255) if sel else COR_TEXTO
            if nota.get("audio"):
                try:
                    seg = (os.path.getsize(os.path.join(m["pasta"], nota["audio"])) - 44) / 32000
                except OSError:
                    seg = 0
                icone, dur = ("■" if tocando and tocando[2] == k else "▶"), f"{int(seg) // 60}:{int(seg) % 60:02d}"
            else:
                icone, dur = "✎", "texto"
            pino = f"[{nota['pino']}] " if nota.get("pino") else ""
            rot, lim = f"{icone}  {k}. {pino}{nota['texto']}", x1 - x0 - 190      # corta pela largura real
            if d.textlength(rot, font=self.f_txt) > lim:
                while rot and d.textlength(rot + "…", font=self.f_txt) > lim:
                    rot = rot[:-1]
                rot += "…"
            d.text((x0 + 44, yy + 23), rot, font=self.f_txt, fill=cor, anchor="lm")
            d.text((x1 - 44, yy + 23), dur, font=self.f_peq, fill=cor, anchor="rm")
        for j, linha in enumerate(dica):
            d.text(((x0 + x1) // 2, y1 - 18 - 26 * (len(dica) - 1 - j)), linha, font=self.f_peq, fill=COR_CINZA, anchor="mm")

    def _desenha_nivel_placas(self, d):
        g = self.galeria
        d.rectangle([0, 0, OV_W, OV_H], fill=(16, 19, 23, 246))
        d.text((60, 34), "Placas", font=self.f_grande, fill=COR_TEXTO)
        sub = f"{len(g['placas'])} placas  ·  apagadas ficam 2 dias na lixeira"
        if OV_W > OV_H:
            d.text((OV_W - 60, 52), sub, font=self.f_peq, fill=COR_CINZA, anchor="ra")
        else:
            d.text((60, 92), sub, font=self.f_peq, fill=COR_CINZA)
        if not g["placas"]:
            d.text((OV_W // 2, OV_H // 2), "Nenhuma placa ainda  ·  VERMELHO cria uma", font=self.f_txt_b,
                   fill=COR_CINZA, anchor="mm")
            return
        por_pag = max(5, (OV_H - 200) // 58)
        ini = (g["sel"] // por_pag) * por_pag
        for k, p in enumerate(g["placas"][ini:ini + por_pag]):
            i, yy = ini + k, (110 if OV_W > OV_H else 130) + k * 58
            sel = i == g["sel"]
            d.rounded_rectangle([60, yy, OV_W - 60, yy + 50], radius=10, fill=COR_ACENTO if sel else (36, 41, 48, 255))
            cor = (16, 19, 23, 255) if sel else COR_TEXTO
            atual = "●  " if p["nome"] == self.conf.get("placa") else ""
            d.text((82, yy + 25), atual + p["nome"], font=self.f_txt_b, fill=cor, anchor="lm")
            d.text((OV_W - 82, yy + 25), f"{p['itens']} itens  ·  {time.strftime('%d/%m %H:%M', time.localtime(p['alterada']))}",
                   font=self.f_peq, fill=cor, anchor="rm")
        if len(g["placas"]) > por_pag:
            d.text((OV_W - 60, OV_H - 80 if OV_W > OV_H else 50), f"página {ini // por_pag + 1} de {(len(g['placas']) - 1) // por_pag + 1}",
                   font=self.f_peq, fill=COR_CINZA, anchor="ra")

    @staticmethod
    def _grade_geom():
        """(colunas, linhas, largura, altura, espaço) da grade da galeria: 4x3 deitada, 2 colunas em pé."""
        tw, th, gap = 248, 186, 20
        if OV_W > OV_H:
            return 4, 3, tw, th, gap
        return 2, max(1, (OV_H - 104 - 110) // (th + gap)), tw, th, gap

    def _desenha_nivel_itens(self, img, d):
        g = self.galeria
        d.rectangle([0, 0, OV_W, OV_H], fill=(16, 19, 23, 246))
        d.text((60, 30), g["placa"] or "", font=self.f_grande, fill=COR_TEXTO)
        d.text((OV_W - 60, 48), f"{len(g['lista'])} itens", font=self.f_peq, fill=COR_CINZA, anchor="ra")
        if not g["lista"]:
            d.text((OV_W // 2, OV_H // 2), "Placa sem fotos ou vídeos ainda", font=self.f_txt_b, fill=COR_CINZA, anchor="mm")
            return
        cols, rows, tw, th, gap = self._grade_geom()
        x0, y0 = (OV_W - (cols * tw + (cols - 1) * gap)) // 2, 104
        por_pag = cols * rows
        ini = (g["i"] // por_pag) * por_pag
        pagina = g["lista"][ini:ini + por_pag]
        self._prepara_miniaturas(pagina)
        for k, m in enumerate(pagina):
            i, col, row = ini + k, k % cols, k // cols
            x, yy = x0 + col * (tw + gap), y0 + row * (th + gap)
            mini = self._miniaturas.get(m)
            if mini is not None:
                img.paste(mini, (x, yy))
            else:
                d.rectangle([x, yy, x + tw, yy + th], fill=(50, 56, 64, 255))
                d.text((x + tw // 2, yy + th // 2), "…", font=self.f_txt_b, fill=COR_CINZA, anchor="mm")
            if i == g["i"]:
                d.rectangle([x - 5, yy - 5, x + tw + 5, yy + th + 5], outline=COR_ACENTO, width=5)
            rot = os.path.basename(m)[:4] + ("  ▶" if m.endswith(".mp4") else "") + ("  ✎" if placas.tem_anotacao(m) else "")
            self._caixa(d, (x + 10, yy + th - 10), rot, self.f_peq, ancora="lb")
            o = self._ordem_grade(m)
            if o:
                d.ellipse([x + tw - 30, yy + 8, x + tw - 8, yy + 30], fill=self.COR_ORDEM[o["estado"]],
                          outline=(255, 255, 255, 255), width=2)
        if len(g["lista"]) > por_pag:
            d.text((OV_W - 60, OV_H - 80 if OV_W > OV_H else 76), f"página {ini // por_pag + 1} de {(len(g['lista']) - 1) // por_pag + 1}",
                   font=self.f_peq, fill=COR_CINZA, anchor="ra")

    def _desenha_nivel_item(self, d, cx, y):
        g = self.galeria
        midia = g["lista"][g["i"]]
        a = placas.anotacoes(midia)
        oculta = g.get("ocultar", 0)
        if oculta < 2:
            vx, vy, vw, vh = self._area_video()
            for p in a["pinos"]:
                sx, sy = self._ponto_tela(p["x"], p["y"], g.get("dims"))
                if vx <= sx <= vx + vw and vy <= sy <= vy + vh:
                    d.ellipse([sx - 17, sy - 17, sx + 17, sy + 17], fill=(240, 80, 70, 230), outline=(255, 255, 255, 255), width=2)
                    d.text((sx, sy), str(p["n"]), font=self.f_cap, fill=(255, 255, 255, 255), anchor="mm")
        if g.get("marcando"):
            sx, sy = self._ponto_tela(*g["cursor"], g.get("dims"))
            for (ax, ay, bx, by) in ((sx - 34, sy, sx - 8, sy), (sx + 8, sy, sx + 34, sy),
                                     (sx, sy - 34, sx, sy - 8), (sx, sy + 8, sx, sy + 34)):
                d.line([ax, ay, bx, by], fill=(255, 220, 60, 255), width=3)
            d.ellipse([sx - 20, sy - 20, sx + 20, sy + 20], outline=(255, 220, 60, 255), width=2)
        if g.get("notas_menu") is not None:
            self._desenha_menu_notas(d)
        # Cabeçalho do item
        if oculta < 1:
            tipo = ("▶ tocando" if self.reproducao else "vídeo") if midia.endswith(".mp4") else "foto"
            self._caixa(d, (cx, 24), f"{g['placa']}  ·  {g['i'] + 1} de {len(g['lista'])}  ·  {tipo} {os.path.basename(midia)[:4]}"
                        f"{self._selo(midia)}", self.f_txt_b, COR_ACENTO, ancora="ma")
        # Notas (as mais recentes embaixo), acima da linha de dicas
        if oculta < 2 and a["notas"] and g.get("notas_menu") is None:   # com o menu aberto, a lista é ele
            for nota in reversed(a["notas"][-3:]):
                marca = f"[{nota['pino']}] " if nota.get("pino") else "• "
                self._caixa(d, (self._area_video()[0] + 16, y), marca + nota["texto"][:70] + ("  ♪" if nota.get("audio") else ""),
                            self.f_peq, ancora="lb")
                y -= 42
            if len(a["notas"]) > 3:
                self._caixa(d, (self._area_video()[0] + 16, y), f"+ {len(a['notas']) - 3} notas anteriores", self.f_peq,
                            COR_CINZA, ancora="lb")
                y -= 42
            y -= 10
        return y

    def alterna_gravacao(self):
        if self.gravacao is None:
            if self.ultimo_quadro is None or not self.camera_ok:
                self.aviso("Sem imagem para gravar", COR_ALERTA)
                return
            pasta = self._pasta_placa()
            num = self._proximo_num(pasta)
            quando = time.strftime("_%Y%m%d-%H%M%S") if hora_valida() else ""
            destino = os.path.join(pasta, f"{num:04d}{quando}.mp4")
            self.gravacao = Gravacao(destino, self._filtro_como_na_tela(), self._dims())
            log(f"gravando {destino}")
            self.aviso(f"Gravando vídeo {num:04d}", (240, 80, 70, 255))
        else:
            g, self.gravacao = self.gravacao, None
            self.desenha()
            threading.Thread(target=self._fecha_gravacao, args=(g,), daemon=True).start()

    def _fecha_gravacao(self, g):
        s = int(g.segundos())
        ok = g.para()
        os.sync()
        log(f"vídeo {g.destino}: {s} s, {g.quadros} quadros, {g.perdidos} descartados, ok={ok}")
        nome = os.path.basename(g.destino)[:4]
        if ok:
            placas.registra_item(g.destino, f"vídeo {nome} gravado ({s} s)")
            self.aviso(f"Vídeo {nome} salvo ({s // 60:02d}:{s % 60:02d})  ·  {self.conf['placa']}", COR_ACENTO, 4)
        else:
            self.aviso("Erro ao salvar o vídeo", COR_ALERTA, 4)

    # ---------- fotos
    @staticmethod
    def _proximo_num(pasta):
        """Fotos e vídeos dividem a mesma numeração dentro da placa."""
        nums = [int(n[:4]) for n in os.listdir(pasta) if n[:4].isdigit()]
        return max(nums, default=0) + 1

    def _pasta_placa(self):
        placas.cria(self.conf["placa"])
        return placas.pasta(self.conf["placa"])

    def foto(self, pedido=None):
        """pedido: {"aumento": bool, "analise": bool} quando a foto vem das Ferramentas de IA no ao vivo."""
        q = self.ultimo_quadro
        if q is None:
            self.aviso("Sem imagem para fotografar", COR_ALERTA)
            return
        pasta = self._pasta_placa()
        num = self._proximo_num(pasta)
        quando = time.strftime("_%Y%m%d-%H%M%S") if hora_valida() else ""
        destino = os.path.join(pasta, f"{num:04d}{quando}.png")
        coleta = self._comeca_coleta(destino, pedido)
        original = self._original_de(destino)
        os.makedirs(os.path.dirname(original), exist_ok=True)
        # Uma passada só: a foto como está na tela (recorte do zoom + brilho) e o quadro original inteiro
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "rawvideo",
                            "-pix_fmt", "nv12", "-video_size", "{}x{}".format(*self._dims()), "-i", "-",
                            "-filter_complex", f"[0]split[a][b];[a]{self._filtro_como_na_tela()}[tela]",
                            "-map", "[tela]", "-frames:v", "1", "-y", destino,
                            "-map", "[b]", "-frames:v", "1", "-y", original], input=q, capture_output=True)
        if r.returncode != 0:
            log(f"foto falhou: {r.stderr.decode(errors='replace')[:200]}")
            self.aviso("Erro ao salvar a foto", COR_ALERTA)
            if coleta:
                coleta["cancelada"] = True
                coleta["foto_pronta"].set()
            return
        os.sync()
        if coleta:
            coleta["foto_pronta"].set()
        self.ultima_foto = destino
        log(f"foto {destino}")
        placas.registra_item(destino, f"foto {num:04d} tirada")
        self.aviso(f"Foto {num:04d} salva  ·  {self.conf['placa']}", COR_ACENTO)
        self.painel(f"F{num % 1000:03d}")
        if pedido and coleta is None:
            self._pedidos_da_foto(destino, pedido, com_rajada=False)

    def _comeca_coleta(self, destino, pedido=None):
        """Começa a juntar a rajada da foto (os quadros seguintes do ao vivo). Uma coleta em curso termina
        com o que já tem. Sem rajada: com a rajada do PC armada ou com menos de 1 GB livre."""
        antiga = self._coleta
        if antiga is not None:
            antiga["fim"].set()
        self._coleta = None
        if self._rajada is not None:
            return None
        if not rajadas.espaco_ok(FOTOS):
            if not self._avisou_espaco:
                self._avisou_espaco = True
                self.aviso("Pouco espaço: foto sem rajada", COR_ALERTA, 4)
            return None
        c = {"n": rajadas.N_QUADROS, "quadros": [], "t": [], "fim": threading.Event(), "foto_pronta": threading.Event(),
             "pedido": pedido}
        self._coleta = c
        threading.Thread(target=self._rajada_da_foto, args=(destino, c, self._tela_agora()), daemon=True).start()
        return c

    def _tela_agora(self):
        x0, y0, cw, ch = self._recorte()
        return {"recorte": [x0, y0, int(cw) & ~1, int(ch) & ~1], "brilho": self.conf.get("brilho", 50),
                "rotacao": self.conf.get("rotacao", 0), "dims": list(self._dims())}

    def _rajada_da_foto(self, destino, c, tela):
        """Thread: espera os quadros, mede o toque e grava a rajada ao lado da foto."""
        c["fim"].wait(3.0)
        c["fim"].set()
        if self._coleta is c:
            self._coleta = None
        n = min(len(c["quadros"]), len(c["t"]))
        if not c["foto_pronta"].wait(15) or c.get("cancelada"):
            return log("rajada da foto: a foto não foi gravada, rajada descartada")
        if n < rajadas.MINIMO_QUADROS:
            log(f"rajada da foto: só {n} quadros, foto sem rajada")
            if c.get("pedido"):
                self._pedidos_da_foto(destino, c["pedido"], com_rajada=False)
            return
        quadros, W, H = c["quadros"][:n], *tela["dims"]
        x0, y0, cw, ch = tela["recorte"]
        r = {"W": W, "H": H, "caixa": (x0 + cw // 4, y0 + ch // 4, x0 + 3 * cw // 4, y0 + 3 * ch // 4)}
        ref = self._perfis_rajada(r, quadros[0])
        maximo = 0.0
        for q in quadros[1::max(1, n // 12)]:
            pf = self._perfis_rajada(r, q)
            maximo = max(maximo, math.hypot(self._desloc_perfil(ref[0], pf[0]), self._desloc_perfil(ref[1], pf[1])) * 2)
        veredito, cor = self._veredito_toque(maximo)
        info = {"n": n, "w": W, "h": H, "formato": "nv12", "foto": os.path.basename(destino),
                "t": [round(t - c["t"][0], 4) for t in c["t"][:n]],
                "toque": {"max_px": round(maximo, 2), "veredito": veredito}, "tela": tela}
        tamanho = rajadas.grava(destino, quadros, info)
        log(f"rajada da foto: {n} quadros, {tamanho / 1e6:.1f} MB, toque {maximo:.1f} px ({veredito})")
        placas.registra_item(destino, f"rajada de {placas.curto(destino)} guardada ({n} quadros, "
                                      f"toque {veredito.split(' (')[0]}, {maximo:.1f} px)")
        self.aviso(f"Rajada: toque {veredito.split(' (')[0]} ({maximo:.1f} px)", cor, 2)
        if c.get("pedido"):
            self._pedidos_da_foto(destino, c["pedido"], com_rajada=True)

    def captura(self, modo="tela"):
        """Quadro atual em /run/captura.png para o PC puxar pelo ADB (não entra na galeria nem exige placa).
        modo "tela" = como está na tela (zoom + brilho); "inteira" = quadro cru da câmera."""
        q = self.ultimo_quadro
        if q is None:
            log("captura: sem imagem")
            return
        filtro = self._filtro_como_na_tela() if modo.strip() != "inteira" else "null"
        tmp = CAPTURA + ".tmp.png"
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "rawvideo",
                            "-pix_fmt", "nv12", "-video_size", "{}x{}".format(*self._dims()), "-i", "-",
                            "-vf", filtro, "-frames:v", "1", "-y", tmp], input=q, capture_output=True)
        if r.returncode != 0:
            log(f"captura falhou: {r.stderr.decode(errors='replace')[:200]}")
            return
        os.chmod(tmp, 0o644)
        os.replace(tmp, CAPTURA)                 # troca atômica: o PC nunca lê um arquivo pela metade
        log(f"captura {modo} -> {CAPTURA}")

    TELA_PNG = "/run/tela.png"

    def captura_tela(self):
        """Print em /run/tela.png, na orientação de quem vê: o vídeo (com o zoom) na área do vídeo e a
        interface por cima. Serve para conferir layouts pelo PC sem olhar a TV."""
        base = Image.new("RGB", (OV_W, OV_H))
        o = self.tela_atual["orientacao"]
        W, H = self._dims()
        qw, qh = tela.quadro_tela(W, H, o)
        with self.trava_buf:
            buf = bytes(self.mem[OFF_VIDEO:OFF_VIDEO + QUADRO])
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "nv12",
                            "-video_size", f"{qw}x{qh}", "-i", "-", "-frames:v", "1", "-pix_fmt", "rgb24",
                            "-f", "rawvideo", "-"], input=buf, capture_output=True)
        if r.returncode == 0 and len(r.stdout) == qw * qh * 3:
            x0, y0, cw, ch = self._recorte()
            _, (rx, ry, rw, rh) = tela.janela_video(W, H, (x0, y0, cw, ch), o, *self._tela_fisica())
            vid = tela.para_logico(Image.frombytes("RGB", (qw, qh), r.stdout).crop((rx, ry, rx + rw, ry + rh)), o)
            ax, ay, aw, ah = self._area_video()
            base.paste(vid.resize((aw, ah)), (ax, ay))
        ui = getattr(self, "_ultima_interface", None)
        if ui is not None and ui.size == base.size:
            base.paste(ui, (0, 0), ui)
        tmp = self.TELA_PNG + ".tmp.png"
        base.save(tmp)
        os.chmod(tmp, 0o644)
        os.replace(tmp, self.TELA_PNG)
        self._tela_png_t = time.strftime("%H:%M:%S")
        log(f"captura da tela -> {self.TELA_PNG} ({OV_W}x{OV_H})")

    # Faixa de deslocamento boa para a super-resolução: abaixo, os quadros caem quase no mesmo lugar;
    # acima, a peça provavelmente escorregou (a região pode sair do recorte).
    TOQUE_LEVE, TOQUE_FORTE = 1.0, 5.0
    RAJADA_W, RAJADA_H, RAJADA_Y = 620, 96, 150   # painel da rajada na camada de avisos

    def inicia_rajada(self, arg=None):
        """'rajada <n> [passo] [espera_s] [x0 y0 x1 y1]': guarda n quadros crus do vídeo ao vivo (1 a cada
        'passo'), já girados, num arquivo só, para o PC puxar de uma vez.

        espera_s diferente de 0: a TV pede "Aperte OK quando estiver pronto" e só começa no OK (ou VERDE,
        ou o botão do microscópio); VOLTAR/HOME cancela. espera_s < 0 = sem prazo (o padrão do PC: a
        rajada fica armada até o usuário apertar); > 0 = desiste depois desses segundos. Antes da coleta
        há uma contagem 3-2-1. Durante a coleta, o deslocamento da região (x0..y1 relativos ao quadro
        inteiro) é medido ao vivo e a TV diz se o toque está leve, bom ou forte demais."""
        velha = self._rajada
        if velha is not None and velha["estado"] != "esperando":
            return log("rajada: já há uma em andamento (o PC pega o resultado dela)")
        if velha is not None:                        # pedido novo troca a rajada armada (sem .json de erro)
            velha["substituida"] = True
            velha["inicio"].set()
            log("rajada: a armada foi trocada por um pedido novo")
        p = (arg or "").split()
        n = max(2, min(RAJADA_MAX, int(p[0]) if p else 24))
        passo = max(1, min(10, int(p[1]) if len(p) > 1 else 3))
        espera = float(p[2]) if len(p) > 2 else 0.0
        espera = None if espera < 0 else min(3600.0, espera)          # None = sem prazo
        reg = self._le_regiao(p[3:7]) if len(p) >= 7 else [0.25, 0.25, 0.75, 0.75]
        W, H = self._dims()
        caixa = (int(reg[0] * W), int(reg[1] * H), int(reg[2] * W), int(reg[3] * H))
        r = self._rajada = {"n": n, "passo": passo, "cont": 0, "quadros": [], "t": [], "W": W, "H": H,
                            "caixa": caixa, "fim": threading.Event(), "inicio": threading.Event(),
                            "coletando": False, "estado": "esperando" if espera != 0 else "contando",
                            "msg": None, "desloc": [], "cancelada": False}
        if espera != 0:
            r["msg"] = ("Aperte OK quando estiver pronto · VOLTAR cancela", COR_ACENTO)
            self.desenha()
        else:
            r["inicio"].set()
        threading.Thread(target=self._executa_rajada, args=(r, espera), daemon=True).start()

    def _botao_rajada(self, nome):
        """Botão enquanto a rajada espera o OK. Devolve True se o botão era para ela."""
        r = self._rajada
        if r is None or r["estado"] != "esperando":
            return False
        if nome in ("ok", "verde", "camera"):
            r["estado"] = "contando"
        elif nome in ("voltar", "home", "vermelho"):
            r["cancelada"] = True
        else:
            return True                                  # outros botões não fazem nada enquanto espera
        r["inicio"].set()
        return True

    def _executa_rajada(self, r, espera):
        try:
            if espera != 0 and not r["inicio"].wait(espera):      # wait(None) espera sem prazo
                return self._fim_rajada(r, f"o OK não veio em {espera:.0f} s")
            if r.get("substituida"):
                return
            if r["cancelada"]:
                return self._fim_rajada(r, "cancelada no controle")
            for k in ("3", "2", "1"):
                r["msg"] = (k, COR_TEXTO)
                self.desenha()
                time.sleep(0.6)
            r["estado"], r["msg"] = "coletando", ("● Rajada · toque de leve na bancada", COR_ALERTA)
            r["coletando"] = True
            self.desenha()
            limite = time.monotonic() + r["n"] * r["passo"] / max(self.fps, 5.0) + 5
            ref, visto = None, 0
            while not r["fim"].is_set() and time.monotonic() < limite:
                time.sleep(0.04)
                if len(r["quadros"]) <= visto:
                    continue
                visto = len(r["quadros"])                # só o mais novo: se atrasar, pula quadros
                pf = self._perfis_rajada(r, r["quadros"][visto - 1])
                if ref is None:
                    ref = pf
                    continue
                dx = self._desloc_perfil(ref[0], pf[0]) * 2
                dy = self._desloc_perfil(ref[1], pf[1]) * 2
                r["desloc"].append(math.hypot(dx, dy))
                self._atualiza_painel_rajada(r)
            if not r["fim"].is_set():
                return self._fim_rajada(r, f"só {len(r['quadros'])} de {r['n']} quadros (câmera parada?)")
            maximo = max(r["desloc"], default=0.0)
            veredito = self._veredito_toque(maximo)[0]
            with open(RAJADA + ".raw.tmp", "wb") as f:
                for q in r["quadros"]:
                    f.write(q)
            info = {"n": r["n"], "w": r["W"], "h": r["H"], "formato": "nv12", "passo": r["passo"],
                    "t": [round(t - r["t"][0], 4) for t in r["t"]], "id": time.time(),
                    "toque": {"max_px": round(maximo, 2), "veredito": veredito}}
            self._grava_rajada_json(info)
            log(f"rajada: {r['n']} quadros {r['W']}x{r['H']} em {info['t'][-1]:.1f} s, toque {maximo:.1f} px ({veredito})")
            texto, cor = self._veredito_toque(maximo)
            self.aviso(f"Rajada pronta · toque {texto} ({maximo:.1f} px)", cor, 4)
        finally:
            if self._rajada is r:                    # a substituída não apaga a nova
                self._rajada = None
                self.desenha()

    def _fim_rajada(self, r, erro):
        """Rajada que não aconteceu: avisa na TV e no .json (o PC para de esperar na hora)."""
        log(f"rajada: {erro}")
        self._grava_rajada_json({"erro": erro, "id": time.time()})
        self.aviso(f"Rajada cancelada: {erro}", COR_ALERTA, 4)

    @staticmethod
    def _grava_rajada_json(info):
        if os.path.exists(RAJADA + ".raw.tmp"):
            os.chmod(RAJADA + ".raw.tmp", 0o644)
            os.replace(RAJADA + ".raw.tmp", RAJADA + ".raw")
        with open(RAJADA + ".json.tmp", "w") as f:
            json.dump(info, f)
        os.chmod(RAJADA + ".json.tmp", 0o644)
        os.replace(RAJADA + ".json.tmp", RAJADA + ".json")   # por último: o PC espera por ele

    def _veredito_toque(self, px):
        if px < self.TOQUE_LEVE:
            return "leve demais", COR_ALERTA
        if px <= self.TOQUE_FORTE:
            return "bom", COR_ACENTO
        return "forte demais (a peça pode ter escorregado)", COR_VERMELHO

    @staticmethod
    def _perfis_rajada(r, q):
        """Médias por coluna e por linha da região, em meia resolução (Pillow em C; ~6 ms na box)."""
        im = Image.frombytes("L", (r["W"], r["H"]), q[:r["W"] * r["H"]]).crop(r["caixa"])
        im = im.resize((max(8, im.width // 2), max(8, im.height // 2)), Image.BOX)
        return (list(im.resize((im.width, 1), Image.BOX).tobytes()),
                list(im.resize((1, im.height), Image.BOX).tobytes()))

    @staticmethod
    def _desloc_perfil(a, b, alcance=12):
        """Deslocamento de b em relação a a (menor diferença média, com ajuste de parábola)."""
        n = len(a)
        ma, mb = sum(a) / n, sum(b) / n
        a = [v - ma for v in a]
        b = [v - mb for v in b]
        custos = {}
        for d in range(-alcance, alcance + 1):
            i0, i1 = max(0, -d), min(n, n - d)
            if i1 - i0 < n // 2:
                continue
            custos[d] = sum(abs(a[i] - b[i + d]) for i in range(i0, i1)) / (i1 - i0)
        m = min(custos, key=custos.get)
        if m - 1 in custos and m + 1 in custos:
            c0, c1, c2 = custos[m - 1], custos[m], custos[m + 1]
            den = c0 - 2 * c1 + c2
            if den > 0:
                return m + 0.5 * (c0 - c2) / den
        return float(m)

    def _imagem_painel_rajada(self, r):
        img = Image.new("RGBA", (self.RAJADA_W, self.RAJADA_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, self.RAJADA_W - 1, self.RAJADA_H - 1], radius=14, fill=COR_FUNDO)
        texto, cor = r["msg"]
        if r["estado"] == "coletando":
            maximo = max(r["desloc"], default=0.0)
            vered, cor_v = self._veredito_toque(maximo)
            d.text((self.RAJADA_W // 2, 28), f"● Rajada  {len(r['quadros'])}/{r['n']}", font=self.f_txt_b,
                   fill=COR_ALERTA, anchor="mm")
            d.text((self.RAJADA_W // 2, 68), f"toque: {vered.split(' (')[0]}  ({maximo:.1f} px)", font=self.f_txt_b,
                   fill=cor_v, anchor="mm")
        else:
            fonte = self.f_grande if len(texto) <= 2 else self.f_txt_b
            d.text((self.RAJADA_W // 2, self.RAJADA_H // 2), texto, font=fonte, fill=cor, anchor="mm")
        return img

    def _atualiza_painel_rajada(self, r):
        with self.trava:
            if self._rajada is r and r["msg"]:
                self._escreve_area(self._imagem_painel_rajada(r), (OV_W - self.RAJADA_W) // 2, self.RAJADA_Y)

    def _escreve_area(self, img, x, y):
        """Escreve só um retângulo da camada de avisos (sem redesenhar tudo: ~35 ms na box)."""
        ori = self.tela_atual["orientacao"]
        if ori:
            x, y, _, _ = tela.retangulo_fisico(x, y, img.width, img.height, ori, (OV_W, OV_H))
            img = tela.para_fisico(img, ori)
        dados, w = img.tobytes("raw", "BGRA"), img.width * 4
        for k in range(img.height):
            o = OFF_OVERLAY + ((y + k) * tela.FISICO[0] + x) * 4
            self.mem[o:o + w] = dados[k * w:(k + 1) * w]

    @staticmethod
    def _original_de(caminho):
        """Quadro original (inteiro, sem ajuste) de uma foto: <placa>/.originais/<mesmo nome>."""
        return os.path.join(os.path.dirname(caminho), ".originais", os.path.basename(caminho))

    # ---------- ferramentas de IA: ordens de serviço para a Oficina (PC)
    RESULTADO_PC = "/data/oficina-resultado"
    ANALISE_PC = "/data/oficina-analise.json"
    ANALISE_MAX = 65536
    OFICINA_S = 10               # sem sinal de vida da Oficina há mais que isso: fechada
    UDC = "/sys/class/udc"

    def sinal_oficina(self, arg):
        """'oficina_viva claude=0|1 hora=<epoch>', a cada 3 s. Com o relógio sem valer (box religada), usa a hora."""
        self._oficina_visto = time.monotonic()
        campos = dict(c.split("=", 1) for c in arg.split() if "=" in c)
        self._oficina_claude = campos.get("claude") == "1"
        if not hora_valida() and campos.get("hora", "").isdigit():
            log("relógio acertado pelo sinal da Oficina")
            self.executa("hora", campos["hora"])

    def _cabo_pc(self):
        try:
            for d in os.listdir(self.UDC):
                with open(os.path.join(self.UDC, d, "state")) as f:
                    if f.read().strip() == "configured":
                        return True
        except OSError:
            pass
        return False

    def estado_pc(self):
        cabo = self._cabo_pc()
        viva = cabo and self._oficina_visto is not None and time.monotonic() - self._oficina_visto < self.OFICINA_S
        return {"cabo": cabo, "oficina": bool(viva), "claude": bool(viva and self._oficina_claude)}

    def _motivo_pc(self, precisa_claude=False):
        e = self.estado_pc()
        if not e["cabo"]:
            return "PC não conectado (cabo USB)"
        if not e["oficina"]:
            return "Oficina fechada no PC"
        if precisa_claude and not e["claude"]:
            return "Claude indisponível no PC"
        return None

    def _motivo_aumento(self, midia):
        if midia.endswith(".mp4"):
            return "vídeo não tem aumento"
        if placas._base(midia).endswith("_ia"):
            return "esta já é a foto melhorada"
        if not rajadas.tem(midia):
            return "foto sem rajada"
        o = self._ordem_de(midia)
        if o and o["estado"] in fila.VIVOS:
            return "já está na fila"
        return None

    def _cria_ordem(self, midia, tipo):
        try:
            fila.cria(os.path.basename(os.path.dirname(midia)), os.path.basename(midia), tipo=tipo)
        except (ValueError, OSError) as e:
            log(f"{tipo}: {e}")
            return False
        nome = "aumento com IA pedido" if tipo == "aumento" else "leitura com IA pedida"
        placas.registra_item(midia, f"{nome} para {placas.curto(midia)}")
        log(f"{tipo} pedido: {midia}")
        return True

    def foto_com_ia(self, acao):
        """Ferramentas de IA no ao vivo: tira a foto e faz os pedidos quando a rajada fica pronta."""
        if acao == "analisar_ia":
            m = self._motivo_pc(precisa_claude=True)
            if m:
                return self.aviso(f"Analisar com IA: {m}", COR_ALERTA, 5)
        if self._tem_placa():
            self._arma_ia(acao)

    def _arma_ia(self, acao):
        """Liga o assistente de foco e espera o OK (ou VERDE, ou o botão do microscópio) para fotografar."""
        nome = "Analisar" if acao == "analisar_ia" else "Aumentar qualidade"
        self._ia_armado = {"acao": acao, "foco_antes": self.foco is not None,
                           "msg": f"{nome}: foque pela barra  ·  OK fotografa  ·  VOLTAR desiste"}
        if self.foco is None:
            self.foco = {"r": list(self.FOCO_PADRAO), "atual": 0.0, "max": 0.0, "vista": None}
            t = getattr(self, "_foco_t", None)
            if t is None or not t.is_alive():
                self._foco_t = threading.Thread(target=self.loop_foco, daemon=True)
                self._foco_t.start()
        log(f"ferramentas de IA: {acao} armado, esperando o OK")
        self.desenha()

    def _botao_ia(self, nome):
        """Botão com a foto das Ferramentas de IA armada (só no ao vivo). Devolve True se era para ela."""
        a = self._ia_armado
        if a is None or self._contexto() != "ao_vivo":
            return False
        if nome in ("ok", "verde", "camera"):
            fotografa = True
        elif nome in ("voltar", "home", "vermelho"):
            fotografa = False
        else:
            return False                               # zoom, mover etc. continuam valendo para enquadrar
        with self.trava:
            self._ia_armado = None
            if not a["foco_antes"]:
                self.foco = None
            if fotografa:
                self.foto(pedido={"aumento": True, "analise": a["acao"] == "analisar_ia"})
            else:
                self.aviso("Cancelado", COR_CINZA)
            self.desenha()
        return True

    def _pedidos_da_foto(self, destino, pedido, com_rajada):
        feitos = []
        if pedido.get("aumento") and com_rajada and self._cria_ordem(destino, "aumento"):
            feitos.append("aumentar")
        if pedido.get("analise") and self._cria_ordem(destino, "analise"):
            feitos.append("ler")
        num = os.path.basename(destino)[:4]
        if pedido.get("aumento") and not com_rajada:
            sem = "Foto " + num + " sem rajada: não dá para aumentar"
            return self.aviso(sem + (", vai para a leitura" if feitos else ""), COR_ALERTA, 5)
        pc = self._motivo_pc(precisa_claude=False)
        self.aviso(f"Foto {num} na fila para {' e '.join(feitos)} com IA" + (f" · {pc}" if pc else ""),
                   COR_ALERTA if pc else COR_ACENTO, 5)
    COR_ORDEM = {"na_fila": COR_CINZA, "processando": COR_ALERTA, "pronto": COR_ACENTO, "erro": COR_VERMELHO}

    def _fila_cache(self):
        """(placa, foto, tipo) -> ordem mais recente; relê a pasta só quando ela muda."""
        v = fila.versao()
        if getattr(self, "_fila_v", None) != v:
            self._fila_v, self._fila = v, {(o["placa"], o["foto"], o["tipo"]): o for o in fila.lista()}
        return self._fila

    def _ordem_de(self, midia, tipo="aumento"):
        return self._fila_cache().get((os.path.basename(os.path.dirname(midia)), os.path.basename(midia), tipo))

    def _ordem_grade(self, midia):
        """A ordem que a bolinha da grade mostra: a viva mais recente, senão a última."""
        ordens = [o for o in (self._ordem_de(midia), self._ordem_de(midia, "analise")) if o]
        vivas = [o for o in ordens if o["estado"] in fila.VIVOS]
        return max(vivas or ordens, key=lambda o: o["atualizada"]) if ordens else None

    def _selo(self, midia):
        partes = []
        o = self._ordem_de(midia)
        if o:
            partes.append({"na_fila": "na fila", "processando": "processando", "pronto": "melhorada"}.get(
                o["estado"], f"erro: {o.get('motivo', '')[:40]}"))
        o = self._ordem_de(midia, "analise")
        if o:
            partes.append({"na_fila": "leitura na fila", "processando": "lendo com IA", "pronto": "lida com IA"}.get(
                o["estado"], f"erro na leitura: {o.get('motivo', '')[:40]}"))
        return "".join("  ·  " + x for x in partes)

    def _pede_aumento(self, midia):
        m = self._motivo_aumento(midia)
        if m:
            return self.aviso(f"Aumentar qualidade: {m}", COR_CINZA, 4)
        if not self._cria_ordem(midia, "aumento"):
            return self.aviso("Esta foto já está na fila", COR_CINZA)
        pc = self._motivo_pc()
        self.aviso("Na fila para aumentar" + (f" · {pc}: o pedido espera o PC" if pc else ": o PC processa em seguida"),
                   COR_ALERTA if pc else COR_ACENTO, 5)

    def _pede_analise(self, midia):
        if midia.endswith(".mp4"):
            return self.aviso("A leitura com IA é só em fotos", COR_CINZA)
        m = self._motivo_pc(precisa_claude=True)
        if m:
            return self.aviso(f"Analisar com IA: {m}", COR_ALERTA, 5)
        o = self._ordem_de(midia, "analise")
        if o and o["estado"] in fila.VIVOS:
            return self.aviso("Esta foto já está na fila de leitura", COR_CINZA)
        antes = ""
        if self._motivo_aumento(midia) is None and not os.path.exists(placas._base(midia) + "_ia.png") \
                and self._cria_ordem(midia, "aumento"):
            antes = " (aumenta a qualidade antes)"
        if self._cria_ordem(midia, "analise"):
            self.aviso(f"Na fila para leitura com IA{antes}", COR_ACENTO, 5)

    def _apaga_rajada(self, midia):
        """MENU > apagar rajada: a primeira escolha reabre o menu nela e pede OK de novo."""
        g = self.galeria
        pend = g.get("confirma_rajada")
        if not pend or pend[0] != midia or time.monotonic() > pend[1]:
            g["confirma_rajada"] = (midia, time.monotonic() + CONFIRMA_S)
            self.abre_opcoes("galeria_item")
            if self.opcoes and "apagar_rajada" in self.opcoes["lista"]:
                self.opcoes["sel"] = self.opcoes["lista"].index("apagar_rajada")
            return self.aviso("Aperte OK de novo para apagar a rajada", COR_ALERTA, CONFIRMA_S)
        g.pop("confirma_rajada", None)
        rajadas.apaga(midia)
        o = self._ordem_de(midia)
        if o and o["estado"] == "na_fila":
            fila.remove_ordem(o["id"])
        log(f"rajada apagada: {midia}")
        placas.registra_item(midia, f"rajada de {placas.curto(midia)} apagada")
        self.aviso("Rajada apagada", COR_ACENTO)

    def ordem_externa(self, acao, arg):
        """'ordem_pega <id>', 'ordem_pronta <id>' ou 'ordem_erro <id> <motivo>', vindos da Oficina."""
        id_, _, resto = arg.strip().partition(" ")
        o = fila.le(id_) if fila.ID_RE.fullmatch(id_) else None
        if o is None:
            return log(f"{acao}: ordem {id_[:20]!r} não existe")
        try:
            if acao == "ordem_pega":
                fila.muda(id_, "processando")
            elif acao == "ordem_erro":
                motivo = resto.strip()[:120] or "sem motivo"
                fila.muda(id_, "erro", motivo=motivo)
                nome = "aumento" if o["tipo"] == "aumento" else "leitura com IA"
                log(f"{nome} da {o['placa']}/{o['foto']} falhou: {motivo}")
                foto = os.path.join(placas.pasta(o["placa"]), o["foto"])
                placas.registra_item(foto, f"{nome} de {placas.curto(foto)} deu erro: {motivo}")
                self.aviso(f"{nome.capitalize()} da foto {o['foto'][:4]} falhou: {motivo[:50]}", COR_ALERTA, 6)
            elif o["tipo"] == "analise":
                self._analise_pronta(o)
            else:
                self._ordem_pronta(o)
        except (ValueError, OSError) as e:
            return log(f"{acao}: {e}")
        self.desenha()

    def _ordem_pronta(self, o):
        foto = os.path.join(placas.pasta(o["placa"]), o["foto"])
        if not os.path.isfile(foto):
            fila.muda(o["id"], "erro", motivo="a foto não existe mais")
            return log(f"ordem_pronta: {foto} não existe mais")
        try:
            with Image.open(self.RESULTADO_PC + ".png") as im:
                if im.format != "PNG" or max(im.size) > 4096:
                    raise ValueError(f"{im.format} {im.size}")
                im.load()
            with open(self.RESULTADO_PC + ".json", encoding="utf-8") as f:
                rel = json.load(f)
            segundos = float(rel.get("segundos", 0))
            texto = (f"Aumento de resolução {int(rel.get('fator', o['fator']))}x · {int(rel['usados'])}/{int(rel['n'])} "
                     f"quadros · cobertura {float(rel['cobertura']):.0%} · {segundos:.0f} s")
        except (OSError, ValueError, KeyError, TypeError) as e:
            log(f"ordem_pronta: resultado inválido ({e})")
            fila.muda(o["id"], "erro", motivo="resultado inválido")
            return self.aviso(f"Aumento da foto {o['foto'][:4]}: o PC mandou um resultado inválido", COR_ALERTA, 5)
        novo = foto[:-4] + "_ia.png"
        if os.path.exists(novo):
            placas.remove_midia(novo, registrar=False)  # refeito: troca o resultado e a nota antiga
        shutil.copyfile(self.RESULTADO_PC + ".png", novo + ".tmp")
        os.chmod(novo + ".tmp", 0o644)
        os.replace(novo + ".tmp", novo)
        placas.adiciona_nota(novo, texto, registrar=False)
        placas.registra_item(foto, f"{placas.curto(foto)} melhorada com IA em {segundos:.0f} s "
                                   f"({int(rel['usados'])}/{int(rel['n'])} quadros, cobertura {float(rel['cobertura']):.0%})")
        os.sync()
        self._miniaturas.pop(novo, None)
        fila.muda(o["id"], "pronto", segundos=segundos)
        log(f"aumento pronto: {novo} ({texto})")
        self.aviso(f"Foto {o['foto'][:4]} melhorada · {segundos:.0f} s", COR_ACENTO, 4)
        g = self.galeria
        if g is not None and g.get("placa") == o["placa"] and g.get("lista"):
            atual = g["lista"][g["i"]]
            g["lista"] = self._midias_placa(o["placa"])
            g["i"] = g["lista"].index(atual) if atual in g["lista"] else min(g["i"], len(g["lista"]) - 1)

    def _analise_pronta(self, o):
        foto = os.path.join(placas.pasta(o["placa"]), o["foto"])
        if not os.path.isfile(foto):
            fila.muda(o["id"], "erro", motivo="a foto não existe mais")
            return log(f"leitura pronta: {foto} não existe mais")
        try:
            if os.path.getsize(self.ANALISE_PC) > self.ANALISE_MAX:
                raise ValueError("grande demais")
            with open(self.ANALISE_PC, encoding="utf-8") as f:
                dados = json.load(f)
            texto = placas.adiciona_analise(foto, dados)
        except (OSError, ValueError) as e:
            log(f"leitura pronta: resultado inválido ({e})")
            fila.muda(o["id"], "erro", motivo="resultado inválido")
            return self.aviso(f"Leitura da foto {o['foto'][:4]}: o PC mandou um resultado inválido", COR_ALERTA, 5)
        segundos = dados.get("segundos", 0)
        fila.muda(o["id"], "pronto", segundos=segundos if isinstance(segundos, (int, float)) else 0)
        os.sync()
        log(f"leitura pronta: {foto}: {texto}")
        self.aviso(f"Leitura {o['foto'][:4]}: {texto}"[:80], COR_ACENTO, 8)

    def _remove_midia(self, caminho):
        placas.remove_midia(caminho)              # item + original + anotações + notas + miniatura

    def _filtro_como_na_tela(self):
        """Filtro do ffmpeg que reproduz a tela: recorte do zoom/posição, brilho e volta a 640x480."""
        x0, y0, cw, ch = self._recorte()
        cw, ch = int(cw) & ~1, int(ch) & ~1
        W, H = self._dims()
        f = [] if (cw, ch) == (W, H) else [f"crop={cw}:{ch}:{x0}:{y0}", f"scale={W}:{H}:flags=lanczos"]
        desloc = (self.conf.get("brilho", 50) - 50) * 12 // 5
        if desloc:
            f.insert(0, f"lutyuv=y=clip(val+({desloc})\\,0\\,255)")   # vírgulas escapadas para o ffmpeg
        return ",".join(f) or "null"

    def apaga_ultima(self):
        if self.ultima_foto and os.path.exists(self.ultima_foto):
            self._remove_midia(self.ultima_foto)
            self.aviso(f"Apagada: {os.path.basename(self.ultima_foto)}", COR_ALERTA)
            self.ultima_foto = None
        else:
            self.aviso("Nenhuma foto recente para apagar", COR_ALERTA)

    # ---------- pedidos do PC (servidor MCP)
    FOTO_PC = "/data/mcp-foto.png"
    ITEM_RE = re.compile(r"\d{4}[\w-]*\.(png|mp4)")
    # Laplaciano 3x3, o mesmo do cv2.Laplacian do servidor MCP. Com scale=4 o resultado cabe em 0..255
    # (só passaria de |508|), e a variância volta à escala do PC multiplicando por 16.
    LAPLACIANO = ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=4, offset=128)
    FOCO_W, FOCO_H, FOCO_Y = 460, 64, 84         # barra do assistente de foco na camada de avisos
    FOCO_PADRAO = [0.35, 0.35, 0.65, 0.65]       # região quando o assistente é ligado pelo controle

    def troca_foto_processada(self, nome):
        """Troca a última foto pela versão processada no PC (recorte, realce, giro, média...).
        O quadro original inteiro, em .originais/, fica como a estação gravou."""
        alvo = self.ultima_foto
        if not alvo or os.path.basename(alvo) != nome or not alvo.endswith(".png"):
            return log(f"foto_processada: {nome} não é a última foto")
        try:
            with Image.open(self.FOTO_PC) as im:
                if im.format != "PNG" or max(im.size) > 4096:
                    raise ValueError(f"{im.format} {im.size}")
                im.load()
        except (OSError, ValueError) as e:
            return log(f"foto_processada: arquivo inválido ({e})")
        tmp = alvo + ".tmp"
        shutil.copyfile(self.FOTO_PC, tmp)
        os.chmod(tmp, 0o644)
        os.replace(tmp, alvo)
        os.sync()
        self._miniaturas.pop(alvo, None)
        log(f"foto processada pelo PC: {alvo}")

    def _midia_externa(self, caminho):
        """'<placa>/<arquivo>' vindo do PC -> caminho do item na galeria, ou None se inválido."""
        placa, _, arquivo = caminho.partition("/")
        midia = os.path.join(placas.pasta(placa), arquivo)
        if placas.nome_valido(placa) != placa or not self.ITEM_RE.fullmatch(arquivo) or not os.path.isfile(midia):
            log(f"item inválido vindo do PC: {caminho}")
            return None
        return midia

    def nota_externa(self, acao, arg):
        """'nota_editar <placa>/<arquivo> <k> <texto>' ou 'nota_apagar <placa>/<arquivo> <k>', pelas
        mesmas funções do placas.py que o controle usa."""
        partes = arg.split(maxsplit=2)
        midia = self._midia_externa(partes[0]) if len(partes) >= 2 else None
        if midia is None or not partes[1].isdigit():
            return log(f"{acao}: campos inválidos")
        k = int(partes[1])
        if acao == "nota_editar":
            if len(partes) < 3 or not partes[2].strip():
                return log("nota_editar: falta o texto")
            placas.edita_nota(midia, k, partes[2].strip()[:500])
            log(f"nota {k} editada pelo PC em {midia}")
            self.aviso(f"Nota {k} corrigida pelo PC", COR_ACENTO, 3)
            self._atualiza_menu_notas(midia)
        else:
            self._apaga_nota(midia, k)

    def anota_externo(self, arg):
        """'<placa>/<arquivo> <x|-> <y|-> <texto>': pino (só em foto) e nota de texto, pelo placas.py,
        no mesmo formato das notas feitas pelo controle."""
        partes = arg.split(maxsplit=3)
        if len(partes) < 4:
            return log("anotar: faltam campos")
        caminho, sx, sy, texto = partes
        placa, _, arquivo = caminho.partition("/")
        midia = self._midia_externa(caminho)
        if midia is None:
            return
        pino = None
        if sx != "-" or sy != "-":
            x, y = float(sx), float(sy)
            if not (0 <= x <= 1 and 0 <= y <= 1) or not midia.endswith(".png"):
                return log(f"anotar: pino inválido {sx} {sy} em {arquivo}")
            pino = placas.adiciona_pino(midia, x, y)
        k = placas.adiciona_nota(midia, texto.strip()[:500], pino=pino)
        log(f"anotação do PC: {caminho} nota {k}" + (f", pino {pino}" if pino else ""))
        self.aviso(f"Nota {k} em {placa}/{arquivo[:4]}" + (f" · pino {pino}" if pino else ""), COR_ACENTO, 3)

    @staticmethod
    def _le_regiao(valores):
        r = [float(v) for v in valores]
        if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
            raise ValueError(f"região inválida: {valores}")
        return r

    def mostra_regiao(self, arg):
        p = arg.split()
        r = self._le_regiao(p[:4])
        seg = min(60.0, max(1.0, float(p[4]))) if len(p) > 4 else 5.0
        self.regiao = (r, time.monotonic() + seg)
        self.desenha()

    def _regiao_na_tela(self, r):
        """Região relativa à imagem da tela -> retângulo na camada de avisos."""
        vx, vy, vw, vh = self._area_video()
        return [vx + r[0] * vw, vy + r[1] * vh, vx + r[2] * vw, vy + r[3] * vh]

    def alterna_foco(self, arg=None):
        p = (arg or "").split()
        ligar = p[0] == "ligar" if p else self.foco is None
        if not ligar:
            if self.foco is not None:
                self.foco = None
                self.aviso("Assistente de foco desligado", COR_CINZA)
            return
        r = self._le_regiao(p[1:5]) if len(p) >= 5 else list(self.FOCO_PADRAO)
        self.foco = {"r": r, "atual": 0.0, "max": 0.0, "vista": None}
        t = getattr(self, "_foco_t", None)
        if t is None or not t.is_alive():
            self._foco_t = threading.Thread(target=self.loop_foco, daemon=True)
            self._foco_t.start()
        self.aviso("Foco: ajuste até a barra chegar na marca", COR_ACENTO, 3)

    def _nitidez(self, q, r):
        """Variância do Laplaciano no plano Y do quadro cru, na região r (relativa à tela)."""
        W, H = self._dims()
        x0, y0, cw, ch = self._recorte()
        a, b = int(x0 + r[0] * cw), int(y0 + r[1] * ch)
        c, d = int(x0 + r[2] * cw), int(y0 + r[3] * ch)
        if c - a < 8 or d - b < 8:
            return 0.0
        # 1 px de margem: na borda o filtro do Pillow copia o pixel original, e essa borda sai depois
        m = (max(a - 1, 0), max(b - 1, 0), min(c + 1, W), min(d + 1, H))
        y = Image.frombytes("L", (W, H), q[:W * H]).crop(m).filter(self.LAPLACIANO)
        y = y.crop((1, 1, y.width - 1, y.height - 1))
        # x16 desfaz o scale=4; (255/219)² é o ganho do Y "limitado" (16-235) para o RGB do PNG que o
        # PC mede, então a barra fica na mesma escala do 'medir' com zoom 1
        return ImageStat.Stat(y).var[0] * 16 * (255 / 219) ** 2

    def loop_foco(self):
        """~4 vezes por segundo: nitidez da região e só a barra redesenhada (2-3 ms na box; o
        redesenho inteiro da camada custa ~35 ms). O máximo zera quando o zoom ou a posição mudam."""
        while self.rodando:
            f = self.foco
            if f is None:
                return
            q = self.ultimo_quadro
            if q is not None and self.camera_ok:
                vista = (self.zoom_i, tuple(round(c, 4) for c in self.centro))
                if vista != f["vista"]:
                    f["vista"], f["max"] = vista, 0.0
                f["atual"] = self._nitidez(q, f["r"])
                f["max"] = max(f["max"], f["atual"])
                self._atualiza_barra_foco()
            time.sleep(0.25)

    def _foco_visivel(self):
        return (self.foco is not None and self.galeria is None and self.tela_ligada and not self.opcoes
                and not self.ajuda and self.teclado is None and self.aprendendo is None)

    def _imagem_barra_foco(self):
        f = self.foco
        img = Image.new("RGBA", (self.FOCO_W, self.FOCO_H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, self.FOCO_W - 1, self.FOCO_H - 1], radius=10, fill=COR_FUNDO)
        d.text((14, self.FOCO_H // 2), "foco", font=self.f_peq, fill=COR_TEXTO, anchor="lm")
        x0, x1, y0, y1 = 70, self.FOCO_W - 110, 20, self.FOCO_H - 20
        escala = max(f["max"] * 1.15, 1.0)
        perto = f["max"] > 0 and f["atual"] >= 0.9 * f["max"]
        d.rectangle([x0, y0, x1, y1], fill=(60, 66, 74, 255))
        d.rectangle([x0, y0, x0 + (x1 - x0) * min(f["atual"] / escala, 1), y1],
                    fill=COR_ACENTO if perto else COR_ALERTA)
        xm = x0 + (x1 - x0) * f["max"] / escala
        d.line([xm, y0 - 8, xm, y1 + 8], fill=COR_TEXTO, width=3)
        d.text((self.FOCO_W - 14, self.FOCO_H // 2), f"{f['atual']:.0f}", font=self.f_peq, fill=COR_TEXTO,
               anchor="rm")
        return img

    def _pos_barra_foco(self):
        return (OV_W - self.FOCO_W) // 2, self.FOCO_Y

    def _atualiza_barra_foco(self):
        """Escreve só a área da barra na memória da camada de avisos."""
        with self.trava:
            if not self._foco_visivel():
                return
            self._escreve_area(self._imagem_barra_foco(), *self._pos_barra_foco())

    def _desenha_regioes(self, img, d):
        """Retângulo pedido pelo PC, o painel da rajada e, com o assistente de foco, a região e a barra."""
        r = self._rajada
        if r is not None and r["msg"]:
            img.alpha_composite(self._imagem_painel_rajada(r), ((OV_W - self.RAJADA_W) // 2, self.RAJADA_Y))
        if self.galeria is not None:
            return
        agora = time.monotonic()
        if self.regiao and self.regiao[1] <= agora:
            self.regiao = None
        if self.regiao:
            d.rectangle(self._regiao_na_tela(self.regiao[0]), outline=(255, 210, 0, 255), width=3)
        if self._foco_visivel():
            d.rectangle(self._regiao_na_tela(self.foco["r"]), outline=(236, 239, 242, 170), width=2)
            img.alpha_composite(self._imagem_barra_foco(), self._pos_barra_foco())

    # ---------- painel frontal e tarefas periódicas
    def loop_periodico(self):
        self._painel_atual = None
        while self.rodando:
            agora = time.monotonic()
            if agora >= getattr(self, "_proximo_hdmi", 0):
                self._proximo_hdmi = agora + 2
                try:
                    self._confere_cabo_hdmi()
                except OSError as e:
                    log(f"tela: cabo HDMI: {e}")
            p = self.pendente_tela
            if p is not None:
                if agora >= p["expira"]:
                    self.reverte_tela()
                elif int(agora * 2) % 2 == 0:
                    self.desenha()                       # contagem regressiva da confirmação
            g = self.gravacao
            if g is not None and g.segundos() > GRAVACAO_MAX_S:
                log("gravação chegou ao limite de tempo")
                self.executa("gravar")
                g = None
            if self.painel_msg and self.painel_msg[1] > agora:
                texto = self.painel_msg[0]
            elif g is not None:
                s = int(g.segundos())
                texto = f"{s // 60 % 100:02d}{s % 60:02d}1"   # tempo de gravação, com o ícone aceso
            elif hora_valida():
                texto = time.strftime("%H%M") + "0"       # relógio, sem ícone de rede
            else:
                n = len(self._fotos_placa())
                texto = f"F{n % 1000:03d}"
            if not self.tela_ligada:
                texto = "----"                          # tela desligada: display da frente apagado
            if texto != self._painel_atual:
                self._escreve_painel(texto)
                self._painel_atual = texto
            if agora >= getattr(self, "_proxima_orfa", 0):
                self._proxima_orfa = agora + 30
                try:
                    if fila.reabre_orfas(time.time()):
                        log("aumento: ordem parada em 'processando' voltou para a fila")
                        self.desenha()
                except (OSError, ValueError) as e:
                    log(f"fila: {e}")
            limpo = getattr(self, "_aviso_limpo", None)
            if limpo and limpo[1] <= agora:
                self._aviso_limpo = None
                self.desenha()
            elif any(a[2] <= agora for a in self.avisos) or (self.regiao and self.regiao[1] <= agora):
                self.desenha()
            elif self.teclado is not None and self.teclado.get("foco") == "campo":
                self.desenha()            # faz a letra escolhida piscar
            elif g is not None and int(g.segundos()) != getattr(self, "_rec_s", -1):
                self._rec_s = int(g.segundos())
                if self.ocultar < 2:
                    self.desenha()        # atualiza o tempo do REC na tela
            if agora - getattr(self, "_lixeira_t", -1e9) > 3600:     # esvazia a lixeira de hora em hora
                self._lixeira_t = agora
                for n in placas.esvazia_lixeira():
                    log(f"lixeira: {n} apagada de vez")
            self.grava_estado()
            time.sleep(0.5)

    def grava_estado(self):
        f = self.foco
        estado = {"placa": self.conf["placa"], "zoom": ZOOMS[self.zoom_i], "congelado": self.congelado,
                  "reticula": self.conf.get("reticula"), "camera": self.camera_ok, "fps": round(self.fps, 1),
                  "ultima_foto": self.ultima_foto, "hora_valida": hora_valida(), "brilho": self.conf.get("brilho"),
                  "gravando": self.gravacao.destino if self.gravacao else None,
                  "galeria": self.galeria is not None, "comparar": self.comparar,
                  "ocultar": {"ao_vivo": self.ocultar, "galeria": self._nivel_ocultar() if self.galeria else None},
                  "rotacao": self.conf.get("rotacao", 0), "quadro": "{}x{}".format(*self._dims()),
                  "pc": self.estado_pc(),
                  "tela_png": getattr(self, "_tela_png_t", None),
                  "saida": getattr(self, "_saida", None),
                  "fora_da_tela": getattr(self, "_fora_da_tela", 0),
                  "tela": {**self.tela_atual, "logica": [OV_W, OV_H], "fisica": list(self._tela_fisica()),
                           "edid": getattr(self, "edid", None),
                           "pendente": self.pendente_tela and max(0, round(self.pendente_tela["expira"] - time.monotonic(), 1))},
                  "menu": self.opcoes and {"ctx": self.opcoes["ctx"], "lista": self.opcoes["lista"],
                                           "sel": self.opcoes["sel"], "topo": self.opcoes.get("topo", 0)},
                  "ia_armado": self._ia_armado and self._ia_armado["acao"],
                  "teclado": self.teclado and {"modo": self.teclado.get("modo"), "txt": self.teclado["txt"]},
                  "foco": f and {"recorte": f["r"], "atual": round(f["atual"]), "max": round(f["max"])},
                  "rajada": self._rajada and self._rajada["estado"]}
        try:
            with open(ESTADO + ".tmp", "w") as f:
                json.dump(estado, f, ensure_ascii=False)
            os.replace(ESTADO + ".tmp", ESTADO)
        except OSError:
            pass

    # ---------- comandos externos (ADB / integração)
    def loop_comandos(self):
        if not os.path.exists(FIFO):
            os.mkfifo(FIFO, 0o620)
        os.chown(FIFO, 0, 2000)        # o usuário shell do adbd (grupo 2000) pode escrever
        os.chmod(FIFO, 0o620)
        while self.rodando:
            with open(FIFO) as f:
                for linha in f:
                    partes = linha.strip().split(maxsplit=1)
                    if partes and partes[0] == "oficina_viva":      # a cada 3 s: sem log nem trava
                        self.sinal_oficina(partes[1] if len(partes) > 1 else "")
                        continue
                    if partes:
                        log(f"comando: {linha.strip()}")
                        try:
                            self.executa(partes[0], partes[1] if len(partes) > 1 else None)
                        except Exception as e:  # noqa: BLE001
                            log(f"comando falhou: {e}")

    # ---------- início
    def _garante_registros(self):
        for p in placas.lista():
            try:
                if placas.garante_registro(p["nome"]):
                    log(f"registro iniciado: {p['nome']}")
            except OSError as e:
                log(f"registro de {p['nome']}: {e}")

    def roda(self):
        self._desliga_outras_camadas()
        self._led(self.conf.get("led", self.LED_PADRAO))
        self.inicia_saida()
        self.desenha()
        self.configura_video()
        self.configura_overlay()
        self.aplica_brilho()
        for alvo in (self.loop_video, self.loop_entradas, self.loop_periodico, self.loop_comandos):
            threading.Thread(target=alvo, daemon=True).start()
        log("estação iniciada")
        threading.Thread(target=self._aquece_voz, daemon=True).start()
        threading.Thread(target=self._garante_registros, daemon=True).start()
        while self.rodando:
            time.sleep(1)


if __name__ == "__main__":
    os.environ["TZ"] = "<-03>3"   # horário de Brasília, sem horário de verão
    time.tzset()
    Estacao().roda()
