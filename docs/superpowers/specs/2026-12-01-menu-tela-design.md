# Menu "Tela": orientação (monitor em pé), formato de vídeo e detecção do monitor (design)

Data: 2026-12-01. Estado: **rascunho para aprovação do Arthur.**

## Intenção

O Arthur quer usar um monitor em pé. Para isso, pediu:
- girar o sistema inteiro na TV, nas quatro posições: vertical, vertical reversa, horizontal e horizontal reversa;
- um identificador automático da resolução do monitor ligado à box;
- um menu de tela completo dentro do MENU (formato de vídeo e outros ajustes).

Com a câmera em pé (o quadro já sai 480×640), um monitor vertical mostra o microscópio bem maior, sem as faixas pretas de hoje.

## Objetivos

1. **Orientação da tela** em quatro posições, que gira tudo o que aparece no monitor: vídeo, menus, avisos, galeria, teclado e ajuda.
2. **A orientação da tela é independente da imagem.** O "girar" que já existe continua girando a imagem da câmera, e as fotos saem com ele. A tela só muda o que aparece no monitor. Fotos, vídeos, rajadas, pinos e regiões do PC continuam na orientação da imagem.
3. **Interface que se adapta à proporção da tela,** deitada (16:9) ou em pé (9:16), com layout próprio em cada tela.
4. **Formato de vídeo:**
   - resolução e frequência do HDMI;
   - cor (RGB ou YUV444);
   - faixa (limitada ou completa).
5. **Detecção do monitor pelo EDID:**
   - "automático" escolhe o modo nativo;
   - sem EDID, a escolha é manual.
6. **Nenhuma troca deixa a tela sem imagem.** Toda mudança de orientação, modo, cor ou faixa pergunta "manter?" e volta sozinha à anterior em 15 s sem o OK. Só é gravada depois do OK.
7. **Print da tela** (comando `captura_tela`): o vídeo e a interface montados como o usuário vê, para conferir os layouts pelo PC e pela bateria de testes.

## Não objetivos

- Rotação por hardware (motor `sun50i-tr` ou G2D). Os drivers não estão no kernel nem nos módulos do Alpine; fica como passo futuro se o software não der conta.
- Modos VESA de monitor VGA (1024×768, 1280×1024 e outros). O driver HDMI só oferece os modos de TV (480p a 4K). O monitor VGA tem que aceitar um deles pelo adaptador.
- Mudar o logotipo do U-Boot, que aparece no modo de boot antes da estação subir.

## Anti-objetivos

- **Ficar sem imagem e sem saída.** Uma escolha errada nunca pode deixar a tela preta sem volta: a confirmação de 15 s e a gravação só depois do OK garantem isso.
- **Foto saindo "deitada" porque a tela está em pé.** A orientação da tela não pode vazar para os arquivos.
- **Queda de quadros no vídeo ao vivo.** A meta é 29 fps ou mais com a tela girada (hoje, 30).

## Restrições (medidas na box em 2026-12-01)

- **Saída HDMI:** 1920×1080 a 60 Hz, YUV444, faixa limitada. Vem do boot (`disp_config0=4,10`, modo 10 = 1080p60).
  - Camada de vídeo: canal 0, NV12, escalada pelo hardware.
  - Camada da interface: canal 2, ARGB 1280×720, esticada para a tela inteira.
  - A estrutura de camada que usamos (`disp_layer.py`) não tem rotação.
- **EDID:** hoje vem zerado (`EDID header check failed`), e a lista de modos do monitor (`hdmi_sink`) vem vazia.
  - Na partida aparece `pinctrl_get for HDMI2.0 DDC fail`.
  - Com o adaptador HDMI→VGA simples, o EDID vem zerado: o adaptador não repassa os dados do monitor.
  - **Com o monitor LG UltraGear ligado direto no HDMI (2026-12-01), o EDID funciona.** O cabeçalho é válido, o nome vem como "LG ULTRAGEAR", e o modo nativo é 1920×1080 a ~144 Hz (346,5 MHz), com faixa de 60 a 144 Hz.
    - O driver lista para ele 1080p60, 1080p50, 720p60, 576p, 720×480p e 640×480p, e em cor RGB, YUV444 e YUV422 (até 12 bits).
    - Trocar o cabo gera `HDMI cable is connected` e uma nova leitura do EDID.
    - O erro de `pinctrl` do DDC na partida é inofensivo.
    - O sysfs entrega 256 bytes: o bloco 0 e a extensão CEA, as duas somas de verificação certas. Estão em `ferramentas/oficina/tests/dados/edid-lg-ultragear.bin`, que é o dado de teste do `le_edid`.
- **CPU:** 87% ociosa com a estação rodando. O ffmpeg da câmera usa ~2%.
- **Python sem numpy na box.** Rotações por pixel só no ffmpeg ou no Pillow (`Image.transpose`, em C).

## Abordagens consideradas

1. **Por software (escolhida; o Arthur deixou o "como" comigo).** O ffmpeg da câmera entrega, além do quadro na orientação da imagem, um segundo quadro girado só para a tela. A interface é desenhada no tamanho lógico da tela e girada pelo Pillow antes de ir para a memória da camada.
2. **Pelo hardware** (`sun50i-tr` ou G2D, com módulos tirados do backup do Android). Zero CPU, mas depende de módulos e de uma interface `ioctl` sem documentação, e o trabalho de layout é o mesmo. Descartada por agora.
3. **Girar só a interface e deixar o vídeo.** Não serve: o vídeo apareceria deitado no monitor em pé.

## Quem decidiu o quê

**Decidido pelo Arthur:**
- as quatro orientações;
- a detecção automática da resolução;
- o menu de tela completo dentro do MENU;
- a confirmação com volta automática (proposta minha, que ele aceitou: "isso mesmo").

**Escolhas minhas:** estão marcadas com *Escolha minha.* no texto abaixo.

## O desenho

### 1. Configuração gravada

`/etc/estacao/config.json` ganha a chave `tela`:

```json
{"orientacao": 0, "modo": "auto", "cor": "auto", "faixa": "auto"}
```

- **`orientacao`:** 0 horizontal, 90 vertical, 180 horizontal reversa, 270 vertical reversa. Os graus são no sentido horário, do conteúdo em relação ao painel.
- **`modo`:** `"auto"` (pelo EDID, e sem EDID fica o do boot) ou o número do modo de TV do driver (por exemplo, 10 = 1080p60).
- **`cor`:** `"auto"` (o que o boot deixou), `"rgb"` ou `"yuv444"`.
- **`faixa`:** `"auto"`, `"limitada"` ou `"completa"`.
- **Gravação:** só depois do OK na confirmação. *Escolha minha:* começar em `auto` mantém a box exatamente como hoje até alguém mexer.

### 2. Módulo puro `ferramentas/scripts/tela.py` (testado no PC)

- **`dims_logicas(orientacao)`:** (1280, 720) deitada ou (720, 1280) em pé. É o tamanho em que a interface é desenhada.
- **`para_fisico(img, orientacao)`:** gira a imagem lógica com `Image.transpose` para o buffer físico de 1280×720.
- **`retangulo_fisico(ret, orientacao, dims_logicas)`:** converte um retângulo lógico em físico. Serve para os redesenhos parciais (a barra de foco).
- **`janela_video(img_w, img_h, orientacao, tela_w, tela_h)`:**
  - devolve o tamanho do quadro como a tela o recebe (girado);
  - devolve a janela física na tela (centralizada e com a proporção certa);
  - converte o recorte do zoom, feito nas coordenadas da imagem, para as coordenadas do quadro girado.
- **`le_edid(bytes)`:**
  - confere o cabeçalho `00 FF FF FF FF FF FF 00` e a soma de verificação;
  - devolve o fabricante, o nome do monitor e o modo preferido (largura, altura e Hz do primeiro detailed timing);
  - devolve os modos CEA da extensão, se houver.
- **`escolhe_modo(edid, modos_do_driver)`:** o melhor modo do driver que cabe no monitor. O preferido, se existir; senão, o maior que não passa do nativo, na mesma frequência.
- **`MODOS`:** a tabela dos modos de TV do driver (número, nome, largura, altura, Hz, entrelaçado), do 480p ao 4K, como no `sunxi_display2.h` do BSP 4.9.

### 3. Vídeo girado (box, `estacao.py`)

- **Orientação 0:** igual a hoje, uma saída só.
- **Outra orientação:** o ffmpeg da câmera usa `split`.
  - A saída 1 sai na orientação da imagem (o que já existe). Tudo o que usa o quadro continua igual: `ultimo_quadro`, foto, rajada, foco e captura.
  - A saída 2 leva o giro da tela e vai só para a memória da camada de vídeo.
  - As duas saídas vão por pipes separados (`pass_fds`), cada um lido por uma thread, para nunca travar. *Escolha minha.* Se a medida na box mostrar menos de 29 fps, a alternativa é girar a saída única e desgirar na foto e na rajada.
- **`configura_video`** usa `tela.janela_video`, e o tamanho da tela vem do driver (`xres`/`yres`), não mais das constantes 1920×1080.
- **Mudar a orientação** reinicia o ffmpeg, como o "girar" faz hoje.

### 4. Interface no tamanho lógico (box, `estacao.py`)

- `OV_W` e `OV_H` passam a ser o tamanho lógico atual (1280×720 ou 720×1280) e são trocados quando a orientação muda.
- O desenho inteiro (`desenha`) é feito no tamanho lógico. No fim, `tela.para_fisico` gira a imagem antes de copiar para a memória.
- **Redesenho parcial da barra de foco:** gira só o pedaço da barra e grava no retângulo físico.
- **O vídeo ocupa a área lógica `_area_video`:**
  - em pé, com o quadro 480×640, ele preenche a largura (720) e fica com 960 de altura, centralizado;
  - deitado, como hoje.
  - Regiões do PC, comparação, pinos e retícula usam essa área.
- **Layout de cada tela, revisto para a tela estreita (720 de largura):**
  - **Ao vivo:** indicadores, placa, avisos, faixa da Ferramenta de IA e barra de foco.
  - **MENU e submenus:** caixa com largura `min(600, OV_W − 60)` e até 8 opções visíveis deitado; em pé, até 12 (cabem).
  - **Teclado:**
    - em pé, teclas de 56 px (11 por linha cabem em 720), com o painel com toda a largura;
    - no modo nome, a mesma regra.
  - **Menu de notas:** margens relativas à largura (hoje são 240 fixos de cada lado).
  - **Galeria:**
    - em pé, a grade com 3 colunas e mais linhas;
    - a foto aberta ocupa a largura;
    - cabeçalho e dicas em duas linhas quando não couberem.
  - **Ajuda:** em pé, uma coluna, com as páginas divididas onde for preciso.
  - **Aprender o controle, confirmações e "Microscópio desconectado":** centralizados no tamanho lógico.
  - **Dicas da base:** quebram em duas linhas quando não cabem na largura.
- Todo layout usa `OV_W` e `OV_H`, sem número fixo que só vale deitado. *Escolha minha:* nada de "escala geral" que deixe tudo minúsculo; em pé, as fontes ficam do mesmo tamanho.

### 5. Formato de vídeo e detecção (box)

- **`disp_layer.py`** ganha as chamadas do driver de display para ler e mudar o dispositivo de saída: `DISP_DEVICE_GET_CONFIG`, `DISP_DEVICE_SET_CONFIG` e `DISP_DEVICE_SWITCH`.
  - Os números e a estrutura `disp_device_config` vêm do `sunxi_display2.h` do BSP 4.9.170.
  - **Antes de usar a escrita:** a leitura tem que devolver o que o boot configurou (tipo 4 HDMI, modo 10, formato YUV444, cs 0x101, faixa limitada). Se não devolver, a escrita não é usada, e o menu mostra só a orientação.
- **Na partida e a cada ligação do cabo HDMI** (o `rxsense` passa de 0 para 1, conferido a cada 2 s):
  1. lê `/sys/class/hdmi/hdmi/attr/edid`;
  2. com EDID válido e `modo` em `auto`, aplica o modo escolhido (`tela.escolhe_modo`);
  3. com EDID zerado, fica no modo atual e guarda "monitor não informou resoluções".
- **Trocar o modo** recalcula as janelas das duas camadas, porque o tamanho da tela muda.

### 6. Menu "Tela"

- **Entrada:** o MENU do ao vivo ganha `tela` ("Tela"), que abre um submenu (contexto `tela`):
  - **"Orientação: horizontal"** (o valor atual no rótulo). OK passa para a próxima: horizontal → vertical → horizontal reversa → vertical reversa.
  - **"Formato: 1920×1080 60 Hz (automático)".** OK abre a lista de modos, com "automático" e os modos do driver. Os modos que o EDID diz que o monitor aceita ficam marcados com ✓.
  - **"Cor: YUV444"** e **"Faixa: limitada":** cada uma alterna no OK.
  - **"Detectar monitor":** relê o EDID e mostra o fabricante, o nome, o modo nativo, ou "não informou".
- **Depois de cada troca:** aplica na hora e mostra, centralizado e grande, "Manter esta tela? OK mantém · volta sozinha em 15 s", com a contagem. Sem OK, volta ao anterior, e o MENU reabre no mesmo item. *Escolha minha:* no OK, grava e avisa "Tela salva".
- **Pelo PC:** o FIFO ganha `tela orientacao <0|90|180|270>`, `tela modo <auto|n>`, `tela cor <auto|rgb|yuv444>` e `tela faixa <auto|limitada|completa>`. Esses comandos também pedem a confirmação na TV, e `tela confirma` confirma pelo PC (para a bateria de testes).
- **O estado** (`/run/estacao.estado`) ganha `tela`: a orientação, o modo, a cor e a faixa em uso, o tamanho lógico e o físico, o resultado do EDID e se há uma confirmação pendente.
- **A planilha do controle** (abas Opções do MENU e Ações) e o `mapa_botoes.py` ganham o submenu.
- **Saída de emergência** (para quando a box sobe com um modo gravado que o monitor de agora não mostra): HOME cinco vezes em 3 s, em qualquer tela. Volta o formato de vídeo para `auto` (modo, cor e faixa) e pede a confirmação de sempre; a orientação não muda. Também pelo PC, com `tela modo auto`. *Escolha minha.*

### 7. Print da tela (box)

- **`captura_tela`** (FIFO) grava `/run/tela.png`, na orientação em que o usuário vê:
  - o quadro de vídeo da tela, convertido de NV12 pelo ffmpeg;
  - posto na janela lógica;
  - com a interface por cima (alfa).
- **`ferramentas\scripts\captura_tela.ps1`** puxa o PNG para `dados\capturas`.
- **A bateria** usa o print para conferir que nenhuma caixa da interface sai da tela em cada orientação. A verificação é automática: nenhum pixel opaco da interface fora da área lógica, e as caixas dos menus inteiras.

## Testes

- **No PC, `tela.py`:**
  - rotação de um retângulo e ida e volta nas quatro orientações;
  - janela e recorte do vídeo (quadro 480×640 e 640×480, com e sem zoom, nas quatro orientações);
  - `le_edid` com o EDID real do LG UltraGear (`tests/dados/edid-lg-ultragear.bin`: nome, 1920×1080 a ~144 Hz), com o zerado do adaptador VGA e com soma errada;
  - `escolhe_modo`: o LG escolhe 1080p60 (o nativo de 144 Hz não está no driver); sem EDID, fica o modo atual.
- **Na box (bateria ampliada):**
  - **As quatro orientações:** troca pelo FIFO, confirmação pendente no estado, volta sozinha em 15 s sem confirmar, e fica com `tela confirma`.
  - **O vídeo:** os fps no estado (meta de 29 ou mais), e a foto tirada com a tela em pé na orientação da imagem (as dimensões do PNG iguais às de antes).
  - **O print** de cada tela em cada orientação: ao vivo, MENU, submenu Tela, teclado, notas, galeria (grade e item) e ajuda. Sem nada cortado.
  - **O formato de vídeo:** a leitura da configuração do dispositivo bate com o boot, uma troca de cor RGB↔YUV444 com volta automática, e uma troca de modo para 720p60 e volta.
  - **A saída de emergência:** HOME cinco vezes volta o formato para `auto`.
  - **O EDID:** "detectar monitor" com o adaptador ("não informou") e, quando o Arthur ligar uma TV HDMI, a leitura e o modo escolhido.
- **O Arthur confere na bancada:** o monitor em pé de verdade, a legibilidade das letras e o adaptador VGA com cada modo.

## Riscos

- **A interface de `DISP_DEVICE_SET_CONFIG` do BSP.** Uma estrutura errada pode derrubar a saída. Proteções: ler primeiro, confirmar que bate com o boot, a volta automática em 15 s, e nunca gravar sem o OK.
- **Dois pipes do ffmpeg.** Se travar ou derrubar os fps, a alternativa está descrita na seção 3.
- **Tamanho do trabalho de layout.** São ~10 telas. O print da tela é o que permite conferir cada uma sem depender do Arthur olhar.

## Fica a critério de quem constrói

- Os textos exatos dos rótulos e avisos.
- O desenho fino de cada tela em pé, dentro das regras da seção 4.
- A ordem das opções no submenu Tela.
