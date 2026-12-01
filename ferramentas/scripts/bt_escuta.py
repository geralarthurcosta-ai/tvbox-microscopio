"""Escuta passiva de anúncios BLE com o Barrot BR8052 da box, pela pilha Bumble (sem a pilha do kernel).

Varredura PASSIVA: a box só recebe, não transmite nada (nem pedido de scan).
Uso (root, por causa da energia do rádio e da serial): python3 bt_escuta.py [segundos]
"""
import asyncio, sys, time
sys.path.insert(0, '/opt/bumble')
from bumble.device import Device
from bumble.hci import Address
from bumble.transport import open_transport
from bumble.core import AdvertisingData

RF = '/sys/class/rfkill/rfkill0/state'
WL = '/sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state'

class SemReset:
    """'Driver' que não faz nada: evita o HCI_Reset, que derruba a ROM do Barrot."""
    def __init__(self, host): self.host = host
    async def init_controller(self): self.host.ready = True

async def sem_reset(host): return SemReset(host)

def energia(on):
    """Liga/desliga o rádio. Ao ligar, desliga antes: sem HCI_Reset (que derruba a ROM do Barrot),
    cortar a energia é o único jeito de zerar conexões que ficaram presas no chip."""
    if on:
        open(RF, 'w').write('0'); open(WL, 'w').write('0'); time.sleep(0.5)
        open(WL, 'w').write('1'); time.sleep(0.3); open(RF, 'w').write('1'); time.sleep(1.0)
    else:
        open(RF, 'w').write('0'); open(WL, 'w').write('0')

async def main(segundos):
    vistos = {}
    endereco = open('/etc/estacao/bt-endereco').read().strip()
    async with await open_transport('serial:/dev/ttyS1,115200,rtscts') as (fonte, destino):
        dev = Device.with_hci('Lab Arthur', Address(endereco), fonte, destino)
        orig = dev.host.reset
        dev.host.reset = lambda driver_factory=None: orig(driver_factory=sem_reset)
        await dev.power_on()
        v = dev.host.local_version
        print(f'controlador pronto: HCI {v.hci_version} fabricante 0x{v.company_identifier:04x}; endereço {endereco}', flush=True)

        def anuncio(a):
            chave = str(a.address)
            nome = a.data.get(AdvertisingData.COMPLETE_LOCAL_NAME) or a.data.get(AdvertisingData.SHORTENED_LOCAL_NAME)
            aparencia = a.data.get(AdvertisingData.APPEARANCE)
            uuids = (a.data.get(AdvertisingData.COMPLETE_LIST_OF_16_BIT_SERVICE_CLASS_UUIDS) or []) + \
                    (a.data.get(AdvertisingData.INCOMPLETE_LIST_OF_16_BIT_SERVICE_CLASS_UUIDS) or [])
            fab = a.data.get(AdvertisingData.MANUFACTURER_SPECIFIC_DATA)
            novo = chave not in vistos
            vistos[chave] = (nome, aparencia, a.rssi)
            if novo or nome:
                print(f'{time.strftime("%H:%M:%S")} {chave:24s} rssi {a.rssi:4d} conect={a.is_connectable} '
                      f'nome={nome!r} aparência={aparencia} uuids={[str(u) for u in uuids]} fab={fab!r}', flush=True)
        dev.on('advertisement', anuncio)
        await dev.start_scanning(active=False, filter_duplicates=False)
        await asyncio.sleep(segundos)
        await dev.stop_scanning()
    print(f'fim: {len(vistos)} dispositivos distintos', flush=True)

if __name__ == '__main__':
    energia(True)
    try:
        asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 60))
    finally:
        energia(False)
        print('rádio desligado', flush=True)
