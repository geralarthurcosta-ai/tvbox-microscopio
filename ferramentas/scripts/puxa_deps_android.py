"""Copia da box (Android, via ADB) um binário de 32 bits e toda a árvore de bibliotecas de que ele depende.

Resultado: <destino>/bin/<binário>, <destino>/bin/linker e <destino>/lib/*.so (planas).
No Alpine isso vira /system/bin e /system/lib, que é onde o linker do bionic procura por padrão.

Uso: python -I puxa_deps_android.py <adb.exe> <destino> /system/bin/adbd [outros binários...]
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from elf_needed import analisa  # noqa: E402

ADB, DESTINO = sys.argv[1], Path(sys.argv[2])
BINARIOS = sys.argv[3:]
BUSCA = ["/apex/com.android.runtime/lib/bionic", "/apex/com.android.runtime/lib",
         "/system/lib", "/apex/com.android.conscrypt/lib", "/apex/com.android.media/lib",
         "/vendor/lib"]


def adb(*args: str) -> str:
    r = subprocess.run([ADB, *args], capture_output=True, text=True)
    return r.stdout


def puxa(remoto: str, local: Path) -> None:
    local.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([ADB, "pull", remoto, str(local)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"falhou: {remoto}: {r.stderr.strip()}")


def acha(lib: str) -> str | None:
    saida = adb("shell", " ".join(f"[ -f {d}/{lib} ] && echo {d}/{lib};" for d in BUSCA))
    linhas = [l.strip() for l in saida.splitlines() if l.strip()]
    return linhas[0] if linhas else None


pendentes, vistas, origem = [], set(), {}
for b in BINARIOS:
    local = DESTINO / "bin" / Path(b).name
    puxa(b, local)
    _, interp, needed = analisa(str(local))
    pendentes += needed
    if interp and not (DESTINO / "bin" / "linker").exists():
        real = adb("shell", f"readlink -f {interp}").strip()
        puxa(real, DESTINO / "bin" / "linker")
        origem["linker"] = real

while pendentes:
    lib = pendentes.pop()
    if lib in vistas:
        continue
    vistas.add(lib)
    caminho = acha(lib)
    if caminho is None:
        print(f"NÃO ENCONTRADA: {lib}")
        continue
    local = DESTINO / "lib" / lib
    puxa(caminho, local)
    origem[lib] = caminho
    pendentes += analisa(str(local))[2]

for nome, de in sorted(origem.items()):
    print(f"{nome:32} <- {de}")
total = sum(f.stat().st_size for f in DESTINO.rglob("*") if f.is_file())
print(f"{len(origem)} arquivos, {total / 1e6:.1f} MB")
