"""Gera o initramfs (cpio newc + gzip) da estação de microscópio.

Conteúdo: /init (script), /bin/busybox (estático, do Alpine), /dev/console e os diretórios
de montagem. Não depende de ferramentas de Linux, então roda no Windows.

Uso: python -I mk_initramfs.py <init> <busybox.static> <saida.cpio.gz>
"""
import gzip
import sys
from pathlib import Path


def entrada(nome: str, modo: int, dados: bytes = b"", ino: int = 0, rdev=(0, 0)) -> bytes:
    nome_b = nome.encode() + b"\0"
    campos = [ino, modo, 0, 0, 1, 0, len(dados), 0, 0, rdev[0], rdev[1], len(nome_b), 0]
    cab = b"070701" + b"".join(f"{c:08x}".encode() for c in campos)
    corpo = cab + nome_b
    corpo += b"\0" * (-len(corpo) % 4)
    corpo += dados
    corpo += b"\0" * (-len(corpo) % 4)
    return corpo


def main() -> None:
    init_src, busybox_src, saida = sys.argv[1:4]
    init = Path(init_src).read_bytes().replace(b"\r\n", b"\n")
    busybox = Path(busybox_src).read_bytes()
    if busybox[:4] != b"\x7fELF" or busybox[4] != 2 or busybox[18] != 0xB7:
        raise SystemExit("busybox não é um ELF aarch64")

    partes = []
    ino = 1
    for d in ["bin", "dev", "proc", "sys", "mnt", "newroot"]:
        partes.append(entrada(d, 0o040755, ino=ino)); ino += 1
    partes.append(entrada("dev/console", 0o020600, ino=ino, rdev=(5, 1))); ino += 1
    partes.append(entrada("bin/busybox", 0o100755, busybox, ino=ino)); ino += 1
    partes.append(entrada("init", 0o100755, init, ino=ino)); ino += 1
    partes.append(entrada("TRAILER!!!", 0, ino=0))
    cpio = b"".join(partes)
    cpio += b"\0" * (-len(cpio) % 512)
    Path(saida).write_bytes(gzip.compress(cpio, compresslevel=9, mtime=0))
    print(f"{saida}: {len(cpio)} bytes cpio, {Path(saida).stat().st_size} bytes gzip")


if __name__ == "__main__":
    main()
