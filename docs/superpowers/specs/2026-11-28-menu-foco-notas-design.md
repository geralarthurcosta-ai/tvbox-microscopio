# MENU com rolagem, foco integrado às Ferramentas de IA e notas pelo teclado da box (design curto)

Data: 2026-11-28. Estado: **aprovado pelo Arthur** (pedido em 4 itens e respostas às 3 perguntas, todas na opção recomendada).

## Pedido (Arthur)

1. Tirar a seta de "Ferramentas de IA".
2. O MENU ficou longo demais: rolagem em loop.
3. Integrar o assistente de foco às Ferramentas de IA, porque ele roda na box e não gasta tokens. Com isso, tirar o "assistente de foco" do MENU.
4. Edição das notas pelo usuário, com o teclado da box.

## Respostas às perguntas

- **Foco:** ao escolher "Aumentar" ou "Analisar" no ao vivo, a barra de foco liga sozinha e OK (ou VERDE, ou o botão do microscópio) fotografa. VOLTAR, HOME e VERMELHO desistem. Não há prazo.
- **Teclado de nota:** espaço de verdade, linha de acentos, pontuação básica, até 200 caracteres, começando com o texto atual.
- **Notas:** editar e criar. No menu de notas, AMARELO edita a nota selecionada (VERMELHO continua regravando pela voz). No MENU da foto, "nova nota de texto" abre o teclado vazio.

## Desenho

1. **Rótulo** "ferramentas de IA", sem a seta, em `mapa_botoes.py` e na planilha.
2. **Rolagem do MENU:**
   - mostra no máximo 8 opções;
   - a janela acompanha a seleção, e o ▼ no último volta ao primeiro (o laço já existia);
   - "▲" e "▼" pequenos indicam que há mais acima ou abaixo;
   - a conta fica numa função pura, `mapa_botoes.janela_menu(n, sel, topo, visiveis)`, com teste.
3. **Foco integrado:**
   - "Aumentar" ou "Analisar" no ao vivo não tira a foto na hora. Antes, liga o assistente na região central e mostra, enquanto espera, "Foque pela barra · OK fotografa · VOLTAR desiste".
   - OK, VERDE ou o botão do microscópio desligam o assistente e tiram a foto com os pedidos (o fluxo que já existe). VOLTAR, HOME ou VERMELHO desligam e avisam "Cancelado".
   - Se o assistente já estava ligado antes, ele continua ligado no fim.
   - "Assistente de foco" sai do MENU do ao vivo (de `OPCOES` e da planilha).
   - O comando `foco` do FIFO, a ferramenta `foco_assistido` do MCP e a voz continuam funcionando.
4. **Notas pelo teclado:**
   - O teclado na tela ganha o modo nota (`nota` para editar a nota k, `nota_nova` para criar), com layout próprio:
     - números;
     - qwerty;
     - asdf… mais "ç";
     - zxcv… mais vírgula e ponto, e "⌫";
     - a linha de acentos `á é í ó ú â ê ô ã õ à`;
     - a linha `- + / : ; ? ! ( ) % °`;
     - a linha "maiúsc., espaço, salvar".
   - No modo nota, o espaço é um espaço de verdade, cabem até 200 caracteres e o campo rola com o cursor. O painel fica mais alto para caber as 7 linhas.
   - O teclado abre por cima da foto, sem sair da galeria. Ao salvar ou cancelar, volta à foto (e ao menu de notas, quando veio dele).
   - **Ao salvar:**
     - editar usa `placas.edita_nota`, que mantém o pino e o áudio e escreve no registro;
     - nota nova usa `placas.adiciona_nota`;
     - texto vazio não salva e avisa "Nota vazia: use DEL no menu de notas para apagar".
   - **Mapa:**
     - `notas` ganha `amarelo → editar_nota`;
     - `galeria_item` ganha `nova_nota` nas opções do MENU, depois de "notas";
     - a planilha (abas Botões, Ações e Opções do MENU) e a página de ajuda das anotações acompanham.

## Testes

- `janela_menu`: seleção visível, laço e lista curta.
- Teclado: as funções de digitar e apagar passam a ser puras e testáveis no PC (`teclado.py`, novo módulo pequeno, sem dependências da box), com limite e espaço por modo.
- **Na box:**
  - MENU rolando com 12 itens;
  - "Aumentar" no ao vivo arma o foco e só fotografa no OK, e VOLTAR cancela;
  - editar e criar nota pelo teclado com acentos, conferindo o `.anot.json` e o registro.
