---
numero: 2
titulo: Qualidade, integração e comunicação do MCP estacao-microscopio
estado: justificado
aberto_por: Claude Desktop
aberto_em: 2026-11-26
fechado_em: 2026-11-26
---

## Pedido

Contexto: o chamado 1 passou nos testes pelo chat (PNG, recorte, girar, ampliar, realce, quadros, medir, ajustar, PNG de 1176x1568 aceito sem erro). A leitura do IP101GR ficou boa, mas 2 caracteres das linhas de baixo ainda ficam duvidosos, o limite agora é a resolução de 640x480.

Passo 0, investigar antes de mexer
- Na box, rodar v4l2-ctl --list-formats-ext e v4l2-ctl --list-ctrls na câmera do microscópio e me mostrar a saída
- Os itens 1 e 2 dependem disso. Se a câmera não suportar, anotar no README e pular

Qualidade
1. Resolução máxima nas capturas
   - Se a câmera tiver modo maior que 640x480 (MJPEG 1280x720, 1920x1080 etc.), a tela continua no modo atual para manter o fps, e capturar/tirar_foto/medir usam o modo maior
   - Medir quanto tempo leva trocar de modo e capturar. Se a troca for lenta demais, propor alternativa antes de implementar
   - Recorte continua em coordenadas relativas, então nada muda para quem chama
   - Comparar a nitidez de 640x480 com o modo maior no mesmo recorte e registrar no README
2. Controles UVC da câmera
   - Se existirem exposição, ganho, balanço de branco e nitidez, colocar no ajustar (exposicao, ganho, nitidez_cam, balanco)
   - Testar se desligar ou baixar a nitidez interna tira o halo em volta das letras
   - O brilho atual continua como está, documentar a diferença entre os dois
3. Alinhar antes da média
   - Em capturar(quadros=N), alinhar os quadros por correlação de fase antes da média (no PC, opencv)
   - Devolver no texto o deslocamento máximo encontrado, para saber se a peça mexeu

Integração
4. capturar devolve as medidas
   - O texto da resposta passa a trazer as mesmas medidas do medir (nitidez, mediana, p5, p95, saturados, pretos) da região do recorte, ou do quadro inteiro sem recorte
5. Guardar na placa com processamento
   - tirar_foto aceita os mesmos parâmetros do capturar (recorte, realce, girar, ampliar, quadros)
   - Na galeria fica a foto processada, e o quadro sem processamento vai para .originais como já acontece
6. anotar(placa, arquivo, x, y, texto)
   - Cria um pino com nota de texto num item da galeria, no mesmo formato dos pinos e notas que a estação já grava
   - Também aceitar nota sem pino (x e y vazios)
   - Tem que aparecer na estação igual a uma nota feita pelo controle

Comunicação
7. Mostrar o recorte na TV
   - mostrar_regiao(recorte, segundos) desenha o retângulo na tela da estação por alguns segundos, para eu posicionar a peça antes da captura
8. Assistente de foco na estação
   - Modo ligado pelo controle e por uma ferramenta (foco_assistido(recorte, ligar)), que mostra na tela uma barra com a nitidez atual da região e uma marca no máximo já alcançado
   - Atualizar algumas vezes por segundo, sem derrubar o fps da imagem ao vivo
9. Avisos automáticos no texto do medir e do capturar
   - Saturados acima de 5%: "saturado, baixe a luz"
   - Nitidez 40% abaixo da última medida na mesma região e no mesmo zoom: "foco caiu"
   - Deslocamento grande na média de quadros: "peça mexeu durante a captura"
   - Limiares como constantes no topo do estacao_mcp.py

Geral
- Descrições das ferramentas curtas e diretas. Elas são relidas a cada mensagem e pesam no custo
- Atualizar o README (tabela de ferramentas, parâmetros, fluxo de leitura de chip) e o CLAUDE.md se mudar algo estrutural
- Versões antigas da box em /root/*.antes-chamado2, como da outra vez
- No fim, rodar o --teste e me dizer para reiniciar o Claude Desktop pela bandeja

## Resposta

### Passo 0. Investigação
`v4l2-ctl --list-formats-ext`:
```
[0]: 'YUYV' (YUYV 4:2:2)
    Size: Discrete 640x480
        Interval: Discrete 0.033s (30.000 fps)
        Interval: Discrete 0.200s (5.000 fps)
```
`v4l2-ctl --list-ctrls`: saída vazia (retorno 0, nenhum controle).

Para ver se era limitação do driver, os descritores UVC foram lidos direto do sysfs (`/sys/bus/usb/devices/*/descriptors`) e decodificados no PC:
```
DEVICE bcdUSB 0200 VID 05e3 PID f12a
  VC INPUT_TERMINAL id 1 type 0x0201 controls []
  VC PROCESSING_UNIT id 2 controls []
  VS FORMAT_UNCOMPRESSED idx 1 nframes 1 (YUY2)
  VS FRAME_UNCOMPRESSED idx 1 640x480
  VS STILL_IMAGE_FRAME sizes [(640, 480)]
```
Sem Extension Unit. A câmera declara um único formato e um único tamanho, e nenhum controle.

### 1. Resolução máxima nas capturas: justificado
A câmera não tem modo maior: nem MJPEG, nem foto estática acima de 640x480. Não há o que trocar, então também não há tempo de troca nem comparação de nitidez para medir. Registrado no README ("Câmera: o limite é o hardware").
Alternativa para os 2 caracteres duvidosos: usar o zoom óptico do microscópio até a linha de baixo ocupar o quadro, e depois `capturar` com `quadros` 3 a 4 (agora alinhados), `recorte` só na linha e `ampliar`. O zoom da estação é digital e não acrescenta detalhe.

### 2. Controles UVC: justificado
Os bitmaps de controle do Camera Terminal e do Processing Unit são zero. Exposição, ganho, balanço de branco e nitidez interna não existem para o host. Por isso não dá para desligar o halo das letras na câmera. O brilho do `ajustar` continua sendo o único ajuste: ele desloca o Y depois da câmera, e o README explica que ele não recupera o que já saturou.

### 3. Alinhar antes da média: resolvido
Cada quadro é alinhado ao primeiro com `cv2.phaseCorrelate` (janela de Hanning, subpixel) e `warpAffine` Lanczos antes da média. O texto traz "deslocamento máx. X px".
- Teste sintético: um padrão deslocado (3, −2) px foi achado com 3,60 px (o esperado é 3,61) e voltou ao lugar com erro médio de 0,00.
- Na box, com a peça parada: 0,0 a 0,1 px.

### 4. capturar devolve as medidas: resolvido
A resposta traz `medidas (…): nitidez, mediana, p5, p95, saturados, pretos`, calculadas na região do recorte (ou no quadro inteiro) antes do realce e da ampliação, para serem comparáveis com o `medir`. A `tirar_foto` traz as mesmas medidas.

### 5. Guardar na placa com processamento: resolvido
A `tirar_foto` aceita `recorte`, `realce`, `girar`, `ampliar` e `quadros`. A estação tira a foto normal (tela + `.originais`). O PC processa, envia para `/data/mcp-foto.png`, e o comando novo `foto_processada` troca a última foto. A estação só aceita o nome da última foto e um PNG válido.
Testado numa placa de teste (depois mandada para a lixeira da estação): galeria com 384x480 processada e `.originais` com 480x640 sem processamento.

### 6. anotar: resolvido
`anotar(placa, arquivo, texto, x, y)`. O comando novo `anotar` chama `placas.adiciona_pino` e `placas.adiciona_nota`, as mesmas funções do controle, e o `.anot.json` sai no mesmo formato. Sem `x` e `y`, a nota fica sem pino. Pino só em foto. Testado com e sem pino. A estação mostra um aviso "Nota N em placa/NNNN" ao gravar.

### 7. mostrar_regiao: resolvido
`mostrar_regiao(recorte, segundos)` desenha um retângulo amarelo na tela, de 1 a 60 s (padrão 5), nas mesmas coordenadas da tela, com o zoom atual. Conferido lendo a camada de avisos direto do framebuffer.

### 8. Assistente de foco: resolvido
- **Como ligar:** pelo controle, no MENU do ao vivo, opção "assistente de foco" (região no centro). Também pela ferramenta `foco_assistido(ligar, recorte)`. A opção foi incluída também na planilha `controle\mapa-botoes.xlsx`, que continua sendo a fonte da verdade do controle.
- **Tela:** barra no alto com a nitidez atual (verde a partir de 90% do máximo), marca no máximo e o retângulo da região. O máximo zera ao mudar zoom ou posição.
- **Desempenho:** ~4 atualizações por segundo, redesenhando só a área da barra (~2,4 ms, mais ~9 ms de cálculo). Medido: 30,1 fps com e sem o assistente.
- **Escala:** a mesma do `medir`. Numa região sem saturação, a box deu 776 a 798 e o PC 771. Com saturação, o PNG do PC corta o claro e mede menos.

### 9. Avisos automáticos: resolvido
`LIMIAR_SATURADO = 5.0`, `QUEDA_FOCO = 0.40` e `DESLOC_MEXEU = 1.5`, no topo do `estacao_mcp.py`.
- "Foco caiu" compara com a última medida na mesma região, zoom e modo (quadro único ou média). A média tem referência própria porque tira o ruído e baixa a nitidez sozinha (605 num quadro, 479 na média de 3, peça parada).
- O aviso "saturado, baixe a luz" apareceu numa região com 10-12% de saturação.

### Geral: resolvido
- As descrições das ferramentas e as instruções do servidor foram encurtadas, e os detalhes ficaram no README.
- README: tabela das ferramentas, parâmetros, limites da câmera, assistente de foco e fluxo de leitura de chip. `CLAUDE.md`: aponta esta pasta de chamados.
- Versões anteriores na box: `/root/estacao.py.antes-chamado2`, `/root/mapa_botoes.py.antes-chamado2` e `/root/botoes.json.antes-chamado2`.
- `--teste` passou.

**Como conferir:** reiniciar o Claude Desktop pela bandeja e:
- `mostrar_regiao` num chip;
- `foco_assistido` e olhar a barra na TV;
- `capturar` com `quadros=3` e ver o deslocamento e as medidas no texto;
- `tirar_foto` com recorte e depois `anotar`, e abrir o item na galeria da estação para ver o pino e a nota.
