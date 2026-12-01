"""Pareia com o controle remoto (BLE) e explora o GATT dele, pela pilha Bumble sobre a serial.

- conecta SÓ no endereço dado e pareia (LE Secure Connections se ele aceitar), com bonding;
  chaves em /etc/estacao/bt-chaves.json
- lista serviços/características (dump em /etc/estacao/bt-gatt.txt), lê o que for legível
  (inclui o Report Map do HID)
- assina todas as notificações e registra o que chega em /var/log/bt-notif.log, com instruções na TV
Uso (root): python3 bt_parear.py F0:8C:CA:5B:07:7F [segundos_de_registro]
"""
import asyncio, sys, time
sys.path.insert(0, '/usr/local/sbin'); sys.path.insert(0, '/opt/bumble')
from bt_escuta import energia, sem_reset
from bumble.device import Device, Peer
from bumble.hci import Address
from bumble.keys import JsonKeyStore
from bumble.pairing import PairingConfig, PairingDelegate
from bumble.transport import open_transport
from bumble.snoop import create_snooper
from bumble import hci

ALVO = Address(sys.argv[1], Address.PUBLIC_DEVICE_ADDRESS)
DURACAO = int(sys.argv[2]) if len(sys.argv) > 2 else 60
LOG = open('/var/log/bt-notif.log', 'a', buffering=1)
DUMP = open('/etc/estacao/bt-gatt.txt', 'w', buffering=1)

def tv(msg):
    try:
        with open('/run/estacao.cmd', 'w') as f: f.write('texto ' + msg + '\n')
    except OSError: pass

def p(*a):
    print(*a, flush=True); print(*a, file=DUMP)

async def main():
    endereco = open('/etc/estacao/bt-endereco').read().strip()
    global _snoop_ctx                       # a referência precisa sobreviver, senão o arquivo fecha
    _snoop_ctx = create_snooper('btsnoop:file:/var/log/bt-hci.snoop')
    snooper = _snoop_ctx.__enter__()
    async with await open_transport('serial:/dev/ttyS1,115200,rtscts') as (fonte, destino):
        dev = Device.with_hci('Lab Arthur', Address(endereco), fonte, destino)
        dev.host.snooper = snooper
        dev.keystore = JsonKeyStore(namespace='lab-arthur', filename='/etc/estacao/bt-chaves.json')
        dev.pairing_config_factory = lambda conn: PairingConfig(
            sc=True, mitm=False, bonding=True,
            delegate=PairingDelegate(io_capability=PairingDelegate.NO_OUTPUT_NO_INPUT))
        orig = dev.host.reset
        dev.host.reset = lambda driver_factory=None: orig(driver_factory=sem_reset)
        await dev.power_on()
        # Espera o controle anunciar (modo de pareamento) e só então conecta
        visto = asyncio.Event()
        def anuncio(a):
            if str(a.address).split('/')[0] == str(ALVO).split('/')[0]:
                visto.set()
        dev.on('advertisement', anuncio)
        conn = None
        for tentativa, legado in ((1, False), (2, True), (3, True)):
            tv('Segure OK + VOLTAR no controle (pareamento)')
            await dev.start_scanning(active=False, filter_duplicates=False)
            p(f'tentativa {tentativa}: esperando o controle anunciar ...')
            visto.clear()
            try:
                await asyncio.wait_for(visto.wait(), 60)
            except asyncio.TimeoutError:
                p('controle não apareceu em 60 s'); await dev.stop_scanning(); continue
            await dev.stop_scanning()
            if legado:   # força o LE_Create_Connection clássico (a ROM pode não cumprir o estendido)
                orig_sup = dev.host.supports_command
                dev.host.supports_command = lambda op, o=orig_sup: False if op == hci.HCI_LE_EXTENDED_CREATE_CONNECTION_COMMAND else o(op)
            tv('Bluetooth: conectando no controle...')
            p(f'visto; conectando ({"legado" if legado else "estendido"}) ...')
            try:
                conn = await dev.connect(ALVO, timeout=15)
                break
            except Exception as e:  # noqa: BLE001
                p(f'conexão falhou: {e!r}')
        if conn is None:
            tv('Bluetooth: não conectou'); return
        p(f'conectado: handle {conn.handle}')
        try:
            await conn.pair()
            p('pareado e cifrado:', conn.is_encrypted, '| chaves salvas')
        except Exception as e:  # noqa: BLE001
            p('pareamento falhou:', repr(e))
        tv('Controle conectado e pareado')
        peer = Peer(conn)
        try:
            p('MTU:', await peer.request_mtu(247))
        except Exception as e:  # noqa: BLE001
            p('MTU não negociado:', e)
        await peer.discover_services()
        notificaveis = []
        for s in peer.services:
            p(f'\nSERVIÇO {s.uuid}  (handles {s.handle}..{s.end_group_handle})')
            await s.discover_characteristics()
            for c in s.characteristics:
                await c.discover_descriptors()
                props = str(c.properties)
                valor = ''
                if 'READ' in props:
                    try:
                        v = await c.read_value()
                        valor = v.hex() if isinstance(v, (bytes, bytearray)) else repr(v)
                    except Exception as e:  # noqa: BLE001
                        valor = f'(erro leitura: {e})'
                p(f'  CARAC {c.uuid} h={c.handle} props={props} valor={valor[:300]}')
                for d in c.descriptors:
                    try:
                        dv = (await d.read_value()).hex()
                    except Exception:  # noqa: BLE001
                        dv = '?'
                    p(f'      desc {d.type} h={d.handle} = {dv}')
                if 'NOTIFY' in props or 'INDICATE' in props:
                    notificaveis.append((s.uuid, c))
        t0 = time.monotonic()
        for su, c in notificaveis:
            def cb(valor, c=c, su=su):
                LOG.write(f'{time.monotonic() - t0:8.3f} h={c.handle} {c.uuid} {bytes(valor).hex()}\n')
            try:
                await c.subscribe(cb)
                p(f'assinado: h={c.handle} {c.uuid} (serviço {su})')
            except Exception as e:  # noqa: BLE001
                p(f'falha ao assinar h={c.handle}: {e}')
        LOG.write(f'--- {time.strftime("%F %T")} início do registro\n')
        roteiro = [(0, 'Aperte devagar: OK, setas, VOLTAR, HOME'), (15, 'Aperte TV, lampada e numeros'),
                   (30, 'SEGURE o MICROFONE e fale uma frase'), (42, 'Solte. Agora segure MIC e fale de novo'),
                   (52, 'Solte e espere'), (DURACAO, 'Fim do registro do controle')]
        for seg, msg in roteiro:
            await asyncio.sleep(max(0, seg - (time.monotonic() - t0)))
            tv(msg); LOG.write(f'{time.monotonic() - t0:8.3f} >> {msg}\n')
        await conn.disconnect()
    p('fim')

if __name__ == '__main__':
    energia(True)
    try:
        asyncio.run(main())
    finally:
        energia(False); print('rádio desligado', flush=True)
