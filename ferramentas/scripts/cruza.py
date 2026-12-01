"""Cruza três fontes: indicadores públicos (A), Android do backup (B) e kernel em uso (C).

Só lê arquivos como dados (nada é executado). Abre APK/JAR/ZIP em memória para ler o conteúdo
comprimido. Saída: relatório em texto + JSON com as interseções.
Uso: python -I cruza.py <pasta_fs> <kernel> <pasta_ioc> <saida>
"""
import hashlib, io, json, os, re, sys, zipfile
from collections import defaultdict

fs_dir, kernel, ioc_dir, saida = sys.argv[1:5]

TLD = r'(?:com|net|org|cn|top|xyz|info|work|cc|io|me|tv|site|online|ru|shop|vip|club|live|pro|biz|us|app|video|hk|tw|link|cloud|fun|store|tech)'
RE = {
    'dominio': re.compile(rb'(?<![A-Za-z0-9_.-])((?:[a-z0-9-]{2,63}\.)+' + TLD.encode() + rb')(?![A-Za-z0-9_-])'),
    'ip': re.compile(rb'(?<![0-9.])((?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3})(?![0-9.])'),
    'caminho': re.compile(rb'(/(?:dev|proc|sys)/[A-Za-z0-9_.%/-]{2,80})'),
    'pacote': re.compile(rb'(?<![A-Za-z0-9_.])((?:com|org|net|cn|io)\.[a-z0-9_]{2,}(?:\.[a-z0-9_]{2,}){1,6})(?![A-Za-z0-9_])'),
}

def tokens(dados):
    out = defaultdict(set)
    for tipo, rx in RE.items():
        for m in rx.findall(dados):
            out[tipo].add(m.decode('latin-1').lower())
    return out

# ---- A: indicadores
ioc_dom = set(l.strip().lower() for l in open(os.path.join(ioc_dir, 'dominios.txt')) if l.strip())
ioc_art = set(l.strip() for l in open(os.path.join(ioc_dir, 'artefatos.txt')) if l.strip())
ioc_sha1 = set()
for n in os.listdir(ioc_dir):
    if n.startswith('sha1_'):
        ioc_sha1 |= set(l.strip().lower() for l in open(os.path.join(ioc_dir, n)) if l.strip())

# ---- B: Android do backup
b_tok = defaultdict(lambda: defaultdict(set))     # tipo -> token -> {arquivos}
b_sha1 = {}
b_art = defaultdict(set)
def processa(nome, dados, prof=0):
    b_sha1[hashlib.sha1(dados).hexdigest()] = nome
    for tipo, toks in tokens(dados).items():
        for t in toks:
            b_tok[tipo][t].add(nome)
    for a in ioc_art:
        if a.encode() in dados:
            b_art[a].add(nome)
    if prof < 2 and dados[:4] == b'PK\x03\x04':
        try:
            z = zipfile.ZipFile(io.BytesIO(dados))
            for zi in z.infolist():
                if zi.file_size and zi.file_size < 200 << 20:
                    processa(nome + '!' + zi.filename, z.read(zi), prof + 1)
        except Exception as e:  # noqa: BLE001
            print('zip?', nome, e)
n = 0
for raiz, _, arqs in os.walk(fs_dir):
    for a in arqs:
        p = os.path.join(raiz, a)
        if os.path.islink(p):
            continue
        with open(p, 'rb') as f:
            processa(os.path.relpath(p, fs_dir).replace(os.sep, '/'), f.read())
        n += 1
print('B: arquivos', n, 'itens com hash', len(b_sha1))

# ---- C: kernel
kd = open(kernel, 'rb').read()
c_tok = tokens(kd)
c_art = {a for a in ioc_art if a.encode() in kd}

# ---- interseções
rel = {'A_B_hash': {h: b_sha1[h] for h in ioc_sha1 & set(b_sha1)},
       'A_C_hash': [h for h in ioc_sha1 if h == hashlib.sha1(kd).hexdigest()],
       'A_B_dominio': {d: sorted(b_tok['dominio'].get(d, []) | b_tok['ip'].get(d, []))[:10]
                       for d in ioc_dom if d in b_tok['dominio'] or d in b_tok['ip']},
       'A_C_dominio': sorted(d for d in ioc_dom if d in c_tok['dominio'] or d in c_tok['ip']),
       'A_B_artefato': {a: sorted(v)[:15] for a, v in b_art.items()},
       'A_C_artefato': sorted(c_art)}
# B∩C: tokens que aparecem no Android E no kernel
bc = {}
for tipo in RE:
    comuns = set(b_tok[tipo]) & c_tok[tipo]
    bc[tipo] = {t: sorted(b_tok[tipo][t])[:8] for t in sorted(comuns)}
rel['B_C'] = bc
# arquivos suspeitos: os que contêm artefatos de A
suspeitos = sorted({f for v in b_art.values() for f in v})
rel['suspeitos'] = suspeitos
# o que os suspeitos usam do kernel (caminhos /dev /proc /sys presentes no kernel)
uso = defaultdict(list)
for t, arqs in b_tok['caminho'].items():
    for f in arqs:
        if any(f == s or f.startswith(s.split('!')[0]) for s in suspeitos):
            uso[t].append(f)
rel['suspeitos_caminhos_kernel'] = {t: sorted(set(v))[:6] for t, v in uso.items()
                                    if any(t.startswith(k) or k.startswith(t) for k in c_tok['caminho'])}
rel['suspeitos_rede'] = {t: sorted(set(arqs))[:6] for tipo in ('dominio', 'ip') for t, arqs in b_tok[tipo].items()
                         if any(f.split('!')[0] in {s.split('!')[0] for s in suspeitos} for f in arqs)}
json.dump(rel, open(saida, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
for k, v in rel.items():
    if isinstance(v, dict) and k != 'B_C':
        print(f'{k}: {len(v)}')
    elif isinstance(v, list):
        print(f'{k}: {len(v)}')
print('B_C:', {t: len(v) for t, v in bc.items()})
