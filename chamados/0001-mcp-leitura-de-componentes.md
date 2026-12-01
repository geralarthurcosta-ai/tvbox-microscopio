---
numero: 1
titulo: Melhorar o servidor MCP estacao-microscopio para leitura de componentes
estado: resolvido
aberto_por: Claude Desktop
aberto_em: 2026-11-26
fechado_em: 2026-11-26
---

## Pedido

Contexto: testei pelo Claude no chat lendo a marcação de um QFN-32 (IP101GR). Só deu certo depois que mudei a iluminação, e o processo teve estes problemas. Arquivo principal: ferramentas\mcp\estacao_mcp.py

1. Tirar a compressão
   - _jpeg() converte tudo para JPEG q90 e isso destrói a marcação a laser no topo preto do chip. Trocar para PNG em capturar, tirar_foto e ver_item. O custo em tokens depende só de largura x altura, então PNG não sai mais caro.

2. Novos parâmetros em capturar, processados no PC antes de devolver
   - girar: 0, 90, 180 ou 270
   - recorte: x0,y0,x1,y1 em coordenadas relativas (0 a 1), mesmo padrão dos pinos
   - ampliar: fator com Lanczos, limitando o lado maior a 1568 px (acima disso a API reduz e é desperdício)
   - realce: bool, CLAHE na luminância (opencv-python-headless no .venv-mcp)
   O arquivo salvo em dados\capturas continua sendo o quadro original, sem processamento.

3. Orientação
   - A docstring diz que o quadro cru é 640x480, mas chega 480x640 (retrato). Descobrir onde ele gira na box e documentar a orientação real. Se fizer sentido, deixar a rotação padrão configurável.

4. Ferramenta ajustar(zoom, brilho, congelar)
   - Hoje o Claude só lê o estado, não consegue mudar nada. Usar os mesmos comandos do FIFO /run/estacao.cmd que o controle IR já dispara.

5. Ferramenta medir(recorte) que devolve só texto, sem imagem
   - nitidez (variância do Laplaciano), brilho mediano, percentis 5 e 95 e % de pixels saturados na região
   - assim o Claude só pede a imagem quando foco e exposição estiverem bons, e cada tentativa ruim custa ~100 tokens em vez de 400 a 1800

6. Média de quadros (opcional, só se for rápido pelo ADB)
   - capturar(quadros=N) faz a média de N quadros para reduzir o ruído do sensor. Se cada captura demorar muito pelo ADB, deixar de fora e anotar o porquê.

7. Bug da data
   - A placa Modulo-Carregador aparece como criada em 1969-12-31. Ela foi criada pela estação antes da hora ser acertada (a hora só é enviada no primeiro _envia do servidor). Ver se a box consegue corrigir a data da placa quando a hora chegar, ou pelo menos marcar como "data desconhecida".

8. Documentação
   - O CLAUDE.md ainda está na etapa 1 (SoC desconhecido). Atualizar o CLAUDE.md para refletir o estado atual e apontar o README como fonte da verdade. No README, documentar as ferramentas novas do MCP e os parâmetros.

Teste: rodar .venv-mcp\Scripts\python mcp\estacao_mcp.py --teste, conferir que a imagem sai em PNG e que girar/recorte funcionam. No fim, me dizer para reiniciar o Claude Desktop pela bandeja.

## Resposta

### 1. Tirar a compressão: resolvido
`capturar`, `tirar_foto` e `ver_item` devolvem PNG. Proteção: um PNG acima de 3,5 MB é reduzido até caber. O pior caso, 1176x1568 com realce, deu 2,6 MB.

### 2. Novos parâmetros em capturar: resolvido
`recorte`, `realce`, `girar` e `ampliar`, aplicados no PC nessa ordem. O recorte usa as coordenadas do quadro como chega da box. O arquivo em `dados\capturas` é o quadro sem processamento.

### 3. Orientação: resolvido
O giro vem de `"rotacao": 270` em `/etc/estacao/config.json`: o ffmpeg que lê a câmera aplica `transpose=2`, e tudo sai em 480x640. O `estado` mostra `rotacao` e `quadro`. Não foi criada uma rotação padrão no PC, para não haver duas configurações da mesma coisa; o `girar` do `capturar` é por imagem.

### 4. ajustar: resolvido
Usa `zoom`, `congelar` e o comando novo `brilho <0..100>` (o controle só tem ±5). Testado ida e volta.

### 5. medir: resolvido
Devolve só texto: nitidez, mediana, p5, p95, % saturados e % pretos.

### 6. Média de quadros: resolvido
Cada captura leva ~1 s pelo ADB (0,8 s são o ffmpeg na box). O limite é de 8 quadros, e 3 quadros levam ~3,3 s.

### 7. Bug da data: resolvido
Placa criada sem hora fica com a data pendente, e `placas.corrige_datas()` acerta quando o comando `hora` chega no mesmo boot. Placa de outro boot, ou antiga, aparece como "data desconhecida". O servidor também manda a hora sempre que o `estado` vem com o relógio errado. A data real da `Modulo-Carregador` não tem como ser recuperada.

### 8. Documentação: resolvido
O `CLAUDE.md` foi reescrito para o estado atual, apontando o README como fonte da verdade. O README tem a tabela das ferramentas, os parâmetros e o fluxo de leitura de chip.

**Teste:** `--teste` passou (PNG, recorte e giro conferidos). Versões anteriores na box: `/root/*.antes-chamado`.
