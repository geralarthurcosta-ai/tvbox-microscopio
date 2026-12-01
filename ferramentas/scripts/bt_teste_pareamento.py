"""Teste guiado: mostra instruções na TV (FIFO da estação) e registra quando um endereço BLE anuncia.

Escuta PASSIVA (não transmite). Uso: python3 bt_teste_pareamento.py F0:8C:CA:5B:07:7F
"""
import asyncio, sys, time
sys.path.insert(0, '/usr/local/sbin'); sys.path.insert(0, '/opt/bumble')
from bt_escuta import energia, sem_reset
from bumble.device import Device
from bumble.hci import Address
from bumble.transport import open_transport

ALVO = sys.argv[1].upper()
ROTEIRO = [(0, 'Teste Bluetooth: NAO toque no controle'), (15, 'Segure o MICROFONE agora (5 s)'),
           (20, 'Solte e espere'), (35, 'Aperte e solte o MICROFONE uma vez'), (40, 'Espere'),
           (55, 'Segure OK + VOLTAR agora (5 s)'), (60, 'Solte e espere'), (75, 'Segure HOME + VOLTAR (5 s)'),
           (80, 'Solte e espere'), (95, 'Fim do teste')]

def tv(msg):
    try:
        with open('/run/estacao.cmd', 'w') as f: f.write('texto ' + msg + '\n')
    except OSError: pass

async def main():
    t0 = time.monotonic(); fase = ['']
    eventos = []
    async with await open_transport('serial:/dev/ttyS1,115200,rtscts') as (fonte, destino):
        dev = Device.with_hci('Lab Arthur', Address(open('/etc/estacao/bt-endereco').read().strip()), fonte, destino)
        orig = dev.host.reset
        dev.host.reset = lambda driver_factory=None: orig(driver_factory=sem_reset)
        await dev.power_on()
        def anuncio(a):
            if str(a.address).split('/')[0].upper() == ALVO:
                eventos.append((time.monotonic() - t0, fase[0], a.rssi, a.is_connectable))
        dev.on('advertisement', anuncio)
        await dev.start_scanning(active=False, filter_duplicates=False)
        t0 = time.monotonic()
        for seg, msg in ROTEIRO:
            await asyncio.sleep(max(0, seg - (time.monotonic() - t0)))
            fase[0] = msg; tv(msg); print(f'{seg:3d}s  >> {msg}', flush=True)
        await dev.stop_scanning()
    # resumo: anúncios do alvo por fase
    por_fase = {}
    for t, f, rssi, c in eventos:
        p = por_fase.setdefault(f, [t, t, 0, rssi]); p[1] = t; p[2] += 1
    print(f'\nanúncios de {ALVO}: {len(eventos)}')
    for f, (ini, fim, n, rssi) in por_fase.items():
        print(f'  {ini:5.1f}s..{fim:5.1f}s  {n:4d} anúncios  rssi {rssi}  durante: {f}')

energia(True)
try:
    asyncio.run(main())
finally:
    energia(False); print('rádio desligado')
