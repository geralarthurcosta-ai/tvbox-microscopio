# SDD ledger — plan: docs/superpowers/plans/2026-11-27-aumento-resolucao.md
Spec: docs/superpowers/specs/2026-11-27-aumento-resolucao-design.md
Ruling: sem git e sem os scripts sdd-workspace/task-start/task-done — o projeto não é repositório git (Arthur não pediu git) — registro por md5 e cópias .antes-* na box; custo se errado: sem diff para a revisão final, ela lê os arquivos inteiros.
Pre-flight: T2 consome fila.remove_da_foto/remove_da_placa/renomeia_placa (T1) — batem. T3 consome rajadas.grava/espaco_ok/N_QUADROS/MINIMO_QUADROS (T2) — batem. T4 consome fila.* e rajadas.tem/apaga — batem. T5 consome formato da rajada (T2: nv12.gz + json com tela.recorte/brilho) e comandos ordem_* + /data/oficina-resultado.{png,json} (T4) — batem. T6 consome Atendente/Box/trava (T5) — batem.
Task 1: Ruling: +1 teste (test_versao_muda) além dos 7 do plano — versao() é interface usada na T4 e não tinha teste — custo nenhum.
Task 1: complete (fila.py md5 663ec000b94aaf42f7a73bcaa9c29458, tests: pytest tests/test_fila.py → 8 passed)
Task 2: Ruling: os testes de gancho falharam na coleta (import de rajadas), não no comportamento do gancho — ganchos e módulo nasceram no mesmo passo, como o plano manda — custo: um gancho poderia passar sem ter sido visto falhar; os 4 testes de gancho checam efeitos que só o gancho produz (ordem some/renomeia), então não passariam sem ele. +1 teste test_apaga_placa_leva_ordens (gancho de apaga sem teste no plano). espaco_ok usa shutil.disk_usage (statvfs não existe no Windows dos testes).
Task 2: complete (rajadas.py md5 239b642c9c790cb2f692941062c748a4, placas.py md5 f8445ef1fb779dab1154338d54c66e20, tests: pytest → 15 passed)
Task 3: Ruling: a coleta começa no início de foto(), antes do ffmpeg (a foto leva 1-2 s na box; o tremor do botão acontece no aperto) — o plano dizia "depois", a spec diz "logo depois do disparo" — custo se errado: nenhum, a rajada só é gravada se a foto for gravada (evento foto_pronta).
Task 3: Ruling: achado na verificação — a thread descartava a rajada em silêncio porque a coleta (0,8 s) acabava antes da foto existir; corrigido com evento foto_pronta e log quando descarta.
Task 3: Ruling: "duas fotos a 0,2 s" não é reproduzível: foto() segura a trava por ~1-2 s, então a segunda foto sempre começa depois da coleta da primeira acabar. A lógica de encerrar a coleta anterior fica, sem verificação ao vivo — custo: se um dia a foto ficar mais rápida, esse caminho roda sem ter sido visto.
Task 3: Ruling: achado — edições por script Python no Windows gravaram CRLF (estacao.py, placas.py, rajadas.py, chamado 0007, plano). Tudo convertido para LF; daqui em diante, escrever com newline="\n" — custo: nenhum (Python na box aceita os dois).
Task 3: complete (box: estacao.py 5da69aaa, placas.py aec6cfd6, rajadas.py b7fbb120, fila.py 663ec000; rajada real: 24 quadros, 8,3 MB zlib, fps 29,8, toque 0,06 px leve demais; tests: pytest → 15 passed, pyflakes limpo)
Task 4: Ruling: "apagar rajada" confirma reabrindo o MENU já na opção (OK de novo em 4 s), porque o MENU fecha ao executar — custo: nenhum.
Task 4: Ruling: apagar a rajada com ordem na_fila remove a ordem (senão a Oficina tentaria puxar uma rajada que não existe); com ordem processando, a opção não aparece.
Task 4: Ruling: refazer o aumento de uma foto troca o _ia.png e a nota antiga (placas.remove_midia do _ia antes de gravar).
Task 4: Ruling: o selo e o ponto colorido não foram vistos na TV (sem captura da camada de avisos); sem exceção no log e com os estados certos nos arquivos — Arthur confere na bancada.
Task 4: complete (box: estacao.py 06564cdd, mapa_botoes.py 21e3c551, botoes.json c37fb9f2; verificado na box: menu cria ordem, ordem_pega, ordem_pronta cria _ia.png com nota, PNG 5000 px -> erro "resultado inválido", órfã volta em ≤30 s, apagar foto leva rajada e ordens, id inexistente/injeção só loga, apagar rajada com OK 2x; MCP --teste → ok; pyflakes limpo)
Task 5: Ruling: a caixa do filtro encolhe 16 px nas bordas do quadro (MARGEM), porque o registro descarta como "fora" todo quadro deslocado quando a região é o quadro inteiro (zoom 1x) — custo: o resultado em zoom 1x perde 16 px de cada lado (896x1216 em vez de 960x1280).
Task 5: Ruling: RajadaAusente (subclasse de BoxErro) vira ordem_erro "a rajada não está mais na box"; os outros BoxErro deixam a ordem para a órfã. Pillow entrou só no grupo dev (fixtures dos testes).
Task 5: Ruling: teste test_le_rajada corrigido — NV12 da câmera é faixa limitada; Y=200 vira 214 em RGB (o mesmo que o ffmpeg da box faz).
Task 5: Ruling: otimização trazida da T7 para cá — a reconstrução levava 63,7 s de 66 s (bincount refeito 8x por quadro por iteração); agora índices e pesos são calculados uma vez (superres._carimbos/_soma): 8,1 s, mesmo resultado (test_superres_rapido compara com a versão antiga; MCP --teste +3,5 dB igual). Ciclo real 66 s -> 9 s. Custo: ~400 MB de RAM no PC durante a reconstrução em zoom 1x.
Task 5: Ruling: cabo puxado no meio não foi simulado de verdade (adb kill-server se religa sozinho); coberto por test_adb_cai_no_meio; fica para o Arthur na bancada.
Task 5: complete (superres.py md5 7efae2e65fa1f2b5eca130341ae89bfb; ciclo real --uma: pronto, _ia.png 2,1 MB na galeria; --atender: pronto em 9 s; segunda instância recusada; tests: pytest → 31 passed; MCP --teste ok; pyflakes limpo)
Task 6: Ruling: o ponto de entrada da janela é oficina/janela_app.py, e não janela.py, porque o nome colidiria com o pacote janela/ — o atalho aponta para pythonw.exe janela_app.py.
Task 6: Ruling: a Api lê a fila do snapshot do Atendente (Atendente.ultima_fila) em vez de consultar o ADB de novo; a box (conectada) entra em cache de 3 s.
Task 6: PARCIAL — feitos: pywebview 6.2.1 no pyproject/uv.lock, janela/api.py, janela/ui/{index.html,app.css,app.js}, janela_app.py, tests test_api.py (5) e test_janela.py (1); pytest → 37 passed; pyflakes limpo. FALTAM: icone.ico, criar-atalho.ps1, passo 5 da tarefa (abrir pelo ícone, netstat sem LISTENING, segunda instância).

## Retomar aqui (sessão encerrada em 2026-11-27 por contexto cheio)

Estado da box (já rodando):
- /root: estacao.py 06564cdd, placas.py aec6cfd6, rajadas.py b7fbb120, fila.py 663ec000, mapa_botoes.py 21e3c551; /etc/estacao/botoes.json c37fb9f2.
- Cópias anteriores: /root/estacao.py.antes-aumento-resolucao (= aef66824, versão do chamado 0006), placas.py, mapa_botoes.py e /etc/estacao/botoes.json com o mesmo sufixo.
- Placa de teste Teste-Oficina (fotos 0001 a 0006, itens _ia) e ordens de teste em /mnt/fotos/.fila. A placa ativa ficou Teste-Oficina; antes era Modulo-Carregador. Na tarefa 7: perguntar ao Arthur e voltar para Modulo-Carregador, e apagar a placa de teste só com o OK dele.
- Planilha controle/mapa-botoes.xlsx ganhou 2 linhas na aba "Opções do MENU" (cópia anterior: scratchpad, mapa-botoes.antes-aumento.xlsx).

Revisar antes de continuar:
1. Ler este registro inteiro (decisões das tarefas 1 a 6).
2. Rodar, em ferramentas/oficina, .venv\Scripts\python -m pytest -q. Esperado: 37 passed.
3. Conferir na box os md5 acima.
4. Python no Windows grava CRLF: gravar arquivos com newline="\n" e nunca juntar "python - <<EOF" com "</dev/null", porque isso abre o Python interativo, que fica em laço e enche o disco de log.

Próximos passos:
- Tarefa 6: gerar icone.ico (Pillow do grupo dev, uma vez só), criar criar-atalho.ps1 (WScript.Shell; destino .venv\Scripts\pythonw.exe janela_app.py; diretório oficina; ícone icone.ico) e fazer o passo 5 do plano.
- Tarefa 7, conforme o plano:
  - limpar os arquivos de teste do cartão em /data (teste_cartao.*, um_bloco.*), além de /data/oficina-resultado.* e /data/{fila,rajadas,placas,estacao,mapa_botoes}.py, botoes.json;
  - medir com o Arthur uma foto real do HULYN pelo botão do microscópio;
  - escrever a seção do README;
  - estado do slot microSD no hardware: lê, mas o cartão de testes travou na primeira gravação de 4 KB;
  - SHA256 dos arquivos e das rodas do uv.lock.
- Para o Arthur conferir na bancada: o selo e o ponto colorido na TV (não deu para ver daqui), o cabo puxado com a Oficina atendendo e a foto pelo botão do microscópio (toque "bom").
- Por fim, a revisão final (executing-plans): revisão do próprio autor, já que o projeto não tem git.

Números medidos até aqui:
- rajada: 24 quadros, 8,3 MB (zlib 1), o que dá cerca de 1300 rajadas nos 10,9 GB;
- foto continua com ~1 s;
- ciclo da Oficina em zoom 1x: 9 s (eram 66 s antes da otimização do superres; a reconstrução foi de 63,7 s para 8,1 s).

## Sessão 2 (2026-11-27, retomada)
Retomada: pytest 37 passed; md5 da box = locais (estacao 06564cdd, placas aec6cfd6, rajadas b7fbb120, fila 663ec000, mapa_botoes 21e3c551, botoes.json c37fb9f2).
Task 6: Ruling: ícone próprio icone.ico (lupa sobre grade, cores da tela; gerado uma vez com Pillow, script fora do projeto) em vez do imageres.dll do plano — decidido na sessão 1, mantido — custo: um arquivo a mais.
Task 6: Ruling: achado na verificação — o "antes" da janela era o quadro cru (sem o brilho da tela) e o "depois" levava o brilho; na janela o aumento parecia lavar a imagem (mediana 81 x 121). O depois bate com a foto da galeria (123), então só o antes mudou: filtro.como_na_tela() usado pelos dois. test_atendente::test_antes_com_o_brilho_da_tela RED→GREEN.
Task 6: minor (deferred): a lista "Fila" mostra a ordem já em processamento até o próximo snapshot da fila (~10 s); o título da janela usa o ícone padrão do Python (o atalho usa icone.ico); um deslocamento de ~45 px da rolagem apareceu uma vez e não se repetiu.
Task 6: complete (passo 5: atalho criado; aberta pelo ícone com ordem na fila → fila, camadas e pronta com antes/depois, 10,5 s e 8,9 s; netstat sem nenhuma porta do pid; segunda abertura sem janela nova; md5: *icone.ico 2c1b6182, *criar-atalho.ps1 b85749bc, *janela_app.py 5edc7753, api.py bdc7d87b, index.html c1e773ef, app.css 803dfc43, app.js fcf62587, filtro.py d07b8440, atendente.py d02f83d4, tests: pytest → 38 passed; pyflakes limpo)
Task 7: Ruling: filtro.CAMADAS removido — o plano o listava como interface, mas ninguém o consome e a ordem estava errada (a real, de superres e da tela, é registro, reconstrucao, media, polimento) — custo: nenhum.
Task 7: passo 1 — código revisado (Oficina sem comentários nem código morto; coleta no loop_video = teste + append + monotonic por quadro; selos com cache da fila: 30 fotos mediana 1,7 ms, pior 6,0 ms, releitura da fila 17 ms só quando a pasta muda). /data limpo (teste_cartao.*, um_bloco.*, oficina-resultado.*, cópias de passagem); cartao-backup.tar mantido (fora da lista do plano).
Task 7: passo 2 — medidas: rajada média 8,30 MB (4 rajadas); 10,8 GB livres → ~1300 rajadas; foto 1150-1220 ms (3 fotos); Oficina zoom 1x 8,0 s (filtro 7,1: registro 0,46, reconstrução 6,48, cor 0,10, polimento 0,03; ADB ~0,9) → 896x1216; zoom 2x 2,9 s (filtro 2,0: 0,18/1,77/0,03/0,00) → 480x640. Fotos de teste 0007 a 0011 na Teste-Oficina. FALTA: HULYN real com o botão do microscópio e o toque (Arthur).
Task 7: passo 3 — README: seção "Aumento de resolução (galeria + Oficina)" com SHA256 de 23 arquivos e das 17 rodas (PyPI); linha ordem_* na Fase 5; slot microSD na tabela de hardware; .venv da Oficina em Ferramentas; item 0 dos próximos passos virou a lista da bancada.
Task 7: passo 4 — pytest 38 passed; MCP --teste ok; pyflakes limpo (Oficina, scripts da box, superres, estacao_mcp); md5 box = PC (estacao, placas, rajadas, fila, mapa_botoes, botoes.json). FALTA a rodada completa na bancada (Arthur).
Task 7: passo 5 — spec com estado "implementado"; memória atualizada.
Final review: self-review (o Arthur não pediu subagente; a sessão 1 já tinha definido revisão do próprio autor) — os 5 pontos do "Foco da revisão" conferidos contra testes e verificações; nenhum achado novo além dos da tarefa 6.
