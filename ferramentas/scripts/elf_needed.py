"""Lista o interpretador e as dependências (DT_NEEDED) de um ELF little-endian, 32 ou 64 bits.

Uso: elf_needed.py arquivo [arquivo ...]
"""
import struct
import sys


def analisa(caminho: str):
    d = open(caminho, "rb").read()
    if d[:4] != b"\x7fELF":
        raise ValueError(f"{caminho}: não é ELF")
    elf64 = d[4] == 2
    if elf64:
        phoff, = struct.unpack_from("<Q", d, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", d, 0x36)
        ph_fmt, dyn_fmt, dyn_sz = "<IIQQQQQQ", "<qQ", 16
    else:
        phoff, = struct.unpack_from("<I", d, 0x1C)
        phentsize, phnum = struct.unpack_from("<HH", d, 0x2A)
        ph_fmt, dyn_fmt, dyn_sz = "<IIIIIIII", "<iI", 8
    interp, dyn, loads = None, None, []
    for i in range(phnum):
        campos = struct.unpack_from(ph_fmt, d, phoff + i * phentsize)
        if elf64:
            t, _fl, off, va, _pa, fsz, _msz, _al = campos
        else:
            t, off, va, _pa, fsz, _msz, _fl, _al = campos
        if t == 3:
            interp = d[off:off + fsz].rstrip(b"\0").decode()
        elif t == 2:
            dyn = (off, fsz)
        elif t == 1:
            loads.append((va, off, fsz))
    if dyn is None:
        return elf64, interp, []

    def v2o(va):
        for lva, off, fsz in loads:
            if lva <= va < lva + fsz:
                return off + va - lva
        raise ValueError("endereço fora dos segmentos")

    ents = [struct.unpack_from(dyn_fmt, d, dyn[0] + dyn_sz * k) for k in range(dyn[1] // dyn_sz)]
    strtab = v2o(next(v for t, v in ents if t == 5))
    needed = [d[strtab + v:d.index(b"\0", strtab + v)].decode() for t, v in ents if t == 1]
    return elf64, interp, needed


if __name__ == "__main__":
    for c in sys.argv[1:]:
        elf64, interp, needed = analisa(c)
        print(f"{c}: {'64' if elf64 else '32'} bits, interp={interp}")
        print("  needed:", " ".join(needed))
