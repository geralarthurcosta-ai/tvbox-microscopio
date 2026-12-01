"""Serviço do controle remoto Bluetooth (btrc) da estação de microscópio.

Fala com o rádio Barrot BR8052 pela serial (/dev/ttyS1), usando a pilha Bumble em espaço de
usuário: a pilha Bluetooth do kernel 4.9 não é usada. Aceita SÓ o controle pareado
(endereço e chaves em /etc/estacao). Nada de BR/EDR, nada de anúncio: a box só se conecta ao
controle, nunca o contrário.

- botões (relatórios HID de teclado e de consumo) -> FIFO da estação: "botao <nome>"
- microfone (uso 0x00CF) -> grava os quadros de voz (relatório 0x1E) até o silêncio, converte
  para WAV em /run/voz e avisa a estação: "voz <arquivo> <segundos>"
- bateria e conexão -> /run/btrc.estado (JSON) e avisos na estação

Uso: btrc.py [--depura]   (roda em laço; o init reinicia se cair)
"""
import asyncio
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, '/usr/local/sbin')
sys.path.insert(0, '/opt/bumble')
from bt_escuta import energia, sem_reset          # noqa: E402
from hbg_voz import pacote_para_sbc                # noqa: E402
from bumble.device import Device                   # noqa: E402
from bumble.hci import Address                     # noqa: E402
from bumble.keys import JsonKeyStore               # noqa: E402
from bumble.pairing import PairingConfig, PairingDelegate  # noqa: E402
from bumble.transport import open_transport        # noqa: E402

CONF = '/etc/estacao'
CONTROLE = open(f'{CONF}/bt-controle').read().strip()        # endereço público do controle
FIFO = '/run/estacao.cmd'
ESTADO = '/run/btrc.estado'
VOZ_DIR = '/run/voz'
DEPURA = '--depura' in sys.argv

# Handles GATT do "HIGHTV UP+ RCU" (fixos; levantados com bt_parear.py)
H_CONSUMO, H_VOZ, H_MOUSE, H_TECLADO, H_BATERIA = 48, 52, 56, 60, 16
# Serviço proprietário 0xFFF0 (FFF1, FFF2, FFF4): o controle parece só mandar voz a quem assina
H_FFF = (73, 76, 82)

# Usos HID -> nomes de botão da estação (os mesmos nomes do controle IR)
TECLADO = {0x28: 'ok', 0x52: 'cima', 0x51: 'baixo', 0x50: 'esquerda', 0x4F: 'direita',
           0x1E: '1', 0x1F: '2', 0x20: '3', 0x21: '4', 0x22: '5', 0x23: '6', 0x24: '7',
           0x25: '8', 0x26: '9', 0x27: '0', 0x4B: 'pg+', 0x4E: 'pg-', 0x2A: 'del', 0x65: 'menu'}
CONSUMO = {0x0224: 'voltar', 0x0223: 'home', 0x00E9: 'vol+', 0x00EA: 'vol-', 0x0095: 'tvzinha', 0x0030: 'power',
           0x0069: 'vermelho', 0x006A: 'verde', 0x006C: 'amarelo', 0x006B: 'azul'}
# Modo mouse do controle: botão 1 = OK, botão 2 = VOLTAR; movimento = setas (um passo por toque)
MOUSE_BOTOES = {0x01: 'ok', 0x02: 'voltar'}
USO_MICROFONE = 0x00CF                       # "Voice Command"
SILENCIO_FIM_VOZ = 0.5                       # sem quadros de voz por esse tempo = fim da fala


def log(msg):
    print(f'{time.strftime("%F %T")} {msg}', flush=True)


def estacao(cmd):
    """Manda um comando para a estação sem travar se ela não estiver rodando."""
    try:
        fd = os.open(FIFO, os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(fd, (cmd + '\n').encode())
        finally:
            os.close(fd)
    except OSError:
        pass


class Btrc:
    def __init__(self):
        self.estado = {'conectado': False, 'bateria': None, 'desde': None}
        self.voz = None                      # lista de pacotes durante a fala
        self.voz_ultimo = 0.0
        self.tecla_atual = 0
        self.n_voz = 0

    def grava_estado(self):
        try:
            with open(ESTADO + '.tmp', 'w') as f:
                json.dump(self.estado, f)
            os.replace(ESTADO + '.tmp', ESTADO)
        except OSError:
            pass

    # ---------- relatórios HID
    def teclado(self, v):
        v = bytes(v)
        tecla = v[2] if len(v) > 2 else 0
        if DEPURA:
            log(f'teclado {v.hex()}')
        if tecla and tecla != self.tecla_atual:
            nome = TECLADO.get(tecla)
            if nome:
                estacao(f'botao {nome}')
            else:
                log(f'tecla HID 0x{tecla:02x} sem nome')
        self.tecla_atual = tecla

    def consumo(self, v):
        v = bytes(v)
        uso = int.from_bytes(v[:2], 'little') if len(v) >= 2 else 0
        if DEPURA:
            log(f'consumo {v.hex()}')
        if not uso:
            return
        if uso == USO_MICROFONE:
            if self.voz is None:
                self.voz = []
                self.voz_ultimo = time.monotonic()
                log('microfone: início')
                estacao('ouvindo')               # a tela mostra "Fale agora"
            return
        nome = CONSUMO.get(uso)
        if nome:
            estacao(f'botao {nome}')
        else:
            log(f'uso de consumo 0x{uso:04x} sem nome')

    def mouse(self, v):
        """Relatório de mouse: [botões, dx, dy, roda]. O controle repete o movimento enquanto a
        seta está apertada; vale um passo por toque (o primeiro relatório depois de parado)."""
        v = bytes(v)
        if DEPURA:
            log(f'mouse {v.hex()}')
        if len(v) < 3:
            return
        botoes = v[0]
        dx, dy = int.from_bytes(v[1:2], 'little', signed=True), int.from_bytes(v[2:3], 'little', signed=True)
        if botoes and botoes != getattr(self, 'mouse_botoes', 0) and botoes in MOUSE_BOTOES:
            estacao(f'botao {MOUSE_BOTOES[botoes]}')
        self.mouse_botoes = botoes
        movendo = bool(dx or dy)
        if movendo and not getattr(self, 'mouse_movendo', False):
            if abs(dx) >= abs(dy):
                estacao('botao ' + ('direita' if dx > 0 else 'esquerda'))
            else:
                estacao('botao ' + ('baixo' if dy > 0 else 'cima'))
        self.mouse_movendo = movendo

    def voz_quadro(self, v):
        if self.voz is None:                 # voz sem o aperto anterior: começa assim mesmo
            self.voz = []
            log('microfone: início (sem tecla)')
        self.voz.append(bytes(v))
        self.voz_ultimo = time.monotonic()

    def bateria(self, v):
        self.estado['bateria'] = bytes(v)[0]
        self.grava_estado()

    async def vigia_voz(self):
        """Fecha a gravação quando os quadros param de chegar e converte para WAV."""
        while True:
            await asyncio.sleep(0.1)
            if self.voz is None or time.monotonic() - self.voz_ultimo < SILENCIO_FIM_VOZ:
                continue
            pacotes, self.voz = self.voz, None
            if len(pacotes) < 50:            # menos de 0,4 s: toque acidental
                log(f'microfone: descartado ({len(pacotes)} quadros)')
                estacao('ouvindo fim')
                continue
            os.makedirs(VOZ_DIR, mode=0o750, exist_ok=True)
            base = f'{VOZ_DIR}/fala_{time.strftime("%Y%m%d-%H%M%S")}'
            with open(base + '.sbc', 'wb') as f:
                f.write(b''.join(pacote_para_sbc(p) for p in pacotes))
            # passa-alta de 90 Hz: tira vento e ronco, que só atrapalham o reconhecimento
            r = await asyncio.to_thread(subprocess.run, ['/usr/bin/ffmpeg', '-hide_banner', '-loglevel', 'error',
                                        '-y', '-f', 'sbc', '-i', base + '.sbc', '-af', 'highpass=f=90',
                                        '-ar', '16000', base + '.wav'],
                                        capture_output=True)
            os.remove(base + '.sbc')
            seg = len(pacotes) * 128 / 16000
            if r.returncode == 0:
                log(f'microfone: {seg:.1f} s -> {base}.wav')
                estacao(f'voz {base}.wav {seg:.1f}')
                # guarda só as 20 últimas falas (ficam em RAM)
                falas = sorted(n for n in os.listdir(VOZ_DIR) if n.endswith('.wav'))
                for n in falas[:-20]:
                    os.remove(os.path.join(VOZ_DIR, n))
            else:
                log(f'microfone: erro no ffmpeg: {r.stderr.decode(errors="replace")[:200]}')

    # ---------- conexão
    async def roda(self):
        endereco = open(f'{CONF}/bt-endereco').read().strip()
        async with await open_transport('serial:/dev/ttyS1,115200,rtscts') as (fonte, destino):
            dev = Device.with_hci('Lab Arthur', Address(endereco), fonte, destino)
            dev.keystore = JsonKeyStore(namespace='lab-arthur', filename=f'{CONF}/bt-chaves.json')
            dev.pairing_config_factory = lambda c: PairingConfig(
                sc=True, mitm=False, bonding=True,
                delegate=PairingDelegate(io_capability=PairingDelegate.NO_OUTPUT_NO_INPUT))
            orig = dev.host.reset
            dev.host.reset = lambda driver_factory=None: orig(driver_factory=sem_reset)
            await dev.power_on()
            log(f'rádio pronto (endereço {endereco}); aguardando o controle {CONTROLE}')
            asyncio.create_task(self.vigia_voz())
            alvo = Address(CONTROLE, Address.PUBLIC_DEVICE_ADDRESS)
            while True:
                try:
                    conn = await dev.connect(alvo, timeout=None)   # o rádio conecta quando o controle acordar
                except Exception as e:  # noqa: BLE001
                    log(f'falha ao conectar: {e!r}')
                    await asyncio.sleep(2)
                    continue
                fim = asyncio.get_running_loop().create_future()
                conn.on('disconnection', lambda motivo: fim.done() or fim.set_result(motivo))
                gc = conn.gatt_client
                for h, cb in ((H_TECLADO, self.teclado), (H_CONSUMO, self.consumo), (H_VOZ, self.voz_quadro),
                              (H_MOUSE, self.mouse), (H_BATERIA, self.bateria)):
                    gc.notification_subscribers[h] = {cb}
                for h in H_FFF:
                    gc.notification_subscribers[h] = {lambda v, h=h: log(f'FFF h={h}: {bytes(v).hex()}')}
                async def prepara():
                    try:
                        await conn.encrypt()                     # usa a chave do pareamento salvo
                    except Exception as e:  # noqa: BLE001
                        codigo = getattr(e, 'error_code', None)
                        if codigo != 0x06:                       # só "PIN or Key Missing" pede pareamento novo;
                            raise                                # o resto (ex.: 62, conexão caiu) é só tentar de novo
                        # O controle apagou o pareamento. Como só conectamos no endereço dele, pareamos de novo.
                        log('o controle perdeu o pareamento (código 6); pareando de novo')
                        await conn.pair()
                        log('pareado de novo; chaves atualizadas')
                    for h in (H_TECLADO, H_CONSUMO, H_VOZ, H_MOUSE, H_BATERIA) + H_FFF:
                        await gc.write_value(h + 1, b'\x01\x00', with_response=True)   # CCCD: notificações
                try:
                    await asyncio.wait_for(prepara(), 20)       # nunca esperar para sempre num link que caiu
                    self.estado.update(conectado=True, desde=time.time())
                    self.grava_estado()
                    log('controle conectado e cifrado')
                    estacao('controle conectado')
                except Exception as e:  # noqa: BLE001
                    log(f'erro ao preparar a conexão: {e!r} código {getattr(e, "error_code", "?")}')
                    try:
                        await asyncio.wait_for(conn.disconnect(), 5)
                    except Exception:  # noqa: BLE001
                        pass
                    await asyncio.sleep(3)           # não insistir em laço apertado
                # Espera a desconexão, conferindo de tempos em tempos se a conexão ainda existe
                # (se o aviso de desconexão se perder, o laço não pode ficar parado aqui).
                while not fim.done() and conn.handle in dev.connections:
                    await asyncio.wait([fim], timeout=10)
                motivo = fim.result() if fim.done() else 'sumiu'
                self.estado.update(conectado=False)
                self.grava_estado()
                log(f'controle desconectado (motivo {motivo})')
                estacao('controle desconectado')


if __name__ == '__main__':
    import signal
    # SIGTERM (init, pkill) vira SystemExit para o 'finally' desligar o rádio
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    energia(True)
    try:
        asyncio.run(Btrc().roda())
    finally:
        energia(False)
        log('rádio desligado')
