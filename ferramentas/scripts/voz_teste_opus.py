"""Testa se os pacotes de voz do controle são Opus, decodificando com a libopus (ctypes).

Uso: python3 voz_teste_opus.py voz_pacotes.txt [taxa] -> mostra quantos pacotes decodificam e grava voz_opus_N.wav
"""
import ctypes, ctypes.util, struct, sys, wave
lib = ctypes.CDLL(ctypes.util.find_library('opus') or 'libopus.so.0')
lib.opus_decoder_create.restype = ctypes.c_void_p
lib.opus_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int16), ctypes.c_int, ctypes.c_int]
lib.opus_packet_get_nb_samples.argtypes = [ctypes.c_char_p, ctypes.c_int32, ctypes.c_int32]
lib.opus_strerror.restype = ctypes.c_char_p
taxa = int(sys.argv[2]) if len(sys.argv) > 2 else 16000
rajadas, atual, ult = [], [], None
for l in open(sys.argv[1]):
    t, h = l.split(); t = float(t)
    if ult is not None and t - ult > 0.5: rajadas.append(atual); atual = []
    atual.append(bytes.fromhex(h)); ult = t
rajadas.append(atual)
for n, r in enumerate(rajadas):
    err = ctypes.c_int()
    dec = lib.opus_decoder_create(taxa, 1, ctypes.byref(err))
    pcm = (ctypes.c_int16 * 5760)()
    ok = falha = 0; amostras = []; erros = {}
    for p in r:
        k = lib.opus_decode(dec, p, len(p), pcm, 5760, 0)
        if k > 0: ok += 1; amostras.extend(pcm[:k])
        else: falha += 1; erros[lib.opus_strerror(k).decode()] = erros.get(lib.opus_strerror(k).decode(), 0) + 1
    dur = len(amostras) / taxa
    print(f'rajada {n}: {len(r)} pacotes, {ok} decodificados, {falha} com erro {erros}, áudio {dur:.2f} s')
    if amostras:
        with wave.open(f'/tmp/voz_opus_{n}.wav', 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(taxa)
            w.writeframes(struct.pack(f'<{len(amostras)}h', *amostras))
