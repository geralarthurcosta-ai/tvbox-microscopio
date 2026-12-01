# Aumento de resolução com IA, pela galeria (design)

Data: 2026-11-27. Estado: **implementado em 2026-11-27** (aprovado pelo Arthur no mesmo dia; o estado atual está no README, seção "Aumento de resolução"). Pedido junto com a aprovação: no fim, passar o código a limpo, otimizado, e registrar no README o que for preciso.

## Intenção

O Arthur quer ler a marcação dos componentes com mais clareza. A câmera só entrega 640×480. Hoje a super-resolução existe como ferramenta solta do servidor MCP: o Claude escolhe o recorte, pede a rajada e devolve a imagem. Cada rodada custa tokens e uma ida e volta no chat.

Ele quer o modelo de um chão de fábrica simples:

- **A box é o posto de trabalho.** Ele tira a foto normalmente. Depois, na galeria, escolhe "Aumento de resolução com IA" no MENU, e a box emite uma ordem de serviço.
- **O PC é a célula de processamento.** Um app com ícone na área de trabalho atende a fila, passa os quadros pelo filtro em camadas e devolve a foto pronta.
- **A galeria é o estoque de saída.** A foto melhorada aparece ao lado da original.

A metáfora dele é o filtro de barro antigo: pedras, areia, carvão e algodão, cada camada tira um tipo de sujeira, e todas trabalham juntas numa passada só.

## Objetivos

1. Toda foto tirada na estação guarda junto, escondida, a rajada de quadros crus que veio logo depois do disparo.
2. Na galeria, MENU → "Aumento de resolução com IA" cria uma ordem de serviço na box, mesmo com o PC desligado.
3. A TV mostra o andamento da ordem na própria foto: "na fila", "processando", "pronto" ou "erro".
4. Um app no PC, a **Oficina** (nome provisório), atende a fila quando está aberto, sem gastar tokens e sem precisar do Claude Desktop.
5. O resultado volta como um item novo da galeria, na mesma placa, ao lado da foto original.

## Não objetivos

- O Claude não fica no meio de cada foto. Ler o texto do chip depois continua sendo pedido no chat, pelas ferramentas que já existem.
- A Oficina não organiza placas, fotos nem notas. Isso é trabalho do Bancada.
- Nada roda o tempo todo: a Oficina só atende enquanto está aberta.
- O cartão de memória fica para depois (ver "Armazenamento"). O cartão de testes não grava no slot da box.
- A super-resolução da ferramenta MCP `super_resolucao` continua como está.

## Anti-objetivos (falharia mesmo funcionando)

- **IA que inventa detalhe.** Uma rede generativa troca "8" por "B" e entrega um texto bonito e errado. Todas as camadas usam só a informação que os quadros têm. O nome "com IA" é o que o Arthur escolheu para o menu. No README fica registrado que é reconstrução de vários quadros, não rede neural (*escolha minha*).
- **Tirar foto ficar mais lento.** O botão de foto tem que continuar instantâneo. A rajada é guardada depois, sem bloquear.
- **Perder a foto original.** Nada substitui ou apaga a foto e o `.originais` dela.
- **Abrir rede ou porta.** Tudo passa pelo ADB, como hoje. A Oficina não abre porta nem servidor HTTP, igual ao Bancada.

## Restrições

- Box: H313 com 4×A53. Não tem numpy nem OpenCV. Tem uns 1,4 GB de RAM livre. Todo o processamento pesado fica no PC.
- `/mnt/fotos` (eMMC, ext4) tem 10,9 GB livres.
- A comunicação PC → box é por ADB: FIFO `/run/estacao.cmd` e arquivos. A box não chama o PC, então quem pergunta à box é o PC.
- O código do PC é a cópia de referência. Antes de trocar, a versão anterior da box é guardada em `/root/estacao.py.antes-<tema>`.
- Mesmo padrão do Bancada: Python 3.12+, uv e pywebview. Sem Node, sem porta de rede e sem comentários no código, com as explicações no README.

## Abordagens consideradas

Para a origem dos quadros:

1. **Cada foto guarda a rajada junto (escolhida pelo Arthur).** Permite decidir depois, até dias depois, e entrega detalhe real. Custa espaço.
2. Uma rajada nova na hora do pedido. Exige a peça de novo sob a lente, na mesma posição.
3. Só camadas de foto única. O ganho é pequeno.

Para quem atende a fila no PC:

1. **Dentro do servidor MCP.** Gasta zero tokens, mas só funciona com o Claude Desktop aberto.
2. **Um app separado (escolhida, em formato de app com ícone na área de trabalho).** Gasta zero tokens e não depende do Claude Desktop. O trabalho a mais é só a janela.
3. O Claude processa quando o Arthur pede no chat. Gasta tokens e é mais lento.

O Arthur pediu que o formato de app não atrasasse a entrega nem gastasse mais. Por isso a entrega vem em duas partes:

- **parte 1, o núcleo:** box, fila e filtro, com a Oficina rodando sem janela, por linha de comando;
- **parte 2:** a janela da Oficina por cima do mesmo núcleo.

## Quem decidiu o quê

**Decidido pelo Arthur:**
- a rajada guardada junto de cada foto;
- a opção no MENU da galeria, sob demanda e nunca o tempo todo;
- o PC atendendo sem tokens, em formato de app na área de trabalho;
- as rajadas na eMMC agora, com o cartão depois;
- a entrega sem atraso nem custo a mais.

**Proposto por mim, sem objeção dele até aqui:**
- a fila persistente na box, com "na fila", "processando" e "pronto" na TV;
- a entrega em duas partes;
- o nome provisório "Oficina".

**Escolhas minhas, para ele conferir:** estão marcadas com *Escolha minha.* no texto abaixo.

## O desenho

### 1. Rajada junto com a foto (box, `estacao.py`)

- `foto()` grava a foto como hoje. Depois, numa thread, junta os **24 quadros seguintes** do vídeo ao vivo (passo 1, cerca de 0,8 s), no mesmo formato da rajada atual: NV12, já girados. *Escolha minha.*
- Arquivo da rajada: `<placa>/.rajadas/<base da foto>.nv12.gz` (zlib nível 1). Ao lado fica `<base>.json` com `n`, `w`, `h`, `formato`, `t`, o toque medido (`max_px`, veredito) e o **filtro da tela no momento da foto**: zoom, recorte, brilho e rotação. Assim o PC devolve o resultado com o mesmo enquadramento da foto. *Escolha minha.*
- Como a pasta fica dentro da placa, renomear ou apagar a placa leva as rajadas junto. `placas.remove_midia` passa a apagar também a rajada e as ordens da foto.
- Gravar a rajada não pode atrasar a próxima foto. Se o botão for apertado de novo durante a coleta, a rajada em curso termina com os quadros que já tem. *Escolha minha.*
- Vídeos (`.mp4`) não ganham rajada. Também não ganha rajada a foto tirada enquanto uma rajada da `super_resolucao` está armada ou em coleta: as duas não disputam os quadros. *Escolha minha.*
- Espaço: cerca de 11 MB crus por foto, menos com zlib (o tamanho real será medido na box). Abaixo de 1 GB livre na `/mnt/fotos`, a foto sai sem rajada, e a TV avisa uma vez. *Escolha minha.*

**Ponto de atenção.** A super-resolução precisa que a imagem se mexa uma fração de pixel entre os quadros:

- O botão do próprio microscópio, apertado na mão, faz isso sozinho.
- O controle remoto não mexe nada.

Sem movimento, as camadas de média ainda tiram o ruído, mas o ganho de detalhe cai: no teste do HULYN, a cobertura ficou em 25% contra 100%. Por isso a TV mostra, por 2 s depois da foto, o veredito do toque ("rajada: toque bom"), com a mesma medida ao vivo que a rajada já usa. Assim o Arthur aprende quando a foto vai render. *Escolha minha.*

### 2. Ordem de serviço (box)

- MENU na foto da galeria. A lista `opcoes` de `galeria_item` em `mapa_botoes.py` ganha:
  - **"Aumento de resolução com IA"**: cria a ordem. Só aparece em fotos que têm rajada.
  - **"Apagar rajada"**: libera espaço. Pede confirmação, como o apagar. *Escolha minha.*
- A ordem é o arquivo `/mnt/fotos/.fila/<id>.json`, com `placa`, `foto`, `fator` (2), `criada` e `estado`. Fica na eMMC, então sobrevive a desligar a box na tomada. Uma foto tem no máximo uma ordem viva. *Escolha minha.*
- Estados: `na_fila` → `processando` → `pronto` ou `erro` (com motivo). Só a box escreve o arquivo. O PC muda o estado pelo FIFO, com os comandos:
  - `ordem_pega <id>`
  - `ordem_pronta <id> <arquivo>`
  - `ordem_erro <id> <motivo>`
- Na TV:
  - a foto da galeria mostra um selo com o estado;
  - a grade mostra um ícone pequeno;
  - quando a ordem termina, aparece um aviso: "Foto 0012 melhorada · 18 s".
- Uma ordem fica em `processando` por no máximo 10 min sem notícia do PC. Passado esse tempo, volta para `na_fila`, para o caso de a Oficina ter sido fechada no meio. *Escolha minha.*

### 3. Resultado na galeria (box)

- O PC envia o PNG para `/data/oficina-resultado.png` e manda `ordem_pronta`.
- A box confere o arquivo: PNG, no máximo 4096 px, como em `troca_foto_processada`. Depois grava um **item novo** na mesma placa, `<base da foto>_ia.png`, que já cabe no `ITEM_RE`, com miniatura. A foto original fica intacta. *Escolha minha.*
- O item novo leva no `.json` de anotações uma nota de texto automática, com fator, quadros usados, cobertura e tempo, para ficar registrado como foi feito. *Escolha minha.*
- A rajada não é apagada sozinha. O Arthur apaga pelo MENU quando quiser. *Escolha minha.*

### 4. Filtro em camadas (PC, núcleo da Oficina)

Uma passada só, nesta ordem. Reaproveita `ferramentas/mcp/superres.py`:

| Camada | Filtro de barro | O que faz |
|---|---|---|
| Registro e descarte | pedras | `superres.registra`: alinha ao primeiro quadro e descarta os quadros borrados, os que estão fora ou os de correlação baixa |
| Média | areia | média alinhada: tira o ruído do sensor (é o ganho que sobra mesmo sem toque) |
| Reconstrução | carvão | `superres.reconstroi` em 2×, por convolução normalizada e IBP |
| Polimento | algodão | realce leve e contraste local (CLAHE suave), sem halo |

- A região processada é o **recorte que a tela mostrava na foto** (o zoom do momento), e não o quadro inteiro. Com zoom 1×, é o quadro inteiro: cerca de 25 s no PC em 2×. Com zoom maior, fica bem mais rápido. A rotação e o brilho da tela são aplicados no fim, para o resultado sair igual à foto, só que mais nítido. *Escolha minha.*
- Se o registro usar menos de 4 quadros, a ordem termina em `erro`, com motivo claro ("a peça mexeu demais", "rajada parada demais" etc.), em vez de devolver uma imagem pior. *Escolha minha.*

### 5. A Oficina (PC)

- Pasta `ferramentas/oficina/`, projeto uv próprio. O núcleo (`nucleo/`) não sabe nada da janela.
- **Parte 1, sem janela:** `oficina.py --atender` faz o ciclo "procura ordem, puxa, processa, devolve", conferindo a fila a cada 3 s pelo ADB. Isso já serve para usar e testar pela TV. *Escolha minha.*
- **Parte 2, com janela:** pywebview, igual ao Bancada (HTML embutido, `js_api`, sem porta). Ao abrir, ela começa a atender. O painel mostra:
  - o estado da box (ligada ou desligada pelo cabo);
  - a fila, a ordem em processamento com progresso por camada e as prontas, com antes e depois e o tempo de cada uma.
- Atalho na área de trabalho do Windows (`Oficina.lnk`), com ícone.
- Uma instância só, por arquivo de trava. O servidor MCP não mexe na fila, então os dois convivem. *Escolha minha.*
- Depois, o núcleo vira o MOD da estação no Bancada, como foi feito com o Rabisco: núcleo separado da casca.

### 6. Armazenamento e cartão (para depois)

Agora as rajadas ficam na eMMC, dentro da pasta da placa. O cartão de memória só entra quando houver um que grave no slot da box. O de testes travou na primeira gravação de 4 KB. Ele lê, e a box percebe quando ele entra e sai.

Quando o cartão voltar, o desenho dele é um trabalho separado:

- montagem no boot e ao inserir;
- rajadas no cartão com volta automática para a eMMC;
- o que fazer com as rajadas existentes.

## Testes

- **Box:**
  - foto com rajada sem atrasar a próxima foto;
  - menu só em fotos com rajada;
  - fila sobrevivendo a reiniciar a estação;
  - ordem órfã voltando para `na_fila`;
  - apagar a foto leva a rajada e a ordem;
  - espaço baixo resulta em foto sem rajada.
- **Núcleo:** o filtro no sintético de `superres.simula`, com ganho em dB sobre o Lanczos, e o caso "parado demais" terminando em erro com motivo.
- **Bancada:** foto real do HULYN com o botão do microscópio, do menu até o item `_ia` na galeria, medindo o tempo total.
- O `--teste` do servidor MCP continua passando.

## Fica a critério de quem constrói

- Formato exato do selo na TV e do ícone na grade.
- Nível do zlib e se vale guardar só o Y (cinza) mais o croma reduzido. A decisão depende do tamanho medido na box.
- Detalhes do CLAHE e do realce, desde que sem halo no teste sintético.
- Layout da janela da Oficina, dentro do esboço aprovado.
