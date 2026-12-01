"""Testa se os pacotes de voz do controle são LC3, decodificando com a liblc3 (ctypes).

Varia o recorte do pacote (cabeçalho), a duração do quadro e a taxa. Um fluxo LC3 correto
decodifica com ZERO quadros inválidos (lc3_decode devolve 1 quando aciona o PLC).
Uso: python3 voz_teste_lc3.py voz_pacotes.txt
"""
import ctypes, struct, sys, wave, math
lib = ctypes.CDLL('liblc3.so.1')
lib.lc3_decoder_size.restype = ctypes.c_uint
lib.lc3_setup_decoder.restype = ctypes.c_void_p
lib.lc3_setup_decoder.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
lib.lc3_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
raj, at, ult = [], [], None
for l in open(sys.argv[1]):
    t, h = l.split(); t = float(t)
    if ult is not None and t - ult > 0.5: raj.append(at); at = []
    at.append(bytes.fromhex(h)); ult = t
raj.append(at)
RECORTES = {'inteiro': lambda p: p, 'sem_byte0': lambda p: p[1:], 'sem_ultimo': lambda p: p[:-1],
            'sem_2_inicio': lambda p: p[2:], 'sem_4_inicio': lambda p: p[4:]}
res = []
for rec, fr in RECORTES.items():
    for dt in (7500, 10000):
        for sr in (8000, 16000, 24000, 32000, 48000):
            mem = ctypes.create_string_buffer(lib.lc3_decoder_size(dt, sr))
            dec = lib.lc3_setup_decoder(dt, sr, sr, mem)
            n = sr * dt // 1000000
            pcm = (ctypes.c_int16 * n)()
            amostras, erros = [], 0
            for p in raj[0]:
                q = fr(p)
                if lib.lc3_decode(dec, q, len(q), 0, pcm, 1) != 0: erros += 1
                amostras.extend(pcm[:n])
            res.append((erros, rec, dt, sr, amostras))
res.sort(key=lambda x: x[0])
for erros, rec, dt, sr, a in res[:8]:
    zcr = sum(1 for x, y in zip(a, a[1:]) if (x < 0) != (y < 0)) / len(a)
    print(f'{rec:12s} quadro {dt/1000:4.1f} ms {sr:5d} Hz: inválidos {erros:3d}/{len(raj[0])}  ZCR {zcr:.3f}')
erros, rec, dt, sr, a = res[0]
with wave.open('/tmp/lc3_melhor.wav', 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(struct.pack(f'<{len(a)}h', *a))
