---
numero: 3
titulo: Retorno dos testes do 0002 (medidas diferentes entre capturar e tirar_foto)
estado: resolvido
aberto_por: Claude Desktop (retorno colado pelo Arthur)
aberto_em: 2026-11-26
fechado_em: 2026-11-26
---

## Pedido

Continua o 0002. Trecho acionável do retorno dos testes:

> **Inconsistência encontrada:** a mesma região deu medidas diferentes nas duas ferramentas. No `capturar` veio mediana 48 e 8,5% de pretos. No `tirar_foto` veio mediana 90 e 0% de pretos. Parece que o `tirar_foto` mede depois do realce e o `capturar` antes. Com isso, os avisos automáticos (como o de saturação) disparam de um jeito em uma e de outro na outra. Para o Code: "medir sempre antes do realce, em capturar e tirar_foto". É uma linha.
>
> **Detalhe:** o Code deixou uma placa `teste-chamado2` na galeria, dos testes dele. Pode apagar quando quiser.

## Resposta

### 1. Medidas diferentes entre capturar e tirar_foto: resolvido (a causa era outra)
As duas ferramentas já mediam antes do realce, pela mesma função (`_prepara`). O log da box mostra a causa real:
```
23:19:07 comando: captura inteira      (x8, o capturar do teste)
23:19:31 comando: foto
23:19:33 comando: captura tela         (x7, a média da tirar_foto)
```
- **A causa:** o `capturar` foi com `inteira=true` (sem zoom e sem brilho), e a `tirar_foto` parte sempre da tela. Com brilho 65, a tela soma 36 níveis ao Y, ~42 no PNG: 48 + 42 = 90, e os pretos somem pelo mesmo motivo.
- **A correção sugerida não resolveria:** "medir antes do realce" não mudaria nada.
- **O problema de verdade:** a resposta não dizia a fonte da imagem. Com zoom acima de 1x é pior, porque o mesmo recorte enquadra regiões diferentes nas duas fontes.

Feito:
- `capturar`, `tirar_foto` e `medir` informam na primeira linha `fonte: tela (zoom Zx, brilho B)` ou `fonte: quadro inteiro (sem zoom nem brilho)`.
- A `tirar_foto` ganhou `inteira`, que processa o quadro cru guardado em `.originais`.
- A referência do aviso "foco caiu" já é separada por fonte.

Conferido na mesma região (`0.19,0.31,0.69,0.72`):

| | fonte tela | fonte quadro inteiro |
|---|---|---|
| `capturar` | mediana 89, pretos 0,0% | mediana 47, pretos 8,7% |
| `tirar_foto` | mediana 89, pretos 0,0% | mediana 47, pretos 8,8% |

### 2. Placa teste-chamado2: resolvido
Ela já não estava na galeria: foi movida para `/mnt/fotos/.lixeira/teste-chamado2__20261126-230500` logo depois do teste do 0002. A lixeira não aparece na galeria e é esvaziada sozinha em 2 dias. A placa do teste deste chamado (`teste-fonte`) teve o mesmo destino.

### Observações sobre o retorno
- **`medir` continua útil:** o `capturar` traz as medidas, mas também manda a imagem. Para acertar foco e exposição em várias tentativas, o `medir` sai mais barato, porque devolve só texto.
- **Descrição do `foco_assistido`:** dizia que a escala era diferente da do `medir`. Desde o ajuste de escala no 0002 ela é a mesma (com zoom 1 e sem saturação), e a descrição foi corrigida.
- **`mostrar_regiao`:** o comando chegou à box (`regiao 0.1900 0.3100 0.6900 0.7200 10`). Se o retângulo apareceu em volta do chip, só o Arthur pode confirmar olhando a TV.

`--teste` passou. Reiniciar o Claude Desktop pela bandeja para carregar a versão nova.
