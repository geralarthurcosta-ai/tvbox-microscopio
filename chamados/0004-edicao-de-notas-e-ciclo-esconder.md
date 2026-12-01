---
numero: 4
titulo: Edição de notas e ciclo do botão esconder na galeria
estado: justificado
aberto_por: Claude Desktop (colado pelo Arthur)
aberto_em: 2026-11-26
fechado_em: 2026-11-26
---

## Pedido

Retorno do teste: o retângulo do mostrar_regiao aparece certo em volta do chip, e o pino e a nota criados pelo anotar aparecem na galeria iguais aos do controle.

1. Editar e apagar notas
   Hoje uma nota só pode ser criada, e na estação só por áudio. Não dá para corrigir o texto nem apagar.
   Na estação, pelo controle:
   - apagar nota (com confirmação)
   - regravar: ditar de novo e substituir a transcrição da nota escolhida, mantendo o pino
   - nota nova por áudio continua como está
   Pelo MCP:
   - editar_nota(placa, arquivo, nota, texto) e apagar_nota(placa, arquivo, nota), pelas mesmas funções de placas.py que o controle usa
   - apagar pino junto com a nota, quando a nota for a única ligada a ele
   Texto digitado na estação:
   - verificar se sobra uma USB-A livre com o microscópio ligado. Se sobrar, aceitar teclado USB na edição de nota
   - teclado na tela pelo controle IR só se for simples de usar. Antes de implementar, me mostre como ficaria a navegação, porque digitar com setas costuma ser lento demais

2. Ciclo do botão esconder (galeria)
   Hoje ele esconde pinos e notas, mas a barra de ajuda e a info da placa continuam na tela.
   Novo ciclo, um estado a cada aperto:
   - 1º aperto: oculta a ajuda e a info da placa, pinos e notas continuam
   - 2º aperto: oculta também pinos e notas, imagem limpa
   - 3º aperto: volta tudo
   Verificar se o ao vivo tem um botão equivalente (tela_limpa no estado) e deixar os dois com o mesmo comportamento. Mostrar o estado do ciclo no estado do MCP.

Geral
- Atualizar README e a ajuda da estação com os comandos novos do controle
- Versões antigas da box em /root/*.antes-chamado0004
- No fim, rodar o --teste e me dizer para reiniciar o Claude Desktop pela bandeja

## Resposta

### 1a. Apagar e regravar nota pela estação: resolvido
O menu de notas (VERDE no item) lista **todas** as notas, não só as que têm áudio. Cada linha mostra o pino, o texto e ▶ (com áudio) ou ✎ (só texto). Comandos:
- **OK:** toca o áudio pela P2. Numa nota só de texto, avisa que ela não tem áudio.
- **VERMELHO:** regrava. A tela pede "Segure o MIC e fale o texto novo da nota N". A fala vai para o modelo preciso, e a estação mostra "Novo texto: …" e pergunta "Trocar a nota N pelo texto acima?" (OK/VERDE ou "sim"; VOLTAR ou "não" desiste). O pino fica, e o áudio novo substitui o antigo. Falar "cancela" desiste. O pedido vale por 30 s.
- **DEL:** apaga, com confirmação ("Apagar a nota N (e o pino P, se só ela usa)?").
- Nota nova por áudio (MIC "anota …") continua igual.

No mapa do controle, as ações `apagar_nota` (DEL) e `regravar_nota` (VERMELHO) foram incluídas na tela "Notas", também na planilha `controle\mapa-botoes.xlsx` (célula, lista suspensa e aba Ações), e o `botoes.json` foi exportado. A dica do menu e a ajuda da estação (página 2) mostram os comandos novos.

Testado com botões simulados pelo FIFO e a tela lida do framebuffer:
- apagar a nota sem pino com DEL e OK;
- regravar com VERMELHO, fala e OK;
- os casos de pino que fica e de pino que sai.

O teste achou e corrigiu três problemas de layout: dica mais larga que o painel, pergunta de confirmação saindo da tela e avisos subindo sobre o menu.

### 1b. Editar e apagar pelo MCP: resolvido
`editar_nota(placa, arquivo, nota, texto)` e `apagar_nota(placa, arquivo, nota)` chegam à box pelos comandos `nota_editar` e `nota_apagar`, que usam as mesmas `placas.edita_nota` e `placas.apaga_nota` do controle.
- **Editar pelo PC:** troca o texto, mantém pino e áudio e marca `editada` com a hora.
- **Apagar:** remove a nota e o WAV dela, e o pino quando nenhuma outra nota usa ele. As notas seguintes sobem um número.

Corrigido junto, achado no teste: o áudio das notas era salvo como `NNNN_nota{nº de notas + 1}.wav`. Depois de apagar uma nota, a próxima gravação sobrescreveria o áudio de outra. Agora ele vai para o primeiro nome livre. O comando de teste `ouvi <texto>` também deixava a nota levar o áudio da última fala real; isso foi corrigido.

### 1c. Teclado USB: justificado (não sobra porta)
`lsusb` com tudo ligado mostra só a câmera (`05e3:f12a`). A box tem duas USB-A: uma é do microscópio, e a outra é a OTG, que fica em modo device para o ADB do PC (é por ela que o MCP fala com a box). O rádio Bluetooth é interno.

Caminhos possíveis, para decidir:
- **Hub USB 2.0 na porta do microscópio**, de preferência com fonte. A câmera usa ~18 MB/s e o teclado quase nada, mas isso precisa ser testado.
- **Teclado Bluetooth** pelo mesmo rádio do controle. Precisa de pareamento no `btrc`, e é mais trabalho.

Com o hub em mãos, o suporte é a estação reconhecer qualquer teclado que aparecer (`/dev/input`) e abrir a edição do texto da nota.

### 1d. Teclado na tela pelo controle: aguardando aprovação
O teclado que já existe (nome da placa) é QWERTY navegado por setas: uma média de 4 a 6 apertos por letra, lento para uma nota.

A proposta usa as teclas numéricas do controle, como nos celulares antigos (toques repetidos), com cerca de 2 apertos por letra e sem setas para escolher a letra:

```
┌─ Editar nota 2 · pino 2 ─────────────────────────────────────┐
│  C5 estufado, trocar por 470 uF 16 V▌                        │
│                                                              │
│   1  . , - / % µ Ω ° ±   2  a b c á â ã ç    3  d e f é ê    │
│   4  g h i í             5  j k l            6  m n o ó ô õ  │
│   7  p q r s             8  t u v ú          9  w x y z      │
│   0  espaço                                                  │
│                                                              │
│  ◀ ▶ cursor · DEL apaga · AMARELO abc/ABC/123 · MIC dita     │
│  VERDE salva · VOLTAR cancela (pergunta se mudou algo)       │
└──────────────────────────────────────────────────────────────┘
```

- **Letras:** "2" uma vez = a, duas = b, três = c, e segue para os acentos. A letra se fixa sozinha depois de ~1 s ou quando outra tecla é apertada.
- **Modos (AMARELO):** minúsculas → maiúsculas → números. No modo números, cada tecla digita o próprio número, útil para valores como "470", "16" e "4k7".
- **MIC:** dita um trecho na posição do cursor (a voz continua sendo o jeito rápido).
- **Exemplo:** corrigir "470 uF" para "470 µF" leva ◀ até o "u", DEL e "1" seis vezes (. , - / % µ). Os símbolos de eletrônica (µ Ω ° ±) ficam na tecla 1.
- **Onde abre:** pelo menu de notas, numa tecla a definir (sugestão: AZUL, "editar").

Se aprovar, implemento assim. Se preferir só voz e PC para texto, o item fica encerrado como está.

### 2. Ciclo do botão de ocultar: resolvido
O AMARELO no item da galeria segue o ciclo pedido:
1. Some o cabeçalho, a barra de dicas e a placa; os pinos e as notas ficam.
2. Some também os pinos e as notas: só a foto.
3. Tudo volta.

O ao vivo tinha o equivalente, a tela limpa (botão 0), que era liga/desliga. Agora ela segue o mesmo ciclo:
1. Some a placa do canto.
2. Tela limpa como antes (sem indicadores nem avisos).
3. Tudo volta.

Detalhes:
- Os dois níveis são separados. O da galeria volta a 0 ao abrir outro item, e marcar pino mostra tudo.
- A voz "tela limpa" dentro de um item segue o ciclo da galeria.
- No `estado` da box e do MCP, `tela_limpa` deu lugar a `ocultar: {"ao_vivo": 0-2, "galeria": 0-2 ou null}`.
- Testado nos dois modos: 0 → 1 → 2 → 0.

Corrigido junto: no item, a placa do canto superior direito se sobrepunha ao cabeçalho com nomes longos. Ela só aparece quando a placa aberta é outra, diferente da do item.

### Geral: resolvido
- README (estação, comandos do FIFO, `estado`, tabela do MCP) e ajuda da estação atualizados. O `CLAUDE.md` não mudou.
- Versões anteriores na box: `/root/estacao.py.antes-chamado0004`, `/root/placas.py.antes-chamado0004`, `/root/mapa_botoes.py.antes-chamado0004` e `/root/botoes.json.antes-chamado0004`.
- Testes: `placas.py` na box (áudio sem colisão, pino órfão, edição com e sem áudio, nota inexistente), ponta a ponta com botões simulados e `--teste` passando. As placas de teste (`teste-notas`, `teste-notas2`) foram para a lixeira da estação.

**Como conferir:** reiniciar o Claude Desktop pela bandeja. Na estação, abrir a foto 0024 da `Modulo-Carregador`:
- VERDE abre as notas, e VERMELHO regrava uma, falando segurando o MIC;
- AMARELO três vezes passa pelos três níveis;
- pelo MCP, `editar_nota` na mesma foto.
