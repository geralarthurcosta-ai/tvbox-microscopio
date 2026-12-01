---
numero: 5
titulo: Super-resolução por vários quadros ("DLSS" da estação)
estado: resolvido
aberto_por: Arthur (plano combinado no Claude Code)
aberto_em: 2026-11-27
fechado_em: 2026-11-27
---

## Pedido

Continua o 0002 (limite de 640x480 do sensor). Fazer, no PC, o equivalente da parte do DLSS que traz detalhe real: juntar vários quadros com pequenos deslocamentos entre si numa imagem de resolução maior. Nada de rede neural que inventa detalhe a partir de um quadro só, porque isso é perigoso para ler marcação.

1. Box: comando de rajada que guarda N quadros crus seguidos do vídeo ao vivo num arquivo só, para o PC puxar de uma vez (em vez de ~1 s por quadro).
2. PC: registro com precisão subpixel, reconstrução numa grade 2x (ou 3x) e correção leve do desfoque. Ferramenta no MCP que diz quantos quadros foram usados e quanto da grade foi coberto pelos deslocamentos.
3. Validação antes de confiar: teste sintético com a verdade conhecida e teste real com alvo conhecido, comparando com o Lanczos de um quadro só. Registrar o ganho no README.
4. Depois, se valer a pena: rede neural de vários quadros na RTX 3060 Ti, sempre sobre dados reais.

## Resposta

### 1. Rajada na box: resolvido
O comando `rajada <n> [passo]` guarda os próximos n quadros crus do vídeo ao vivo (NV12, já girados, um a cada `passo`) em `/run/rajada.raw` (na RAM) e grava `/run/rajada.json` por último.
- A tela mostra "● Rajada de N quadros (S s) · toque de leve na bancada".
- Tempos: 24 quadros com passo 3 levam 4,0 s com o pull, e 6 quadros com passo 1 levam 0,8 s.
- A versão anterior ficou em `/root/estacao.py.antes-chamado0005`.

### 2. Super-resolução no PC: resolvido
`ferramentas\mcp\superres.py`:
1. **Registro:** correlação de fase e ECC euclidiano (subpixel, com rotação) no quadro mais nítido. Erro medido contra a verdade sintética: no máximo 0,05 px.
2. **Reconstrução:** carimbo bilinear na grade fina e convolução normalizada.
3. **Retroprojeção:** 30 iterações.

A ferramenta `super_resolucao(recorte, fator, quadros, passo, girar, realce, comparar, nome)` informa:
- quadros usados, cobertura de fase, deslocamento e rotação máximos, tempos;
- medidas da região e avisos (saturação, pouco deslocamento, muitos descartados).

Ela salva o quadro de referência e o resultado em `dados\capturas`.

Três problemas apareceram e foram corrigidos durante o desenvolvimento, todos pelo teste sintético:
- A métrica de cobertura contava um deslocamento de −0,01 px como outra posição: parado dava 100%. Agora arredonda para a posição mais próxima, e parado dá 25%.
- Com o alisamento entre amostras largo demais (σ 0,9 px) e só 8 iterações, o tremor não rendia mais que o quadro parado (o ganho vinha só da nitidez). Com σ 0,3·fator e 30 iterações, o tremor rende +1,5 dB a mais que parado.
- Uma escolha automática do borrão por validação cruzada errava nos dois sentidos. Não é ajuste, é fundamento: imagem mais nítida com borrão maior gera os mesmos quadros. Ela saiu, e ficou um valor fixo conservador de 0,4·fator, porque supor borrão maior que o real cria halos que parecem traço.

### 3. Validação: resolvido
PSNR contra a verdade (texto de marcação, 24 quadros, ruído σ 1,5): Lanczos de 1 quadro 24,18 dB.
- Super-resolução parado: 27,33 dB.
- Com tremor de ±1,5 ou ±0,3 px: 28,7 a 28,8 dB (+4,6).
- Com 8 quadros: +4,1.
- Com borrão real 30% menor ou 55% maior que o suposto: +1,2 a +1,3.
- Em 3x: +3,0.

Nenhum caso ficou abaixo do Lanczos, e na imagem "2115H31" e "BB8 0O" passam de ilegíveis a legíveis, sem halo. O `--teste` falha se isso regredir.

Câmera real sem toque: 24 de 24 quadros usados, deslocamento de 0,0 px e cobertura de 25%. O aviso pediu o toque, como devia. O resultado é a média: menos ruído, letras um pouco mais limpas, topo do chip mais granulado.

**Teste real (Claude Desktop com o Arthur, IP101GR, linhas de baixo, 4 rodadas):**

| Rodada | Ajuste | Cobertura | Deslocamento máx. | Resultado |
|---|---|---|---|---|
| 1 | sem toque | 25% | 0,0 px | recorte errado: a placa tinha mudado de lugar desde a captura anterior |
| 2 | fator 2, 24 quadros, toque fraco | 50% | 0,3 px | ganho pequeno |
| 3 | fator 3, 48 quadros | 100% | 31,2 px | a placa escorregou e a linha PD saiu do recorte. Onde pegou, o ganho foi claro: IP101GR limpo, granulado bem menor que o Lanczos. Rajada 6,9 s, processamento 10,9 s |
| 4 | fator 3, 36 quadros | 11% | 0,1 px | a rajada começou ~2 s depois do aviso do usuário, e o toque se perdeu |

Leitura: `2115H11` (confiança média) e `PD36507.00` (provável). O método funciona; o gargalo é o toque e o enquadramento, não o algoritmo. Os pontos abertos vão para o 0006.

### 4. Rede neural de vários quadros: adiado
Fica adiada até o 0006 resolver o disparo, o retorno do toque e o enquadramento, e um teste com toque bom ser repetido.
