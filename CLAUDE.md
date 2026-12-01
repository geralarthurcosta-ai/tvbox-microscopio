# Estação de microscópio na TV box

## Objetivo
Uma TV box (P+ HighTV, Allwinner H313) virou estação dedicada de microscópio USB: ligou, aparece a câmera do microscópio em tela cheia no HDMI, com fotos, vídeos e notas organizadas por placa, controle IR/Bluetooth, voz e integração com o Claude por MCP.

Dono do projeto: Arthur (engenheiro de eletrônica, sistemas embarcados). Trate como trabalho sério. Fale em português.

## Fonte da verdade: `README.md`
O `README.md` desta pasta registra o hardware identificado, as decisões, os comandos e o que funcionou ou não, fase por fase. Antes de mexer em qualquer coisa, leia a parte do README que trata do assunto. Ao terminar um trabalho, registre lá o que foi feito (imagens e ferramentas com SHA256, comandos, resultado).

## Chamados
Pedidos de ajuste chegam como arquivos em `chamados\` (em geral abertos pelo Claude Desktop depois de testes de bancada). Ao começar, procure os que estão com `estado: aberto`. O formato e os estados (`aberto`, `em_andamento`, `resolvido`, `justificado`) estão em `chamados\LEIA-ME.md`. Responda no próprio arquivo, item por item.

## Estado em resumo (detalhes no README)
- **Box:** Allwinner H313, 2 GB DDR3, eMMC Samsung 16 GB, fonte 5 V / 2 A.
- **Sistema:** kernel 4.9 e bootloader do fabricante (únicos com HDMI funcionando) e **Alpine Linux mínimo** (BusyBox/OpenRC) no lugar do Android. O Android foi apagado da eMMC (`super` zerada, `UDISK` apagada e reformatada como `/mnt/fotos`). Backup da eMMC em `backup\`.
- **Estação:** `ferramentas\scripts\estacao.py` (na box em `/root/estacao.py`), com armazenamento em `placas.py`.
- **Acesso:** ADB pelo cabo USB (porta OTG). Root com `adb shell "raiz '<comando>'"`.
- **Integração com o Claude:** servidor MCP `ferramentas\mcp\estacao_mcp.py` (registrado em `.mcp.json` e no Claude Desktop).
- **Microscópio:** UVC "HD camera" `05e3:f12a`, só YUYV 640x480.
- **Monitor:** LG UltraGear no HDMI (EDID lido). MENU → Tela gira para monitor em pé e troca o formato de vídeo, sempre com confirmação de 15 s. Emergência: HOME 5x volta o formato ao automático.

## Regras de segurança (não negociáveis)
1. **A box fica sem rede.** O kernel e o bootloader são binários do fabricante, sem correções de segurança, e TV box não homologada é alvo conhecido do malware BADBOX 2.0 (alerta da Anatel). Ligar qualquer rede na box (Ethernet, Wi-Fi, Bluetooth com perfil de rede) só por decisão explícita do Arthur, isolada e observada. Tudo passa pelo USB/ADB.
2. **Download só de fonte oficial**, conferindo SHA256 (ou assinatura) antes de usar, e registrando o hash no README. Ferramenta do Windows só do site oficial.
3. **Antes de gravar qualquer disco ou partição:** listar, mostrar tamanho e modelo, e **pedir confirmação explícita do Arthur** do alvo.
4. **Qualquer ação destrutiva ou irreversível** (apagar partição, apagar placas ou fotos, regravar `boot`/`vbmeta`): perguntar antes e conferir que existe backup.
5. **Saída de emergência:** modo FEL da ROM (botão "data" segurado ao ligar) e o backup completo. Detalhes no README.

## Como trabalhar na box
- No Git Bash, use `MSYS_NO_PATHCONV=1` antes dos comandos `adb` (sem isso, `/data/` vira caminho do Windows).
- **Atualizar a estação:** `adb push scripts/estacao.py /data/estacao.py` e `adb shell "raiz 'cp /data/estacao.py /root/estacao.py && pkill -f \"python3 /root/estacao.py\"'"`. O `microscopio.sh` reinicia em 2 s. Guarde uma cópia do arquivo anterior na box antes de trocar.
- Confira com `md5sum` que o arquivo local é igual ao da box antes de editar: o código do PC é a cópia de referência.
- **Servidor MCP:** depois de mudar `estacao_mcp.py`, rode `.venv-mcp\Scripts\python mcp\estacao_mcp.py --teste` (dentro de `ferramentas`). O Claude Desktop só carrega a versão nova depois de reiniciado pela bandeja.

## Pendências
- Módulo RTC: sem bateria de relógio, a hora só vale depois que o PC manda o comando `hora` (o servidor MCP faz isso sozinho).
- Prioridades atuais: seção "Próximos passos" do README.

## Fontes
- Anatel, alerta sobre BADBOX 2.0 em TV box não homologada: https://www.gov.br/anatel/pt-br/assuntos/noticias/anatel-emite-alerta-sobre-malware-bad-box-2-0-em-tv-boxes-piratas
- Kernel mainline, suporte à H616/H313 (possível caminho futuro, hoje sem HDMI confirmado): DTS `sun50i-h313-tanix-tx1.dts`
