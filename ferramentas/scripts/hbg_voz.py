"""Converte o áudio de voz do controle HBG (HIGHTV UP+ RCU) em SBC padrão.

Formato descoberto por engenharia reversa da libhbgdecode.so (Android original da box):
- cada notificação do relatório HID 0x1E tem 60 bytes = UM quadro SBC sem o cabeçalho de 4 bytes;
- os 60 bytes vêm em 3 pedaços de 20, cada um embaralhado (DecryptionSBC2: chave fixa 0x32 e
  tabela de permutação);
- parâmetros fixos no decodificador deles: 16 kHz, mono, 16 blocos, 8 sub-bandas, loudness, bitpool 28.
Este módulo desembaralha, recoloca o cabeçalho (9C 31 1C + CRC-8) e devolve quadros SBC de 64 bytes,
que qualquer decodificador SBC aceita (ex.: ffmpeg -f sbc).
"""
CHAVE = 0x32
TABELA = [0, 12, 13, 3, 4, 9, 10, 11, 16, 17, 18, 19, 5, 6, 14, 15, 1, 2, 7, 8]
CABECALHO = bytes([0x31, 0x1C])     # 16 kHz | 16 blocos | mono | loudness | 8 sub-bandas ; bitpool 28


def desembaralha(q: bytes, chave: int = CHAVE) -> bytes:
    b = bytearray(q[:20])
    for i in range(19, 0, -1):
        b[TABELA[i]] = ((b[TABELA[i]] + b[TABELA[i - 1]]) & 0xFF) ^ (i ^ chave)
    b[0] = ((b[0] - 0x3E) & 0xFF) ^ chave
    return bytes(b)


def crc8_sbc(dados: bytes, nbits: int) -> int:
    """CRC-8 do SBC (polinômio 0x1D, inicial 0x0F) sobre os primeiros nbits, MSB primeiro."""
    crc = 0x0F
    for i in range(nbits):
        bit = (dados[i // 8] >> (7 - i % 8)) & 1
        top = (crc >> 7) & 1
        crc = (crc << 1) & 0xFF
        if top ^ bit:
            crc ^= 0x1D
    return crc


def pacote_para_sbc(p: bytes) -> bytes:
    corpo = b''.join(desembaralha(p[k:k + 20]) for k in (0, 20, 40))
    # CRC cobre os bytes 1-2 do cabeçalho e os fatores de escala (8 sub-bandas x 4 bits, mono)
    crc = crc8_sbc(CABECALHO + corpo[:4], 16 + 32)
    return b'\x9c' + CABECALHO + bytes([crc]) + corpo


if __name__ == '__main__':
    import sys
    raj, at, ult = [], [], None
    for l in open(sys.argv[1]):
        t, h = l.split(); t = float(t)
        if ult is not None and t - ult > 0.5: raj.append(at); at = []
        at.append(bytes.fromhex(h)); ult = t
    raj.append(at)
    for n, r in enumerate(raj):
        open(f'voz_{n}.sbc', 'wb').write(b''.join(pacote_para_sbc(p) for p in r))
        print(f'voz_{n}.sbc: {len(r)} quadros')
