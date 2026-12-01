# Aumento de resolução com IA, pela galeria: plano de construção

> **Para quem executa:** SUB-SKILL OBRIGATÓRIA: superpowers:subagent-driven-development ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`) para acompanhar.

**Objetivo:** cada foto da estação guarda a rajada dela. O MENU da galeria cria uma ordem de serviço, e um app no PC, a Oficina, devolve a foto melhorada para a galeria.

**Arquitetura:** na box ficam dois módulos só com a biblioteca padrão (`fila.py` e `rajadas.py`), mais ganchos no `estacao.py` e no `placas.py`. No PC fica um projeto uv em `ferramentas/oficina`, com o núcleo separado da janela. O núcleo fala com a box pelo ADB, como o servidor MCP: lê arquivos e escreve linhas no FIFO. O filtro reaproveita `ferramentas/mcp/superres.py`.

**Pilha:**
- Box: Python 3.14 do Alpine, Pillow e ffmpeg já instalados.
- PC: Python ≥ 3.12, uv, numpy, opencv-python-headless, pywebview (só na tarefa 6) e pytest.

**Spec:** `docs/superpowers/specs/2026-11-27-aumento-resolucao-design.md`

## Restrições globais

- A box fica sem rede. Tudo passa pelo `ferramentas\platform-tools\adb.exe`, com `MSYS_NO_PATHCONV=1` no Git Bash.
- Antes de trocar qualquer arquivo na box, guardar a cópia anterior em `/root/<arquivo>.antes-aumento-resolucao` e conferir com `md5sum` que o arquivo local é igual ao da box.
- Atualizar a estação: `adb push scripts/<arquivo> /data/<arquivo>`, depois `raiz 'cp /data/<arquivo> /root/<arquivo> && pkill -f "python3 /root/estacao.py"'`. O `microscopio.sh` reinicia em 2 s.
- Downloads só do PyPI oficial, pelo `uv.lock`, que guarda os hashes. Os SHA256 das rodas vão para o README na tarefa 7.
- **A Oficina abre só pelo Python do `.venv`, nunca por `uv run`,** para nada ser baixado ao iniciar. Ela não abre porta nem servidor HTTP.
- Código da Oficina: sem comentários, com as explicações no README (padrão do Bancada). Código da box: segue o estilo existente, com docstrings curtas.
- O botão de foto continua instantâneo. A rajada é guardada numa thread.
- A rajada fica em `<placa>/.rajadas/<base>.nv12.gz` e `<base>.json`. As ordens ficam em `/mnt/fotos/.fila/<id>.json`, em JSON de uma linha só. O resultado é o item `<base>_ia.png`.
- Valores fixos:
  - 24 quadros, passo 1;
  - mínimo de 8 quadros para gravar a rajada;
  - 1 GB livre mínimo;
  - ordem órfã depois de 600 s;
  - menos de 4 quadros usados é erro;
  - fator 2;
  - PNG de no máximo 4096 px;
  - fila consultada a cada 3 s.
- O projeto não tem git. Onde o fluxo pede um commit, o passo é registrar: `md5sum` local e na box, e a cópia `.antes-*` guardada.
- O `--teste` do servidor MCP (`.venv-mcp\Scripts\python mcp\estacao_mcp.py --teste`, dentro de `ferramentas`) tem que continuar passando.

## Foco da revisão

1. **Relógio da box pulando.** Sem bateria, o comando `hora` pode adiantar o relógio em anos. Esperado: as ordens em `processando` voltam para `na_fila`, mas um `ordem_pronta` que chegue depois continua aceito. Teste em `test_fila.py::test_pronta_aceita_ordem_reaberta` (tarefa 1).
2. **Foto apagada ou placa renomeada com a ordem na fila.** Esperado:
   - foto apagada: a ordem some;
   - placa renomeada: a ordem acompanha o nome novo;
   - um `ordem_pronta` de foto que não existe mais só registra no log.

   Testes em `test_placas_ganchos.py` (tarefa 2) e na verificação da tarefa 4.
3. **Duas fotos seguidas.** A segunda foto encerra a coleta da primeira, que grava com os quadros que já tinha, se forem pelo menos 8, e começa a sua própria. Verificação na box (tarefa 3).
4. **Oficina fechada ou cabo puxado no meio.** A ordem fica em `processando`, e a box devolve para `na_fila` em 600 s. A Oficina não pode travar nem sair com erro. Teste em `test_atendente.py::test_adb_cai_no_meio` (tarefa 5).
5. **PNG de resultado inválido ou grande demais.** A box recusa, registra no log, marca a ordem com `erro` e não cria o item. Verificação na tarefa 4, com um PNG de 5000 px.

---

### Tarefa 1: fila de ordens na box (`fila.py`)

**Arquivos:**
- Criar: `ferramentas/scripts/fila.py`
- Criar: `ferramentas/oficina/pyproject.toml` (já com a configuração do pytest; usado pelos testes das tarefas 1 a 6)
- Teste: `ferramentas/oficina/tests/test_fila.py`

**Interfaces:**
- Produz, em `fila.py` (só biblioteca padrão; `raiz` sempre tem como padrão `RAIZ = "/mnt/fotos/.fila"`):
  - `ESTADOS = ("na_fila", "processando", "pronto", "erro")`
  - `ID_RE = re.compile(r"\d{13}")`
  - `cria(placa: str, foto: str, fator: int = 2, raiz=RAIZ) -> dict`: o `id` são os milissegundos de `time.time()`. Levanta `ValueError` se a foto já tem ordem viva (`na_fila` ou `processando`).
  - `le(id: str, raiz=RAIZ) -> dict | None`
  - `lista(raiz=RAIZ) -> list[dict]`: ordenada por `criada`.
  - `da_foto(placa: str, foto: str, raiz=RAIZ) -> dict | None`: devolve a mais recente.
  - `muda(id: str, estado: str, raiz=RAIZ, **extra) -> dict`. Transições aceitas:
    - `na_fila → processando`;
    - `processando → pronto | erro | na_fila`;
    - `na_fila → pronto | erro` (o caso do relógio, no item 1 do foco).

    Qualquer outra levanta `ValueError`. A função grava `atualizada` e mescla `extra` (por exemplo `motivo`, `segundos`).
  - `reabre_orfas(agora: float, limite_s: float = 600, raiz=RAIZ) -> list[str]`
  - `remove_da_foto(placa: str, foto: str, raiz=RAIZ) -> int`
  - `remove_da_placa(placa: str, raiz=RAIZ) -> int`
  - `renomeia_placa(antigo: str, novo: str, raiz=RAIZ) -> int`
  - `versao(raiz=RAIZ) -> int`: o `st_mtime_ns` da pasta, ou 0. A tela usa como chave de cache.
- Campos da ordem: `id`, `placa`, `foto` (nome do arquivo), `fator`, `criada`, `atualizada`, `estado`, `motivo` (opcional), `segundos` (opcional).
- Cada gravação é atômica (`.tmp` + `os.replace`), com modo 0644 e uma linha só (`json.dumps(..., separators=(",", ":"))`).

- [ ] **Passo 1: criar o `pyproject.toml` e escrever os testes**

`pyproject.toml`:
- `name = "oficina"` e `requires-python = ">=3.12"`;
- dependências: `numpy`, `opencv-python-headless` (o `pywebview` entra na tarefa 6);
- `[dependency-groups] dev = ["pytest>=8"]`;
- `[tool.pytest.ini_options] pythonpath = [".", "../scripts", "../mcp"]`.

Testes, todos com `raiz=tmp_path`:
- `test_cria_e_le`: `cria("P", "0001_x.png")["estado"] == "na_fila"` e `le(id)` devolve a mesma ordem.
- `test_uma_ordem_viva_por_foto`: o segundo `cria` da mesma foto levanta `ValueError`. Depois de `muda(id, "processando")` e `muda(id, "pronto")`, um novo `cria` funciona.
- `test_transicao_invalida`: `muda(id, "pronto")` e depois `muda(id, "processando")` levanta `ValueError`.
- `test_reabre_orfas`: com `atualizada` 601 s antes de `agora`, a ordem volta para `na_fila`. Com 599 s, continua em `processando`.
- `test_pronta_aceita_ordem_reaberta`: depois de `processando` e `reabre_orfas`, `muda(id, "pronto")` é aceito.
- `test_renomeia_e_remove`: `renomeia_placa("P", "Q") == 1` e `da_foto("Q", ...)` acha a ordem. `remove_da_foto` devolve 1, `remove_da_placa` remove as que sobraram, e `lista() == []`.
- `test_arquivo_de_uma_linha`: o conteúdo do `.json` não tem `\n` antes do fim.

- [ ] **Passo 2: rodar e ver falhar**

Rodar, em `ferramentas/oficina`: `uv sync`, depois `.venv\Scripts\python -m pytest tests/test_fila.py -v`.
Esperado: FAIL com `ModuleNotFoundError: fila`.

- [ ] **Passo 3: implementar `fila.py` com as interfaces acima**

- [ ] **Passo 4: rodar e ver passar**

Mesmo comando do passo 2. Esperado: 7 passed.

- [ ] **Passo 5: registrar.** Anotar o `md5sum` de `fila.py`. Ele só vai para a box na tarefa 3.

### Tarefa 2: rajada guardada com a foto (`rajadas.py`) e ganchos no `placas.py`

**Arquivos:**
- Criar: `ferramentas/scripts/rajadas.py`
- Modificar: `ferramentas/scripts/placas.py` (`remove_midia` na linha 285, `renomeia` na 126, `apaga` na 141, e o docstring do topo, com `.rajadas/`)
- Teste: `ferramentas/oficina/tests/test_rajadas.py`, `ferramentas/oficina/tests/test_placas_ganchos.py`

**Interfaces:**
- Consome: `fila.remove_da_foto`, `fila.remove_da_placa` e `fila.renomeia_placa` (tarefa 1).
- Produz, em `rajadas.py`:
  - `PASTA = ".rajadas"`, `N_QUADROS = 24`, `MINIMO_QUADROS = 8`, `MINIMO_LIVRE = 1 << 30`
  - `caminhos(midia: str) -> tuple[str, str]`: devolve `(<placa>/.rajadas/<base>.nv12.gz, <placa>/.rajadas/<base>.json)`, com `<base>` sendo o nome do arquivo sem `.png`.
  - `tem(midia: str) -> bool`
  - `grava(midia: str, quadros: list[bytes], info: dict) -> int`: `zlib.compress(b"".join(quadros), 1)`, gravado com `.tmp` + `os.replace`. O `.json` vai por último. Devolve os bytes gravados.
  - `apaga(midia: str) -> bool`
  - `espaco_ok(pasta: str = "/mnt/fotos", minimo: int = MINIMO_LIVRE) -> bool`: usa `os.statvfs`.
- Campos do `.json`, que a tarefa 5 lê:
  - `n`, `w`, `h`, `formato: "nv12"`, `t` (lista de segundos), `foto`;
  - `toque: {max_px, veredito}`;
  - `tela: {recorte: [x0, y0, cw, ch], brilho, rotacao}`.
- Em `placas.py`:
  - `remove_midia(midia)` também chama `rajadas.apaga(midia)` e `fila.remove_da_foto(<placa>, <arquivo>)`;
  - `renomeia` chama `fila.renomeia_placa`;
  - `apaga(nome)` chama `fila.remove_da_placa`.

  A raiz da fila sai de `FOTOS`: `os.path.join(FOTOS, ".fila")`. Assim o teste troca `placas.FOTOS` e `placas.LIXEIRA` por `tmp_path`.

- [ ] **Passo 1: escrever os testes**

- `test_grava_le_de_volta`: grava 24 quadros de 460 800 bytes com padrões diferentes. `zlib.decompress` do `.gz` é igual a `b"".join(quadros)`, o `.json` traz `n == 24`, e `tem(midia)` é True.
- `test_apaga`: depois de `apaga`, `tem` é False e os dois arquivos sumiram.
- `test_espaco_ok`: `espaco_ok(str(tmp_path), minimo=1)` é True, e com `minimo=1 << 60` é False.
- `test_placas_ganchos.py::test_remove_midia_leva_rajada_e_ordem`: dentro de `<tmp>/P/` cria a foto, a rajada e uma ordem. `placas.remove_midia` apaga as três.
- `test_placas_ganchos.py::test_renomeia_leva_ordem`: depois de `placas.renomeia("P", "Q")`, a rajada está em `Q/.rajadas/` e `fila.da_foto("Q", foto)` acha a ordem.
- `test_placas_ganchos.py::test_rajadas_fora_da_galeria`: `placas.midias("P")` não lista nada de `.rajadas/`.

- [ ] **Passo 2: rodar e ver falhar.** Rodar `.venv\Scripts\python -m pytest tests/test_rajadas.py tests/test_placas_ganchos.py -v`. Esperado: FAIL na importação.

- [ ] **Passo 3: implementar `rajadas.py` e os ganchos do `placas.py`**

- [ ] **Passo 4: rodar todos os testes.** Rodar `.venv\Scripts\python -m pytest -v`. Esperado: tudo passa (7 + 6).

- [ ] **Passo 5: registrar.** Anotar o `md5sum` de `rajadas.py` e de `placas.py`. Os dois vão para a box na tarefa 3.

### Tarefa 3: a foto junta a rajada (`estacao.py`)

**Arquivos:**
- Modificar: `ferramentas/scripts/estacao.py`:
  - `loop_video`, perto da linha 714: o bloco da coleta, junto ao da rajada;
  - `foto()`, na linha 2303;
  - os imports, com `fila` e `rajadas`.

**Interfaces:**
- Consome: `rajadas.grava`, `rajadas.espaco_ok`, `rajadas.N_QUADROS` e `rajadas.MINIMO_QUADROS` (tarefa 2). Usa também `self._perfis_rajada`, `self._desloc_perfil` e `self._veredito_toque`, que já existem.
- Produz:
  - `self._coleta: dict | None`, com as chaves `quadros`, `t`, `fim` (`threading.Event`), `n`;
  - `Estacao._rajada_da_foto(self, destino: str, coleta: dict, tela: dict) -> None`, que roda numa thread;
  - `Estacao._tela_agora(self) -> dict`, que devolve `{"recorte": list(self._recorte()), "brilho": ..., "rotacao": ...}`.

Comportamento, conforme a spec, seção 1:
- **Quando a foto não ganha rajada.** Isso acontece com `self._rajada` diferente de None (a rajada do MCP) ou com `rajadas.espaco_ok()` falso. Sem espaço, a TV avisa uma vez por execução: "Pouco espaço: foto sem rajada", em `COR_ALERTA`.
- **Foto durante uma coleta.** Ela faz `fim.set()` na coleta anterior, que segue para gravar na própria thread, e cria uma coleta nova.
- **A thread da rajada:**
  - espera `fim` por até 3 s;
  - com menos de `MINIMO_QUADROS` quadros, só registra no log;
  - mede o toque com os perfis na caixa central, de 50% do recorte da tela (o máximo de `_desloc_perfil` × 2 entre o primeiro quadro e cada um dos outros, até 12 amostras espaçadas);
  - grava, com `info` contendo `foto`, `t`, `toque` e `tela`;
  - por fim, `self.aviso(f"Rajada: toque {texto} ({max:.1f} px)", cor, 2)`.

- [ ] **Passo 1: guardar a versão anterior na box**

Rodar `raiz 'cp /root/estacao.py /root/estacao.py.antes-aumento-resolucao; cp /root/placas.py /root/placas.py.antes-aumento-resolucao; md5sum /root/estacao.py'`. Esperado: o md5 bate com o `ferramentas/scripts/estacao.py` local, `aef6682476278b687f121bc2cef93a34`. Se não bater, parar e avisar.

- [ ] **Passo 2: implementar a coleta, `_tela_agora` e `_rajada_da_foto`**

- [ ] **Passo 3: conferência estática.** Rodar `.venv-nlu\Scripts\python -m pyflakes scripts/estacao.py scripts/fila.py scripts/rajadas.py scripts/placas.py`, dentro de `ferramentas`. Esperado: nenhuma saída.

- [ ] **Passo 4: enviar para a box**

Enviar `fila.py`, `rajadas.py`, `placas.py` e `estacao.py` para `/root/`, pelo caminho das restrições globais.

- [ ] **Passo 5: verificar na box**

Com uma placa de teste ativa (`placa Teste-Oficina` pelo FIFO):
1. Mandar `foto` pelo FIFO.
2. Rodar `raiz 'ls -l /mnt/fotos/Teste-Oficina/.rajadas/; cat /mnt/fotos/Teste-Oficina/.rajadas/*.json'`.
3. Rodar `raiz 'tail -5 /var/log/microscopio.log'`.

Esperado:
- um `.nv12.gz` e um `.json` com `"n":24` (ou ≥ 8), `tela.recorte` e `toque`;
- no log, o tempo da foto igual ao de antes (a linha `foto ...` sai logo depois do comando);
- o fps do `/run/estacao.estado` ≥ 29.

Depois mandar `foto` duas vezes seguidas, a 0,2 s uma da outra. Esperado: duas rajadas, a primeira com menos quadros.

Anotar o tamanho do `.nv12.gz`, que vai para o README na tarefa 7.

- [ ] **Passo 6: registrar.** Conferir o `md5sum` local e na box dos quatro arquivos.

### Tarefa 4: MENU, selo na TV e comandos da Oficina (`estacao.py`, `mapa_botoes.py`, planilha)

**Arquivos:**
- Modificar: `ferramentas/scripts/mapa_botoes.py`:
  - `ACOES`, perto da linha 107;
  - `OPCOES["galeria_item"]`, na linha 203.
- Modificar: `controle/mapa-botoes.xlsx`, na aba de opções lida por `planilha_controle.py:225-230`. Acrescentar só as linhas novas, com openpyxl, sem regenerar a planilha. Depois rodar `python scripts/planilha_controle.py exporta`, que atualiza `estacao/rootfs/etc/estacao/botoes.json`.
- Modificar: `ferramentas/scripts/estacao.py`:
  - `_opcao_vale` (linha 918);
  - `_faz_galeria` (linha 1049);
  - `executa` (linha 1188);
  - `_desenha_nivel_item` (linha 2225);
  - `_desenha_nivel_itens` (linha 2194);
  - `loop_periodico` (linha 2755);
  - o docstring do topo, com os comandos novos.

**Interfaces:**
- Consome: `fila.*` (tarefa 1), `rajadas.tem` e `rajadas.apaga` (tarefa 2), e `placas.adiciona_nota(midia, texto)`.
- Produz:
  - **ações novas**:
    - `("galeria_item", "aumentar_resolucao")`, com rótulo `"aumentar"` e descrição `"foto: aumento de resolução com IA (o PC processa)"`;
    - `("galeria_item", "apagar_rajada")`, com rótulo `"apagar rajada"` e descrição `"foto: apaga os quadros guardados (OK 2x)"`.

    Nenhuma das duas tem frase de voz. Em `OPCOES["galeria_item"]`, entram depois de `"girar_foto"` e antes de `"apagar"`.
  - **comandos do FIFO**, que a tarefa 5 usa:
    - `ordem_pega <id>`;
    - `ordem_pronta <id>`, que lê `/data/oficina-resultado.png` e `/data/oficina-resultado.json` (`{fator, n, usados, cobertura, segundos}`);
    - `ordem_erro <id> <motivo>`.

    O `<id>` passa por `fila.ID_RE.fullmatch`.
  - `Estacao._fila_cache(self) -> dict[tuple[str, str], dict]`: devolve `(placa, foto) → ordem` e só relê quando `fila.versao()` muda.

Comportamento, conforme a spec, seções 2 e 3:
- **`_opcao_vale`:**
  - `aumentar_resolucao` só vale para `.png` com `rajadas.tem`, sem ordem viva e sem o sufixo `_ia`;
  - `apagar_rajada` só vale para `.png` com `rajadas.tem`.
- **`aumentar_resolucao`:** chama `fila.cria` e mostra o aviso "Na fila: o PC processa quando a Oficina estiver aberta".
- **`apagar_rajada`:** primeiro aperto pede confirmação, segundo confirma, no mesmo padrão de `galeria_apaga` (`g["confirma"]`, `CONFIRMA_S`). Aviso no fim: "Rajada apagada".
- **Selo no cabeçalho do item:** `· na fila`, `· processando`, `· melhorada` ou `· erro: <motivo[:40]>`. Na grade, um ponto pequeno no canto da miniatura, com uma cor por estado.
- **`ordem_pronta`:**
  - valida o PNG (formato PNG, `max(size) <= 4096`, `im.load()`). Se for inválido, registra no log e faz `fila.muda(id, "erro", motivo="resultado inválido")`;
  - grava `<base>_ia.png` (`.tmp` + `os.replace`) e apaga a miniatura antiga;
  - chama `placas.adiciona_nota(novo, f"Aumento de resolução {fator}x · {usados}/{n} quadros · cobertura {cobertura:.0%} · {segundos:.0f} s")`;
  - faz `fila.muda(id, "pronto", segundos=...)`;
  - avisa `f"Foto {base[:4]} melhorada · {segundos:.0f} s"`;
  - se a galeria estiver aberta nessa placa, recarrega `g["lista"]` e mantém o item atual.

  Com a ordem ou a foto inexistentes, só registra no log.
- **`loop_periodico`:** a cada 30 s, chama `fila.reabre_orfas(time.time())`. Se reabrir alguma, chama `desenha()`.

- [ ] **Passo 1: ações e opções**

Acrescentar as ações em `mapa_botoes.py`. Depois as linhas na planilha, e por fim rodar `exporta`.
Conferir com `python -c "import sys; sys.path.insert(0,'scripts'); import mapa_botoes as M; m,o=M.carrega('estacao/rootfs/etc/estacao/botoes.json'); print(M.valida(m), o['galeria_item'])"`. Esperado: `[]` e a lista com as duas ações novas.

- [ ] **Passo 2: implementar menu, selo, comandos e órfãs no `estacao.py`**

- [ ] **Passo 3: conferência estática.** Rodar o mesmo pyflakes da tarefa 3. Esperado: nenhuma saída.

- [ ] **Passo 4: enviar para a box**

Enviar `estacao.py` e `mapa_botoes.py` para `/root/`. O `botoes.json` vai por `adb push estacao/rootfs/etc/estacao/botoes.json /data/botoes.json` e depois `raiz 'cp /etc/estacao/botoes.json /etc/estacao/botoes.json.antes-aumento-resolucao && cp /data/botoes.json /etc/estacao/botoes.json'`, antes de reiniciar a estação.

- [ ] **Passo 5: verificar na box, pelo FIFO e por `botao <nome>`**

1. Abrir a galeria na foto da tarefa 3 e apertar MENU. Esperado: "aumentar" aparece. No `_ia.png`, não aparece.
2. Escolher "aumentar". Esperado: um `/mnt/fotos/.fila/<id>.json` com `"estado":"na_fila"` e o selo "· na fila" na TV.
3. Mandar `ordem_pega <id>`. Esperado: "· processando".
4. Enviar um PNG qualquer de 1280×960 para `/data/oficina-resultado.png`, com o `.json`, e mandar `ordem_pronta <id>`. Esperado:
   - o item `<base>_ia.png` na galeria, com a nota;
   - o aviso "melhorada";
   - a ordem em `pronto`.
5. Repetir com um PNG de 5000 px. Esperado: a ordem em `erro` "resultado inválido" e nenhum item novo.
6. Criar uma ordem, mandar `ordem_pega` e editar `atualizada` para 700 s atrás. Esperado: em até 30 s ela volta para "na fila".
7. Apagar a foto pela galeria. Esperado: rajada e ordem somem.
8. Testar `ordem_pronta` com um id inexistente. Esperado: só a linha no log.
9. Rodar `apagar_rajada` com OK 2x. Esperado: a opção "aumentar" some.

- [ ] **Passo 6: registrar.** Conferir os md5 e rodar o `--teste` do MCP. Esperado: o `--teste` passa inteiro.

### Tarefa 5: núcleo da Oficina, atendendo a fila sem janela

**Arquivos:**
- Modificar: `ferramentas/mcp/superres.py:154`: `super_resolve(quadros_rgb, caixa, fator=2, iteracoes=30, progresso=None)`, que chama `progresso("registro")`, `progresso("reconstrucao")` e `progresso("media")` antes de cada etapa, quando o parâmetro não for None.
- Criar:
  - `ferramentas/oficina/nucleo/__init__.py`;
  - `nucleo/box.py`;
  - `nucleo/filtro.py`;
  - `nucleo/atendente.py`;
  - `nucleo/trava.py`;
  - `ferramentas/oficina/oficina.py`.
- Teste: `tests/test_filtro.py`, `tests/test_atendente.py`, `tests/test_trava.py`

**Interfaces:**
- Consome:
  - os comandos do FIFO e os arquivos `/data/oficina-resultado.*` (tarefa 4);
  - o formato da rajada (tarefa 2);
  - `superres.super_resolve` e `superres.simula`.
- Produz:
  - `nucleo/box.py`:
    - `class BoxErro(Exception)`
    - `class Box`, com `__init__(self, adb: Path)` e os métodos:
      - `conectada() -> bool`;
      - `fila() -> list[dict]`: roda `for f in /mnt/fotos/.fila/*.json; do cat "$f"; echo; done` por `exec-out` e lê um JSON por linha, sem quebrar com a pasta vazia;
      - `envia(linha: str) -> None`: pelo FIFO, com o `hora <epoch>` antes do primeiro comando, como em `estacao_mcp._envia`;
      - `puxa_rajada(placa: str, foto: str, destino: Path) -> tuple[Path, Path]`;
      - `envia_resultado(png: Path, relatorio: dict) -> None`.

      Todo erro do ADB vira `BoxErro`, e o tempo-limite é de 120 s no `pull`.
  - `nucleo/filtro.py`:
    - `class FiltroErro(Exception)`
    - `CAMADAS = ("registro", "media", "reconstrucao", "polimento")`
    - `le_rajada(dados: Path, meta: Path) -> tuple[list[np.ndarray], dict]`: quadros RGB uint8, por `cv2.cvtColor(..., cv2.COLOR_YUV2RGB_NV12)`.
    - `pole(rgb: np.ndarray) -> np.ndarray`: CLAHE no canal L do Lab, com `clipLimit=1.5` e `tileGridSize=(8, 8)`, mais máscara de nitidez com `amount=0.5` e `sigma=1.0` no L.
    - `filtra(quadros_rgb, info, fator=2, progresso=None) -> tuple[np.ndarray, dict]`:
      - a caixa é `info["tela"]["recorte"]` convertida para `(x0, y0, x0 + cw, y0 + ch)`, limitada ao quadro;
      - chama `super_resolve`, depois `progresso("polimento")` e `pole`;
      - aplica o brilho por último, no Y do YCrCb, com deslocamento `(brilho - 50) * 12 // 5`;
      - com `usados < 4`, levanta `FiltroErro`. O motivo é "a peça saiu do enquadramento" se `fora >= n / 2`, senão "a peça mexeu demais".
      - o relatório devolvido é `{fator, n, usados, cobertura, desloc_max}`.
  - `nucleo/atendente.py`:
    - `class Atendente`, com `__init__(self, box, trabalho: Path, progresso=None)` e os métodos:
      - `atende_uma() -> dict | None`: pega a ordem `na_fila` mais antiga, faz `ordem_pega`, puxa, filtra, envia, faz `ordem_pronta` e devolve a entrada do histórico. Com `FiltroErro`, faz `ordem_erro <id> <motivo>`. Com `BoxErro`, registra e devolve None, sem levantar.
      - `roda(parar: threading.Event, intervalo: float = 3.0) -> None`
    - o atributo `historico: list[dict]` guarda as últimas 20, cada uma com `id`, `placa`, `foto`, `estado`, `segundos`, `motivo` e os caminhos locais de antes e depois.
    - `progresso(evento: dict)` recebe `{"id", "camada"}` ou `{"id", "estado"}`.
  - `nucleo/trava.py`:
    - `pega(caminho: Path) -> object | None`: trava exclusiva com `msvcrt.locking` em `%LOCALAPPDATA%\Oficina\oficina.trava`. Devolve None se outra instância já tem a trava.
  - `oficina.py`: `--atender` roda `Atendente.roda` até Ctrl+C, e `--uma` faz um ciclo só. Os dois pegam a trava e saem com uma mensagem se ela já estiver em uso.

- [ ] **Passo 1: escrever os testes**

- `test_filtro.py::test_ganho_sobre_lanczos`:
  - montar a verdade como no `_teste` do MCP (`IP101GR` em 240×140);
  - `lr = superres.simula(verdade, 12, 2, desloc=1.5, rot=0.3)`, cada quadro com `np.repeat(..., 3, axis=2)` e `info = {"n": 12, "tela": {"recorte": [0, 0, w, h], "brilho": 50}}`;
  - chamar `filtra` com `pole` desligado por monkeypatch;
  - o PSNR no Y contra a verdade tem que superar o do Lanczos em mais de 2.5 dB.
- `test_filtro.py::test_pecas_soltas_viram_erro`: 12 quadros de ruído independente (`rng.integers`) levantam `FiltroErro`, e a mensagem contém "mexeu" ou "enquadramento".
- `test_filtro.py::test_polimento_sem_halo`: um degrau de 60 para 190, 200 px de largura e borrado com sigma 1.5. Depois de `pole`, os pixels a 3 px ou mais da borda passam no máximo 12 níveis do patamar local.
- `test_filtro.py::test_progresso_em_ordem`: os eventos recebidos são exatamente `["registro", "reconstrucao", "media", "polimento"]`.
- `test_filtro.py::test_le_rajada`: NV12 sintético gravado com `rajadas.grava` (tarefa 2) e lido de volta dá 24 quadros com a forma `(480, 640, 3)`.
- `test_atendente.py`, com `FakeBox` (fila em memória, comandos guardados numa lista, rajada sintética):
  - `test_ciclo_completo`: a ordem termina com os comandos `["ordem_pega <id>", "ordem_pronta <id>"]` e o histórico com `estado == "pronto"`.
  - `test_filtro_erro_vira_ordem_erro`: o último comando começa com `ordem_erro <id> a peça`.
  - `test_adb_cai_no_meio`: `puxa_rajada` levanta `BoxErro`. `atende_uma()` devolve None, não levanta, e não manda `ordem_pronta`.
  - `test_fila_vazia`: `atende_uma()` devolve None, sem comando.
- `test_trava.py::test_segunda_instancia`: `pega(p)` devolve um objeto, e um segundo `pega(p)` devolve None.

- [ ] **Passo 2: rodar e ver falhar.** Rodar `.venv\Scripts\python -m pytest -v`. Esperado: os testes novos falham na importação, e os das tarefas 1 e 2 passam.

- [ ] **Passo 3: acrescentar o `progresso` ao `superres.super_resolve`** e rodar o `--teste` do MCP. Esperado: passa.

- [ ] **Passo 4: implementar `box.py`, `filtro.py`, `atendente.py`, `trava.py` e `oficina.py`**

- [ ] **Passo 5: rodar todos os testes.** Esperado: tudo passa.

- [ ] **Passo 6: verificar com a box**

1. Criar uma ordem real pelo MENU (tarefa 4), numa foto tirada com o botão do microscópio.
2. Rodar `.venv\Scripts\python oficina.py --uma`.

Esperado: a TV passa por "processando" e chega a "melhorada", e o `_ia.png` aparece na galeria. Anotar o tempo total e o tempo de cada camada.

Repetir com a Oficina aberta em `--atender` e o cabo puxado no meio. Esperado: a Oficina segue viva e registra o erro, e a ordem volta para "na fila" em até 10 min.

- [ ] **Passo 7: registrar.** Anotar os md5 de `superres.py` e dos arquivos novos.

### Tarefa 6: janela da Oficina e atalho na área de trabalho

**Arquivos:**
- Modificar: `ferramentas/oficina/pyproject.toml`, com a dependência `pywebview>=6.2,<7`, a mesma faixa do Bancada.
- Criar:
  - `ferramentas/oficina/janela/__init__.py`;
  - `janela/api.py`;
  - `janela/ui/index.html`, `janela/ui/app.css`, `janela/ui/app.js`;
  - `ferramentas/oficina/janela.py`;
  - `ferramentas/oficina/criar-atalho.ps1`.
- Teste: `tests/test_api.py`

**Interfaces:**
- Consome: `Atendente`, `Box` e `trava.pega` (tarefa 5).
- Produz:
  - `janela/api.py`:
    - `class Api`, com `__init__(self, atendente, box)` e os métodos:
      - `estado() -> dict`: devolve `{"box": bool, "fila": [ordens na_fila], "atual": {id, placa, foto, camada} | None, "prontas": historico}`;
      - `imagem(id: str, qual: str) -> str`: devolve a imagem de antes ou de depois como `data:image/png;base64,...`, só dos caminhos que estão no histórico (qualquer outro id dá string vazia).

    O estado da box vem em cache por 3 s, para a tela não disparar o ADB.
  - `janela.py`:
    - pega a trava; se outra instância já tem, sai em silêncio;
    - sobe a thread do `Atendente.roda` com `progresso` alimentando a `Api`;
    - abre `webview.create_window("Oficina", html=<index.html com o CSS e o JS embutidos>, js_api=api)` e roda `webview.start()`, sem `http_server` e sem depuração;
    - ao fechar a janela, `parar.set()`.
  - **A tela:**
    - uma coluna com três blocos: Fila, Processando (com as quatro camadas e a atual acesa) e Prontas (miniaturas antes e depois, com o tempo);
    - consulta `estado()` a cada 1 s;
    - JS puro, sem dependência.
  - `criar-atalho.ps1`: cria `%USERPROFILE%\Desktop\Oficina.lnk` com o destino `<oficina>\.venv\Scripts\pythonw.exe`, o argumento `janela.py`, o diretório `<oficina>` e o ícone `%SystemRoot%\System32\imageres.dll,<índice de engrenagem>`.

- [ ] **Passo 1: escrever os testes**

- `test_api.py::test_estado_sem_box`: com `FakeBox(conectada=False)`, `estado()["box"]` é False e a chamada não levanta.
- `test_api.py::test_imagem_so_do_historico`: `imagem("0000000000000", "antes") == ""`. Para um id do histórico, devolve uma string que começa com `data:image/png;base64,`.
- `test_api.py::test_atual_segue_progresso`: depois de `progresso({"id": X, "camada": "reconstrucao"})`, `estado()["atual"]["camada"] == "reconstrucao"`.

- [ ] **Passo 2: rodar e ver falhar.** Esperado: FAIL na importação.

- [ ] **Passo 3: rodar `uv sync` com o `pywebview`** e implementar `api.py`, a tela, `janela.py` e `criar-atalho.ps1`.

- [ ] **Passo 4: rodar todos os testes.** Esperado: tudo passa.

- [ ] **Passo 5: verificar**

1. Rodar `powershell -File criar-atalho.ps1`. Esperado: o ícone aparece na área de trabalho.
2. Abrir pelo ícone, com uma ordem na fila. Esperado: a janela mostra a fila, as camadas avançando e a pronta com antes e depois.
3. Rodar `netstat -ano | findstr <pid>`. Esperado: nenhuma porta em LISTENING.
4. Abrir pelo ícone uma segunda vez. Esperado: nenhuma janela nova.

- [ ] **Passo 6: registrar.** Anotar os md5 dos arquivos novos.

### Tarefa 7: passar a limpo, otimizar e README

**Arquivos:**
- Modificar: todos os arquivos tocados nas tarefas 1 a 6.
- Modificar: `README.md`. Entram:
  - uma seção nova, "Aumento de resolução (galeria + Oficina)";
  - uma linha na tabela de comandos da Fase 5, com os comandos `ordem_*`;
  - na parte do hardware, o estado do slot microSD.
- Remover da box: `/data/teste_cartao.py`, `/data/teste_cartao.log`, `/data/teste_cartao.err`, `/data/um_bloco.py`, `/data/um_bloco.log`. São arquivos temporários do teste do cartão.

**Interfaces:** nenhuma nova.

- [ ] **Passo 1: revisar o código novo e o alterado**

- tirar o código morto, as duplicações e as importações sobrando;
- na Oficina, tirar os comentários;
- conferir se a tela não relê a fila a cada `desenha()` (o cache da tarefa 4 tem que funcionar);
- conferir que a coleta no `loop_video` custa só um `append` por quadro.

Medir na box o `desenha()` da galeria com 30 fotos e selos, antes e depois. Esperado: diferença menor que 5 ms.

- [ ] **Passo 2: medir os números do README**

- tamanho médio do `.nv12.gz`;
- quantas rajadas cabem nos GB livres;
- tempo da foto (igual ao de antes);
- tempo total na Oficina com zoom 1× e com zoom 2×;
- tempo de cada camada;
- um caso real do HULYN com o botão do microscópio, com cobertura e veredito do toque.

- [ ] **Passo 3: escrever o README**

Só o estado atual: o que faz, o fluxo, os comandos, os números medidos e a nota de que o "com IA" é reconstrução de vários quadros, sem rede neural. Incluir o SHA256 de cada arquivo, os SHA256 das rodas do `uv.lock` e a origem delas (PyPI). Erros e tentativas não entram.

- [ ] **Passo 4: verificação final**

- todos os testes do pytest passam;
- o `--teste` do MCP passa;
- pyflakes sem saída;
- os md5 da box batem com os locais;
- uma rodada completa na bancada, da foto ao `_ia.png`.

- [ ] **Passo 5: atualizar a spec e a memória.** Na spec, o estado passa a "implementado". Na memória, registrar que o projeto está feito e onde está.
