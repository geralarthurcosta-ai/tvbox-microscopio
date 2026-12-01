"""Mapa dos botões do controle: o que cada botão faz em cada tela da estação.

A fonte da verdade é a planilha controle/mapa-botoes.xlsx. Ela é exportada para
/etc/estacao/botoes.json (ferramentas/scripts/planilha_controle.py exporta), que a estação lê ao
iniciar. Este módulo guarda o padrão de fábrica, usado quando o JSON não existe ou falta uma tela.

Padrão universal adotado (TV box / Android TV / Enigma2):
  OK confirma ou faz a ação principal; VOLTAR sobe um nível e nunca apaga; HOME leva ao ao vivo de
  qualquer tela; MENU abre as opções da tela atual (a ajuda está nelas); setas navegam; "+" avança
  ou aumenta e "−" volta ou diminui; DEL apaga o que está selecionado; as teclas coloridas mantêm a
  mesma família de função em todas as telas e a tela mostra a legenda delas.
"""
import json

# Botões físicos, na ordem do controle: (id, como aparece na tela, onde fica)
BOTOES = [
    ("power", "POWER", "topo, vermelho"), ("mouse", "MOUSE", "topo (só IR)"),
    ("home", "HOME", "abaixo das setas"), ("menu", "MENU", "abaixo das setas"),
    ("voltar", "VOLTAR", "abaixo das setas"),
    ("cima", "▲", "setas"), ("baixo", "▼", "setas"), ("esquerda", "◀", "setas"), ("direita", "▶", "setas"),
    ("ok", "OK", "centro das setas"),
    ("vol+", "VOL+", "lateral"), ("vol-", "VOL−", "lateral"), ("pg+", "PG+", "lateral"), ("pg-", "PG−", "lateral"),
    ("1", "1", "números"), ("2", "2", "números"), ("3", "3", "números"), ("4", "4", "números"),
    ("5", "5", "números"), ("6", "6", "números"), ("7", "7", "números"), ("8", "8", "números"),
    ("9", "9", "números"), ("0", "0", "números"),
    ("del", "DEL", "ao lado do 0"), ("tvzinha", "TV", "ao lado do 0"),
    ("vermelho", "VERMELHO", "coloridas"), ("verde", "VERDE", "coloridas"),
    ("amarelo", "AMARELO", "coloridas"), ("azul", "AZUL", "coloridas"),
    ("camera", "SNAP", "no próprio microscópio"),
]
NOME_TELA = {b: n for b, n, _ in BOTOES}

# Telas (colunas da planilha). "global" vale em todas, a não ser que a tela defina o botão.
CONTEXTOS = [
    ("global", "Todas as telas"),
    ("ao_vivo", "Ao vivo"),
    ("galeria_placas", "Galeria · placas"),
    ("galeria_grade", "Galeria · grade"),
    ("galeria_item", "Galeria · foto/vídeo"),
    ("marcacao", "Marcando pino"),
    ("notas", "Notas"),
    ("opcoes", "Menu de opções"),
    ("ajuda", "Ajuda"),
    ("teclado", "Teclado do nome"),
    ("confirmacao", "Confirmação"),
]
BLOQUEADO = "—"     # na célula: o botão não faz nada nesta tela (nem o global)

# (contexto, ação) -> (rótulo curto na tela, descrição, exemplo de voz)
_V = "ao_vivo"
ACOES = {
    ("global", "tela"): ("tela", "liga/desliga a imagem", "“apaga a tela”"),
    ("global", "inicio"): ("início", "fecha o que estiver aberto e volta ao ao vivo", "“sai”"),
    ("global", "opcoes"): ("opções", "menu com as opções da tela atual (girar, ajuda…)", ""),
    ("global", "galeria"): ("galeria", "abre / fecha a galeria", "“abre a galeria”"),
    ("global", "ajuda"): ("ajuda", "ajuda da tela atual (só com o controle no Bluetooth)", "“ajuda”"),
    (_V, "foto"): ("foto", "tira foto como está na tela", "“tira uma foto”"),
    (_V, "zoom+"): ("zoom +", "aumenta o zoom", "“mais zoom”"),
    (_V, "zoom-"): ("zoom −", "diminui o zoom", "“menos zoom”"),
    (_V, "zoom_min"): ("zoom 1x", "sem zoom", "“sem zoom”"),
    (_V, "zoom_max"): ("zoom máx.", "zoom máximo", "“zoom máximo”"),
    (_V, "mover_esq"): ("mover", "move a imagem para a esquerda", "“vai pra esquerda”"),
    (_V, "mover_dir"): ("mover", "move a imagem para a direita", "“vai pra direita”"),
    (_V, "mover_cima"): ("mover", "move a imagem para cima", "“sobe”"),
    (_V, "mover_baixo"): ("mover", "move a imagem para baixo", "“desce”"),
    (_V, "centralizar"): ("centralizar", "volta a imagem para o centro", "“centraliza”"),
    (_V, "reset"): ("normal", "volta zoom, posição e comparação ao normal", "“volta ao normal”"),
    (_V, "congelar"): ("congelar", "congela / solta a imagem", "“congela”"),
    (_V, "reticula"): ("retícula", "mostra / esconde a mira", "“mostra a mira”"),
    (_V, "foco"): ("assistente de foco", "barra de nitidez do centro da imagem (liga / desliga)", ""),
    (_V, "girar"): ("girar 90°", "gira a câmera 90° (vale para foto e vídeo)", "“gira” · “de cabeça pra baixo”"),
    (_V, "brilho+"): ("brilho +", "mais claro", "“mais claro”"),
    (_V, "brilho-"): ("brilho −", "mais escuro", "“mais escuro”"),
    (_V, "apagar_ultima"): ("apagar última", "apaga a última foto ou vídeo (confirma)", "“apaga a última foto”"),
    (_V, "nomear_placa"): ("nova placa", "abre o teclado para o nome da placa", "“nova placa fonte ATX”"),
    (_V, "renomear_placa"): ("renomear placa", "troca o nome da placa atual", "“muda o nome da placa pra …”"),
    (_V, "apagar_placa"): ("apagar placa", "manda a placa atual para a lixeira (confirma)", "“apaga essa placa”"),
    (_V, "comparar"): ("comparar", "compara com a última foto", "“compara”"),
    (_V, "gravar"): ("gravar", "começa / para o vídeo", "“grava” · “para”"),
    (_V, "tela_limpa"): ("ocultar", "ciclo: esconde a info da placa → tela limpa → mostra tudo", "“tela limpa”"),
    ("galeria_placas", "sel_cima"): ("escolher", "placa de cima", "“anterior”"),
    ("galeria_placas", "sel_baixo"): ("escolher", "placa de baixo", "“próxima”"),
    ("galeria_placas", "pagina_ant"): ("página", "6 placas para cima", ""),
    ("galeria_placas", "pagina_prox"): ("página", "6 placas para baixo", ""),
    ("galeria_placas", "abrir"): ("abrir", "abre a placa escolhida", "“abre essa”"),
    ("galeria_placas", "subir"): ("sair", "sai da galeria", "“volta”"),
    ("galeria_placas", "nomear_placa"): ("nova placa", "abre o teclado para uma placa nova", "“nova placa …”"),
    ("galeria_placas", "apagar"): ("apagar", "apaga a placa escolhida e tudo dela (confirma)", ""),
    ("galeria_grade", "cursor_esq"): ("escolher", "item à esquerda", "“anterior”"),
    ("galeria_grade", "cursor_dir"): ("escolher", "item à direita", "“próxima”"),
    ("galeria_grade", "cursor_cima"): ("escolher", "linha de cima", ""),
    ("galeria_grade", "cursor_baixo"): ("escolher", "linha de baixo", ""),
    ("galeria_grade", "pagina_ant"): ("página", "12 itens para trás", ""),
    ("galeria_grade", "pagina_prox"): ("página", "12 itens para frente", ""),
    ("galeria_grade", "abrir"): ("abrir", "abre o item escolhido", "“abre essa”"),
    ("galeria_grade", "subir"): ("placas", "volta para a lista de placas", "“volta”"),
    ("galeria_grade", "apagar"): ("apagar", "apaga o item (DEL 2x)", ""),
    ("galeria_grade", "nomear_placa"): ("nova placa", "abre o teclado para uma placa nova", "“nova placa …”"),
    ("galeria_item", "anterior"): ("trocar", "item anterior", "“anterior”"),
    ("galeria_item", "proximo"): ("trocar", "próximo item", "“próxima”"),
    ("galeria_item", "tocar"): ("toca", "vídeo: toca / para", "“toca o vídeo”"),
    ("galeria_item", "subir"): ("grade", "volta para a grade", "“volta”"),
    ("galeria_item", "marcar"): ("marcar", "foto: marca um pino", "“marca”"),
    ("galeria_item", "anotacoes"): ("ocultar", "ciclo: esconde dicas e info → esconde pinos e notas → mostra tudo",
                                    "“esconde as anotações”"),
    ("galeria_item", "ouvir_notas"): ("notas", "foto: lista de notas (ouvir, regravar, apagar)", "“ouvir as notas”"),
    ("galeria_item", "girar_foto"): ("girar foto", "foto: gira o arquivo 90° (com os pinos)", "“gira”"),
    ("galeria_item", "nova_nota"): ("nova nota de texto", "item: escreve uma nota no teclado da box", ""),
    ("galeria_item", "ferramentas_ia"): ("ferramentas de IA", "foto: submenu com aumentar qualidade e analisar com IA", ""),
    ("galeria_item", "aumentar_resolucao"): ("aumentar qualidade com IA", "foto: aumento de resolução (o PC processa)", ""),
    ("galeria_item", "analisar_ia"): ("analisar com IA", "foto: leitura da marcação pelo Claude (só com o PC atendendo)", ""),
    ("galeria_item", "apagar_rajada"): ("apagar rajada", "foto: apaga os quadros guardados (OK 2x)", ""),
    ("galeria_item", "apagar"): ("apagar", "apaga o item (DEL 2x)", "“apaga essa foto”"),
    ("galeria_item", "zoom+"): ("zoom +", "aumenta o zoom na foto", "“mais zoom”"),
    ("galeria_item", "zoom-"): ("zoom −", "diminui o zoom na foto", "“menos zoom”"),
    ("galeria_item", "zoom_min"): ("zoom 1x", "sem zoom", ""),
    ("galeria_item", "zoom_max"): ("zoom máx.", "zoom máximo", ""),
    ("galeria_item", "mover_esq"): ("mover", "move a foto", ""),
    ("galeria_item", "mover_dir"): ("mover", "move a foto", ""),
    ("galeria_item", "mover_cima"): ("mover", "move a foto", ""),
    ("galeria_item", "mover_baixo"): ("mover", "move a foto", ""),
    ("galeria_item", "centralizar"): ("centralizar", "centraliza a foto", ""),
    ("marcacao", "mira_esq"): ("mira", "move a mira", ""),
    ("marcacao", "mira_dir"): ("mira", "move a mira", ""),
    ("marcacao", "mira_cima"): ("mira", "move a mira", ""),
    ("marcacao", "mira_baixo"): ("mira", "move a mira", ""),
    ("marcacao", "pino"): ("marca", "fixa um pino na mira", ""),
    ("marcacao", "desfaz_pino"): ("desfaz", "remove o último pino", "“desfaz”"),
    ("marcacao", "fim_marcacao"): ("termina", "sai da marcação", "“pronto”"),
    ("notas", "sel_cima"): ("escolher", "nota de cima", "“anterior”"),
    ("notas", "sel_baixo"): ("escolher", "nota de baixo", "“próxima”"),
    ("notas", "tocar_nota"): ("toca/para", "toca a nota pela P2 / para", "“toca a nota”"),
    ("notas", "volume+"): ("volume +", "volume da saída P2", ""),
    ("notas", "volume-"): ("volume −", "volume da saída P2", ""),
    ("notas", "apagar_nota"): ("apagar", "apaga a nota (DEL 2x); o pino sai junto se nenhuma outra nota usa ele", ""),
    ("notas", "regravar_nota"): ("regravar", "fala de novo a nota (segure o MIC); confirma antes de trocar", ""),
    ("notas", "editar_nota"): ("editar", "edita o texto da nota no teclado da box", ""),
    ("notas", "fechar"): ("fecha", "fecha o menu de notas", "“volta”"),
    ("opcoes", "sel_cima"): ("escolher", "opção de cima", ""),
    ("opcoes", "sel_baixo"): ("escolher", "opção de baixo", ""),
    ("opcoes", "executar"): ("faz", "executa a opção escolhida", "“abre essa”"),
    ("opcoes", "fechar"): ("fecha", "fecha o menu", "“volta”"),
    ("ajuda", "pagina_ant"): ("página", "página anterior", "“página anterior”"),
    ("ajuda", "pagina_prox"): ("página", "próxima página", "“próxima página”"),
    ("ajuda", "fechar"): ("fecha", "fecha a ajuda", "“fecha a ajuda”"),
    ("teclado", "salvar"): ("salvar", "salva o nome", "“salva”"),
    ("teclado", "cancelar"): ("cancelar", "fecha sem salvar", "“cancela”"),
    ("teclado", "apagar_letra"): ("apaga", "apaga a letra", ""),
    ("confirmacao", "sim"): ("sim", "confirma a pergunta", "“sim”"),
    ("confirmacao", "nao"): ("não", "cancela a pergunta", "“não”"),
    (_V, "ferramentas_ia"): ("ferramentas de IA", "submenu: tira a foto e aumenta a qualidade ou analisa com IA", ""),
    (_V, "aumentar_resolucao"): ("aumentar qualidade com IA", "tira a foto e pede o aumento de resolução (o PC processa)", ""),
    (_V, "analisar_ia"): ("analisar com IA", "tira a foto e pede a leitura pelo Claude (só com o PC atendendo)", ""),
    (_V, "monitor"): ("tela", "submenu: orientação do monitor, formato de vídeo e detectar o monitor", ""),
    ("monitor", "tela_orientacao"): ("orientação", "gira a tela: horizontal, vertical, horizontal e vertical reversas", ""),
    ("monitor", "tela_formato"): ("formato", "resolução e frequência da saída HDMI", ""),
    ("monitor", "tela_cor"): ("cor", "RGB ou YUV444 na saída HDMI", ""),
    ("monitor", "tela_faixa"): ("faixa", "faixa de cor limitada ou completa", ""),
    ("monitor", "tela_detectar"): ("detectar monitor", "lê o EDID do monitor e mostra o que ele informa", ""),
    ("ferramentas_ia", "aumentar_resolucao"): ("aumentar qualidade com IA", "aumento de resolução pela Oficina no PC", ""),
    ("ferramentas_ia", "analisar_ia"): ("analisar com IA", "leitura da marcação pelo Claude no PC", ""),
}
# Ações do ao vivo que também valem na foto aberta (zoom e mover a foto)
for _a in ("zoom+", "zoom-", "zoom_min", "zoom_max", "mover_esq", "mover_dir", "mover_cima", "mover_baixo",
           "centralizar"):
    assert ("galeria_item", _a) in ACOES

# Teclas do editor do teclado na tela: fixas (não entram na planilha como editáveis)
TECLADO_EDITOR = ("cima", "baixo", "esquerda", "direita", "ok", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0")

MAPA_PADRAO = {
    "global": {"power": "tela", "home": "inicio", "menu": "opcoes", "mouse": "opcoes", "tvzinha": "galeria"},
    "ao_vivo": {
        "ok": "foto", "camera": "foto", "verde": "foto",
        "cima": "zoom+", "baixo": "zoom-", "pg+": "zoom+", "pg-": "zoom-",
        "esquerda": "mover_esq", "direita": "mover_dir", "4": "mover_esq", "6": "mover_dir",
        "2": "mover_cima", "8": "mover_baixo", "5": "centralizar",
        "voltar": "reset", "amarelo": "congelar", "azul": "reticula",
        "vol+": "brilho+", "vol-": "brilho-", "del": "apagar_ultima", "vermelho": "nomear_placa",
        "1": "zoom_min", "3": "zoom_max", "7": "comparar", "9": "gravar", "0": "tela_limpa",
    },
    "galeria_placas": {
        "cima": "sel_cima", "baixo": "sel_baixo", "pg+": "pagina_prox", "pg-": "pagina_ant",
        "ok": "abrir", "voltar": "subir", "vermelho": "nomear_placa", "del": "apagar",
    },
    "galeria_grade": {
        "esquerda": "cursor_esq", "direita": "cursor_dir", "cima": "cursor_cima", "baixo": "cursor_baixo",
        "pg+": "pagina_prox", "pg-": "pagina_ant", "ok": "abrir", "voltar": "subir", "del": "apagar",
        "vermelho": "nomear_placa",
    },
    "galeria_item": {
        "esquerda": "anterior", "direita": "proximo", "pg+": "proximo", "pg-": "anterior",
        "ok": "tocar", "voltar": "subir", "azul": "marcar", "amarelo": "anotacoes", "verde": "ouvir_notas",
        "del": "apagar", "cima": "zoom+", "baixo": "zoom-", "1": "zoom_min", "3": "zoom_max",
        "4": "mover_esq", "6": "mover_dir", "2": "mover_cima", "8": "mover_baixo", "5": "centralizar",
    },
    "marcacao": {
        "esquerda": "mira_esq", "direita": "mira_dir", "cima": "mira_cima", "baixo": "mira_baixo",
        "ok": "pino", "del": "desfaz_pino", "voltar": "fim_marcacao", "azul": "fim_marcacao", "menu": BLOQUEADO,
    },
    "notas": {
        "cima": "sel_cima", "baixo": "sel_baixo", "ok": "tocar_nota", "voltar": "fechar", "verde": "fechar",
        "vol+": "volume+", "vol-": "volume-", "del": "apagar_nota", "vermelho": "regravar_nota", "amarelo": "editar_nota",
        "menu": BLOQUEADO,
    },
    "opcoes": {"cima": "sel_cima", "baixo": "sel_baixo", "ok": "executar", "voltar": "fechar", "menu": "fechar",
               "mouse": "fechar"},
    "ajuda": {"esquerda": "pagina_ant", "direita": "pagina_prox", "pg+": "pagina_prox", "pg-": "pagina_ant",
              "ok": "fechar", "voltar": "fechar", "menu": "fechar", "mouse": "fechar"},
    "teclado": {"verde": "salvar", "vermelho": "cancelar", "voltar": "cancelar", "del": "apagar_letra",
                "home": "cancelar", "menu": BLOQUEADO, "mouse": BLOQUEADO, "tvzinha": BLOQUEADO},
    "confirmacao": {"ok": "sim", "verde": "sim", "voltar": "nao", "vermelho": "nao", "home": "nao"},
}

# Opções do MENU, por tela, na ordem (a primeira vem selecionada: MENU, OK = girar)
OPCOES = {
    "ao_vivo": ["girar", "ferramentas_ia", "congelar", "reticula", "comparar", "gravar", "tela_limpa", "nomear_placa",
                "renomear_placa", "apagar_placa", "monitor", "ajuda"],
    "galeria_placas": ["abrir", "nomear_placa", "apagar", "ajuda"],
    "galeria_grade": ["abrir", "apagar", "nomear_placa", "ajuda"],
    "galeria_item": ["girar_foto", "ferramentas_ia", "marcar", "ouvir_notas", "nova_nota", "anotacoes", "tocar", "apagar_rajada",
                     "apagar", "ajuda"],
    "ferramentas_ia": ["aumentar_resolucao", "analisar_ia"],     # submenu "Ferramentas de IA"
    "monitor": ["tela_orientacao", "tela_formato", "tela_cor", "tela_faixa", "tela_detectar"],   # submenu "Tela"
}

# Dica na base da tela: ações (ou grupos com um rótulo) na ordem; a tecla sai do mapa
DICAS = {
    "galeria_placas": [(("sel_cima", "sel_baixo"), "escolher"), "abrir", "nomear_placa", "apagar", "subir"],
    "galeria_grade": [(("cursor_esq", "cursor_dir", "cursor_cima", "cursor_baixo"), "escolher"), "abrir",
                      "apagar", "subir", "opcoes"],
    "galeria_item": [(("anterior", "proximo"), "trocar"), "marcar", "ouvir_notas", "anotacoes", "opcoes", "subir"],
    "galeria_video": [(("anterior", "proximo"), "trocar"), "tocar", "apagar", "subir"],
    "marcacao": [(("mira_esq", "mira_dir", "mira_cima", "mira_baixo"), "mira"), "pino", "desfaz_pino",
                 "fim_marcacao"],
    "notas": [(("sel_cima", "sel_baixo"), "escolher"), "tocar_nota", "editar_nota", "regravar_nota", "apagar_nota",
              (("volume+", "volume-"), "volume"), "fechar"],
    "opcoes": [(("sel_cima", "sel_baixo"), "escolher"), "executar", "fechar"],
}


def carrega(caminho="/etc/estacao/botoes.json"):
    """(mapa, opções) em uso: o padrão, com cada tela substituída pela da planilha exportada, se houver."""
    mapa = {c: dict(m) for c, m in MAPA_PADRAO.items()}
    opcoes = {c: list(v) for c, v in OPCOES.items()}
    try:
        with open(caminho, encoding="utf-8") as f:
            externo = json.load(f)
    except (OSError, ValueError):
        return mapa, opcoes
    for ctx, m in externo.get("mapa", {}).items():
        if ctx in mapa and isinstance(m, dict):
            mapa[ctx] = {str(b): str(a) for b, a in m.items()}
    if valida(mapa):                       # planilha com erro: fica no padrão, não num mapa quebrado
        mapa = {c: dict(m) for c, m in MAPA_PADRAO.items()}
    for ctx, v in externo.get("opcoes", {}).items():
        if isinstance(v, list):
            opcoes[ctx] = [str(a) for a in v]
    return mapa, opcoes


def acao(mapa, ctx, botao):
    """Ação do botão na tela: a da tela, senão a global. None = nada."""
    a = mapa.get(ctx, {}).get(botao)
    if a is None:
        a = mapa["global"].get(botao)
    return None if a in (None, "", BLOQUEADO) else a


def teclas_de(mapa, ctx, acao_alvo):
    """Botões que disparam a ação na tela (para dicas e legenda)."""
    teclas = [b for b, _, _ in BOTOES if acao(mapa, ctx, b) == acao_alvo]
    return teclas


def janela_menu(n, sel, topo, visiveis=8):
    """Primeira opção mostrada num menu de n opções com no máximo 'visiveis' na tela, para a selecionada
    ficar visível (o ▼ no último volta ao primeiro, e a janela vai junto)."""
    if n <= visiveis:
        return 0
    topo = max(0, min(topo, n - visiveis))
    if sel < topo:
        return sel
    if sel >= topo + visiveis:
        return sel - visiveis + 1
    return topo


def rotulo(ctx, a):
    info = ACOES.get((ctx, a)) or ACOES.get(("global", a)) or ACOES.get(("ao_vivo", a))
    return info[0] if info else a


def valida(mapa):
    """Problemas no mapa: ação que não existe na tela. Devolve lista de textos."""
    erros = []
    for ctx, m in mapa.items():
        for b, a in m.items():
            if a == BLOQUEADO:
                continue
            if b not in NOME_TELA and b != "mic":
                erros.append(f"{ctx}: botão desconhecido {b!r}")
            if (ctx, a) not in ACOES and ("global", a) not in ACOES:
                erros.append(f"{ctx}: {b} -> ação {a!r} não existe nesta tela")
    return erros


assert not valida(MAPA_PADRAO), valida(MAPA_PADRAO)
