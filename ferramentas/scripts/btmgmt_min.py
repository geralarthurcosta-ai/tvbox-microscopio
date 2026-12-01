"""Cliente mínimo da interface de gerência do Bluetooth do kernel (mgmt), sem bluetoothd.

Uso: btmgmt_min.py info | fecha <endereço-estático> | liga | desliga
'fecha' aplica: power off, BR/EDR off, LE on, não conectável, não descobrível, sem anúncio,
bondable on, endereço estático. O 'btmgmt' do BlueZ trava sem terminal, por isso este cliente.
"""
import socket, struct, sys

AF_BLUETOOTH, BTPROTO_HCI, HCI_CHANNEL_CONTROL, IDX = 31, 1, 3, 0

def abre():
    s = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, BTPROTO_HCI)
    s.bind((0xFFFF, HCI_CHANNEL_CONTROL))       # (dispositivo HCI_DEV_NONE, canal de controle)
    s.settimeout(5)
    return s

def cmd(s, op, dados=b'', idx=IDX):
    s.send(struct.pack('<HHH', op, idx, len(dados)) + dados)
    while True:
        r = s.recv(1024)
        ev, ridx, ln = struct.unpack_from('<HHH', r)
        if ev in (1, 2):                         # Command Complete / Command Status
            rop, st = struct.unpack_from('<HB', r, 6)
            if rop == op:
                return st, r[9:]

CONFIG = {0x0001: 'powered', 0x0002: 'connectable', 0x0004: 'fast-conn', 0x0008: 'discoverable',
          0x0010: 'bondable', 0x0020: 'link-security', 0x0040: 'ssp', 0x0080: 'br/edr', 0x0100: 'hs',
          0x0200: 'le', 0x0400: 'advertising', 0x0800: 'secure-conn', 0x1000: 'debug-keys',
          0x2000: 'privacy', 0x4000: 'configuration', 0x8000: 'static-addr'}

def info(s):
    st, d = cmd(s, 0x0004)
    if st: print('read info status', st); return
    addr = ':'.join('%02X' % b for b in reversed(d[0:6]))
    ver, fab, sup, cur = struct.unpack_from('<BHII', d, 6)
    print(f'endereço {addr}  versão {ver}  fabricante 0x{fab:04x}')
    print('suportado:', ' '.join(n for b, n in CONFIG.items() if sup & b))
    print('ATUAL    :', ' '.join(n for b, n in CONFIG.items() if cur & b))

def main():
    s = abre()
    st, d = cmd(s, 0x0001, idx=0xFFFF)
    print('mgmt versão %d.%d' % struct.unpack_from('<BH', d))
    acao = sys.argv[1] if len(sys.argv) > 1 else 'info'
    um, zero = b'\x01', b'\x00'
    passos = []
    if acao == 'fecha':
        a = bytes(reversed(bytes.fromhex(sys.argv[2].replace(':', ''))))
        passos = [('power off', 0x0005, zero), ('br/edr off', 0x002A, zero), ('le on', 0x000D, um),
                  ('connectable off', 0x0007, zero), ('discoverable off', 0x0006, zero + b'\x00\x00'),
                  ('advertising off', 0x0029, zero), ('bondable on', 0x0009, um),
                  ('static addr', 0x002B, a), ('power on', 0x0005, um)]
    elif acao == 'liga':
        passos = [('power on', 0x0005, um)]
    elif acao == 'desliga':
        passos = [('power off', 0x0005, zero)]
    for nome, op, dados in passos:
        st, _ = cmd(s, op, dados)
        print(f'  {nome:18s} {"ok" if st == 0 else "status 0x%02x" % st}')
    info(s)

main()
