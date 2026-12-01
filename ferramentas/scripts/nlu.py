"""Entendimento dos comandos de voz da estação (NLU), em duas camadas.

1. hassil (o parser de intenções do Home Assistant): casa a frase com os modelos de
   /etc/estacao/intencoes.yaml e já extrai os campos (número do zoom, nome da placa, texto da nota).
   Preciso e previsível; você mesmo pode acrescentar frases no YAML.
2. Rede neural estilo fastText (treinada no PC por nlu_treina.py): quando a frase não casa com
   nenhum modelo (erro do whisper, jeito diferente de falar), ela escolhe a intenção pela
   semelhança com milhares de exemplos. Roda em Python puro, em milissegundos.
Abaixo da confiança mínima, a frase é tratada como "pergunta" (não vira comando).
"""
import json
import re
import sys
import unicodedata
import zlib
from array import array

for _p in ('/opt/estacao-py', '/opt/bumble'):
    if _p not in sys.path:
        sys.path.insert(0, _p)

INTENCOES_YAML = '/etc/estacao/intencoes.yaml'
MODELO_DIR = '/usr/local/share/estacao'
CONFIANCA_MINIMA = 0.60


def normaliza(texto):
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", t).split())


class RedeIntencoes:
    """Inferência da rede estilo fastText (mesmos pedaços e hash de nlu_treina.py)."""

    def __init__(self, pasta=MODELO_DIR):
        meta = json.load(open(f'{pasta}/nlu.json', encoding='utf-8'))
        self.baldes, self.dim = meta['baldes'], meta['dim']
        self.intencoes, self.W, self.b = meta['intencoes'], meta['W'], meta['b']
        self.E = array('f')
        with open(f'{pasta}/nlu.emb', 'rb') as f:
            self.E.frombytes(f.read())

    def _pedacos(self, texto):
        pal = normaliza(texto).split()
        f = []
        for w in pal:
            f.append("w:" + w)
            m = "<" + w + ">"
            for n in (3, 4, 5):
                f.extend("c:" + m[i:i + n] for i in range(len(m) - n + 1))
        f.extend("b:" + a + "_" + b for a, b in zip(pal, pal[1:]))
        return [zlib.crc32(x.encode()) % self.baldes for x in f] or [0]

    def classifica(self, texto):
        idx = self._pedacos(texto)
        d, E = self.dim, self.E
        h = [0.0] * d
        for i in idx:
            base = i * d
            for k in range(d):
                h[k] += E[base + k]
        h = [v / len(idx) for v in h]
        z = [sum(h[k] * self.W[k][j] for k in range(d)) + self.b[j] for j in range(len(self.intencoes))]
        m = max(z)
        ex = [pow(2.718281828459045, v - m) for v in z]
        s = sum(ex)
        j = max(range(len(ex)), key=ex.__getitem__)
        return self.intencoes[j], ex[j] / s


class Entendimento:
    def __init__(self):
        from hassil import Intents
        with open(INTENCOES_YAML, encoding='utf-8') as f:
            self.intents = Intents.from_yaml(f)
        self.skip = self.intents.skip_words
        self.rede = RedeIntencoes()

    def entende(self, texto):
        """Devolve {'intencao', 'campos', 'fonte', 'confianca', 'texto'}."""
        from hassil import recognize_best
        t = normaliza(texto)
        r = recognize_best(t, self.intents, skip_words=self.skip) if t else None
        if r is not None:
            campos = {k: v.value for k, v in r.entities.items()}
            return self._ajusta({'intencao': r.intent.name, 'campos': campos, 'fonte': 'modelo',
                                 'confianca': 1.0, 'texto': texto})
        intencao, conf = self.rede.classifica(t)
        if conf < CONFIANCA_MINIMA:
            intencao = 'pergunta'
        return self._ajusta({'intencao': intencao, 'campos': self._campos_por_regra(intencao, texto),
                             'fonte': 'rede', 'confianca': round(conf, 2), 'texto': texto})

    @staticmethod
    def _ajusta(r):
        # Campos de texto livre: o hassil devolve o trecho normalizado (sem acento/maiúsculas);
        # recupera o mesmo trecho no texto original, como foi falado.
        for campo in ('nome', 'nota'):
            v = r['campos'].get(campo)
            if isinstance(v, str) and v:
                r['campos'][campo] = Entendimento._trecho_original(r['texto'], v)
        if r['campos'].get('nota'):                                  # "anota que o C12..." -> "o C12..."
            r['campos']['nota'] = re.sub(r'^(que|aí|ai)\s+', '', r['campos']['nota'], flags=re.I)
        return r

    @staticmethod
    def _trecho_original(texto, normalizado):
        orig = re.findall(r"[\w.]+", texto)
        norm = [normaliza(w) for w in orig]
        alvo = normalizado.split()
        for i in range(len(norm) - len(alvo) + 1):
            if norm[i:i + len(alvo)] == alvo:
                return " ".join(orig[i:i + len(alvo)]).strip(' .,!?')
        return normalizado

    @staticmethod
    def _depois_de(texto, gatilho):
        m = re.search(r'(?:' + gatilho + r')\s*:?\s+(.+)$', texto, re.I)
        return m.groups()[-1].strip(' .,!?') if m else ''

    def _campos_por_regra(self, intencao, texto):
        t = normaliza(texto)
        if intencao == 'zoom_valor':
            for palavras, v in ((('um e meio', '1 5'), 1.5), (('quatro', '4'), 4), (('tres', '3'), 3),
                                (('dois', 'duas', '2'), 2), (('um', 'uma', '1'), 1)):
                if any(re.search(rf'\b{p}\b', t) for p in palavras):
                    return {'n': v}
            return {}
        if intencao == 'brilho_valor':
            palavras = {'zero': 0, 'dez': 10, 'vinte': 20, 'trinta': 30, 'quarenta': 40, 'cinquenta': 50, 'metade': 50,
                        'sessenta': 60, 'setenta': 70, 'oitenta': 80, 'noventa': 90, 'cem': 100, 'maximo': 100}
            m = re.search(r'\b(\d{1,3})\b', t)
            if m:
                return {'pct': min(100, int(m.group(1)))}
            for w, v in palavras.items():
                if re.search(rf'\b{w}\b', t):
                    return {'pct': v}
            return {}
        if intencao == 'girar':
            for palavras, v in ((('cabeca pra baixo', 'cento e oitenta', '180'), 180), (('duzentos e setenta', '270'), 270),
                                (('noventa', '90'), 90), (('zero', ' 0'), 0)):
                if any(p in ' ' + t for p in palavras):
                    return {'graus': v}
            return {}
        if intencao == 'abrir_placa':
            nome = self._depois_de(texto, r'placa')
            return {'nome': nome} if nome else {}
        if intencao in ('nova_placa', 'renomear_placa'):
            nome = self._depois_de(texto, r'(placa(?: nova)?|nome(?: da placa)?|pra|para|chamada|de)')
            return {'nome': nome} if nome else {}
        if intencao == 'nota':
            return {'nota': self._depois_de(texto, r'(anota\w*|nota|observa\w+|registra que|escreve)')}
        return {}


if __name__ == '__main__':
    e = Entendimento()
    for frase in sys.argv[1:] or ['Tira a foto, chillar, foto.', 'zoom dois']:
        print(frase, '->', e.entende(frase))
