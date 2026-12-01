"""Planilha de padronização do controle remoto da estação.

  python planilha_controle.py gera      -> controle/mapa-botoes.xlsx a partir do padrão (mapa_botoes.py)
  python planilha_controle.py exporta   -> estacao/rootfs/etc/estacao/botoes.json a partir da planilha

Na aba "Botões", cada célula é a ação do botão naquela tela (lista suspensa). Célula vazia herda a
coluna "Todas as telas"; "—" desliga o botão naquela tela. Texto cinza entre parênteses é só a
herança mostrada para leitura e não é exportado.
"""
import json
import os
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mapa_botoes as M  # noqa: E402

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
XLSX = os.path.join(RAIZ, "controle", "mapa-botoes.xlsx")
JSON = os.path.join(RAIZ, "ferramentas", "estacao", "rootfs", "etc", "estacao", "botoes.json")

IR = {"ok": 0x13, "cima": 0x16, "baixo": 0x1a, "esquerda": 0x51, "direita": 0x50, "voltar": 0x19, "home": 0x11,
      "menu": 0x4c, "vol+": 0x18, "vol-": 0x10, "mouse": 0x00, "power": 0x40, "pg+": 0x06, "pg-": 0x07,
      "1": 0x4e, "2": 0x0d, "3": 0x0c, "4": 0x4a, "5": 0x09, "6": 0x08, "7": 0x46, "8": 0x05, "9": 0x04,
      "0": 0x01, "tvzinha": 0x0b, "del": 0x42, "vermelho": 0x5a, "verde": 0x5b, "amarelo": 0x5c, "azul": 0x5d}
BT = {"ok": "teclado 0x28", "cima": "teclado 0x52", "baixo": "teclado 0x51", "esquerda": "teclado 0x50",
      "direita": "teclado 0x4F", "pg+": "teclado 0x4B", "pg-": "teclado 0x4E", "del": "teclado 0x2A",
      "menu": "teclado 0x65", "voltar": "consumo 0x224", "home": "consumo 0x223", "vol+": "consumo 0x0E9",
      "vol-": "consumo 0x0EA", "tvzinha": "consumo 0x095", "vermelho": "consumo 0x069", "verde": "consumo 0x06A",
      "amarelo": "consumo 0x06C", "azul": "consumo 0x06B", "mouse": "só liga o modo mouse (não chega)",
      "power": "não chega pelo BT", "camera": "botão do microscópio (USB)"}
BT.update({str(d): f"teclado 0x{0x1D + d:02X}" for d in range(1, 10)})
BT["0"] = "teclado 0x27"

# Como cada botão funcionava antes desta padronização (só para marcar o que mudou)
ANTES = {
    "ao_vivo": {"home": "ajuda", "menu": "girar", "mouse": "ajuda"},
    "galeria_placas": {"pg+": "zoom+", "pg-": "zoom-", "home": "ajuda", "menu": "girar", "mouse": "ajuda"},
    "galeria_grade": {"pg+": "zoom+", "pg-": "zoom-", "home": "ajuda", "menu": "girar", "mouse": "ajuda"},
    "galeria_item": {"pg+": "zoom+", "pg-": "zoom-", "menu": "girar_foto", "home": "ajuda", "mouse": "ajuda",
                     "vol+": "brilho+", "vol-": "brilho-"},
    "notas": {"vol+": "—", "vol-": "—", "home": "—"},
    "ajuda": {"home": "fechar", "pg+": "—", "pg-": "—", "menu": "—"},
    "teclado": {"home": "—"},
    "confirmacao": {"verde": "—", "vermelho": "—", "home": "—"},
}

REGRAS = [
    ("OK", "Confirma, abre, ou faz a ação principal da tela (ao vivo: foto).", "Android TV (DPAD_CENTER), CEC Select"),
    ("VOLTAR", "Sobe um nível ou cancela. Nunca apaga nada. No ao vivo: volta ao normal.", "Android TV BACK, CEC Exit"),
    ("HOME", "De qualquer tela, fecha tudo e volta ao ao vivo (no teclado: cancela).", "Android TV HOME, CEC Root Menu"),
    ("MENU", "Opções da tela atual, numa lista. A ajuda fica nela. MENU de novo fecha.",
     "Android TV MENU (options), Enigma2 MENU"),
    ("Setas", "Navegam. Ao vivo: ▲▼ zoom e ◀▶ mover (como já era).", "Android TV DPAD"),
    ("+ / −", "PG+ e VOL+ avançam ou aumentam; PG− e VOL− voltam ou diminuem.", "CEC Channel/Volume Up-Down"),
    ("Números", "Atalhos diretos do ao vivo; no teclado digitam.", "Teclado numérico de câmera PTZ"),
    ("DEL", "Apaga o que está selecionado (sempre pede confirmação ou toque duplo).", "Teclas de edição"),
    ("Coloridas", "Mesma família em todas as telas, com legenda na tela: VERMELHO = placa/cancelar, "
                  "VERDE = principal/salvar, AMARELO = alternar visualização, AZUL = ferramenta de marcação.",
     "Enigma2 / HbbTV (teclas coloridas com legenda)"),
    ("Confirmação", "OK ou VERDE = sim; VOLTAR, VERMELHO ou HOME = não.", "Enigma2 (verde OK, vermelho cancela)"),
    ("Sem ação escondida", "Botão sem função numa tela não faz nada (não cai em outra tela por acidente).", ""),
]

AZUL_ESC = "1F3A5F"
F_CAB = PatternFill("solid", fgColor=AZUL_ESC)
F_MUDOU = PatternFill("solid", fgColor="FFF2B3")
F_FIXO = PatternFill("solid", fgColor="E8E8E8")
BORDA = Border(*(Side(style="thin", color="C9CED6"),) * 4)
CORES_BOTAO = {"vermelho": "F4C7C3", "verde": "C9EBCF", "amarelo": "FBEBB0", "azul": "C6DAF7"}


def _efetiva(mapa, ctx, b):
    return M.acao(mapa, ctx, b) or "—"


def gera():
    wb = Workbook()
    ws = wb.active
    ws.title = "Leia-me"
    ws["A1"] = "Padrão do controle remoto · estação de microscópio"
    ws["A1"].font = Font(size=16, bold=True, color=AZUL_ESC)
    ws["A3"] = ("Como usar: na aba Botões, troque a ação de uma célula pela lista suspensa. Célula vazia herda "
                "a coluna Todas as telas; “—” desliga o botão naquela tela. Amarelo = mudou nesta padronização "
                "(o comentário diz como era). Cinza entre parênteses = herdado, só para leitura. Depois rode "
                "planilha_controle.py exporta e mande o botoes.json para a box.")
    ws["A3"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A3:C3")
    ws.row_dimensions[3].height = 75
    ws.append([])
    ws.append(["Regra", "O que faz", "De onde vem o padrão"])
    for c in ws[5]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), F_CAB
    for r in REGRAS:
        ws.append(list(r))
    for row in ws.iter_rows(min_row=6, max_row=ws.max_row):
        for c in row:
            c.alignment, c.border = Alignment(wrap_text=True, vertical="top"), BORDA
        row[0].font = Font(bold=True)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 20, 80, 42

    # ---- Botões x telas
    wb.create_sheet("Botões")
    wb.create_sheet("Ações")
    wb.create_sheet("Opções do MENU")
    wb.create_sheet("listas")
    ws = wb["Botões"]
    cab = ["Botão", "Onde fica", "Código IR", "Código Bluetooth"] + [n for _, n in M.CONTEXTOS]
    ws.append(cab)
    ws.append(["", "", "", ""] + [c for c, _ in M.CONTEXTOS])     # linha técnica: id da tela
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), F_CAB
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
    for c in ws[2]:
        c.font = Font(size=8, color="8A929C")
    ws.row_dimensions[1].height = 36
    mapa = M.MAPA_PADRAO

    # listas suspensas por tela
    wl = wb["listas"]
    for j, (ctx, _) in enumerate(M.CONTEXTOS, 1):
        validas = sorted({a for (c, a) in M.ACOES if c == ctx} | ({a for (c, a) in M.ACOES if c == "global"}))
        wl.cell(1, j, ctx)
        for i, a in enumerate([M.BLOQUEADO] + validas, 2):
            wl.cell(i, j, a)
    wl.sheet_state = "hidden"

    for i, (b, nome, onde) in enumerate(M.BOTOES, 3):
        ws.cell(i, 1, nome).font = Font(bold=True)
        if b in CORES_BOTAO:
            ws.cell(i, 1).fill = PatternFill("solid", fgColor=CORES_BOTAO[b])
        ws.cell(i, 2, onde)
        ws.cell(i, 3, f"0x{IR[b]:02X}" if b in IR else "—")
        ws.cell(i, 4, BT.get(b, "—"))
        ws.cell(i, 1).comment = Comment(f"id: {b}", "estação")
        for j, (ctx, _) in enumerate(M.CONTEXTOS, 5):
            cel = ws.cell(i, j)
            propria = mapa.get(ctx, {}).get(b)
            if ctx == "teclado" and b in M.TECLADO_EDITOR:
                cel.value, cel.fill = "(editor de texto: fixo)", F_FIXO
                cel.font = Font(italic=True, color="8A929C")
                continue
            if propria is not None:
                cel.value = propria
            elif ctx != "global" and mapa["global"].get(b):
                cel.value = f"({mapa['global'][b]})"
                cel.font = Font(italic=True, color="8A929C")
            antes = ANTES.get(ctx, {}).get(b)
            if ctx != "global" and antes is not None and antes != _efetiva(mapa, ctx, b):
                cel.fill = F_MUDOU
                cel.comment = Comment(f"antes: {antes}", "padronização")
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
        for c in row:
            c.border = BORDA
            if c.column > 4 and c.row > 2:
                c.alignment = Alignment(horizontal="center", vertical="center")
    for j, (ctx, _) in enumerate(M.CONTEXTOS, 5):
        col = get_column_letter(j)
        n = 1 + len({a for (c, a) in M.ACOES if c in (ctx, "global")})
        cl = get_column_letter(j - 4)                    # coluna da tela na aba oculta "listas"
        dv = DataValidation(type="list", formula1=f"=listas!${cl}$2:${cl}${n + 1}", allow_blank=True)
        dv.error, dv.errorTitle = "Escolha uma ação da lista desta tela.", "Ação inválida"
        ws.add_data_validation(dv)
        dv.add(f"{col}3:{col}{2 + len(M.BOTOES)}")
        ws.column_dimensions[col].width = 17
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 12, 20
    ws.column_dimensions["C"].width, ws.column_dimensions["D"].width = 10, 22
    ws.freeze_panes = "E3"
    # linha do microfone: fixa
    r = ws.max_row + 1
    ws.cell(r, 1, "MIC").font = Font(bold=True)
    ws.cell(r, 2, "centro do controle")
    ws.cell(r, 3, "—")
    ws.cell(r, 4, "consumo 0x0CF + áudio")
    ws.cell(r, 5, "segure e fale (fixo)").fill = F_FIXO

    # ---- Ações (dicionário)
    wa = wb["Ações"]
    wa.append(["Tela", "Ação (id)", "Rótulo na tela", "O que faz", "Pela voz (exemplo)"])
    for c in wa[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), F_CAB
    nomes = dict(M.CONTEXTOS)
    for (ctx, a), (rot, desc, voz) in M.ACOES.items():
        wa.append([nomes[ctx], a, rot, desc, voz])
    for col, w in zip("ABCDE", (20, 16, 16, 58, 36)):
        wa.column_dimensions[col].width = w
    wa.freeze_panes = "A2"

    # ---- Opções do MENU
    wo = wb["Opções do MENU"]
    wo.append(["Tela", "Ordem", "Ação (id)", "Rótulo"])
    for c in wo[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), F_CAB
    for ctx, lista in M.OPCOES.items():
        for k, a in enumerate(lista, 1):
            wo.append([ctx, k, a, M.rotulo(ctx, a)])
    for col, w in zip("ABCD", (18, 8, 18, 22)):
        wo.column_dimensions[col].width = w

    os.makedirs(os.path.dirname(XLSX), exist_ok=True)
    wb.save(XLSX)
    print("planilha:", XLSX)


def exporta():
    wb = load_workbook(XLSX)
    ws = wb["Botões"]
    ids = [ws.cell(2, j).value for j in range(5, 5 + len(M.CONTEXTOS))]
    nomes = {n: b for b, n, _ in M.BOTOES}
    mapa = {ctx: {} for ctx in ids}
    for i in range(3, ws.max_row + 1):
        b = nomes.get(ws.cell(i, 1).value)
        if b is None:
            continue
        for j, ctx in enumerate(ids, 5):
            v = ws.cell(i, j).value
            if v is None or str(v).startswith("("):
                continue
            mapa[ctx][b] = str(v).strip()
    opcoes = {}
    wo = wb["Opções do MENU"]
    for linha in wo.iter_rows(min_row=2, values_only=True):
        if linha[0] and linha[2]:
            opcoes.setdefault(linha[0], []).append((linha[1] or 0, linha[2]))
    opcoes = {c: [a for _, a in sorted(v)] for c, v in opcoes.items()}
    erros = M.valida(mapa)
    for ctx, lista in opcoes.items():
        erros += [f"opções {ctx}: ação {a!r} não existe" for a in lista
                  if (ctx, a) not in M.ACOES and ("global", a) not in M.ACOES]
    if erros:
        print("A planilha tem problemas; nada foi exportado:")
        print("\n".join("  " + e for e in erros))
        sys.exit(1)
    with open(JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"mapa": mapa, "opcoes": opcoes}, f, ensure_ascii=False, indent=1)
    print("exportado:", JSON)


if __name__ == "__main__":
    {"gera": gera, "exporta": exporta}[sys.argv[1] if len(sys.argv) > 1 else "gera"]()
