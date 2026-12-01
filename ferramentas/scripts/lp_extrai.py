"""Extrai as partições lógicas (system, vendor, product...) da partição super de uma imagem da eMMC.

Uso: python -I lp_extrai.py <imagem_emmc> <pasta_saida>
Lê a GPT para achar a 'super', depois a metadata do liblp (Android dynamic partitions).
Só lê a imagem; escreve um .img por partição lógica.
"""
import os, struct, sys, uuid

img, saida = sys.argv[1], sys.argv[2]
SETOR = 512
f = open(img, 'rb')

# GPT
f.seek(SETOR)
h = f.read(92)
assert h[:8] == b'EFI PART', 'sem GPT'
ent_lba, n_ent, tam_ent = struct.unpack_from('<QII', h, 72)
f.seek(ent_lba * SETOR)
tabela = f.read(n_ent * tam_ent)
parts = {}
for i in range(n_ent):
    e = tabela[i * tam_ent:(i + 1) * tam_ent]
    if e[:16] == b'\0' * 16:
        continue
    ini, fim = struct.unpack_from('<QQ', e, 32)
    nome = e[56:128].decode('utf-16le').rstrip('\0')
    parts[nome] = (ini, fim)
for n, (a, b) in parts.items():
    print(f'GPT {n:14s} setor {a:>9d} .. {b:>9d}  ({(b - a + 1) * SETOR / 2**20:8.1f} MiB)')
super_ini = parts['super'][0] * SETOR

# Geometria e metadata do liblp
f.seek(super_ini + 4096)
geo = f.read(4096)
magic, tam_struct = struct.unpack_from('<II', geo, 0)
assert magic == 0x616C4467, hex(magic)
meta_max, slots, bloco_logico = struct.unpack_from('<III', geo, 40)
print('geometria: metadata_max', meta_max, 'slots', slots, 'bloco', bloco_logico)
f.seek(super_ini + 4096 + 4096 * 2)          # primeira cópia da metadata (slot 0)
meta = f.read(meta_max)
mg, maj, mnr, hdr_size = struct.unpack_from('<IHHI', meta, 0)
assert mg == 0x414C5030, hex(mg)
desc = struct.unpack_from('<' + 'III' * 4, meta, 4 + 2 + 2 + 4 + 32 + 4 + 32)
(p_off, p_n, p_sz, x_off, x_n, x_sz, g_off, g_n, g_sz, b_off, b_n, b_sz) = desc
tab = meta[hdr_size:]
print(f'metadata v{maj}.{mnr}: {p_n} partições, {x_n} extents')
extents = [struct.unpack_from('<QIQI', tab, x_off + i * x_sz) for i in range(x_n)]
os.makedirs(saida, exist_ok=True)
for i in range(p_n):
    e = tab[p_off + i * p_sz: p_off + (i + 1) * p_sz]
    nome = e[:36].rstrip(b'\0').decode()
    attr, prim, n_ext, grupo = struct.unpack_from('<IIII', e, 36)
    total = sum(extents[k][0] for k in range(prim, prim + n_ext)) * SETOR
    print(f'lógica {nome:14s} {total / 2**20:8.1f} MiB em {n_ext} extent(s)')
    if total == 0:
        continue
    with open(os.path.join(saida, nome + '.img'), 'wb') as o:
        for k in range(prim, prim + n_ext):
            n_set, tipo, dado, fonte = extents[k]
            if tipo == 0:   # LINEAR
                f.seek(super_ini + dado * SETOR)
                resto = n_set * SETOR
                while resto:
                    b = f.read(min(resto, 8 << 20))
                    o.write(b)
                    resto -= len(b)
            else:           # ZERO
                o.write(b'\0' * n_set * SETOR)
