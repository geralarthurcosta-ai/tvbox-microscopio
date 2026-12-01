# Ferramentas de IA no MENU da TV, análise pelo Claude e README de cada placa (design)

Data: 2026-11-28. Estado: **implementado em 2026-11-28** (aprovado pelo Arthur na conversa: "integração com o aplicativo Oficina e aplicar tudo"; o estado atual está no README, seção "Ferramentas de IA"). Este documento registra o que foi combinado e marca as escolhas minhas.

## Intenção

O Arthur quer **centralizar as funções na TV**. Do MENU, sem abrir o chat, ele quer pedir a melhoria da imagem e a leitura do componente pelo Claude. A tela tem que dizer quando o PC não pode atender.

Ele também quer achar a informação de novo meses depois ("repescagem") e manter a gestão eficiente. Para isso, cada placa ganha um README que funciona como um log: referencia as imagens e o que se sabe delas, e registra até o que foi apagado.

## Objetivos

1. O MENU do ao vivo e o da foto na galeria ganham **"Ferramentas de IA"**, que abre um submenu com **"Aumentar qualidade com IA"** e **"Analisar com IA"** (pedido do Arthur).
2. **A análise só fica disponível com o computador atendendo** (pedido do Arthur). Sem PC, a TV diz o motivo: "PC não conectado (cabo USB)", "Oficina fechada no PC" ou "Claude indisponível no PC".
3. A Oficina atende os dois tipos de pedido. Para a análise, ela chama o **Claude Code sem janela** (`claude -p`), com a assinatura do Arthur, sem chave de API (abordagem B, escolhida pelo Arthur).
4. O resultado da análise fica **na galeria**: uma nota de texto na foto, visível na TV, e o registro completo da leitura.
5. **README de cada placa** (`/mnt/fotos/<placa>/README.md`), escrito pela box, com duas partes:
   - os itens atuais e o que se sabe deles;
   - um registro que só cresce, como um log, inclusive com o que havia numa imagem apagada (pedido do Arthur).

## Não objetivos

- Pedidos por voz para as ferramentas de IA (dá para acrescentar depois).
- A box falar com a internet. Quem fala com o Claude é o PC; a box continua só no cabo.
- Corrigir depois as datas das linhas gravadas sem hora no registro.

## Anti-objetivos (falharia mesmo funcionando)

- **Leitura inventada apresentada como certa.** A leitura guarda a certeza de cada linha e os caracteres duvidosos, e a nota na TV diz que foi feita com IA.
- **Perder a informação quando a imagem é apagada.** O registro guarda as notas e a leitura que a imagem tinha.
- **Abrir rede ou porta na box,** ou dar ao Claude acesso além de ler a imagem do pedido.
- **Gasto escondido.** Cada análise registra os tokens, o custo equivalente e o modelo.

## Restrições

- A box não chama o PC. O estado do PC chega à box por um sinal de vida que a Oficina manda pelo FIFO.
- O estado do cabo USB a box lê sozinha, em `/sys/class/udc/*/state`: `configured` com o PC ligado ao cabo.
- `claude --bare` exige chave de API, então não serve. O modo usado é `claude -p` com `--setting-sources ""` (sem plugins, hooks nem configurações de usuário), `--strict-mcp-config`, `--disable-slash-commands`, `--no-session-persistence` e `--tools Read --allowedTools Read`, rodando numa pasta de trabalho só com a imagem.
  - Teste com o HULYN melhorado: 15 s, ~10 mil tokens de entrada (quase tudo de cache), 1 mil de saída, US$ 0,055 equivalentes, modelo `claude-opus-5-5`.
  - A resposta veio em JSON dentro de uma cerca de código.
- As opções do MENU vêm da planilha `controle\mapa-botoes.xlsx` (aba "Opções do MENU"), exportada para `botoes.json`. A planilha continua sendo a fonte da verdade.
- O MENU de hoje é uma lista simples, sem submenu.

## Abordagens consideradas (para quem atende a análise)

1. **Esta janela do Claude Code vigiando a fila.** Usa a assinatura e mostra as análises no chat, mas só atende com a sessão aberta e vigiando.
2. **A Oficina chama `claude -p` (escolhida pelo Arthur).** Basta a Oficina aberta e usa a assinatura. Cada pedido começa do zero (~10 mil tokens de entrada, quase todos de cache).
3. A Oficina chamando a API com chave própria. Descartada: custo fora da assinatura.

Também descartada: acordar a sessão a cada minuto para olhar a fila. Gasta tokens sem pedido e atende devagar.

## Quem decidiu o quê

**Decidido pelo Arthur:**
- o menu "Ferramentas de IA" com o submenu e os dois nomes;
- melhoria e análise pelo MENU;
- a análise só com o computador aberto, atendida pela Oficina com o Claude Code (B);
- o README por placa no modelo de log, que registra até a imagem apagada;
- "aplicar tudo, testar e arrumar".

**Escolhas minhas:** estão marcadas com *Escolha minha.* no texto abaixo.

## O desenho

### 1. Submenu "Ferramentas de IA" (box)

- O MENU do `ao_vivo` e o do `galeria_item` ganham a opção `ferramentas_ia` ("Ferramentas de IA ▸"). Ela abre um segundo nível de opções, de contexto `ferramentas_ia`, com:
  - `aumentar_resolucao`: "Aumentar qualidade com IA";
  - `analisar_ia`: "Analisar com IA".
- O "aumentar" que estava solto no MENU da foto passa para dentro do submenu. "Apagar rajada" fica onde está. *Escolha minha.*
- VOLTAR no submenu volta ao MENU de cima. OK executa.
- **Opção indisponível:** aparece apagada, com o motivo na mesma linha (como a "ajuda" sem o controle). OK numa opção apagada mostra o motivo como aviso. *Escolha minha.*
- **No ao vivo:** as duas opções tiram a foto primeiro, com a placa aberta. Sem placa, o aviso de sempre. *Escolha minha.*
  - "Aumentar": cria a ordem de aumento quando a rajada da foto termina de ser gravada.
  - "Analisar": cria a ordem de aumento (se houver rajada) e a de análise.
- **Na galeria:**
  - **"Aumentar":** com as mesmas regras de hoje (foto com rajada e sem ordem de aumento viva).
  - **"Analisar":** vale para foto, inclusive `_ia`, sem ordem de análise viva. Numa foto com rajada, sem `_ia` e sem aumento vivo, cria antes a ordem de aumento. *Escolha minha:* a leitura sai melhor na imagem melhorada.
- **Quando cada opção fica disponível:**
  - **"Analisar com IA":** só com o cabo ligado, a Oficina viva e o Claude disponível no PC.
  - **"Aumentar qualidade com IA":** continua podendo entrar na fila com o PC desligado, como foi aprovado no design anterior. Mesmo assim, o aviso ao pedir diz que o PC não está conectado e que a foto fica na fila. *Escolha minha.*
- As opções saem da planilha. A aba "Opções do MENU" ganha as linhas do `ferramentas_ia`, e `mapa_botoes.py` traz os rótulos e as listas padrão.

### 2. Estado do PC na box

- **Cabo:** `/sys/class/udc/*/state` igual a `configured`. É lido na hora de abrir o submenu e de desenhar o aviso.
- **Sinal de vida:** a Oficina manda `oficina_viva claude=1` (ou `claude=0`) pelo FIFO a cada volta do laço de 3 s. A box guarda a hora (monotônica) do último sinal e o valor de `claude`. Sem sinal há mais de 10 s, a Oficina conta como fechada. *Escolha minha.*
- **Claude disponível:** a Oficina acha o executável `claude`. Um login vencido só aparece na hora do pedido, como erro com motivo.
- **Motivos, em ordem de prioridade:**
  1. "PC não conectado (cabo USB)";
  2. "Oficina fechada no PC";
  3. "Claude indisponível no PC" (só para a análise).
- O estado vai também para `/run/estacao.estado`, no campo `pc` (`cabo`, `oficina`, `claude`).

### 3. Fila com dois tipos (box, `fila.py`)

- A ordem ganha `tipo`: `aumento` ou `analise`. Uma ordem antiga sem `tipo` vale como `aumento`.
- Uma foto tem no máximo uma ordem viva **de cada tipo**.
- `da_foto(placa, foto, tipo)`. `remove_da_foto` remove todos os tipos.
- **Selo na TV:**
  - o cabeçalho da foto mostra o estado do aumento, como hoje, e o da análise ("· lendo com IA", "· lida com IA", "· erro na leitura: …");
  - a bolinha da grade mostra a ordem viva mais recente, ou a última, de qualquer tipo.

### 4. Oficina atende a análise (PC)

- **Ordem de atendimento:** pega a mais antiga na fila. Uma análise cuja foto ainda tem um aumento vivo espera e não é pega. *Escolha minha:* o aumento vem antes.
- **Ciclo da análise:**
  1. `ordem_pega`.
  2. Escolhe a imagem: `<base>_ia.png` se existir na box, senão a própria foto (pedida como `_ia` ou sem rajada).
  3. `adb pull` para `%LOCALAPPDATA%\Oficina\trabalho\<id>\imagem.png`.
  4. `claude -p` com o prompt fixo (abaixo) e as opções da seção "Restrições", com limite de 180 s.
  5. Lê a resposta e extrai o primeiro objeto JSON do texto.
  6. Monta o registro e o envia para `/data/oficina-analise.json`.
  7. `ordem_pronta <id>`.
- **Prompt** *(escolha minha)*: diz que é a foto de um componente no microscópio, que a imagem pode estar girada, e pede só JSON: `{"linhas": [{"texto", "certeza": "alta|media|baixa", "duvidosos"}], "componente", "observacoes"}`. Não pede para adivinhar o que está cortado.
- **Registro enviado:**
  - o pedido: `tipo` "analise", `imagem_lida` (nome do arquivo na placa);
  - a leitura: `linhas`, `componente`, `observacoes`;
  - o custo: `modelo`, `segundos`, `tokens_entrada` (somando o cache), `tokens_saida`, `custo_usd`;
  - `quando` (hora do PC).
- **Erros, cada um vira `ordem_erro` com o motivo:**
  - executável ausente;
  - fim do tempo;
  - `is_error`, que cobre login vencido e falta de internet;
  - resposta sem JSON válido.
- **A janela** mostra a análise nas "prontas": a imagem lida e as linhas lidas com a certeza, sem o par antes e depois.
- O `oficina.py --uma/--atender` atende os dois tipos.

### 5. Resultado da análise na galeria (box)

- `ordem_pronta` de tipo `analise` lê `/data/oficina-analise.json` e o valida:
  - até 64 KB;
  - até 8 linhas de até 80 caracteres;
  - textos sem quebra de linha;
  - números como números.
- Em seguida, `placas.adiciona_analise(midia, registro)`:
  1. acrescenta o registro em `analises` no `.anot.json` do item pedido;
  2. cria a nota de texto "Leitura com IA: L1 / L2 / L3", com "(?)" depois das linhas de certeza baixa;
  3. escreve no registro da placa.
- **Na TV:** o aviso "Leitura 0026: HULYN 18OE-07NL 2243" e a nota na lista de notas.
- O `.anot.json` ganha o campo `analises`, que as funções de anotação existentes preservam (elas reescrevem o dicionário inteiro). `galeria-json` e o MCP passam o campo adiante.

### 6. README de cada placa (box, `placas.py`)

- **`<placa>/.registro.log`:** só recebe linhas, nunca é reescrito. Cada linha é `YYYY-MM-DD HH:MM  texto`. Sem hora válida, a data sai como `(sem hora)`. *Escolha minha:* o log fica num arquivo próprio, e o README é refeito a partir dele.
- **`<placa>/README.md`:** refeito depois de cada evento por `placas.atualiza_readme(placa)`.
  - **Cabeçalho:** nome, data de criação (ou "data desconhecida") e contagem de fotos e vídeos.
  - **"Itens":** uma linha por item, com o tipo, as notas e a última leitura com IA (com a certeza e os duvidosos). A foto `_ia` aparece junto da original.
  - **"Registro":** o conteúdo do `.registro.log`.
- **Eventos registrados:**
  - placa criada e renomeada;
  - foto tirada (com o veredito do toque, quando há rajada) e vídeo gravado;
  - nota adicionada, editada e apagada (pela voz ou pelo PC);
  - foto girada;
  - aumento pedido, pronto e com erro;
  - análise pedida, pronta e com erro;
  - rajada apagada;
  - item apagado, com as notas e a leitura que ele tinha.
- **Placas que já existem:** na partida da estação, uma placa sem `.registro.log` ganha a linha "registro iniciado" e o README.
- **Sem interferir na galeria:** `README.md` e `.registro.log` não são `.png` nem `.mp4`. A galeria, as miniaturas e `galeria-json` continuam ignorando os dois.
- **No chat:** o servidor MCP ganha a ferramenta `registro_da_placa(placa)`, que devolve o README, para a repescagem pelo chat. *Escolha minha.*

## Testes

- **Fila:**
  - os dois tipos;
  - uma ordem viva por tipo;
  - ordem antiga sem `tipo`;
  - `remove_da_foto` com os dois.
- **Placas:**
  - `adiciona_analise` (nota e registro);
  - registro do item apagado com as notas e a leitura;
  - README refeito com os itens;
  - placa antiga ganha "registro iniciado";
  - log que só cresce.
- **Oficina:**
  - extrair o JSON da resposta (com e sem cerca de código, e resposta sem JSON);
  - análise espera o aumento vivo da mesma foto;
  - erros do `claude -p` viram `ordem_erro`;
  - sinal de vida enviado a cada volta.

  O `claude` falso dos testes é um executável de mentira configurável.
- **Box, verificado ao vivo:**
  - submenu no ao vivo e na galeria;
  - opções apagadas com o cabo, com a Oficina fechada e com o Claude indisponível;
  - análise de ponta a ponta no HULYN;
  - README depois de foto, análise e apagar.

## Fica a critério de quem constrói

- O texto exato dos avisos e do prompt, desde que mantenha a certeza e os duvidosos.
- O desenho do submenu, desde que siga o MENU atual.
