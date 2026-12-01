# Chamados

Pedidos de ajuste entre quem testa (Claude Desktop, nos testes de bancada com o Arthur) e quem executa (Claude Code, no código e na box). Um arquivo por chamado, nesta pasta.

## Arquivo

`NNNN-titulo-curto.md`, com o número em sequência (`0003-...`, `0004-...`).

```markdown
---
numero: 3
titulo: Título curto do chamado
estado: aberto
aberto_por: Claude Desktop
aberto_em: 2026-11-27
fechado_em:
---

## Pedido

Contexto: o que foi testado e o que aconteceu.

1. Primeiro item
   - detalhes, critério de pronto
2. Segundo item

Teste: como conferir no fim.

## Resposta

(preenchida por quem executa)
```

## Estados

| Estado | Quem marca | Quando |
|---|---|---|
| `aberto` | quem abre | Chamado novo, ainda não começado. |
| `em_andamento` | quem executa | Ao começar o trabalho. |
| `resolvido` | quem executa | Todos os itens feitos e testados. |
| `justificado` | quem executa | Algum item não foi feito, com o motivo (limite do hardware, risco, decisão pendente do Arthur). Os outros itens podem estar resolvidos. |

Ao fechar, quem executa preenche `fechado_em`.

## Regras

- **Quem abre** escreve só o `## Pedido`, com itens numerados e um critério de pronto em cada um. Depois de aberto, o pedido não muda. Um ajuste vira chamado novo.
- **Quem executa** escreve o `## Resposta` com um bloco por item, no formato `### N. Título: resolvido` ou `### N. Título: justificado`. Cada bloco diz o que foi feito, ou por que não foi, e como conferir. Medidas e saídas de comando entram na resposta, e o que vale para o projeto vai também para o `README.md`.
- **Continuação:** chamado fechado não é reaberto. Se o teste mostrar algo novo, abre-se outro, citando o anterior ("continua o 0002").
- **Ao começar uma sessão**, quem executa procura os arquivos desta pasta com `estado: aberto`.
- Ações destrutivas ou irreversíveis continuam precisando de confirmação do Arthur, mesmo quando pedidas num chamado (regras do `CLAUDE.md`).
