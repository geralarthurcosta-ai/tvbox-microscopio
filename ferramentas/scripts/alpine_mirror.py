"""Monta um espelho offline mínimo do repositório Alpine com os pacotes pedidos e todas as dependências.

Baixa o APKINDEX assinado de cada repositório, resolve as dependências e baixa os .apk
na mesma estrutura de pastas do espelho oficial. Na box, o próprio apk confere a assinatura
do APKINDEX e o hash de cada pacote, então nada aqui precisa ser confiado.

Uso: python -I alpine_mirror.py <pasta_destino> <pacote> [pacote ...]
"""
import gzip
import io
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

VERSAO = "v3.24"
ARCH = "aarch64"
BASE = "https://dl-cdn.alpinelinux.org/alpine"
REPOS = ["main", "community"]


def baixar(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def ler_index(dados: bytes, repo: str) -> list[dict]:
    # O APKINDEX.tar.gz junta dois gzip (assinatura + índice). O gzip.decompress lê todos os membros,
    # e o resultado é um tar único.
    pacotes = []
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(dados)), mode="r:") as t:
        for m in t:
            if m.name != "APKINDEX":
                continue
            texto = t.extractfile(m).read().decode()
            for bloco in texto.split("\n\n"):
                campos = {}
                for linha in bloco.splitlines():
                    if len(linha) > 2 and linha[1] == ":":
                        campos[linha[0]] = linha[2:]
                if "P" in campos:
                    campos["repo"] = repo
                    pacotes.append(campos)
    return pacotes


def nome_dep(dep: str) -> str:
    return re.split(r"[<>=~]", dep, maxsplit=1)[0]


def main() -> None:
    destino = Path(sys.argv[1])
    pedidos = sys.argv[2:]

    por_nome: dict[str, dict] = {}
    provedor: dict[str, str] = {}
    for repo in REPOS:
        url = f"{BASE}/{VERSAO}/{repo}/{ARCH}/APKINDEX.tar.gz"
        dados = baixar(url)
        pasta = destino / VERSAO / repo / ARCH
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "APKINDEX.tar.gz").write_bytes(dados)
        for p in ler_index(dados, repo):
            por_nome.setdefault(p["P"], p)
            provedor.setdefault(p["P"], p["P"])
            for prov in p.get("p", "").split():
                provedor.setdefault(nome_dep(prov), p["P"])

    escolhidos: dict[str, dict] = {}
    pendentes = list(pedidos)
    faltando = []

    def install_if() -> list[str]:
        # Pacotes com campo "i:" entram sozinhos quando todas as condições já estão instaladas
        # (ex.: python3-pycache-pyc0). O apk vai pedir por eles, então precisam estar no espelho.
        novos = []
        for nome, pkg in por_nome.items():
            if nome in escolhidos or "i" not in pkg:
                continue
            conds = [nome_dep(c) for c in pkg["i"].split() if not c.startswith("!")]
            if conds and all(provedor.get(c) in escolhidos for c in conds):
                novos.append(nome)
        return novos

    while True:
        resolve_pendentes(pendentes, escolhidos, por_nome, provedor, faltando)
        extras = install_if()
        if not extras:
            break
        pendentes.extend(extras)

    total = 0
    for nome, pkg in sorted(escolhidos.items()):
        arquivo = f"{pkg['P']}-{pkg['V']}.apk"
        alvo = destino / VERSAO / pkg["repo"] / ARCH / arquivo
        if not alvo.exists():
            alvo.write_bytes(baixar(f"{BASE}/{VERSAO}/{pkg['repo']}/{ARCH}/{arquivo}"))
        total += alvo.stat().st_size
    print(f"pacotes: {len(escolhidos)}  tamanho: {total / 1e6:.1f} MB")
    if faltando:
        print("dependências não resolvidas:", " ".join(sorted(set(faltando))))


def resolve_pendentes(pendentes, escolhidos, por_nome, provedor, faltando) -> None:
    while pendentes:
        dep = pendentes.pop()
        if dep.startswith("!"):
            continue
        nome = provedor.get(nome_dep(dep))
        if nome is None:
            faltando.append(dep)
            continue
        if nome in escolhidos:
            continue
        pkg = por_nome[nome]
        escolhidos[nome] = pkg
        pendentes.extend(pkg.get("D", "").split())


if __name__ == "__main__":
    main()
