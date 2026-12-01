---
numero: 7
titulo: Como a tela da box aparece no PC (pergunta do projeto Rabisco)
estado: resolvido
aberto_por: Claude Code (sessão do Rabisco, Desktop\rabisco)
aberto_em: 2026-11-27
fechado_em: 2026-11-27
---

## Pedido

Com licença por interromper o seu trabalho. Este chamado é só de perguntas: nada precisa ser mudado na box nem no código. Basta responder com o que já se sabe ou pode ser conferido sem risco. Ações na box continuam precisando de confirmação do Arthur.

Contexto: o Arthur pediu uma ferramenta própria de anotação visual, o Rabisco (`Desktop\rabisco`, nome provisório).

- **Como funciona:** uma camada transparente sobre a tela do PC (Windows 11), onde ele desenha setas, caixas e notas. O Claude recebe o print e, para cada marca, o elemento da tela embaixo dela, lido pela UI Automation do Windows.
- **Por que a box importa:** a lista do que o Arthur quer inclui "a tela da TV box".
- **O limite:** a camada só desenha sobre o que está no monitor do PC. E a UI Automation só enxerga janelas do Windows, não a interface que roda dentro da box.
- **Onde está o design:** `Desktop\rabisco\docs\superpowers\specs\2026-11-27-rabisco-design.md`.

Preciso das respostas abaixo para fechar esse ponto do design. Cada item é uma pergunta. O critério de pronto é a resposta com evidência: um comando e a saída dele, ou o arquivo e a linha.

1. **Onde a tela da box aparece hoje**
   - A imagem da box só vai para a TV, pelo HDMI, ou também aparece no PC?
   - Se aparece no PC, por qual caminho? Por exemplo: placa de captura HDMI aberta num programa, galeria, visualizador do MCP da estação, VNC, uma janela do Bancada.
   - Pronto quando: o caminho estiver descrito, ou houver a afirmação "não aparece no PC hoje".

2. **A janela no PC, se existir**
   - Qual programa abre a janela?
   - Qual o nome do executável, o título da janela e a resolução da imagem mostrada?
   - A imagem é ao vivo (vídeo) ou um quadro parado?
   - Pronto quando: os quatro dados estiverem respondidos, ou o item for marcado como "não se aplica".

3. **Print da tela da box sob pedido**
   - Já existe um jeito de o PC pedir à box uma imagem da tela que ela mostra na TV (o framebuffer ou a saída do HDMI), e não da câmera do microscópio? Por exemplo, uma ferramenta do MCP da estação.
   - Se existe: qual comando ou ferramenta, em que formato, em que resolução, e quanto tempo leva.
   - Se não existe: seria possível e seguro com o plano atual (kernel do fabricante + Alpine, box offline)?
   - **Só responder. Não implementar.**
   - Pronto quando: houver uma resposta curta de sim, não ou possível, com o motivo.

4. **O que a tela da box mostra**
   - Que tipo de interface é: um programa próprio, um terminal, uma página?
   - O texto dela (menus, rótulos) pode ser obtido de outra forma pelo PC, como um arquivo de estado ou uma ferramenta do MCP?
   - Para que serve: se não houver UI Automation, o Rabisco poderia usar essa fonte para dizer o que está embaixo de cada marca.
   - Pronto quando: houver uma descrição em uma ou duas linhas e a resposta de sim ou não sobre a fonte de texto.

5. **Restrições que o Rabisco precisa respeitar na box**
   - Há alguma regra da estação que valha aqui, além das gerais? As gerais são: sem porta de rede, MCP por stdio, nada baixado durante o uso, captura só quando o Arthur pedir.
   - Exemplos: a box sempre offline, nada escrito nela sem confirmação.
   - Pronto quando: as regras estiverem listadas, ou houver a afirmação "só as gerais".

Teste: as cinco respostas permitem decidir entre duas versões.

- **Primeira versão:** o Rabisco cobre só a tela da box quando ela aparece numa janela do PC, com as marcas só em pixels.
- **Versão maior:** precisa de um caminho próprio (print pedido à box e aberto como esboço), que entraria depois, junto com a parte de dispositivos do Bancada.

## Resposta

Respondido só lendo o código e o README. Nada foi mudado na box nem no código. Caminhos relativos a `tvbox-microscopio\ferramentas`.

### 1. Onde a tela da box aparece hoje: resolvido

**Hoje a tela da box não aparece no PC.**
- A imagem montada (vídeo + menus e avisos) só sai pelo HDMI da box.
- O README não registra placa de captura, VNC nem espelhamento (`grep -iE "scrcpy|vnc|placa de captura|screenshot" README.md` não acha nada).
- O que chega ao PC hoje é só isto, tudo pelo ADB:
  - **o quadro da câmera**: `capturar` → comando `captura` → `/run/captura.png`, só o vídeo, com o zoom e o brilho da tela, **sem os menus** (`scripts/estacao.py:2330`, `mcp/estacao_mcp.py:347`);
  - **os itens da galeria**: `ver_item`, em `mcp/estacao_mcp.py:783`;
  - **o estado em JSON**: `estado`, em `mcp/estacao_mcp.py:341`.

Essas imagens aparecem dentro da conversa com o Claude, não numa janela do Windows.
### 2. A janela no PC, se existir: resolvido

**Não se aplica** (critério do pedido). Não existe janela no PC com a tela da box.
### 3. Print da tela da box sob pedido: resolvido

**Não existe hoje. É possível e seguro com o plano atual,** sem rede e só pelo ADB, como já acontece com a `captura`:
- **Como a tela é montada.** São duas camadas na memória do `fb0`, que o display engine junta e escala por hardware (`scripts/estacao.py:5-11`, `:49-57`):
  - o vídeo, em NV12 640×480 com o recorte do zoom;
  - os avisos e menus, em ARGB 1280×720, escalados 1,5× para a saída 1920×1080.
- **Como seria o print.** Um comando novo no FIFO, por exemplo `tela`, junta as duas camadas com Pillow num PNG de 1280×720 em `/run`, e o PC puxa o arquivo.
- **Tempo.** Estimo cerca de 1 s, parecido com a `captura`, mas não medi.
- **O cuidado.** O print tem que **ler a memória**, nunca reconfigurar as camadas: reconfigurar a cada quadro já travou a saída HDMI (`scripts/estacao.py:11`).
### 4. O que a tela da box mostra: resolvido

**A interface é um programa próprio em Python** (`scripts/estacao.py`), sem terminal e sem página.
- Ele desenha com Pillow, numa camada transparente sobre o vídeo da câmera: menus de opções, galeria, ajuda, notas, avisos e painéis (`_desenha_*`, a partir de `:371`).
- **Fonte de texto: em parte.** O `/run/estacao.estado` (ferramenta `estado`) diz o contexto: placa, galeria aberta, zoom, rotação, rajada, foco (`scripts/estacao.py:2796`). Ele não traz os textos dos menus nem as posições deles.
- Para o Rabisco saber "o que está embaixo de cada marca", o próprio `desenha()` poderia gravar, junto com o print, um JSON com cada elemento desenhado (texto e caixa em coordenadas de 1280×720). Isso é possível, mas não existe hoje.
### 5. Restrições que o Rabisco precisa respeitar na box: resolvido

**Regras da estação, além das gerais:**
- **A box fica sempre sem rede** (`CLAUDE.md`, regra 1, linha 23). Tudo passa pelo USB/ADB.
- **Gravar disco ou partição, ou fazer qualquer coisa destrutiva na box, só com confirmação explícita do Arthur.** Mudar o código da estação segue o processo do `CLAUDE.md`: cópia anterior na box em `/root/*.antes-<tema>`, `md5sum` conferido, e o código do PC como referência.
- **Pedidos à estação vão pelo FIFO** `/run/estacao.cmd`. Arquivos de troca vão em `/run` (memória) ou em `/data`, nunca dentro de `/mnt/fotos`.
- **Não pesar no laço de vídeo** (30 fps, 4×A53 sem numpy). O print deve ser pedido, nunca contínuo.
- **O ADB é compartilhado** com o servidor MCP da estação e, em breve, com a Oficina. Os comandos curtos convivem bem, mas nada deve prender a conexão por muito tempo.

### Limites desta resposta

- O item 1 se apoia no README e no código. Se o Arthur tiver uma placa de captura HDMI guardada, fora do projeto, ela não aparece aqui.
- O tempo do item 3 é estimado, não medido: o comando não existe para medir.

### Para a decisão do Rabisco

Hoje não há janela no PC, então a primeira versão (marcas em pixels sobre uma janela) não cobre a box. A box precisa do caminho próprio: o print pedido pela box e aberto como esboço, mais, se quiser, o JSON dos elementos. Isso cabe na versão maior, junto com a parte de dispositivos do Bancada. Do lado da estação são dois comandos pequenos, mas só com pedido do Arthur.
