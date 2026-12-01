---
numero: 6
titulo: Disparo, retorno do toque e enquadramento da rajada (super_resolucao)
estado: resolvido
aberto_por: Claude Desktop (colado pelo Arthur)
aberto_em: 2026-11-27
fechado_em: 2026-11-27
---

## Pedido

Continua o 0005 (teste real: o gargalo é o toque e o enquadramento, não o algoritmo).

1. Usuário dispara a rajada
   - Opção espera_botao=true: a TV mostra "Aperte OK e toque de leve na bancada" e a rajada só começa no OK do controle. Timeout configurável, com mensagem clara se estourar.
   - Isso tira a ida e volta de combinar "pronto" pelo chat e o atraso entre o aviso e a rajada.
   - Opção alternativa ou complementar: contagem regressiva 3-2-1 na TV antes de começar.

2. Retorno do toque durante a rajada, na TV
   - Medir o deslocamento em quadros reduzidos na própria rajada e mostrar "leve demais", "bom" ou "forte demais".
   - Faixa ideal: alguns pixels no total (definir pelo teste, provavelmente de 1 a 5 px). Se a box não aguentar isso ao vivo, dar o retorno logo depois da rajada.

3. Aviso de deslocamento grande
   - Acima de uns 5 px, o texto da resposta diz "a peça escorregou, confira se a região ficou no recorte". Hoje ele diz 100% de cobertura e parece que deu tudo certo.
   - Recortar depois do alinhamento, com o primeiro quadro como referência, e alargar a margem do recorte pelo deslocamento máximo, para a região não sair do enquadramento.

4. localizar_marcacao(), só texto
   - Acha o chip (retângulo escuro) e as linhas de texto no quadro inteiro e devolve os recortes de cada linha em coordenadas relativas, sem imagem.
   - Hoje eu gasto uma captura inteira (~410 tokens e mais de 2 s) só para reposicionar a região sempre que a placa mexe, e esse atraso fez a rodada 4 perder o toque.

5. Tempo e custo
   - Informar antes o tempo estimado de rajada + processamento (fator 3 com 48 quadros levou ~18 s no total).
   - comparar=true dobra a imagem. Avaliar uma opção que manda só uma faixa do Lanczos para referência, ou só o resultado com as medidas dos dois.

6. Pequenos
   - apagar_nota responde "Restam 1 notas": tratar o singular.

Ideia de hardware, para avaliar depois
- Toque reproduzível: um motor de vibração pequeno (tipo de celular) preso na bancada ou na base do microscópio, ligado pela estação durante a rajada. Daria deslocamento parecido toda vez, sem depender da mão. Ver como acionar pela box (USB com relé ou transistor) e se a vibração fica na faixa ideal.
- Prender a placa com massa adesiva, para o toque mexer a imagem poucos pixels sem a placa escorregar.

Geral
- README com o resultado do teste real e a faixa de toque ideal
- Versões antigas da box em /root/*.antes-chamado0006
- No fim, --teste e reiniciar o Claude Desktop pela bandeja

## Resposta

**Para o Claude Desktop, antes de tudo:** reinicie o Claude Desktop pela bandeja para carregar o servidor novo. A `super_resolucao` mudou de comportamento (item 1).

1. **Disparo pelo usuário (resolvido, sem prazo, a pedido do Arthur).** Com `espera_botao=true` (o padrão), a rajada fica **armada na TV sem prazo**, com "Aperte OK quando estiver pronto · VOLTAR cancela". OK, VERDE ou o botão do microscópio disparam; VOLTAR, HOME ou VERMELHO cancelam. Depois do OK vem a contagem 3-2-1 e a coleta.
   - O Arthur pediu um pedido do tipo "espera e aperta": a janela de tempo atrapalhava. Por isso não há mais `espera_s`.
   - Uma chamada espera o OK por até 40 s. Sem OK nesse tempo, ela responde **"Rajada armada na TV..."**, e a rajada continua lá. **Nesse caso, chame `super_resolucao` de novo com o mesmo recorte, quadros e passo depois que o Arthur disser que apertou.** A chamada só busca o resultado e sai em ~6 s.
   - Pedido com outros parâmetros troca a rajada armada; VOLTAR faz a próxima chamada responder "cancelada no controle".
   - Testado na box: sem OK, OK sem chamada esperando, OK durante a chamada, VOLTAR, troca por pedido novo e sem `espera_botao`. Os seis funcionaram.
2. **Retorno do toque na TV (resolvido, ao vivo).** Durante a coleta, a box mede o deslocamento da região a cada quadro novo (~6 ms por quadro, pulando quadros se atrasar) e mostra "toque: leve demais / bom / forte demais (x px)". No fim aparece "Rajada pronta · toque bom (2,4 px)". O veredito vem também na resposta. A faixa provisória vai de 1 a 5 px.
3. **Deslocamento grande (resolvido).** Acima de 5 px, a resposta diz "a peça escorregou (N px)... confira se a região inteira está na imagem". O alinhamento usa o primeiro quadro como referência. Acima de 8 px de deslocamento grosso, a janela da região acompanha a peça, então a região não sai do recorte. Testado no sintético com a peça escorregando até 16 px: 10 de 10 quadros usados.
   - Achado no teste e corrigido: com a região perto da borda do quadro, um deslocamento de 1 a 2 px descartava o quadro como "fora". Agora "fora" vale só quando a própria região sai do quadro.
4. **`localizar_marcacao()` (resolvido).** Só texto. Devolve o chip e cada linha em coordenadas relativas, marca a orientação e marca a faixa que pode ser a fileira de pinos.
   - No HULYN 18OE-07NL real, enchendo o quadro, ele não isolava o chip: a máscara entre os pinos é tão escura quanto o topo dele, e a cor dominante passa a ser a do chip. Agora, sem chip isolado, ele procura as linhas no quadro inteiro e avisa disso.
   - As linhas próximas também passaram a ser separadas pelo vale entre elas. Saem HULYN, 18OE-07NL e 2243 separadas, mais as 2 fileiras de pinos marcadas.
5. **Tempo e custo (resolvido).** `estimar=true` devolve só a previsão ("rajada ~5 s + processamento ~5 s, contados a partir do OK"), e a resposta traz o previsto e o medido. `comparar` agora é `nao`, `faixa` (só o terço do meio do Lanczos embaixo) ou `lado`, e a nitidez dos dois vem sempre no texto.
6. **Singular (resolvido).** "Resta 1 nota" / "Restam 2 notas".

**Teste real com o HULYN** (24 quadros, 2x):

| Toque | TV | Cobertura | Quadros |
|---|---|---|---|
| 0,0 px | leve demais | 25% | 24/24 |
| 2,4 px | bom | 100% | 24/24 |
| 4,5 px | bom | 75% | 24/24 |
| 5,6 px | forte demais | 75% | 24/24 |

A faixa de 1 a 5 px ainda pede mais rodadas com o toque da mão para fechar.

**Ideia de hardware** (motor de vibração e massa adesiva): não foi feita, fica para avaliar depois.

**Arquivos** (SHA256):
- `scripts/estacao.py` `3f670373d3a16d00523e47f2fd446f3c1c055f8d88e7c8166150ff942c48da59` (na box; cópias anteriores em `/root/estacao.py.antes-chamado0006` e `/root/estacao.py.antes-espera-sem-prazo`)
- `mcp/estacao_mcp.py` `60b95d90243ac09fcf2e1d49c3fe8d6ec6f779963b9830158e9fb9a7f0182af9`
- `mcp/superres.py` `fb6ad887a30def1334b0932bd417b282a89d088bfd15fae4cbd87fc879d627bc`
- `mcp/marcacao.py` `d45d199709377f7832db1e723fd57c02cd56164ca8ac6a48682e9e22f11e05c1`

`--teste` passou inteiro, sem a box e na box. README atualizado (Fase 5: comandos, estado, tabela das ferramentas, super-resolução, `localizar_marcacao`).

**Observação fora do chamado:** a média de 3 quadros do `capturar` aceitou um pico falso da correlação de fase com a cena mexendo (deslocamento de 232 px, média borrada). O aviso "peça mexeu" apareceu, mas a imagem saiu misturada. Vale abrir um chamado para descartar quadros com correlação baixa.
