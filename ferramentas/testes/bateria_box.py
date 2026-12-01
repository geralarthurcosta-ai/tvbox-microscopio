"""Bateria de testes da estação na box, pelo ADB (só biblioteca padrão).

Uso, dentro de ferramentas:
    oficina\\.venv\\Scripts\\python testes\\bateria_box.py [--com-claude] [--sem-pc] [--so nome1,nome2]

--com-claude  inclui uma leitura com IA de verdade (gasta ~US$ 0,05 da assinatura).
--sem-pc      pula os testes que precisam da Oficina aberta no PC.
--so          roda só os testes com esses nomes (mais a preparação e a limpeza).

Usa a placa Teste-Bateria e, no fim, volta a placa que estava aberta e manda a de teste para a lixeira.
Cada teste confere o resultado por arquivo, estado ou log; nada depende de olhar a TV.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

FERRAMENTAS = Path(__file__).resolve().parents[1]
RAIZ = FERRAMENTAS.parent
ADB = FERRAMENTAS / "platform-tools" / "adb.exe"
ATALHO = Path.home() / "Desktop" / "Oficina.lnk"
PLACA = "Teste-Bateria"
INSTALADOS = {
    "/root/estacao.py": "scripts/estacao.py", "/root/placas.py": "scripts/placas.py",
    "/root/fila.py": "scripts/fila.py", "/root/rajadas.py": "scripts/rajadas.py",
    "/root/mapa_botoes.py": "scripts/mapa_botoes.py", "/root/teclado.py": "scripts/teclado.py",
    "/root/tela.py": "scripts/tela.py", "/root/disp_layer.py": "scripts/disp_layer.py",
    "/etc/estacao/botoes.json": "estacao/rootfs/etc/estacao/botoes.json",
    "/usr/local/bin/galeria-json": "estacao/rootfs/usr/local/bin/galeria-json",
    "/etc/rc.adbd": "estacao/rootfs/etc/rc.adbd",
}


class Pulado(Exception):
    pass


# ---------------------------------------------------------------- acesso à box
def adb(*args, entrada=None, timeout=30):
    r = subprocess.run([str(ADB), *args], input=entrada, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise AssertionError(f"adb {args[0]}: {r.stderr.decode(errors='replace').strip()[:200]}")
    return r.stdout


def raiz(cmd, timeout=30):
    assert "'" not in cmd
    return adb("exec-out", f"raiz '{cmd}'", timeout=timeout).decode("utf-8", errors="replace")


def envia(linha, espera=0.7):
    adb("shell", "cat > /run/estacao.cmd", entrada=(linha + "\n").encode("utf-8"))
    time.sleep(espera)


def botao(nome, espera=0.7):
    envia(f"botao {nome}", espera)


def estado():
    return json.loads(adb("exec-out", "cat /run/estacao.estado"))


def espera(cond, timeout, passo=0.5, msg="condição"):
    fim = time.monotonic() + timeout
    while time.monotonic() < fim:
        try:
            v = cond()
            if v:
                return v
        except (AssertionError, ValueError, subprocess.TimeoutExpired):
            pass
        time.sleep(passo)
    raise AssertionError(f"{msg}: não aconteceu em {timeout} s")


def conectada():
    r = subprocess.run([str(ADB), "get-state"], capture_output=True, timeout=10)
    return r.stdout.strip() == b"device"


def le(caminho):
    return raiz(f"cat {caminho}")


def anot(midia):
    base = midia.rsplit(".", 1)[0]
    try:
        return json.loads(le(base + ".anot.json"))
    except ValueError:
        return {}


def menu_vai(acao):
    """Com um menu aberto, desce até a ação (pelo estado) e devolve o estado."""
    e = estado()
    lista = e["menu"]["lista"]
    assert acao in lista, f"{acao} não está no menu {lista}"
    while e["menu"]["sel"] != lista.index(acao):
        botao("baixo", 0.4)
        e = estado()
    return e


def oficina_aberta():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq pythonw.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True)
    return "pythonw.exe" in r.stdout


def abre_oficina():
    subprocess.run(["cmd", "/c", "start", "", str(ATALHO)], capture_output=True)


# ---------------------------------------------------------------- contexto da rodada
class Rodada:
    placa_antes = None
    linhas_log = 0
    foto_ia = None
    item_nota = None
    ia_armou = False


R = Rodada()


def t_testes_do_pc(a):
    """pytest da Oficina e --teste do servidor MCP."""
    r = subprocess.run([str(FERRAMENTAS / "oficina/.venv/Scripts/python"), "-m", "pytest", "-q"],
                       cwd=FERRAMENTAS / "oficina", capture_output=True, text=True, timeout=300)
    fim = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
    assert r.returncode == 0, f"pytest: {fim}"
    m = subprocess.run([str(FERRAMENTAS / ".venv-mcp/Scripts/python"), "mcp/estacao_mcp.py", "--teste"],
                       cwd=FERRAMENTAS, capture_output=True, text=True, timeout=300)
    assert m.returncode == 0, f"MCP --teste: {(m.stdout + m.stderr)[-300:]}"
    return f"pytest: {fim}; MCP --teste ok"


def t_conexao(a):
    assert conectada(), "box sem ADB"
    e = estado()
    assert e["hora_valida"], "relógio da box sem hora válida"
    assert e["camera"], "câmera desconectada"
    return f"placa {e['placa']}, {e['fps']} fps"


def t_versoes(a):
    saida = raiz("md5sum " + " ".join(INSTALADOS))
    box = {l.split()[1]: l.split()[0] for l in saida.splitlines() if l.strip()}
    diferentes = [r for r, l in INSTALADOS.items()
                  if box.get(r) != hashlib.md5((FERRAMENTAS / l).read_bytes()).hexdigest()]
    assert not diferentes, f"box diferente do PC: {diferentes}"
    return f"{len(INSTALADOS)} arquivos iguais ao PC"


def t_pc_atendendo(a):
    if a.sem_pc:
        raise Pulado("--sem-pc")
    if not estado()["pc"]["oficina"]:
        if not oficina_aberta():
            abre_oficina()
        espera(lambda: estado()["pc"]["oficina"], 40, 1, "Oficina viva")
    pc = estado()["pc"]
    assert pc == {"cabo": True, "oficina": True, "claude": True}, pc
    return str(pc)


def t_preparacao(a):
    e = estado()
    R.placa_antes = e["placa"]
    R.linhas_log = int(raiz("wc -l < /var/log/microscopio.log").strip())
    botao("home", 1)
    envia(f"placa {PLACA}", 1.5)
    espera(lambda: estado()["placa"] == PLACA, 10, msg="placa de teste aberta")
    return f"placa anterior: {R.placa_antes}"


def t_opcoes_do_menu(a):
    b = json.loads(le("/etc/estacao/botoes.json"))
    o = b["opcoes"]
    assert "ferramentas_ia" in o["ao_vivo"] and "foco" not in o["ao_vivo"], o["ao_vivo"]
    assert "ferramentas_ia" in o["galeria_item"] and "nova_nota" in o["galeria_item"], o["galeria_item"]
    assert o.get("ferramentas_ia", ["aumentar_resolucao", "analisar_ia"]) == ["aumentar_resolucao", "analisar_ia"]
    assert b["mapa"]["notas"].get("amarelo") == "editar_nota", b["mapa"]["notas"]
    assert "IA ▶" not in raiz("cat /root/mapa_botoes.py"), "rótulo ainda tem a seta"
    return "ferramentas_ia no ao vivo e na foto, foco fora do MENU, AMARELO edita"


def t_menu_rolagem(a):
    botao("menu", 1)
    e = estado()
    n = len(e["menu"]["lista"])
    assert e["menu"]["ctx"] == "ao_vivo" and (e["menu"]["sel"], e["menu"]["topo"]) == (0, 0), e["menu"]
    assert n > 8, f"menu com {n} opções: não precisa rolar"
    botao("cima", 0.8)
    e = estado()["menu"]
    assert (e["sel"], e["topo"]) == (n - 1, n - 8), f"▲ no primeiro: {e}"
    botao("baixo", 0.8)
    e = estado()["menu"]
    assert (e["sel"], e["topo"]) == (0, 0), f"▼ no último: {e}"
    for _ in range(8):
        botao("baixo", 0.4)
    time.sleep(0.6)
    e = estado()["menu"]
    assert (e["sel"], e["topo"]) == (8, 1), f"descendo: {e}"
    botao("voltar", 0.8)
    assert estado()["menu"] is None, "VOLTAR não fechou o menu"
    return f"{n} opções, 8 visíveis, laço nos dois sentidos"


def t_submenu(a):
    botao("menu", 1)
    e = menu_vai("ferramentas_ia")
    i = e["menu"]["sel"]
    botao("ok", 1)
    m = estado()["menu"]
    assert m and m["ctx"] == "ferramentas_ia" and m["lista"] == ["aumentar_resolucao", "analisar_ia"], m
    botao("voltar", 1)
    m = estado()["menu"]
    assert m and m["ctx"] == "ao_vivo" and m["sel"] == i, f"VOLTAR no submenu: {m}"
    botao("voltar", 0.8)
    assert estado()["menu"] is None
    return "abre, mostra as 2 opções, VOLTAR volta ao MENU na mesma opção"


def t_foco_armado_cancela(a):
    antes = estado()["ultima_foto"]
    envia("aumentar_resolucao", 1.5)
    e = estado()
    assert e["ia_armado"] == "aumentar_resolucao" and e["foco"], f"não armou: {e['ia_armado']}, foco {e['foco']}"
    R.ia_armou = True
    botao("voltar", 1.5)
    e = estado()
    assert e["ia_armado"] is None and e["foco"] is None, f"VOLTAR: armado {e['ia_armado']}, foco {e['foco']}"
    assert e["ultima_foto"] == antes, "tirou foto ao cancelar"
    return "barra liga ao armar; VOLTAR desarma, desliga a barra e não fotografa"


def t_foco_armado_fotografa(a):
    antes = estado()["ultima_foto"]
    envia("aumentar_resolucao", 1.5)
    assert estado()["ia_armado"] == "aumentar_resolucao"
    botao("ok", 1)
    foto = espera(lambda: estado()["ultima_foto"] != antes and estado()["ultima_foto"], 10, msg="foto nova")
    e = estado()
    assert e["ia_armado"] is None and e["foco"] is None, "não desarmou depois do OK"
    assert f"/{PLACA}/" in foto, foto
    R.foto_ia = foto
    if a.sem_pc:
        return f"{foto.rsplit('/', 1)[1]} (sem PC: aumento não conferido)"
    ia = foto[:-4] + "_ia.png"
    espera(lambda: "sim" in raiz(f"[ -f {ia} ] && echo sim || true"), 60, 1, "foto melhorada")
    return f"{foto.rsplit('/', 1)[1]} fotografada no OK e melhorada pela Oficina"


def t_bloqueio_sem_oficina(a):
    if a.sem_pc:
        raise Pulado("--sem-pc")
    subprocess.run(["taskkill", "/F", "/IM", "pythonw.exe"], capture_output=True)
    espera(lambda: not estado()["pc"]["oficina"], 20, 1, "box perceber a Oficina fechada")
    antes = estado()["ultima_foto"]
    envia("analisar_ia", 2)
    e = estado()
    assert e["ia_armado"] is None and e["ultima_foto"] == antes, "analisar armou ou fotografou sem a Oficina"
    abre_oficina()
    espera(lambda: estado()["pc"]["oficina"], 40, 1, "Oficina de volta")
    return "sem a Oficina, analisar não arma; reaberta, a box vê em segundos"


def t_leitura_com_claude(a):
    if not a.com_claude or a.sem_pc:
        raise Pulado("sem --com-claude")
    antes = estado()["ultima_foto"]
    envia("analisar_ia", 1.5)
    botao("ok", 1)
    foto = espera(lambda: estado()["ultima_foto"] != antes and estado()["ultima_foto"], 10, msg="foto nova")
    an = espera(lambda: anot(foto).get("analises"), 120, 2, "leitura com IA gravada")
    return f"lida: {' / '.join(l['texto'] for l in an[-1]['linhas'])} ({an[-1].get('segundos')} s)"


def _abre_item_mais_novo():
    botao("home", 1)
    envia("galeria", 1.5)
    botao("ok", 1.2)
    botao("ok", 1.2)


def t_nota_nova_pelo_teclado(a):
    _abre_item_mais_novo()
    botao("menu", 1)
    menu_vai("nova_nota")
    botao("ok", 1)
    t = estado()["teclado"]
    assert t and t["modo"] == "nota_nova" and t["txt"] == "", f"teclado: {t}"
    for b in ("1", "2"):
        botao(b, 0.5)
    for _ in range(3):
        botao("baixo", 0.4)
    botao("ok", 0.5)                                  # linha de acentos, primeira tecla: á
    botao("baixo", 0.4)
    botao("baixo", 0.4)
    botao("direita", 0.4)
    botao("ok", 0.5)                                  # espaço de verdade
    botao("3", 0.8)
    t = estado()["teclado"]
    assert t["txt"] == "12á 3", f"texto digitado: {t['txt']!r}"
    botao("verde", 1.5)
    assert estado()["teclado"] is None, "VERDE não fechou o teclado"
    novos = raiz(f"ls -t /mnt/fotos/{PLACA}/*.anot.json | head -1").strip()
    R.item_nota = novos.replace(".anot.json", ".png")
    notas = json.loads(le(novos))["notas"]
    assert notas[-1]["texto"] == "12á 3", notas[-1]
    return f"nota \"12á 3\" em {R.item_nota.rsplit('/', 1)[1]}"


def t_editar_nota(a):
    if not R.item_nota:
        raise Pulado("sem a nota do teste anterior")
    botao("verde", 1.2)                               # menu de notas
    botao("amarelo", 1)
    t = estado()["teclado"]
    assert t and t["modo"] == "nota" and t["txt"] == "12á 3", f"teclado: {t}"
    botao("4", 0.8)
    assert estado()["teclado"]["txt"] == "12á 34"
    botao("verde", 1.5)
    nota = anot(R.item_nota)["notas"][-1]
    assert nota["texto"] == "12á 34" and nota.get("editada"), nota
    botao("voltar", 0.8)
    botao("home", 1)
    return "AMARELO abre com o texto, a tecla insere no fim, VERDE salva (com a data da edição)"


def t_readme_e_registro(a):
    reg = le(f"/mnt/fotos/{PLACA}/.registro.log")
    readme = le(f"/mnt/fotos/{PLACA}/README.md")
    esperado = ["tirada", ": 12á 3", "editada: 12á 34"] + ([] if a.sem_pc else ["melhorada com IA"])
    faltam = [x for x in esperado if x not in reg]
    assert re.search(r"nota \d+ em \d{4}(_ia)?: 12á 3", reg), "registro sem a linha da nota nova"
    assert not faltam, f"registro sem: {faltam}"
    assert readme.startswith(f"# {PLACA}") and "## Itens" in readme and "12á 34" in readme.split("## Registro")[0]
    return f"{len(reg.splitlines())} linhas no registro; README com itens e notas"


def t_galeria_json(a):
    g = json.loads(adb("exec-out", "/usr/local/bin/galeria-json", timeout=60))
    p = next(p for p in g["placas"] if p["nome"] == PLACA)
    assert p["itens"] and all("analises" in i for i in p["itens"]), "item sem o campo analises"
    return f"{len(p['itens'])} itens com o campo analises"


def t_apagar_registra(a):
    if not R.item_nota:
        raise Pulado("sem a nota do teste anterior")
    nome = R.item_nota.rsplit("/", 1)[1]
    _abre_item_mais_novo()                            # o item da nota é o mais novo da placa
    botao("del", 0.8)
    botao("del", 1.5)
    assert "sim" not in raiz(f"[ -f {R.item_nota} ] && echo sim || true"), f"{nome} não foi apagado pelo DEL 2x"
    botao("home", 1)
    ultima = le(f"/mnt/fotos/{PLACA}/.registro.log").strip().splitlines()[-1]
    assert "apagada" in ultima and "12á 34" in ultima, ultima
    itens = le(f"/mnt/fotos/{PLACA}/README.md").split("## Registro")[0]
    assert f"`{nome}`)" not in itens and f"melhorada com IA: `{nome}`" not in itens, "o item apagado ainda está nos Itens"
    return ultima.split("  ", 1)[1]


def t_reconexao_usb(a):
    marca = int(raiz("grep -c \"gadget religado\" /var/log/adbd.log || true").strip() or 0)
    s = "/sys/class/udc/5100000.udc-controller/soft_connect"
    script = f"sleep 1; echo disconnect > {s}; sleep 3; echo connect > {s}"
    adb("shell", f"raiz 'setsid sh -c \"{script}\" </dev/null >/dev/null 2>&1 &'")
    espera(lambda: not conectada(), 8, 0.2, "ADB cair com a desconexão")
    t0 = time.monotonic()
    espera(conectada, 30, 0.2, "ADB de volta")
    volta = time.monotonic() - t0                     # desde que o PC percebeu a queda
    depois = int(raiz("grep -c \"gadget religado\" /var/log/adbd.log || true").strip() or 0)
    assert depois > marca, "o log não registrou o religamento"
    return f"ADB caiu e voltou sozinho ({volta:.1f} s depois de o PC notar a queda); log: gadget religado"


def t_log_adbd_gira(a):
    tam = int(raiz("wc -c < /var/log/adbd.log").strip())
    if tam > 1048576:
        espera(lambda: int(raiz("wc -c < /var/log/adbd.log").strip()) < 1048576, 70, 3, "primeiro giro do log")
    raiz("yes teste-rotacao-bateria | head -c 1200000 >> /var/log/adbd.log")
    espera(lambda: int(raiz("wc -c < /var/log/adbd.log").strip()) < 100000, 75, 3, "giro acima de 1 MB")
    atual = le("/var/log/adbd.log")
    assert "log girado" in atual.splitlines()[0], atual[:200]
    assert int(raiz("grep -c teste-rotacao-bateria /var/log/adbd.log.1 || true").strip() or 0) > 50000,         "o anterior não foi para adbd.log.1"
    time.sleep(1)
    assert conectada(), "ADB caiu durante o giro"
    return f"girou acima de 1 MB; atual {len(atual)} bytes; anterior em adbd.log.1"


def t_log_estacao(a):
    novas = raiz(f"tail -n +{R.linhas_log + 1} /var/log/microscopio.log")
    ruins = [l for l in novas.splitlines() if "Traceback" in l or "comando falhou" in l or "Error" in l]
    assert not ruins, f"erros no log: {ruins[:3]}"
    esperado = (["ferramentas de IA: aumentar_resolucao armado"] if R.ia_armou else []) + (["pelo teclado"] if R.item_nota else [])
    faltam = [x for x in esperado if x not in novas]
    assert not faltam, f"log sem: {faltam}"
    return f"{len(novas.splitlines())} linhas novas, nenhuma de erro"


def _tela():
    return estado()["tela"]


def _monitor(cmd, espera=2):
    envia(f"monitor {cmd}", espera)


def _confirma_tela_em(campo, valor):
    """Deixa a tela gravada com campo=valor (troca e confirma pelo PC), se ainda não estiver."""
    if _tela()[campo] != valor:
        _monitor(f"{'orientacao' if campo == 'orientacao' else campo} {valor}", 3)
        _monitor("confirma", 1)


def _ok_humano_desde(linha0):
    return "confirmação da tela" in raiz(f"tail -n +{linha0 + 1} /var/log/microscopio.log")


def _sem_ok_humano(f):
    """Teste de tela: um OK apertado no controle durante o teste confirma a troca e muda o resultado.
    Nesse caso a tela é restaurada (horizontal, automático) e o teste fica pulado, não falho."""
    def envolto(a):
        if _tela()["pendente"]:                     # cada teste começa do zero: horizontal e automático
            _monitor("reverte", 3)
        _confirma_tela_em("orientacao", 0)
        _confirma_tela_em("modo", "auto")
        n0 = int(raiz("wc -l < /var/log/microscopio.log").strip())
        try:
            return f(a)
        except AssertionError:
            if _ok_humano_desde(n0):
                if _tela()["pendente"]:
                    _monitor("reverte", 3)
                _confirma_tela_em("orientacao", 0)
                _confirma_tela_em("modo", "auto")
                raise Pulado("alguém apertou OK no controle durante o teste") from None
            raise
    envolto.__name__ = f.__name__
    return envolto


@_sem_ok_humano
def t_tela_orientacoes(a):
    _confirma_tela_em("orientacao", 0)
    _confirma_tela_em("modo", "auto")
    detalhes = []
    for o in (90, 180, 270):
        _monitor(f"orientacao {o}", 3)
        tl = _tela()
        assert tl["orientacao"] == o and tl["pendente"], f"{o}: {tl}"
        assert tl["logica"] == ([720, 1280] if o in (90, 270) else [1280, 720]), tl["logica"]
        envia("captura_tela", 2.5)
        e = estado()
        assert e["fora_da_tela"] == 0, f"{o}: {e['fora_da_tela']} caixas fora da tela"
        time.sleep(4)
        fps = estado()["fps"]
        assert fps >= 29, f"{o}: {fps} fps"
        detalhes.append(f"{o}°: {fps} fps")
        _monitor("reverte", 2)
        assert _tela()["orientacao"] == 0, "reverte não voltou"
    return "; ".join(detalhes) + "; print sem nada fora da tela"


@_sem_ok_humano
def t_tela_volta_sozinha(a):
    n0 = int(raiz("wc -l < /var/log/microscopio.log").strip())
    _monitor("orientacao 90", 2)
    espera(lambda: not _tela()["pendente"], 25, 1, "fim da confirmação")
    if _ok_humano_desde(n0):
        _confirma_tela_em("orientacao", 0)
        raise Pulado("alguém apertou OK no controle durante a espera")
    assert _tela()["orientacao"] == 0, "não voltou sozinha"
    return "sem o OK, voltou à horizontal em 15 s"


@_sem_ok_humano
def t_tela_foto_mesmo_tamanho(a):
    if not estado()["placa"]:
        raise Pulado("sem placa aberta")
    quadro = estado()["quadro"]
    _monitor("orientacao 90", 3)
    antes = estado()["ultima_foto"]
    envia("foto", 1)
    foto = espera(lambda: estado()["ultima_foto"] != antes and estado()["ultima_foto"], 10, msg="foto nova")
    _monitor("reverte", 2)
    tam = raiz(f"python3 -c \"from PIL import Image; print(\\\"%dx%d\\\" % Image.open(\\\"{foto}\\\").size)\"").strip()
    raiz(f"cd /root && python3 -c \"import placas; placas.remove_midia(\\\"{foto}\\\")\"")
    assert tam == quadro, f"foto {tam} com a tela em pé; o quadro é {quadro}"
    return f"foto {tam} com a tela em pé (igual ao quadro); apagada depois"


@_sem_ok_humano
def t_tela_recusa_ocupada(a):
    envia("aumentar_resolucao", 1.5)
    assert estado()["ia_armado"], "não armou"
    _monitor("orientacao 90", 2)
    o = _tela()["orientacao"]
    botao("voltar", 1.5)
    assert o == 0, "girou com a Ferramenta de IA armada"
    return "com a foto com IA armada, a orientação não muda"


@_sem_ok_humano
def t_tela_formato(a):
    s0 = estado()["saida"]
    if not s0:
        raise Pulado("formato de vídeo indisponível")
    _monitor("cor rgb" if s0["cor"] != "rgb" else "cor yuv444", 3)
    s = estado()["saida"]
    assert s["cor"] != s0["cor"] and _tela()["pendente"], f"cor: {s}"
    _monitor("reverte", 3)
    assert estado()["saida"]["cor"] == s0["cor"], "a cor não voltou"
    _monitor("modo 5", 4)
    e = estado()
    assert e["saida"]["modo"] == 5 and e["tela"]["fisica"] == [1280, 720], f"modo: {e['saida']} {e['tela']['fisica']}"
    _monitor("reverte", 4)
    e = estado()
    assert e["saida"]["modo"] == s0["modo"] and e["tela"]["fisica"][0] == s0["w"], "o modo não voltou"
    return f"cor e modo (720p60) trocam e voltam; de volta a {s0['nome']} {s0['cor']}"


def t_tela_edid(a):
    _monitor("detecta", 2)
    e = _tela()["edid"]
    if not e:
        raise Pulado("o monitor não informou EDID (adaptador?)")
    assert e["nome"] and e["nativo"], e
    return f"{e['nome']}: nativo {e['nativo'][0]}x{e['nativo'][1]} {e['nativo'][2]} Hz, VICs {e['vics']}"


@_sem_ok_humano
def t_tela_emergencia(a):
    if not estado()["saida"]:
        raise Pulado("formato de vídeo indisponível")
    _confirma_tela_em("modo", 5)
    for _ in range(5):
        botao("home", 0.25)
    time.sleep(3)
    e = estado()
    assert e["tela"]["modo"] == "auto" and e["tela"]["pendente"], f"emergência: {e['tela']}"
    _monitor("confirma", 1)
    assert json.loads(raiz("cat /etc/estacao/config.json"))["tela"]["modo"] == "auto"
    return f"HOME 5x: de 720p gravado para o automático ({estado()['saida']['nome']}), confirmado"


def t_limpeza(a):
    botao("home", 1)
    if estado()["tela"]["pendente"]:
        _monitor("reverte", 3)
    _confirma_tela_em("orientacao", 0)
    _confirma_tela_em("modo", "auto")
    if R.placa_antes:
        envia(f"placa {R.placa_antes}", 1.5)
        espera(lambda: estado()["placa"] == R.placa_antes, 10, msg="placa anterior de volta")
    raiz(f"cd /root && python3 -c \"import placas; placas.apaga(\\\"{PLACA}\\\")\"")
    assert "sim" not in raiz(f"[ -d /mnt/fotos/{PLACA} ] && echo sim || true")
    return f"placa {R.placa_antes} de volta; {PLACA} na lixeira"


TESTES = [
    ("testes_do_pc", t_testes_do_pc), ("conexao", t_conexao), ("versoes", t_versoes),
    ("pc_atendendo", t_pc_atendendo), ("preparacao", t_preparacao), ("opcoes_do_menu", t_opcoes_do_menu),
    ("menu_rolagem", t_menu_rolagem), ("submenu", t_submenu), ("foco_armado_cancela", t_foco_armado_cancela),
    ("foco_armado_fotografa", t_foco_armado_fotografa), ("bloqueio_sem_oficina", t_bloqueio_sem_oficina),
    ("leitura_com_claude", t_leitura_com_claude), ("nota_nova_pelo_teclado", t_nota_nova_pelo_teclado),
    ("editar_nota", t_editar_nota), ("readme_e_registro", t_readme_e_registro), ("galeria_json", t_galeria_json),
    ("apagar_registra", t_apagar_registra), ("reconexao_usb", t_reconexao_usb), ("log_adbd_gira", t_log_adbd_gira),
    ("tela_orientacoes", t_tela_orientacoes), ("tela_volta_sozinha", t_tela_volta_sozinha),
    ("tela_foto_mesmo_tamanho", t_tela_foto_mesmo_tamanho), ("tela_recusa_ocupada", t_tela_recusa_ocupada),
    ("tela_formato", t_tela_formato), ("tela_edid", t_tela_edid), ("tela_emergencia", t_tela_emergencia),
    ("log_estacao", t_log_estacao), ("limpeza", t_limpeza),
]
SEMPRE = {"conexao", "preparacao", "limpeza"}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Bateria de testes da estação na box")
    p.add_argument("--com-claude", action="store_true")
    p.add_argument("--sem-pc", action="store_true")
    p.add_argument("--so", default="")
    a = p.parse_args()
    so = set(filter(None, a.so.split(",")))
    resultado = {"ok": 0, "falhou": 0, "pulado": 0}
    for nome, f in TESTES:
        if so and nome not in so | SEMPRE:
            continue
        t0 = time.monotonic()
        try:
            det = f(a)
            r, txt = "ok", det
        except Pulado as e:
            r, txt = "pulado", str(e)
        except Exception as e:  # noqa: BLE001
            r, txt = "falhou", f"{type(e).__name__}: {e}"
        resultado[r] += 1
        print(f"{ {'ok': 'OK    ', 'falhou': 'FALHOU', 'pulado': 'PULADO'}[r] } {nome:24s} {time.monotonic() - t0:5.1f} s  {txt}",
              flush=True)
    print(f"\n{resultado['ok']} ok, {resultado['falhou']} falharam, {resultado['pulado']} pulados")
    return 1 if resultado["falhou"] else 0


if __name__ == "__main__":
    sys.exit(main())
