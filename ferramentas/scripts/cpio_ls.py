"""Lista um ramdisk cpio (newc), comprimido em gzip ou lz4-legacy. Uso: cpio_ls.py ramdisk [filtro]"""
import gzip, sys, re, struct
d = open(sys.argv[1], 'rb').read()
if d[:2] == b'\x1f\x8b':
    d = gzip.decompress(d)
elif d[:4] == b'\x02\x21\x4c\x18':
    raise SystemExit('lz4 legacy: precisa de descompressor lz4')
filtro = re.compile(sys.argv[2]) if len(sys.argv) > 2 else None
p = 0
while p < len(d):
    h = d[p:p+110]
    if h[:6] not in (b'070701', b'070702'): break
    f = [int(h[6+i*8:14+i*8], 16) for i in range(13)]
    mode, fsize, nsize = f[1], f[6], f[11]
    nome = d[p+110:p+110+nsize-1].decode()
    p = (p + 110 + nsize + 3) & ~3
    if nome == 'TRAILER!!!': break
    if not filtro or filtro.search(nome):
        tipo = {0o040000:'d',0o100000:'-',0o120000:'l'}.get(mode & 0o170000,'?')
        alvo = d[p:p+fsize].decode(errors='replace') if tipo == 'l' else ''
        print(f'{tipo} {fsize:>9} {nome}' + (f' -> {alvo}' if alvo else ''))
    p = (p + fsize + 3) & ~3
