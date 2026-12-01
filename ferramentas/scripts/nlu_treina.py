"""Treina a rede neural de intenções da estação (NLU, estilo fastText), para rodar na box.

Ideia (a mesma do NLU das assistentes de voz "clássicas"): a frase transcrita pelo whisper vira
um conjunto de pedaços (n-gramas de 3 a 5 letras + palavras + pares de palavras), cada pedaço
tem um vetor aprendido, a média dos vetores passa por uma camada linear e sai a probabilidade de
cada intenção. Os n-gramas de letras dão robustez a erro de transcrição ("chillar foto" ainda
tem "foto"). Os campos (número do zoom, nome da placa, texto da nota) são extraídos depois, por regras.

O treino usa frases GERADAS a partir de modelos (verbos, sinônimos, enchimentos, ruído que imita
o whisper) e é avaliado num conjunto escrito à mão que não sai dos modelos.

Uso (no PC):  ferramentas/.venv-nlu/Scripts/python.exe nlu_treina.py <pasta_saida>
Saída: nlu.json (metadados, camada de saída) + nlu.emb (tabela de vetores, float32)
"""
import json
import random
import re
import sys
import unicodedata
import zlib
from pathlib import Path

import numpy as np

BALDES = 1 << 15          # tabela de hash dos pedaços
DIM = 24                  # tamanho do vetor de cada pedaço
SEMENTE = 7

# ---------------------------------------------------------------- normalização e pedaços
# (copiado em nlu.py, que roda na box: os dois PRECISAM ser idênticos)

def normaliza(texto):
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", t).split())


def pedacos(texto):
    pal = normaliza(texto).split()
    f = []
    for w in pal:
        f.append("w:" + w)
        m = "<" + w + ">"
        for n in (3, 4, 5):
            f.extend("c:" + m[i:i + n] for i in range(len(m) - n + 1))
    f.extend("b:" + a + "_" + b for a, b in zip(pal, pal[1:]))
    return [zlib.crc32(x.encode()) % BALDES for x in f] or [0]


# ---------------------------------------------------------------- frases de treino
ENCHE_ANTES = ["", "", "", "por favor ", "ei ", "aí ", "agora ", "pode ", "quero ", "consegue ", "vamos ", "bora "]
ENCHE_DEPOIS = ["", "", "", " por favor", " aí", " agora", " pra mim", " rapidinho", " então"]

N = ["um", "dois", "três", "quatro", "1", "2", "3", "4", "um e meio", "1.5"]
NOMES = ["fonte atx", "monitor lg", "placa mãe asus", "tv samsung", "carregador", "controle remoto", "roteador",
         "fonte corsair 650", "amplificador", "notebook dell", "placa de vídeo", "teste um"]
PCT = ["zero", "dez", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa", "cem",
       "50", "70", "30"]
GRAUS = ["noventa", "cento e oitenta", "duzentos e setenta", "zero", "90", "180", "270"]
NOTAS = ["capacitor estufado", "solda fria no c12", "trilha rompida", "resistor queimado", "verificar o diodo d3",
         "oxidação no conector", "trocar o mosfet", "curto no regulador"]

MODELOS = {
    "foto": ["tira uma foto", "tira foto", "foto", "fotografa", "fotografa isso", "bate uma foto", "captura",
             "captura a imagem", "salva a imagem", "registra isso", "clica", "tira um retrato", "faz uma foto",
             "tirar foto", "uma foto", "fotografar"],
    "gravar": ["grava", "gravar", "começa a gravar", "inicia a gravação", "grava um vídeo", "filma", "filmar",
               "começa a filmar", "liga a gravação", "gravar vídeo", "faz um vídeo", "inicia o vídeo"],
    "parar": ["para", "parar", "pare", "para de gravar", "parar a gravação", "chega", "encerra", "finaliza",
              "termina a gravação", "corta", "stop", "desliga a gravação", "para o vídeo"],
    "zoom_mais": ["mais zoom", "aumenta o zoom", "aproxima", "aproxima mais", "zoom", "amplia", "chega mais perto",
                  "aumenta", "mais perto", "dá um zoom", "zoom in", "aproximar"],
    "zoom_menos": ["menos zoom", "diminui o zoom", "afasta", "afasta um pouco", "reduz", "mais longe", "tira o zoom",
                   "zoom out", "diminui", "volta o zoom", "afastar"],
    "zoom_valor": ["zoom {n}", "zoom em {n}", "zoom de {n} vezes", "coloca zoom {n}", "aumento {n}", "{n} vezes",
                   "deixa em {n} vezes", "zoom {n} vezes"],
    "mover_esq": ["vai pra esquerda", "esquerda", "move pra esquerda", "mais pra esquerda", "anda pra esquerda",
                  "desloca pra esquerda", "pro lado esquerdo"],
    "mover_dir": ["vai pra direita", "direita", "move pra direita", "mais pra direita", "anda pra direita",
                  "desloca pra direita", "pro lado direito"],
    "mover_cima": ["sobe", "pra cima", "move pra cima", "mais pra cima", "subir", "vai pra cima", "sobe a imagem"],
    "mover_baixo": ["desce", "pra baixo", "move pra baixo", "mais pra baixo", "descer", "vai pra baixo",
                    "desce a imagem"],
    "centralizar": ["centraliza", "centralizar", "volta pro centro", "no meio", "centro", "coloca no centro",
                    "centraliza a imagem"],
    "congelar": ["congela", "congelar", "congela a imagem", "pausa a imagem", "descongela", "descongelar",
                 "trava a imagem", "solta a imagem", "segura a imagem", "pausa"],
    "reticula": ["retícula", "mira", "liga a mira", "desliga a mira", "mostra a retícula", "tira a retícula",
                 "cruz no meio", "liga a retícula"],
    "brilho_mais": ["mais claro", "clareia", "aumenta o brilho", "mais brilho", "tá escuro", "clarear",
                    "sobe o brilho", "mais luz"],
    "brilho_menos": ["mais escuro", "escurece", "diminui o brilho", "menos brilho", "tá claro demais", "escurecer",
                     "baixa o brilho", "menos luz"],
    "galeria": ["galeria", "abre a galeria", "mostra as fotos", "ver as fotos", "minhas fotos", "abrir galeria",
                "mostra a galeria", "fotos da placa", "ver galeria"],
    "proxima": ["próxima", "próxima foto", "avança", "seguinte", "a próxima", "passa", "próximo"],
    "anterior": ["anterior", "foto anterior", "volta uma", "a anterior", "volta a foto", "a de antes"],
    "sair": ["sai", "sair", "fecha", "fecha a galeria", "sai da galeria", "volta pro vivo", "voltar ao vivo",
             "fechar"],
    "tocar": ["toca", "tocar", "toca o vídeo", "reproduz", "play", "assistir", "roda o vídeo", "passa o vídeo"],
    "comparar": ["compara", "comparar", "compara com a última", "mostra a anterior por cima", "sobrepõe",
                 "comparação", "antes e depois"],
    "tela_limpa": ["tela limpa", "limpa a tela", "esconde tudo", "tira os avisos", "mostra tudo",
                   "esconde as informações"],
    "tela": ["apaga a tela", "desliga a tela", "liga a tela", "acende a tela", "apaga a imagem", "tela preta"],
    "ajuda": ["ajuda", "me ajuda", "mostra a ajuda", "o que eu posso falar", "quais são os comandos", "socorro",
              "comandos"],
    "voltar": ["volta ao normal", "normal", "reseta", "resetar", "volta tudo", "restaura", "zera tudo",
               "padrão"],
    "apagar_foto": ["apaga a foto", "apaga a última foto", "deleta a foto", "exclui a foto", "apaga essa foto",
                    "joga fora essa foto", "remove a foto"],
    "nova_placa": ["nova placa", "placa nova", "nova placa {nome}", "começa uma placa nova", "iniciar placa",
                   "inicia a placa {nome}", "criar placa {nome}", "abre uma placa {nome}", "placa {nome}"],
    "renomear_placa": ["renomeia a placa", "renomear placa", "troca o nome da placa", "muda o nome da placa para {nome}",
                       "renomeia pra {nome}", "o nome da placa é {nome}", "chama a placa de {nome}"],
    "apagar_placa": ["apaga a placa", "apagar placa", "deleta a placa", "exclui a placa", "remove essa placa",
                     "joga fora a placa", "apaga tudo dessa placa"],
    "nota": ["anota {nota}", "anotação {nota}", "nota {nota}", "anotar {nota}", "registra que {nota}",
             "observação {nota}", "escreve {nota}", "anota aí {nota}"],
    "zoom_max": ["zoom máximo", "zoom total", "aproxima tudo", "amplia ao máximo", "máximo zoom", "todo o zoom"],
    "zoom_min": ["sem zoom", "zoom mínimo", "tira todo o zoom", "afasta tudo", "zoom zero", "tira o zoom todo"],
    "brilho_valor": ["brilho {pct}", "brilho em {pct}", "coloca o brilho em {pct}", "deixa o brilho no {pct}",
                     "brilho {pct} por cento", "claridade {pct}"],
    "girar": ["gira", "girar", "gira a imagem", "vira a imagem", "roda a imagem", "de cabeça pra baixo",
              "gira {graus} graus", "vira {graus}", "roda pra {graus}", "deixa de cabeça pra baixo", "gira de novo"],
    "marcar": ["marca", "marcar", "marcação", "coloca um pino", "põe um pino", "quero marcar", "vou marcar aqui"],
    "abrir_placa": ["abre a placa {nome}", "usa a placa {nome}", "volta pra placa {nome}", "muda pra placa {nome}",
                    "troca pra placa {nome}", "vai pra placa {nome}", "abrir placa {nome}"],
    "listar_placas": ["mostra as placas", "lista de placas", "quais são as placas", "ver as placas", "listar placas"],
    "nomear_placa": ["nome da placa", "dar nome à placa", "nomear placa", "abre o teclado", "mostra o teclado"],
    "abrir": ["abre", "abre essa", "abrir", "entra", "seleciona", "escolhe essa", "abre esse aqui", "entra nela"],
    "mostrar_anotacoes": ["esconde as anotações", "mostra as anotações", "tira as marcações", "esconde os pinos",
                          "mostra os pinos", "esconde as notas"],
    "desfazer_pino": ["desfaz", "desfazer", "apaga o pino", "remove o pino", "tira o pino", "apaga o último pino"],
    "pronto": ["pronto", "terminei", "acabou", "termina a marcação", "fim", "terminar"],
    "pagina_proxima": ["próxima página", "página seguinte", "passa a página", "vira a página", "outra página"],
    "pagina_anterior": ["página anterior", "volta a página", "volta uma página", "a página de antes"],
    "fechar_ajuda": ["fecha a ajuda", "sai da ajuda", "fechar ajuda", "esconde a ajuda"],
    "sim": ["sim", "isso", "confirma", "confirmo", "pode", "pode sim", "claro", "certo", "ok", "beleza", "tá bom",
            "positivo", "é isso", "manda ver"],
    "nao": ["não", "cancela", "cancelar", "deixa", "deixa pra lá", "esquece", "negativo", "nem pensar", "não não",
            "para não"],
    "pergunta": ["o que é isso", "qual o valor desse capacitor", "isso é um resistor", "por que queimou",
                 "como eu testo esse diodo", "que componente é esse", "isso tá bom", "qual a tensão aqui",
                 "o que você acha", "me explica isso", "tem algum problema aqui", "quanto vale isso",
                 "onde fica o fusível", "quem fabricou essa placa", "isso tá estufado", "dá pra consertar"],
}


def ruido_whisper(t, rng):
    """Imita erros de transcrição: troca/apaga letras, cola palavras, tira pontuação."""
    t = list(t)
    for _ in range(rng.choice([0, 0, 1, 1, 2])):
        if len(t) < 4:
            break
        i = rng.randrange(len(t))
        op = rng.random()
        if op < 0.4:
            t[i] = rng.choice("aeiourlnstmcp")
        elif op < 0.7:
            del t[i]
        elif t[i] == " ":
            del t[i]
    return "".join(t)


def gera(rng, por_intencao=700):
    dados = []
    for intencao, modelos in MODELOS.items():
        for _ in range(por_intencao):
            m = rng.choice(modelos)
            m = m.replace("{n}", rng.choice(N)).replace("{nome}", rng.choice(NOMES)).replace("{nota}", rng.choice(NOTAS))
            m = m.replace("{pct}", rng.choice(PCT)).replace("{graus}", rng.choice(GRAUS))
            if intencao not in ("sim", "nao", "pergunta"):
                m = rng.choice(ENCHE_ANTES) + m + rng.choice(ENCHE_DEPOIS)
            if rng.random() < 0.15:                    # o whisper às vezes repete
                m = m + " " + m
            if rng.random() < 0.5:
                m = ruido_whisper(m, rng)
            if rng.random() < 0.5:
                m = m.capitalize() + rng.choice(["", ".", "!", "?"])
            dados.append((m, intencao))
    rng.shuffle(dados)
    return dados


# Frases escritas à mão, fora dos modelos (inclui transcrições reais da box)
TESTE = [("Tira a foto, chillar, foto.", "foto"), ("Zoom!", "zoom_mais"), ("O que é isso?", "pergunta"),
         ("Tira a foto.", "foto"), ("bate uma foto aí", "foto"), ("fotografa pra mim", "foto"),
         ("começa a filmar agora", "gravar"), ("pode parar", "parar"), ("chega de gravar", "parar"),
         ("dá uma aproximada", "zoom_mais"), ("afasta mais", "zoom_menos"), ("zoom três", "zoom_valor"),
         ("joga pra esquerda", "mover_esq"), ("um pouco pra direita", "mover_dir"), ("sobe um pouco", "mover_cima"),
         ("centraliza aí", "centralizar"), ("congela essa imagem", "congelar"), ("liga a mira aí", "reticula"),
         ("tá muito escuro", "brilho_mais"), ("escurece um pouco", "brilho_menos"), ("abre as fotos", "galeria"),
         ("próxima imagem", "proxima"), ("volta a anterior", "anterior"), ("fecha isso", "sair"),
         ("toca esse vídeo", "tocar"), ("compara com a foto anterior", "comparar"), ("esconde os avisos", "tela_limpa"),
         ("mostra os comandos", "ajuda"), ("volta tudo ao normal", "voltar"), ("apaga essa última foto", "apagar_foto"),
         ("nova placa fonte da TV", "nova_placa"), ("muda o nome pra fonte atx 2", "renomear_placa"),
         ("apaga essa placa inteira", "apagar_placa"), ("anota que o c12 tá estufado", "nota"), ("pode sim", "sim"),
         ("não, cancela", "nao"), ("qual o valor desse resistor?", "pergunta"), ("esse capacitor tá bom?", "pergunta"),
         ("aproxima o máximo que der", "zoom_max"), ("tira esse zoom todo", "zoom_min"), ("brilho setenta", "brilho_valor"),
         ("vira essa imagem", "girar"), ("bota um pino aqui", "marcar"), ("abre a placa do monitor", "abrir_placa"),
         ("quero ver as placas", "listar_placas"), ("entra nessa", "abrir"), ("esconde essas anotações", "mostrar_anotacoes"),
         ("desfaz esse pino", "desfazer_pino"), ("pronto, terminei", "pronto"), ("passa pra próxima página", "pagina_proxima"),
         ("fecha essa ajuda", "fechar_ajuda")]


# ---------------------------------------------------------------- treino
def treina(dados, intencoes, epocas=12, taxa=0.5):
    rng = np.random.default_rng(SEMENTE)
    E = (rng.standard_normal((BALDES, DIM)) * 0.1).astype(np.float32)
    W = np.zeros((DIM, len(intencoes)), np.float32)
    b = np.zeros(len(intencoes), np.float32)
    idx = {k: i for i, k in enumerate(intencoes)}
    amostras = [(np.array(pedacos(t)), idx[y]) for t, y in dados]
    total = epocas * len(amostras)
    passo = 0
    for ep in range(epocas):
        perda = 0.0
        for f, y in amostras:
            lr = taxa * (1 - passo / total) + 1e-3
            passo += 1
            h = E[f].mean(0)
            z = h @ W + b
            z -= z.max()
            p = np.exp(z); p /= p.sum()
            perda -= np.log(p[y] + 1e-9)
            g = p; g[y] -= 1                         # gradiente da entropia cruzada
            gh = W @ g
            W -= lr * np.outer(h, g)
            b -= lr * g
            np.subtract.at(E, f, lr * gh / len(f))
        print(f"época {ep + 1:2d}: perda média {perda / len(amostras):.3f}")
    return E, W, b


def classifica(E, W, b, intencoes, texto):
    h = E[np.array(pedacos(texto))].mean(0)
    z = h @ W + b; z -= z.max(); p = np.exp(z); p /= p.sum()
    i = int(p.argmax())
    return intencoes[i], float(p[i])


def main():
    saida = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    rng = random.Random(SEMENTE)
    intencoes = list(MODELOS)
    dados = gera(rng)
    print(f"{len(dados)} frases de treino, {len(intencoes)} intenções")
    E, W, b = treina(dados, intencoes)
    acertos = 0
    for t, y in TESTE:
        prev, conf = classifica(E, W, b, intencoes, t)
        ok = prev == y
        acertos += ok
        print(f"  {'✓' if ok else '✗'} {t!r:42s} -> {prev:15s} {conf:.2f}" + ("" if ok else f"   (esperado {y})"))
    print(f"teste escrito à mão: {acertos}/{len(TESTE)}")
    saida.mkdir(parents=True, exist_ok=True)
    E.astype("<f4").tofile(saida / "nlu.emb")
    json.dump({"versao": 1, "baldes": BALDES, "dim": DIM, "intencoes": intencoes,
               "W": W.round(6).tolist(), "b": b.round(6).tolist()},
              open(saida / "nlu.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(f"modelo salvo em {saida} ({(saida / 'nlu.emb').stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
