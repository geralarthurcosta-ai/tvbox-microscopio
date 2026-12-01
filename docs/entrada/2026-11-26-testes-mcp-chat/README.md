# Testes do MCP estacao-microscopio pelo Claude (chat)

Sessão de 26/11/2026, 21h50, até 27/11/2026, 01h10 (horário de Brasília). Os testes foram feitos pelo Claude no app (chat ligado ao PC pelo Claude Desktop), usando o servidor MCP `estacao-microscopio`, com a box ligada por USB/ADB. Peça de teste: placa **Modulo-Carregador**, chip ao lado de um cristal de 25 MHz.

Este documento junta o que foi testado, os números, o que deu errado e o que ficou pendente. As imagens citadas estão em `dados/capturas/` e `dados/galeria/Modulo-Carregador/`. As cópias das principais estão em `imagens/`.

## Resumo

- Chip identificado: **IC Plus IP101GR**, PHY Ethernet 10/100, VQFN-32 4x4 mm, cristal de 25 MHz nos pinos X1/X2. Confere com o datasheet e com o cadastro da LCSC (C79324).
- Marcação lida: `IP101GR` / `2115H11` / `PD36507.00`. O 6º caractere da 2ª linha (1) tem confiança média e o 7º da 3ª linha (7) é provável. O limite é o sensor de 640x480.
- Registrado na galeria: foto **0024** da placa Modulo-Carregador, com o pino 1 no chip e a nota 1 contendo a leitura.
- Ao longo da sessão saíram os chamados 0001 a 0005, e o 0006 ficou aberto (ver Pendências).

## 1. Conexão do MCP com o Claude Desktop

- O Desktop só carrega um servidor MCP novo depois de **Sair pela bandeja** e abrir de novo. Fechar só a janela não basta.
- Depois de reiniciar, as ferramentas aparecem para o chat sem nenhum outro passo. Na reconexão, todas as ferramentas do dispositivo somem por alguns segundos e voltam.
- Primeiro teste, só de leitura (`estado`): tudo certo, com a placa Modulo-Carregador aberta, câmera a 30 fps e hora válida.

## 2. Linha de base (antes do chamado 0001)

**Ferramentas disponíveis:** estado, capturar, tirar_foto, escrever_na_tv, usar_placa, listar_placas, itens_da_placa, ver_item, baixar_nota.

**Teste 1 (captura simples):**
- Pegou a fileira de pinos de um CI grande e os componentes D1/D2 com marcação "3B".
- A placa constava como criada em 31/12/1969, porque foi criada antes de a box acertar o relógio.
- A placa tinha 4 itens. A `0021.png` tinha 3 pinos e nenhum item tinha nota de voz.

**Teste 2 (chip "pouco visível, ângulo e posição desleixados"):**
- Arquivo: `teste-chip-cru.png`.
- O chip estava girado só uns 0,9°. A posição não era o problema.
- No PC (opencv), endireitei, recortei e passei CLAHE e passa-alta: `imagens/realce-local-jpeg-q90.png`. A marcação continuou ilegível.
- Causas:
  1. A imagem chegava em **JPEG q90**: a função `_jpeg()` do próprio servidor convertia tudo antes de enviar. A ponte do Desktop não recomprime.
  2. A luz vinha de cima. A marcação a laser só aparece com luz rasante, e a mediana do topo do chip era 13/255.
  3. O chip ocupava só uns 240 px do quadro.
- Errei o palpite: chutei um QFN-48 que fosse microcontrolador ou controlador de interface. É um QFN-32.

**Teste 3 (o Arthur mudou a iluminação na bancada, sem mexer no código):**
- Arquivo: `teste-chip-2.png`.
- A marcação ficou legível direto na captura crua, só que de cabeça para baixo nessa posição.
- Recorte girado e realçado no PC: `imagens/realce-local-girado.png`.
- Leitura: `IP101GR`, `2115H?1`, `PD3650?.00`. Contei 8 pinos por lado (32) e o cristal marca `WTL T2 25.000`.
- O quadro "cru 640x480" da docstring chegava em 480x640.

## 3. Chamado 0001 (PNG, recorte, girar, ampliar, realce, média, medir, ajustar)

Resultado do teste:
- **PNG grande aceito:** o quadro inteiro ampliado a 1176x1568 com realce e média de 8 quadros (`teste-limite-png.png`) chegou sem erro, abaixo do `LIMITE_PNG` de 3,5 MB.
- **Recorte, girar, ampliar e realce:** certos de primeira (`teste-chip-3.png`). O texto da resposta informa o que foi aplicado e reduz o ampliar quando ele passa de 1568 px.
- **Média de quadros:** foi a melhoria mais visível. O ruído do topo do chip caiu muito.
- **medir:** ~40 tokens por chamada, só texto.
- **Orientação:** a box usa `rotacao: 270` (em `/etc/estacao/config.json`). O `estado` passou a mostrar `rotacao` e `quadro`.

## 4. Chamado 0002 (qualidade, integração e comunicação)

- **Limite de hardware confirmado pelo Code:**
  - A câmera (Genesys `05e3:f12a`, UVC 1.00) só entrega YUYV 640x480. Não tem MJPEG nem resolução maior.
  - Não tem nenhum controle UVC: exposição, ganho, balanço de branco e nitidez não são ajustáveis.
  - O halo em volta das letras vem da câmera e não tem como desligar.
  - Daqui para frente, detalhe só se ganha com aproximação óptica.
- **Alinhamento antes da média:** funcionou, com deslocamento de 0,0 px com a peça parada (`teste-chip-4-media8.png`).
- **Medidas no próprio capturar:** funcionaram.
- **tirar_foto com processamento:** gerou a foto 0024. O quadro sem processamento foi para `.originais`.
- **anotar:** o pino 1 e a nota aparecem na galeria da estação iguais aos do controle (o Arthur conferiu na TV).
- **mostrar_regiao:** o retângulo apareceu em volta do chip (o Arthur conferiu na TV).
- **foco_assistido:** ligou e desligou, nitidez 750 com máximo de 755.

## 5. Chamado 0003 (fonte da imagem)

- **Diagnóstico errado do Claude:** disse que o `tirar_foto` media depois do realce. Na verdade, as duas ferramentas já mediam antes do realce.
- **Causa real, achada pelo Code no log da box:**
  - O `capturar` tinha pedido o quadro inteiro, que vem sem zoom e sem brilho.
  - O `tirar_foto` parte da tela, que tem o brilho 65 (cerca de +42 níveis): 48 + 42 = 90.
- **Correção:** as três ferramentas dizem na primeira linha de qual fonte a imagem veio, e o `tirar_foto` ganhou a opção `inteira`.
- **Conferido depois de reiniciar o Desktop:** na mesma região, a mediana foi 96 na tela e 54 no quadro inteiro. O aviso "saturado, baixe a luz" disparou com 5,6% e 6,7% de pixels saturados.
- **Lição:** comparar medidas só quando forem da mesma fonte e do mesmo zoom.

## 6. Chamado 0004 (editar e apagar notas, ciclo do esconder)

- **editar_nota:** trocou o texto da nota 1 da 0024 e manteve o pino. Acentos enviados: "Marcação", "ilegíveis". Falta conferir na TV.
- **apagar_nota:** criei uma nota temporária sem pino e apaguei. A 0024 ficou só com o pino 1 e a nota 1.
- **Ciclo do botão esconder:** passou a ter 3 estados. A mensagem só aparece no estado em que fica só a imagem. O Code conferiu lendo a tela da box; falta o Arthur conferir na TV.
- **Defeito pequeno:** o `apagar_nota` responde "Restam 1 notas".

## 7. Chamado 0005 (super_resolucao), teste real

A região foi sempre a das linhas de baixo do chip, com girar 180 e comparar=true.

| Rodada | Fator / quadros | Cobertura de fase | Desloc. máx. | O que aconteceu | Arquivo |
|---|---|---|---|---|---|
| 1 | 2x / 24 | 25% | 0,0 px | Nenhum toque chegou. O recorte errou porque a placa tinha mudado de lugar desde a captura anterior | `sr-ip101gr-1-sr2x.png` |
| 2 | 2x / 24 | 50% | 0,3 px | Toque fraco, ganho pequeno, começo das linhas cortado | `sr-ip101gr-2-sr2x.png` |
| 3 | 3x / 48 | 100% | 31,2 px | Toque forte demais e a placa escorregou. A linha PD saiu do recorte. Onde pegou, o ganho foi claro (IP101GR limpo). Rajada 6,9 s, processamento 10,9 s | `sr-ip101gr-3-sr3x.png` |
| 4 | 3x / 36 | 11% | 0,1 px | A rajada começou uns 2 s depois do "pronto", porque antes foi preciso uma captura para reposicionar | `sr-ip101gr-4-sr3x.png` |

As capturas usadas para reposicionar a região são `reposicionar.png` e `reposicionar-2.png`.

**Conclusão:** o método funciona. O gargalo agora é o toque (intensidade e momento) e o enquadramento, não o algoritmo.

## 8. Custo em tokens

**Medido** no meio da sessão (9 requisições):
- 26 tokens de entrada nova, 48.622 de gravação em cache, 1.483.329 de leitura de cache e 2.333 de saída.
- Divisão: instruções fixas do Claude 84,1%, conversa 10,5%, preparação (atualizar ferramentas, buscar ferramentas, shell) 4,9% e as chamadas à estação 0,7%.

**Estimado por ação.** Uma imagem custa cerca de largura × altura / 750 tokens, independente de ser PNG ou JPEG.

| Ação | Tokens aprox. |
|---|---|
| estado / medir / anotar / editar_nota | 40 a 130 |
| capturar quadro inteiro 480x640 | ~410 |
| recorte 480x526 | ~340 |
| tirar_foto recorte 240x263 | ~85 |
| super_resolucao 3x com comparar (1250x267) | ~445 |
| quadro inteiro 1176x1568 | ~2.460 |
| busca de datasheet na web | ~4.000 |
| releitura do contexto, por requisição | ~5 a 8 mil equivalentes |

**Principal conclusão:** o custo maior é o número de idas e voltas, não as imagens. Cada chamada relê o contexto inteiro. As medidas para reduzir isso:
- ferramentas que fazem mais numa chamada só
- medidas em texto antes de qualquer imagem
- chamadas independentes enviadas juntas

A bateria do 0004 levou 5 idas e voltas, contra 9 do teste do chip antes do 0001.

**Fluxo recomendado para ler e registrar um chip:**
1. `mostrar_regiao`
2. `tirar_foto` com recorte e `quadros=8`
3. `anotar`

Use `medir` (só texto) quando precisar acertar foco ou exposição em várias tentativas.

## 9. Pendências

- **Conferir na TV:** os acentos da nota editada da 0024 e o ciclo do botão esconder.
- **Chamado 0006:** foi passado ao Code em texto. Pontos:
  1. a rajada é disparada pelo OK do controle (`espera_botao`) ou por contagem regressiva
  2. a TV diz durante a rajada se o toque está leve demais, bom ou forte demais
  3. aviso quando o deslocamento passar de ~5 px, e recorte feito depois do alinhamento, com margem
  4. `localizar_marcacao()`, só texto, para reposicionar sem gastar uma captura inteira
  5. estimativa de tempo antes da rajada, e um `comparar` mais barato
  6. singular em "Restam 1 notas"
- **Ideias de hardware:**
  - um motor de vibração acionado pela estação, para dar um toque reproduzível
  - prender a placa com massa adesiva para ela não escorregar
- **Rede neural de vários quadros:** adiada até repetir a super-resolução com um toque bom.

## Imagens desta pasta

- `imagens/realce-local-jpeg-q90.png`: o chip endireitado e realçado no PC com 3 filtros, ainda na era do JPEG e da luz de cima. Marcação ilegível.
- `imagens/realce-local-girado.png`: o recorte girado 180° com CLAHE, depois da mudança de luz e ainda em JPEG. Marcação legível.
- As demais são cópias de `dados/capturas/` e da galeria, com os mesmos nomes de lá.
