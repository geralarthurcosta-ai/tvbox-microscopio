"""Teste completo do cartão: grava cada bloco de 1 MiB com o próprio número e confere na leitura.
Pega capacidade falsa (bloco que 'dá a volta' e grava por cima de outro) e mede as velocidades.
Uso: python3 teste_cartao.py /dev/mmcblk1 /data/teste_cartao.log   (APAGA o dispositivo)"""
import os
import struct
import sys
import time

dev, log = sys.argv[1], sys.argv[2]
MIB = 1 << 20
total = int(open(f"/sys/block/{os.path.basename(dev)}/size").read()) * 512 // MIB


def bloco(i):
    return (struct.pack("<QQ", i, i ^ 0x5A5A5A5A5A5A5A5A) + bytes(range(48))) * (MIB // 64)


def escreve(msg):
    with open(log, "a") as f:
        f.write(msg + "\n")


escreve(f"inicio {time.strftime('%H:%M:%S')} {dev} {total} MiB")
fd = os.open(dev, os.O_WRONLY)
t0 = time.monotonic()
for i in range(total):
    os.write(fd, bloco(i))
    if i % 256 == 255:
        os.fsync(fd)
        escreve(f"gravado {i + 1}/{total} MiB, {(i + 1) / (time.monotonic() - t0):.1f} MiB/s")
os.fsync(fd)
os.close(fd)
t_grav = time.monotonic() - t0
escreve(f"gravacao ok: {total / t_grav:.1f} MiB/s")
with open("/proc/sys/vm/drop_caches", "w") as f:
    f.write("3\n")
fd = os.open(dev, os.O_RDONLY)
t0, erros = time.monotonic(), []
for i in range(total):
    lido = os.read(fd, MIB)
    if lido != bloco(i):
        n = struct.unpack("<Q", lido[:8])[0] if len(lido) >= 8 else -1
        erros.append((i, n))
        if len(erros) <= 20:
            escreve(f"ERRO bloco {i}: leu o bloco {n}")
    if i % 256 == 255:
        escreve(f"lido {i + 1}/{total} MiB, {(i + 1) / (time.monotonic() - t0):.1f} MiB/s")
os.close(fd)
escreve(f"leitura: {total / (time.monotonic() - t0):.1f} MiB/s")
primeiro = erros[0][0] if erros else None
escreve(f"FIM {'OK' if not erros else 'FALHOU'}: {len(erros)} blocos errados de {total}"
        + (f"; primeiro errado em {primeiro} MiB (capacidade real ~{primeiro} MiB)" if erros else "")
        + f"; gravacao {total / t_grav:.1f} MiB/s")
