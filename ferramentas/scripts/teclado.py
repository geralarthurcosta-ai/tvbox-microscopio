"""Teclado na tela da estação: layouts e edição do texto (puro, sem tela, para testar no PC).

Modos: "nome" (nome da placa: letras sem acento, o espaço vira "-", até 32) e "nota" (texto livre de uma
nota: acentos, pontuação e espaço, até 200). t = {"txt": texto, "alvo": posição do cursor}.
"""
LAYOUT = {
    "nome": [list("1234567890"), list("qwertyuiop"), list("asdfghjkl-"), list("zxcvbnm_.") + ["APAGA"],
             ["SHIFT", "ESPACO", "SALVAR"]],
    "nota": [list("1234567890"), list("qwertyuiop"), list("asdfghjklç"), list("zxcvbnm,.") + ["APAGA"],
             list("áéíóúâêôãõà"), list("-+/:;?!()%°"), ["SHIFT", "ESPACO", "SALVAR"]],
}
ESPACO = {"nome": "-", "nota": " "}
MAXIMO = {"nome": 32, "nota": 200}


def digita(t, ch, maximo, insere=False):
    """Nome: com uma letra escolhida, a tecla TROCA essa letra (corrige várias em sequência); no fim,
    acrescenta. Nota (insere=True): insere no cursor. O cursor passa para depois da letra."""
    alvo = t.get("alvo", len(t["txt"]))
    if alvo < len(t["txt"]) and not insere:
        t["txt"] = t["txt"][:alvo] + ch + t["txt"][alvo + 1:]
    elif len(t["txt"]) < maximo:
        t["txt"] = t["txt"][:alvo] + ch + t["txt"][alvo:]
    else:
        return
    t["alvo"] = min(alvo + 1, len(t["txt"]))


def apaga(t, antes=False):
    """Nome: apaga a letra escolhida (no fim, a última). Nota (antes=True): apaga a letra antes do cursor."""
    alvo = t.get("alvo", len(t["txt"]))
    if antes:
        if alvo > 0:
            t["txt"] = t["txt"][:alvo - 1] + t["txt"][alvo:]
            alvo -= 1
    elif alvo < len(t["txt"]):
        t["txt"] = t["txt"][:alvo] + t["txt"][alvo + 1:]
    elif t["txt"]:
        t["txt"] = t["txt"][:-1]
    t["alvo"] = min(alvo, len(t["txt"]))


def janela_campo(n, alvo, visiveis):
    """Primeira letra mostrada no campo, para o cursor (0..n) ficar sempre visível."""
    return max(0, alvo - visiveis + 1)
