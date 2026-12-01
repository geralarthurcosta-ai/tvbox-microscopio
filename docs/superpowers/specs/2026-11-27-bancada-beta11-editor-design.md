# Bancada beta 1.1: editor (design curto)

Data: 2026-11-27. Aprovado pelo Arthur ("ok"). Origem: grupos A e B de `2026-11-27-bancada-feedback-beta1.md`, sem as animações (que vão para a identidade visual).

## Intenção

Fazer a edição parar de travar nos pontos que o Arthur encontrou no beta 1.0 e trazer o básico esperado de um editor: arrastar e colar imagens, links, desfazer. Sem mudar o visual: isso é o passo seguinte do cronograma.

## Abordagens

- **Escolhida:** estender o editor em JS puro que já existe, sem nenhuma dependência nova.
- **Descartadas:**
  - Trocar por um editor pronto: exigiria npm, o que contraria a decisão da parte 1.
  - Usar a API de arrastar do pywebview pelo lado Python, com caminho completo do arquivo: não cobre colar da área de transferência, então seriam dois caminhos em vez de um.

## Decisões

1. **Menu "/":**
   - abre para cima quando não cabe embaixo da janela;
   - um bloco cujo texto é só "/" reabre o menu ao receber foco ou clique.
2. **Menu do bloco:** clicar no "⋮⋮" (que continua arrastável) abre um menu com "Transformar em…" (todos os tipos) e "Apagar". "Transformar" segue as regras de `changeType`.
3. **Tabela:**
   - Enter desce uma célula; na última linha, cria uma linha nova e foca nela;
   - Tab e Shift+Tab andam pelas células na ordem natural do navegador.
4. **Desfazer e refazer** (Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z):
   - pilha de cópias da página (blocos, título, propriedades), no máximo 100, só em memória, zerada ao trocar de página;
   - a digitação é agrupada: uma pausa de cerca de 1 s fecha o passo;
   - mudanças de estrutura (inserir, apagar, mover, transformar, linha ou coluna, anexo) fecham um passo na hora;
   - o atalho substitui o desfazer nativo do navegador dentro do editor;
   - desfazer e refazer salvam como uma edição normal.
5. **Arrastar e colar arquivos** (um só caminho):
   - soltar arquivos na área da página cria um bloco por arquivo (imagem ou anexo) depois do bloco sob o ponteiro, ou no fim;
   - Ctrl+V com imagem na área de transferência cria um bloco de imagem depois do bloco em foco, nomeado `pasted-<AAAAMMDD-HHMMSS>.png`;
   - a tela lê o arquivo (FileReader) e chama `add_attachment_data(slug, name, base64)` no Python, que decodifica e grava com as mesmas regras de nome seguro e colisão dos anexos;
   - limite de 50 MB por arquivo; acima disso aparece um aviso e nada é gravado;
   - o bloqueio contra a janela navegar para fora continua valendo em qualquer lugar.
6. **Links no texto:**
   - Sintaxe nova de texto `<http://...>` ou `<https://...>`: o conteúdo entre `<` e `>` começa com `http://` ou `https://` e não tem espaço nem `<>`. Qualquer outro `<` continua texto literal.
   - Vira link ao colar um endereço, ou ao digitar um endereço seguido de espaço ou Enter.
   - Backspace logo depois dessa conversão (antes de qualquer outra tecla) desfaz o link e deixa o texto puro, sem os `< >`.
   - Fora de edição, o link aparece destacado. Clicar nele mostra uma barra com o endereço completo e os botões "Abrir no navegador" e "Cancelar".
   - Só `http` e `https` abrem, sempre no navegador do sistema, via `open_url(url)` no Python. O Python revalida o esquema.
   - Em edição, o bloco mostra o texto cru com os `< >`.
7. **Barra lateral:** um botão na barra de cima a oculta ou mostra. A escolha fica salva em `settings.json` (`sidebar: true/false`).
8. **Formato de dados:** continua o formato 1. A regra do link entra na seção de texto do README. Um texto antigo não muda de sentido.

## Não objetivos

- Colar texto formatado de fora (tabela do Excel, listas).
- Copiar e colar blocos.
- Animações e visual novo.
- Desfazer entre páginas ou depois de fechar o app.

## Fica para quem construir

- Nome exato de funções e arquivos, seguindo a estrutura da parte 1.
- Posicionamento fino dos menus.
- Ícones dos botões novos.
