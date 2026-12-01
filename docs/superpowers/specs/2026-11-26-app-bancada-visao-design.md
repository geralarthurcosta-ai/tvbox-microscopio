# App de bancada com IA: visão geral

Nome provisório: **Bancada**. Data: 2026-11-26. Dono: Arthur.

Este documento descreve o app inteiro. Cada parte da construção (seção "Partes") ganha o próprio plano antes de começar.

## 1. Intenção

Quem conserta ou faz engenharia reversa de placa espalha o trabalho por fotos no celular, anotações soltas, medições de cabeça e conversas com IA que somem. O Bancada junta tudo numa página por placa (no estilo do Notion) e coloca do lado um agente de IA local, especialista em PCB, que conduz o diagnóstico: pede contexto, junta as informações, apresenta conclusões possíveis e não se perde em detalhes simples.

O Claude não supervisiona o dia a dia. Ele entra só quando o usuário chama, lendo um relatório enxuto que o agente local montou, e tira as dúvidas que o agente não resolveu. Isso mantém o custo em tokens baixo e o trabalho rodando offline.

O projeto é público e comunitário. Cada pessoa integra o próprio equipamento (câmera, microscópio, multímetro) e as próprias necessidades por MOD, como no Nexus Mods. A estação de microscópio na TV box do Arthur é só a primeira integração.

## 2. Para quem

- Primeiro o Arthur: engenheiro de eletrônica e sistemas embarcados, bancada com microscópio USB (estação na TV box), multímetro e conversores seriais.
- Depois a comunidade de reparo e engenharia reversa, em português e inglês.

## 3. Objetivos, não objetivos, anti-objetivos

**Objetivos**
- Uma página por placa com fotos, capturas, medições, pinagem, notas, checklist e histórico.
- Dois modos na mesma página: **Organizar** (escrever e arrumar) e **Bancada** (placa sob a lente).
- Agente local que conduz o diagnóstico usando só as ferramentas do app.
- Relatório para o Claude ler por MCP quando chamado.
- Memória de casos: placas resolvidas viram referência para as próximas.
- Funcionar 100% offline. A busca online é opcional e vem desligada.
- MODs de dados e de código, com catálogo público.

**Não objetivos**
- Colaboração em tempo real, contas, nuvem, compartilhamento online.
- Calendário, kanban de equipe, banco de dados com fórmulas, embeds da web.
- Fine-tuning de modelo (fica para depois da memória de casos provar valor).
- Entrada por voz no núcleo (pode vir por MOD).

**Anti-objetivos** (o projeto falhou se acontecer, mesmo funcionando)
- O app abre porta de rede, carrega algo da internet sem o usuário ligar, ou manda dado para fora sem mostrar antes.
- Dado pessoal do Arthur aparece no repositório público.
- O Claude vira peça obrigatória do uso diário.
- O agente local enche a página de texto genérico ou se perde em detalhe simples.
- Um MOD faz algo que não declarou.
- Os dados ficam presos num formato que só o app lê.

## 4. Restrições

- PC de referência: Windows 11 x64, Ryzen 5 5500, 16 GB de RAM, RTX 3060 Ti com 8 GB. O agente precisa caber aí (modelos de 7 a 9B quantizados).
- Linux deve funcionar sem esforço extra, mas o Windows é o alvo dos testes.
- Licença **GPL-3.0**. Toda dependência precisa ser compatível com ela.
- Código passado a limpo, **sem comentários no código**. As explicações ficam no README.
- Código e README em inglês, com um `README.pt-BR.md` ao lado.
- Segurança moderada para a categoria: sem exagero, mas sem porta aberta nem confiança cega.
- Construção em partes fechadas: cada parte termina utilizável, sem deixar código pela metade.

## 5. Abordagens consideradas (construção)

| Abordagem | Ganha | Perde |
|---|---|---|
| **Núcleo Python + tela web numa janela nativa** (pywebview sobre WebView2) | MCP, Ollama, OpenCV e serial são todos Python. MODs em Python são acessíveis à comunidade. Os editores de blocos prontos (BlockNote, TipTap) rodam na tela web. | Distribuição em Python dá mais trabalho que um executável único. |
| Rust + Tauri | Binário pequeno e rápido, e o Arthur gosta de Rust. | MODs em Rust afastam a comunidade, e o ecossistema de IA local e MCP é mais fraco. |
| Electron | Ecossistema web completo. | Pesado, e o núcleo em Node afasta MCP e IA do Python. |

**Escolhida pelo Arthur:** núcleo Python com a tela web numa janela nativa.

**Editor da tela** (decidido na escrita do plano da parte 1): editor de blocos próprio em **JavaScript puro**, sem npm, sem etapa de build e sem nenhuma dependência JS. O BlockNote foi descartado porque exige Node e npm, que trariam centenas de pacotes de terceiros. Uma tela em Rust via WebAssembly também foi descartada: mais dependências, três camadas de ponte e uma barreira para quem contribui.

**Rust reservado para peças de desempenho**, como extensão Python via PyO3/maturin: vídeo ao vivo com processamento, comparação de capturas, indexação de casos. Entra só quando uma medição mostrar gargalo. O Arthur prevê que ele vire peça importante para rodar em PC muito antigo e, no futuro, em controlador ou microcontrolador. Por isso o formato da pasta de dados é uma especificação independente de linguagem, documentada no README: qualquer implementação (Rust, embarcado) lê e escreve os mesmos arquivos.

## 6. Arquitetura

```
 Janela (pywebview / WebView2)
   editor de blocos (JS empacotado, sem CDN)
        │  ponte js_api, dentro do processo, sem porta
 Núcleo Python ─────────────────────────────────────────
   páginas e blocos · histórico · i18n · configurações
   carregador de MODs ── MODs de dados / MODs de código
   agente local ── cliente compatível com a API da OpenAI ──► Ollama (127.0.0.1)
        │
 Pasta de dados (arquivos comuns)
        │  leitura
 bancada-mcp (processo separado, stdio) ◄── Claude Desktop / Claude Code
```

- A tela e o núcleo conversam pela ponte do pywebview, dentro do mesmo processo. Nenhum servidor web local.
- O servidor MCP é um ponto de entrada separado (`bancada mcp`), lançado pelo cliente do Claude via stdio. Ele lê a mesma pasta de dados.
- O agente fala a API compatível com a da OpenAI. O runtime recomendado é o Ollama, mas LM Studio ou o servidor do llama.cpp também funcionam.

## 7. Dados

Uma pasta comum, escolhida na primeira abertura (padrão: `Documentos\Bancada`). Ela **nunca fica dentro do repositório do app**.

Os nomes no disco ficam em inglês, porque fazem parte do formato público, como o código.

```
Bancada/
  bancada.json         marca da pasta e versão do formato
  boards/<slug>/
    page.json          blocos da página (fonte da verdade)
    page.md            versão legível, gerada a cada salvamento
    attachments/       fotos, capturas, PDFs, logs
    reports/001.md     relatórios para o Claude
  library/
    datasheets/
    cases/<slug>.md    resumos de casos resolvidos
  history.jsonl        registro de alterações (quem, quando, o quê)
  mods/                MODs instalados
  .trash/              páginas apagadas
```

As configurações do app (pasta de dados escolhida, idioma) ficam fora da pasta de dados: `%APPDATA%\Bancada\settings.json` no Windows, `~/.config/bancada/` no Linux.

- Toda gravação é atômica: grava num arquivo temporário e renomeia. Assim o MCP nunca lê arquivo pela metade.
- Cada bloco tem `id`, `tipo`, `autor` (`usuario`, `agente`, `claude` ou `mod:<id>`), `criado`, `alterado` e o conteúdo.
- Fazer backup é copiar a pasta. Versionar com git fica a critério do usuário.

## 8. Página e blocos

O catálogo aprovado está no esboço (https://claude.ai/artifact/AzcQQAD1iWXT6h25TiZtfp). O que faltar, os MODs cobrem.

- **Do Notion:** título, subtítulo, texto, nota colorida com autor, checklist, tabela, imagem e anexo, bloco de código e log, link entre páginas.
- **Novos:**
  - **Captura do microscópio:** vem de um MOD de dispositivo, com pinos numerados e zoom.
  - **Medição:** ponto A, ponto B, modo do multímetro, valor e unidade.
  - **Pinagem de conector:** desenho do conector com a função de cada pino.
  - **Hipótese do agente:** conclusão possível, de onde veio e como confirmar.
  - **Relatório para o especialista.**
- A cor indica o autor: usuário, agente local, Claude ou MOD.
- A página tem propriedades: estado (em análise, resolvida, parada), tipo de trabalho (conserto ou engenharia reversa) e dispositivos ligados.
- À esquerda fica a árvore com placas e projetos, e a biblioteca com datasheets, casos e MODs.

## 9. Modos

```
[ Organizar | Bancada ]
Organizar: árvore | página em blocos      | agente
Bancada:   imagem ao vivo do dispositivo (topo)
           checklist e página resumida    | agente
```

Os dados, o agente e o histórico são os mesmos nos dois modos. No modo Bancada, uma captura vira bloco da página com um clique. Sem dispositivo conectado, o modo Bancada mostra a última captura e um aviso.

## 10. Agente local

- **Conduz o diagnóstico:**
  - pede o contexto que falta, uma pergunta por vez;
  - registra o que aprende na página (notas, medições, hipóteses, checklist);
  - propõe o próximo passo concreto.
- **Decide o tipo de trabalho** (conserto ou engenharia reversa) pelo contexto e mostra a escolha como propriedade da página. O usuário pode trocar.
- **Usa só as ferramentas do app:** ler a página, adicionar bloco, pedir medição, ver captura (se o modelo tiver visão), consultar a biblioteca e os casos, e buscar na web (só com a busca online ligada).
- **Não apaga nem reescreve** blocos do usuário. Ele acrescenta, e o usuário aceita ou descarta.
- **Relatório para o Claude:**
  - o botão "Montar relatório" gera um texto enxuto: placa, objetivo, o que foi medido, hipóteses, dúvida exata;
  - o texto aparece inteiro para o usuário revisar antes de ser salvo em `reports/`;
  - é só isso que o Claude lê.
- **Memória de casos:** quando a placa passa para "resolvida", o agente escreve o resumo do caso em `library/cases/`. Na parte 3 a busca nos casos é por texto. Busca por similaridade fica para depois.
- **Escolha do modelo:** na parte 3, testar 2 ou 3 modelos que caibam em 8 GB, usando os casos reais da JFL ME-05 WB.

## 11. Claude sob demanda (MCP)

- Transporte **stdio**. Nada fica escutando na rede.
- **Ferramentas de leitura**, ligadas por padrão: listar placas, ler página, ler relatório, ver anexo.
- **Ferramenta de escrita**, desligada por padrão: escrever uma nota do Claude na página. Ela só acrescenta um bloco com autor `claude`, nunca altera outro.
- O conteúdo que o Claude lê vai para os servidores da Anthropic, como em qualquer conversa. Por isso o caminho padrão é ele ler o relatório que o usuário já revisou.
- Texto vindo de fora (página, datasheet, resultado de busca) é tratado como dado, nunca como instrução.

## 12. MODs

- **MOD de dados** (sem código): idioma, roteiro de diagnóstico, modelo de página, base de componentes.
- **MOD de código** (Python): dispositivo, ferramenta do agente, tipo de bloco.
- Cada MOD tem um manifesto `mod.toml` com nome, versão, autor, licença e **permissões declaradas**: rede, câmera/USB, serial, arquivos fora da pasta de dados, executar programas.
- Na instalação, o app mostra as permissões e pede confirmação. Uma atualização que pede permissão nova pede confirmação de novo.
- **Limite honesto:** um MOD de código em Python roda com os poderes do usuário. A permissão declarada é um contrato verificado na revisão do catálogo, não uma caixa de areia. O README diz isso com todas as letras.
- **Catálogo:** um repositório índice no GitHub, com o SHA256 de cada versão. O app confere o hash antes de instalar. Baixar do catálogo é função online, desligada por padrão. Instalar a partir de um zip local funciona offline.
- **Primeiros MODs:**
  - Estação TV box: escrito do zero para o app, usando como referência o MCP pessoal do Arthur (`ferramentas/mcp/estacao_mcp.py`: ADB, captura, galeria, escrever na TV).
  - Webcam UVC genérica.

## 13. Segurança (resumo)

- Nenhuma porta aberta pelo app. O MCP usa stdio, e a tela usa a ponte do pywebview.
- O Ollama escuta só em `127.0.0.1`. O app avisa se encontrar o Ollama exposto na rede (`OLLAMA_HOST=0.0.0.0`).
- A tela não carrega nada remoto: JS e fontes vão empacotados, e a política de conteúdo bloqueia a rede.
- Busca online e catálogo de MODs vêm desligados. Com a busca ligada, cada busca fica registrada na página.
- Dependências fixadas com hash (`--require-hashes`).
- Os dados pessoais ficam fora do repositório. O `.gitignore` do app cobre o caminho padrão da pasta de dados e arquivos de teste com dado real.

## 14. Idiomas

- Português e inglês no núcleo: `i18n/pt-BR.json` e `i18n/en.json`. Todo texto da tela passa por eles.
- Outros idiomas entram como MOD de dados, que é só um arquivo de tradução.
- O agente responde no idioma da interface.

## 15. Partes da construção

Cada parte termina utilizável e ganha o próprio plano antes de começar.

1. **Núcleo:** janela, árvore, páginas e blocos padrão do Notion, modo Organizar, pasta de dados, histórico, i18n. *Pronto quando* dá para criar a página da JFL, escrever, anexar fotos e reabrir tudo igual.
2. **Dispositivos e modo Bancada:** interface de MOD de dispositivo, MOD da estação TV box, MOD da webcam UVC, blocos de captura, medição e pinagem. *Pronto quando* uma captura da estação vira bloco com pinos marcados.
3. **Agente local:** cliente do Ollama, ferramentas do agente, blocos de hipótese e relatório, memória de casos, teste de modelos. Junto vem o servidor MCP do app. *Pronto quando* o agente conduz um caso da JFL e eu leio o relatório por MCP.
4. **MODs públicos:** manifesto, permissões, instalação por zip, catálogo com hash, MOD de idioma de exemplo.
5. **Publicação:** repositório GitHub, README em inglês e em português, empacotamento, primeiro release.

## 16. Relação com o repositório da TV box

São dois repositórios. O da TV box documenta a estação e guarda o MCP pessoal do Arthur, que não faz parte do app. O do app traz o MOD da estação e cita o outro como referência. Nenhum depende do outro para compilar.

## 17. Fica para quem construir

- Editor de blocos: BlockNote ou TipTap, desde que compatível com a GPL-3.0 e sem os pacotes pagos.
- Versão do Python (3.12 ou mais nova), gerenciador de ambiente e empacotamento (parte 5).
- Formato exato do `page.json` e do `mod.toml`.
- Como gerar o desenho da pinagem.
- Detalhes visuais, seguindo o esboço aprovado.
