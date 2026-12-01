# Estação de microscópio na TV box

Registro do que foi encontrado, decidido e testado. Objetivo e regras de segurança: ver `CLAUDE.md`.

## Hardware identificado

| Item | Valor | Como foi obtido |
|---|---|---|
| SoC | **Allwinner H313** (marcação `P9031BB 99K1`) | Leitura direta do chip, com o dissipador removido |
| Família | H313 é variante da H616. No kernel mainline, a DTS de placa H313 (Tanix TX1) usa `compatible = "allwinner,sun50i-h616"` | DTS `sun50i-h313-tanix-tx1.dts` no kernel |
| Fonte original | 5 V / 2,0 A | Etiqueta da fonte |
| Android | 10, kernel 4.9.170, build `Hightv UP+ 20231115-1302` | Configurações > Sobre |
| Portas USB | Uma delas passou a funcionar como device depois de um ajuste do Arthur nas Opções do desenvolvedor. A box aparece como `VID_1F3A&PID_1007` (Allwinner), com interfaces MTP e ADB e nada mais | Windows PnP |
| Plataforma | `ro.hardware=sun50iw9p1` (família H616), `ro.board.platform=cupid` | ADB `getprop` |
| eMMC | 15028 MB, partições dinâmicas (`super` com 2048 MB). Dados do usuário (`UDISK`) com 11797 MB | `/dev/block/by-name` |
| RAM | 2 GB (`MemTotal` 2024140 kB) | `/proc/meminfo` |
| Chips de RAM | 4 chips, modelo ainda não lido. O nó `dram` ativo na DT do fabricante indica **DDR3** (`dram_type=3`) a 600 MHz (`dram_clk=0x258`). A DT traz 7 conjuntos de parâmetros (`dram_para1`..`7`, com tipos 3, 7 e 8), escolhidos por GPIO (`dram_select_para`). Os parâmetros efetivos ficam no cabeçalho do boot0, que está no backup | `/sys/firmware/devicetree/base/dram*` |
| PMIC | **X-Powers AXP1530**, no i2c 5, endereço 0x36. Saídas: dcdc1 0,96 V, dcdc2 1,12 V, dcdc3 1,5 V (tensão de DDR3), aldo1 1,8 V, dldo1 3,3 V | `/sys/bus/i2c/devices`, `/sys/class/regulator` |
| eMMC | Samsung (`manfid 0x15`), modelo `AJTD4R`, 16 GB | `/sys/block/mmcblk0/device` |
| Chip ID | `sunxi_chipid 32c05c003c0048080104c42434631fd0`, `chiptype 00005c00`, `secure: normal` (sem secure boot) | `/sys/class/sunxi_info/sys_info` |
| Slot microSD | Lê o cartão e percebe quando ele entra e sai. O cartão de testes travou na primeira gravação de 4 KB, então as rajadas ficam na eMMC | Teste na box (2026-11-27) |
| Monitor | LG UltraGear direto no HDMI: EDID lido (1920×1080 a 144 Hz); a box usa 1080p60. Com o adaptador HDMI→VGA simples, o EDID vem zerado | EDID pelo menu Tela (2026-12-01) |

## Suporte de software (levantado em 2026-11-21)

- **ophub `amlogic-s9xxx-armbian`:** do lado Allwinner, a tabela de dispositivos só lista `h6` e `h618`. Não aparece **H313 nem H616**.
- **Kernel mainline:** existe suporte à SoC H616 e DTS para boxes H313 (Tanix TX1 e X96Q).
- **HDMI na H616/H313:** pelo que foi encontrado, o mainline não tinha saída HDMI e o Armbian usava um patch derivado do kernel do fabricante. Status atual não confirmado.
- **Imagem oficial Armbian para box H313:** nenhuma encontrada.

## Decisão (2026-11-21)

Plano B: manter o Android original **permanentemente sem rede**, fazer uma limpeza de apps via ADB pelo USB e usar o app UVC Camera (`humer.uvc_camera`, F-Droid). Linux fica como possível upgrade futuro, quando houver conversor USB-TTL.

## Decisão revista (2026-11-22): kernel do fabricante com Linux mínimo

Arthur escolheu a "opção mais limpa": manter **só o kernel 4.9 e o bootloader do fabricante**, porque com eles o HDMI funciona, e trocar todo o Android por um **Alpine Linux mínimo**, com BusyBox/OpenRC e `ffmpeg` mandando `/dev/video0` para o framebuffer. Do Android não sobra nada além do kernel e do bootloader.

- O kernel não tem `CONFIG_FHANDLE`, então systemd não roda nele. Por isso Alpine com OpenRC/BusyBox.
- O kernel e o bootloader continuam sendo binários do fabricante e não têm correções de segurança. **A box continua sem rede para sempre.**

Fases:
1. **Validar em chroot, sem gravar no sistema:** Alpine aarch64 e `ffmpeg` em `/data`. Parar o Android com `stop` e mandar o microscópio para `/dev/graphics/fb0`.
2. **Imagem de boot própria:** kernel do fabricante com um initramfs nosso. Testar gravando na partição `recovery` (a original está no backup). O boot normal continua no Android, e `reboot recovery` sobe o Alpine.
3. **Rootfs definitivo** numa partição da eMMC, mais o serviço do microscópio com reinício automático.
4. **Troca definitiva:** a nossa imagem vai para `boot` e o Android (`super`) é apagado. Só com confirmação.

5. **Integração com o Claude** (pedido do Arthur): quando tudo estiver funcionando, criar uma integração para usar pelo Claude Desktop e pelo Claude Code (servidor MCP no PC, falando com a box pelo ADB). Ferramentas previstas: última foto e fotos por placa, criar a pasta de uma placa nova, pedir uma captura, escrever texto na TV. A base são scripts de linha de comando que depois viram ferramentas MCP. A box continua offline enquanto usar o kernel do fabricante.

Para qualquer erro de boot: FEL da ROM da Allwinner pela porta OTG (gravada em máscara, não tem como estragar), mais o backup completo.

### Fase 1: resultados (2026-11-22)

- **Microscópio:** UVC 1.00 "HD camera", ID USB `05e3:f12a` (Genesys Logic). Entrega **só YUYV 640x480**, a 30 ou 5 fps.
- **Alpine 3.24.4** em chroot em `/data/local/tmp/alpine`, com `ffmpeg` 8.1.3, `v4l-utils` e `python3`. Os pacotes vêm de um espelho offline montado no PC (`ferramentas\scripts\alpine_mirror.py`), e o `apk` confere as assinaturas.
- **Com o Android parado (`stop`), nenhuma camada do display engine fica ativa** e a tela fica preta. Quem liga a camada é o hwcomposer. Por isso o vídeo exige configurar a camada pelo `ioctl DISP_LAYER_SET_CONFIG` (0x47) do `/dev/disp`. Isso está em `ferramentas\scripts\disp_layer.py`, com o layout das structs tirado de `include/video/sunxi_display2.h` do BSP 4.9 sun50iw9 (cópia em `ferramentas\bsp-ref\`).
- **O que funcionou:** a camada no canal 0 em **NV12** (`DISP_FORMAT_YUV420_SP_UVUV`, 0x4c), 640x480 escalado pelo hardware para 1440x1080, centralizado. Configurada **uma vez só**, com cada quadro copiado para o mesmo buffer na memória do `fb0`. O `ffmpeg` só converte YUYV para NV12 (~60% de um núcleo).
- **O que não funcionou:**
  - **YUYV direto na camada** (0x43): a tela fica verde, porque o croma chega zerado.
  - **Reconfigurar a camada a cada quadro** (dois buffers alternados): gera dezenas de erros por segundo no display engine. Depois disso a saída ficou verde até reiniciar a box. O `DISP_SHADOW_PROTECT` não resolveu.
  - **`ffmpeg` em RGB direto no `fbdev`:** funciona, mas usa ~275% de CPU.
- **Wi-Fi e Bluetooth desligados de forma permanente** (`wifi_on=0`, `bluetooth_on=0`, scans desligados) e **modo avião ligado**. Conferido depois de reiniciar: só a `lo` ativa.

### Fase 2: resultado (2026-11-22) ✅

**A box sobe direto no Alpine, sem Android, e mostra o microscópio na TV.**

- **Verified boot:** o U-Boot (2018.05 da Allwinner) tem libavb. A `vbmeta` original é assinada com a **chave de teste pública do AOSP** (`testkey_rsa4096`), e as `vbmeta_system` e `vbmeta_vendor` com a `testkey_rsa2048`. Por isso foi possível gerar uma `vbmeta` válida trocando só o hash da recovery (`ferramentas\scripts\avb_recovery.py`, com o verificador RSA em Python puro testado antes na `vbmeta` original).
- **Imagem:** `ferramentas\estacao\recovery-estacao-avb.img` (SHA256 `12e23144f3ac743cea817d6351c4cd986c44514b3388a65b4b29f86c00e9e7b0`). É o kernel e a DTB originais com o initramfs `ferramentas\estacao\initramfs\init` (BusyBox estático), montada com o `mkbootimg` do AOSP (header v2).
- **Vbmeta nova:** `ferramentas\estacao\vbmeta-estacao.img` (SHA256 `90a37092f96cd1a0a29356acf50dbfc8fa3bceede0bbbb7d93ba5af4db855963`). Foram gravados só os primeiros 4032 bytes da partição.
- **Alpine:** fica em `/cache/alpine` (a partição `cache` não foi formatada, o Android continua montando ela). O initramfs monta a cache, faz bind de `/cache/alpine` e chama o `switch_root`. A configuração de boot está em `ferramentas\estacao\rootfs\etc\` (`inittab`, `rc.estacao`, `rc.desliga`).
- **Como entrar:** `adb reboot recovery` no Android. O `init` zera o campo `command` da `misc`, então o próximo boot volta ao Android.
- **No primeiro boot:** o display frontal mostrou `boot` e o LED de cima ficou em arco-íris (estado padrão do driver, porque ninguém mais controla esses dois).
- **Botões na placa** ("up", "data" e "reset"), testados em 2026-11-22:
  - **"data" segurado ao ligar:** a box entra em **modo FEL** da ROM da Allwinner (o PC vê `USB\VID_1F3A&PID_EFE8`). É a saída de emergência definitiva, porque funciona mesmo com a eMMC apagada. Para usar no Windows faltam um driver WinUSB e o `sunxi-fel`.
  - **"reset" segurado:** tela preta e nada no USB (o SoC fica em reset enquanto o botão está apertado).
  - **"up"** (fica dentro da case): ainda não testado. Provavelmente é a tecla de recovery do U-Boot (`key_boot_recovery`, LRADC).
- **Fastboot do U-Boot** (`adb reboot bootloader`, ou "Reboot to bootloader" na recovery de fábrica): aparece como `USB\VID_1F3A&PID_1010`. **Funciona com o driver oficial do Google** (`usb_driver_r13-windows.zip`, SHA-1 `08a48c39084e9443f6146c239cbd3be6f91e681b`, catálogo assinado pela Google LLC, em `ferramentas\google-usb-driver\`). O driver foi associado manualmente no Gerenciador de Dispositivos ("Com disco…" > `android_winusb.inf` > "Android Bootloader Interface").
  - Variáveis: `secure: yes`, `version: 0.5`, `max-download-size: 0x02000000` (32 MB). `getvar all` não é suportado.
  - **Gravação testada:** `fastboot flash recovery dados\boot\recovery.img` (a mesma imagem que já estava na partição) deu OKAY sem pedir desbloqueio. O hash ficou igual depois (`89bcf031…`).
  - O fastboot também aparece na recovery de fábrica ("Enter fastboot"), com o mesmo ID.
- **Sideload por ADB na recovery de fábrica não funciona:** o USB não sobe em modo device ("Timeout waiting for messages from minadbd").

### ADB no Alpine (2026-11-22) ✅

- **O `adbd` do Android 10 roda no Alpine.** O userland do Android é de 32 bits (ARMv7), então foram copiados o `adbd`, o linker do bionic (`/apex/com.android.runtime/bin/linker`) e 28 bibliotecas para `/system/bin` e `/system/lib` dentro do Alpine (`ferramentas\scripts\puxa_deps_android.py`; cópia local em `ferramentas\adbd-android\system\`).
- **Gadget USB montado pelo `rc.estacao`** via configfs, igual ao do Android: VID/PID `1f3a:1007`, mesmo serial, MS OS descriptors (`MSFT100`) e só a função `ffs.adb`. O Windows usa o `winusb.inf` nativo, sem instalar driver. O `rc.adbd` sobe o `adbd` e liga o gadget ao `5100000.udc-controller` quando a FunctionFS fica pronta.
- **Cabo solto e recolocado:** o `adbd` fecha e reabre a FunctionFS, e o kernel desliga o gadget do controlador (`UDC` vazio). No Android, quem religa é o `init` (propriedade `sys.usb.ffs.ready`). Aqui, o `rc.adbd` confere a cada 0,5 s, enquanto o `adbd` vive, e religa o gadget quando os endpoints estão prontos. O log registra "gadget religado". Teste por software: `echo disconnect > /sys/class/udc/5100000.udc-controller/soft_connect` e depois `connect`; a box volta a `configured` na hora. Antes disso, o `adbd` ficava em laço ("timed out while waiting for FUNCTIONFS_BIND") até a box ser religada.
- **Log do `adbd` com rotação:** acima de 1 MB, o `rc.adbd` copia `/var/log/adbd.log` para `adbd.log.1` (uma geração só) e esvazia o atual, que começa com "log girado". A conferência é feita na partida e a cada ~60 s. Como o `adbd` escreve com `O_APPEND`, copiar e esvaziar não perde linhas.
- **Root:** o `adbd` derruba os privilégios para o uid 2000 e liga o `no_new_privs`, então setuid (`su`, `doas`) não funciona no `adb shell`. A solução é o serviço `raizd` (root, em Python), que executa comandos pedidos pelo socket `/run/raiz.sock`, só aceito do uid 2000 (`SO_PEERCRED`). No PC: `adb shell raiz 'comando'`.
- **Cuidado ao instalar pelo Android:** o `su` usa `umask 077`. As pastas criadas assim ficaram fechadas para o uid 2000 e o `adb shell` não abria. Os scripts agora usam `umask 022`.
- **O Android regrava a recovery de fábrica a cada boot** (serviço `flash_recovery`, `/system/bin/install-recovery.sh` e `/system/recovery-from-boot.p`). Confirmado pelo hash. Enquanto o Android existir, é preciso regravar a nossa recovery antes de cada `reboot recovery`.
- **O U-Boot não bloqueia por AVB:** a recovery de fábrica subiu mesmo com a nossa `vbmeta`, que tem outro hash de recovery.
- **No Alpine o microscópio roda a ~29,5 fps** (no Android eram ~20).

### Fase 4a: Alpine na partição `boot` (2026-11-22) ✅

- **`boot`:** `ferramentas\estacao\boot-estacao-avb.img` (SHA256 `ea342892c6bb2c71bf41658a6ee4bffde69eff55214a51788f7385a08f009056`). É a mesma imagem da recovery de teste, com o rodapé AVB de `boot`. Gerada com `ferramentas\scripts\avb_particao.py`.
- **`vbmeta`:** `ferramentas\estacao\vbmeta-estacao-boot.img` (SHA256 `8f07e890932daf5ca4eb1f800dd97f6bd957f1cddb2cf5334edb6d39f2c472cd`). Foi feita a partir da `vbmeta` original, trocando só o hash da `boot`. O da `recovery` continua o de fábrica (`adfdd8ae…`).
- **`recovery`:** volta a ser a de fábrica (`89bcf031…`) e fica como estepe, com acesso ao fastboot. Como o Android não sobe mais, o `flash_recovery` não roda.
- **Resultado:** um `reboot` normal sobe direto o Alpine (`androidboot.mode=normal`), com o microscópio e o ADB.
- **Para voltar ao Android** (só se precisar): `fastboot flash boot dados\boot\boot.img` e `fastboot flash vbmeta dados\boot\vbmeta-64k.bin` (os primeiros 4032 bytes), ou restaurar do backup.

### Fase 4b: Android apagado (2026-11-22) ✅

- **Partição `super` (2048 MB: `system`, `vendor` e `product` do Android, com o `netservice`) zerada** pelo Alpine: `dd if=/dev/zero of=/dev/mmcblk0p4 bs=4M` (40 s, 50 MB/s). Conferido com `cmp /dev/mmcblk0p4 /dev/zero` → `EOF on /dev/mmcblk0p4` (tudo zero).
- Depois disso a box reiniciou normalmente no Alpine, com o microscópio funcionando.
- A `super` original está no backup `backup\backup-emmc-tvbox.7z`.
- **`UDISK` (11,8 GB, a antiga `/data` do Android, com os apps de IPTV e a atualização do `netservice` 3.4.6) apagada** com `blkdiscard`. Por amostragem em 9 pontos da partição, a leitura voltou toda zero. Depois foi **reformatada em ext4 com o rótulo `fotos`** (`mkfs.ext4 -L fotos -O ^orphan_file,^metadata_csum_seed -m 0`) e é montada no boot em `/mnt/fotos` (11,2 GB livres). Essa partição **não estava no backup**, por decisão (só tinha IPTV).
- **Faxina:** a `metadata` (ext4 do Android) foi zerada e conferida com `cmp`. A `vbmeta_system` e a `vbmeta_vendor` foram **mantidas de propósito**: a nossa `vbmeta` encadeia as duas e o U-Boot lê ambas na verificação de boot. Zerar poderia travar o boot, sem ganho nenhum (não têm nada executável).
- **O que restou do fabricante na eMMC:** o bootloader (boot0 e U-Boot), a `env`, o kernel e a DTB (dentro da nossa `boot`), a `recovery` de fábrica (como estepe), a `vbmeta`, as `vbmeta_system` e `vbmeta_vendor` (sem uso agora), `misc`, `metadata`, `private`, `frp`, `media_data`, `Reserve0` e `empty`.

### Identidade visual "Lab Arthur" (2026-11-22) ✅

- **Logos do U-Boot** ficam na partição `bootloader` (p1, FAT16): `bootlogo.bmp` (1280x720, 24 bits) e `fastbootlogo.bmp` (246x257, 24 bits). Também há `font24.sft`, `font32.sft`, `magic.bin` e a pasta `bat/` com imagens de bateria.
- **Logos novos** gerados por `ferramentas\scripts\gera_logo.ps1` (System.Drawing): um microscópio em traço com "LAB ARTHUR / estação de microscópio". Ficam em `ferramentas\estacao\logo\` (bootlogo SHA256 `24bd40f1…`, fastbootlogo `750eb213…`). Os originais da UP+ estão em `dados\logo-original\`.
- Gravação: `mount -t vfat -o rw /dev/mmcblk0p1`, troca dos dois `.bmp`, `umount`. Conferido na TV.
- **O "boot" no display frontal durante o U-Boot** está no binário do U-Boot e não foi alterado.

### Fase 3: periféricos (em andamento)

- **Display frontal (FD655), regras testadas com o Arthur olhando o painel:**
  - **4 caracteres** (`echo 1230 > /sys/class/fd655/panel`): só os dígitos, com os dois pontos e os ícones apagados ("modo texto").
  - **5 caracteres** ("modo relógio"): dois pontos e ícone de relógio/alarme acesos. O 5º caractere controla o **ícone de rede**: `0` apagado, `1` ou `2` aceso. No Android era `HHMM0`, por exemplo `02580`.
  - **Caracteres:** só **hexadecimal**, 0-9 e A, b, C, d, E, F. Outras letras saem erradas (L vira 7, r vira um símbolo estranho). O `-` sai em branco. Espaços no começo são descartados, então para deixar um dígito em branco use `-`.
  - Exemplos: relógio offline `HHMM0`; texto `CAFE` ou `-20-`.
- **LED de cima:** `/dev/rgbled_ctl_dev` (só root), com os atributos `/sys/class/rgbled_ctl/{suspend_flag,transfer_mode}` (`transfer_mode`=85; `suspend_flag`=1 não apaga o LED).
  - **Formato:** o driver aceita uma escrita de exatamente 8 bytes com o texto `"modo,brilho,velocidade"`. Os espaços são descartados, e os limites são modo de 0 a 23, brilho de 0 a 3 e velocidade de 0 a 5. Outro tamanho devolve `-EINVAL`.
  - **Valores conferidos olhando o LED:** `"0,0,0"` apaga, e `"0,3,0"` é o efeito de fábrica.
  - **Como foi descoberto:** pela desmontagem de `rgbled_ctl_dev_write` no kernel extraído da imagem `boot` (endereço do `/proc/kallsyms` menos `0xffffff8008080000` = posição no `Image`). O valor `(modo << 16) | (brilho << 8) | velocidade` é enviado duas vezes por `RGBLED_CTL_Send_Data`, em bit-bang no pino PI5.
  - **Ferramenta:** capstone 5.0.9, do PyPI, num venv temporário (`capstone-5.0.9-py3-none-win_amd64.whl`, SHA256 `732cedbbb56d42e723f14d7af6387f1454194a820b4b96b56d1e53f865ef85d0`).
- **Controle IR:** `/dev/input/event1` (`sunxi-ir`). No Alpine não há tradutor (o `multi_ir` era do Android). Os códigos crus foram lidos e mapeados (ver "Estação: o que ela faz hoje").
- **Botão de foto do microscópio:** `/dev/input/event2` ("HD camera", `KEY_CAMERA`).

### Estação: o que ela faz hoje (2026-11-24)

O programa é `ferramentas\scripts\estacao.py` (na box: `/root/estacao.py`, mantido rodando por `/root/microscopio.sh`, log em `/var/log/microscopio.log`).

- **Imagem:** zoom, deslocamento, brilho, girar 90°/180° (no ffmpeg da captura), retícula, congelar, comparar com a foto anterior, assistente de foco (liga sozinho nas Ferramentas de IA do ao vivo; pelo PC, comando `foco` e ferramenta `foco_assistido`).
- **Ocultar em 3 níveis (botão 0 no ao vivo, AMARELO no item da galeria), um nível a cada aperto:**
  1. Some a info: no ao vivo, a placa no canto; no item, o cabeçalho, a barra de dicas e a placa. Os pinos e as notas ficam.
  2. Só a imagem: no ao vivo, a tela limpa (sem indicadores nem avisos); no item, também sem pinos e notas.
  3. Tudo de volta.
  - Só o nível 2 mostra um aviso, discreto e por 2,5 s, com o botão que traz tudo de volta ("Só a imagem · 0 mostra tudo"), como a tela cheia de um player de vídeo. Os outros níveis não avisam, porque a mudança já é visível.
  - O ao vivo e a galeria têm níveis separados. O da galeria volta a 0 ao abrir outro item, e marcar pino mostra tudo. O `estado` traz os dois em `ocultar`.
- **Placas:** todo trabalho é uma placa, uma pasta em `/mnt/fotos/<placa>/` (formato em `placas.py`). Sem placa aberta, foto e vídeo ficam bloqueados. Fotos e vídeos saem como estão na tela, e o quadro original vai para `.originais/`. Apagar uma placa manda para `/mnt/fotos/.lixeira`, que esvazia em 2 dias.
- **Galeria em 3 níveis** (placas → grade → item): pinos marcados na foto, notas de voz (WAV + transcrição em `NNNN.anot.json`) e notas de texto (do PC), girar a foto. O MENU da foto traz "Ferramentas de IA" e, em foto com rajada, "apagar rajada" (ver "Ferramentas de IA"). Cada placa tem um README com os itens e o registro de tudo.
- **Menu de notas** (VERDE no item): lista todas as notas, com o pino e ▶ (com áudio) ou ✎ (só texto).
  - **OK:** toca o áudio pela saída P2 (codec `hw:0,0`, `LINEOUT`).
  - **AMARELO:** edita o texto da nota no teclado da box, começando com o texto atual. O pino e o áudio ficam.
  - **VERMELHO:** regrava. Segure o MIC e fale o texto novo; a estação mostra o texto e pergunta antes de trocar (OK ou "sim"). O pino fica, e o áudio novo substitui o antigo. "Cancela" desiste.
  - **DEL duas vezes:** apaga, como apagar uma foto. O primeiro DEL avisa o que vai sair ("Aperte DEL de novo para apagar a nota 1 e o pino 1"; o pino só entra na frase quando nenhuma outra nota usa ele), e o segundo, em até 4 s, apaga.
  - As funções ficam em `placas.py` (`adiciona_nota`, `edita_nota`, `apaga_nota`), as mesmas para o controle e para o PC. O áudio vai sempre para o primeiro `NNNN_notaKK.wav` livre, porque o número da nota muda quando uma nota anterior é apagada e o do arquivo não.
- **Texto digitado na estação: não há porta livre.** Uma USB-A é do microscópio e a outra é a OTG, em modo device para o ADB do PC (`lsusb` mostra só a câmera; o rádio Bluetooth é interno). Um teclado USB precisaria de um hub na porta do microscópio. Para escrever e corrigir texto, há o teclado na tela (abaixo), a voz (regravar) e o PC (`editar_nota`).
- **POWER (ação `tela`):** apaga e acende juntos a imagem (as duas camadas do display), o display da frente (`----`) e o LED de cima (`"0,0,0"`). Ao religar, o relógio volta na hora, e o LED volta a `conf["led"]`, cujo padrão é `"0,3,0"`. Na partida, a estação acende o LED com esse mesmo valor. A escrita no LED leva ~0,94 s (o driver manda os bits um a um), por isso roda numa thread própria, que aplica sempre o último valor pedido. O POWER do controle Bluetooth chega como o código HID de consumo 0x0030, mapeado para `power` no `btrc.py`. Com o Bluetooth conectado o IR é ignorado, então sem esse mapeamento o POWER só funcionava quando o controle estava dormindo e o toque vinha pelo IR.
- **Controle:** IR (`/dev/input/event1`) e Bluetooth (rádio Barrot BR8052 com a pilha Bumble, serviço `/usr/local/sbin/btrc.py`). Com o Bluetooth conectado, o IR é ignorado.
- **Mapa de botões no padrão de TV box / Android TV:** OK confirma, VOLTAR sobe um nível, HOME volta ao início, MENU abre as opções da tela, PG± passa itens. A fonte da verdade é a planilha `controle\mapa-botoes.xlsx`. O comando `planilha_controle.py exporta` gera `/etc/estacao/botoes.json`, e o padrão fica em `mapa_botoes.py`.
- **Voz pelo microfone do controle:** whisper.cpp na box (`vozd`), com o modelo base para comandos e o small para texto livre (nomes, notas). O entendimento usa hassil com `/etc/estacao/intencoes.yaml` e uma rede pequena treinada no PC como reserva. Um aviso "● Fale agora" aparece quando o microfone abre.
- **Teclado na tela** (`ferramentas\scripts\teclado.py`, com o controle):
  - **Modo nome** (placa): letras sem acento, o espaço vira "-", até 32 caracteres. Uma tecla troca a letra escolhida no nome.
  - **Modo nota:** abre por cima da foto, sem sair da galeria. Tem espaço de verdade, acentos (`á é í ó ú â ê ô ã õ à ç`), pontuação (`, . - + / : ; ? ! ( ) % °`) e até 200 caracteres. A tecla insere no cursor, e DEL apaga a letra antes dele. O campo rola com o cursor.
  - **Como abrir no modo nota:** AMARELO no menu de notas edita a nota escolhida; "nova nota de texto", no MENU da foto, cria uma. VERDE salva e VOLTAR cancela. Uma nota vazia não é salva.
  - **Depois de salvar:** a mudança vai para o registro da placa (README), e o menu de notas volta na mesma nota.
- **MENU com rolagem:** mostra no máximo 8 opções. A janela acompanha a seleção, ▼ no último volta ao primeiro (e ▲ no primeiro vai ao último), ▲ e ▼ na margem indicam que há mais, e o título mostra a posição (por exemplo, "Opções · 9/11").
- **Ajuda** em 3 páginas (controle, galeria, voz). Só abre com o controle Bluetooth ativo.

### Fase 5: integração com o Claude (2026-11-26) ✅

- **Comandos do FIFO `/run/estacao.cmd` usados pelo PC:**
  - `captura [tela|inteira]`: grava o quadro atual em `/run/captura.png`, fora da galeria e sem precisar de placa. `ferramentas\scripts\captura.ps1` puxa a captura para `dados\capturas`.
  - `zoom <fator>`, `brilho <0..100>`, `congelar` (alterna), `girar [graus]`, `placa <nome>`, `foto`, `texto <mensagem>` e `hora <epoch>`.
  - `regiao x0 y0 x1 y1 [segundos]`: retângulo amarelo na tela, de 1 a 60 s.
  - `foco [ligar x0 y0 x1 y1 | desligar]`: assistente de foco. Sem argumento, alterna.
  - `anotar <placa>/<arquivo> <x|-> <y|-> <texto>`: pino e/ou nota de texto, gravados por `placas.adiciona_pino` e `placas.adiciona_nota`, as mesmas funções do controle.
  - `nota_editar <placa>/<arquivo> <k> <texto>` e `nota_apagar <placa>/<arquivo> <k>`: corrigem ou apagam a nota k por `placas.edita_nota` e `placas.apaga_nota`.
  - `rajada <n> [passo] [espera] [x0 y0 x1 y1]`: n quadros crus seguidos em `/run/rajada.raw` + `/run/rajada.json`, para a super-resolução. `espera` −1 = armada sem prazo até o OK (o que o PC usa), 0 = começa já, > 0 = desiste depois desses segundos. A região serve para o retorno do toque na TV. Um pedido novo troca uma rajada que ainda espera o OK.
  - `ouvi <texto>`: texto já transcrito, interpretado como uma fala (sem áudio; serve para testar a voz pelo ADB). `botao <nome>`: simula um botão do controle.
  - `foto_processada <arquivo>`: troca a última foto pela `/data/mcp-foto.png`. Só aceita o nome da última foto e um PNG válido de até 4096 px.
  - `ordem_pega <id>`, `ordem_pronta <id>`, `ordem_erro <id> <motivo>` e `oficina_viva claude=0|1 hora=<epoch>`: usados pela Oficina (ver "Ferramentas de IA").
  - `aumentar_resolucao` e `analisar_ia`: o mesmo que as Ferramentas de IA no ao vivo (tiram a foto e fazem os pedidos).
  - `monitor orientacao <0|90|180|270>`, `monitor modo <auto|n>`, `monitor cor <auto|rgb|yuv444>` e `monitor faixa <auto|limitada|completa>`: pedem a confirmação na TV.
  - `monitor confirma` e `monitor reverte` fecham a confirmação pelo PC.
  - `monitor detecta` relê o EDID, e `monitor redetecta` simula o cabo HDMI ligado de novo (testes).
  - `captura_tela`: print da tela em `/run/tela.png`.
  - (`tela` sem argumento continua ligando e desligando a imagem.)
  - Regiões (`x0 y0 x1 y1`) são relativas (0 a 1) à imagem como está na tela, com o zoom atual. A lista completa de comandos está no cabeçalho de `estacao.py`.
- **`/run/estacao.estado`** traz também `rotacao` (graus), `quadro` (tamanho do quadro já girado, por exemplo `480x640`), `foco` (`null`, ou recorte, nitidez atual e máxima), `ocultar` (nível do ciclo no ao vivo e no item da galeria), `pc` (`cabo`, `oficina`, `claude`), `menu` (`ctx`, `lista`, `sel`, `topo`, ou `null`), `ia_armado` (a Ferramenta de IA esperando o OK, ou `null`), `teclado` (`modo` e `txt`, ou `null`), `tela` (orientação, modo, cor e faixa em uso, `logica`, `fisica`, `edid` e `pendente`), `saida` (o modo do driver em uso: número, nome, largura, altura, Hz, cor e faixa), `fora_da_tela`, `tela_png` e `rajada` (`null`, `esperando`, `contando` ou `coletando`).
- **`/usr/local/bin/galeria-json`** (na box, só leitura, roda como o usuário do adb): devolve a galeria inteira em JSON, com pinos e notas. `criada` vem `null` quando a data da placa é desconhecida. Fonte: `ferramentas\estacao\rootfs\usr\local\bin\galeria-json`.
- **Câmera: o limite é o hardware.** Descritores UVC lidos do sysfs (`/sys/bus/usb/devices/*/descriptors`, `05e3:f12a`, USB 2.0, UVC 1.00):
  - Um único formato: YUYV 640x480, a 30 ou 5 fps. A foto estática (still image) também só tem 640x480. Não há MJPEG nem resolução maior.
  - Nenhum controle: os bitmaps `bmControls` do Camera Terminal e do Processing Unit são zero, e não há Extension Unit. `v4l2-ctl --list-ctrls` volta vazio. Exposição, ganho, balanço de branco e nitidez interna não são ajustáveis, então o halo em volta das letras (nitidez interna da câmera) não tem como ser desligado.
  - Para ganhar resolução na marcação, o caminho é o zoom óptico do microscópio: o chip ou a linha de interesse ocupando o quadro todo. O zoom da estação é digital e não acrescenta detalhe.
- **Orientação do quadro:** a câmera entrega 640x480, e a estação gira o quadro já na leitura da câmera (filtro `transpose` do ffmpeg), conforme `rotacao` em `/etc/estacao/config.json`. Com `rotacao` 270 (o valor de hoje), tela, fotos, originais, vídeos e capturas saem todos em pé, 480x640. A rotação é mudada pelo controle ou pelo comando `girar`, e a box guarda o valor. O servidor MCP não tem rotação própria: o `girar` do `capturar` é por imagem (por exemplo, para deixar o texto de um chip na horizontal).
- **Data das placas:** a box não tem bateria de relógio. Uma placa criada antes de a hora chegar grava `"criada": null`, mais o relógio errado e o `boot_id`. Quando chega o comando `hora`, `placas.corrige_datas()` calcula a data certa das placas do mesmo boot. As de outro boot ficam com data desconhecida, assim como as placas antigas gravadas com data de 1969/1970 (por exemplo, `Modulo-Carregador`).
- **Assistente de foco na estação:** liga sozinho quando uma Ferramenta de IA é escolhida no ao vivo (com a região no centro, 0,35 a 0,65). Também liga pelo comando `foco` e pela ferramenta `foco_assistido`. Saiu do MENU, porque já vem integrado às ferramentas.
  - Mostra no alto da tela uma barra com a nitidez atual da região (verde quando está a 90% do máximo ou mais, laranja abaixo disso), uma marca no máximo alcançado e o retângulo da região. O máximo zera quando o zoom ou a posição mudam.
  - Roda numa thread própria, ~4 vezes por segundo. Calcula a nitidez no plano Y do quadro cru e reescreve só a área da barra na camada de avisos: ~9 ms de cálculo e ~2,4 ms de desenho na box, contra ~35 ms de um redesenho inteiro. Medido: 30,1 fps com e sem o assistente.
  - A nitidez é a mesma do `medir`: Laplaciano 3x3 com `ImageFilter.Kernel` (scale 4 e 1 px de borda descartado, porque na borda o Pillow copia o pixel original) e ganho (255/219)², que leva o Y de faixa limitada para a escala do PNG. Conferido numa região sem saturação: box 776 a 798, PC 771. Com zoom ou com saturação, a box (quadro cru, sem brilho) mede um pouco mais que o PNG da tela.
- **Servidor MCP** `ferramentas\mcp\estacao_mcp.py` (venv `ferramentas\.venv-mcp`: SDK `mcp` 2.3.0, Pillow 13.0.0, `opencv-python-headless` 5.1.0.95 e numpy 2.5.5, do PyPI).
  - As imagens vão para o Claude em **PNG**, sem perda, porque compressão com perda apaga a marcação a laser no topo preto dos chips. O custo em tokens depende só de largura x altura. Se um PNG passar de 3,5 MB, ele é reduzido até caber (limite de 5 MB por imagem da API, já contando o base64). O pior caso, quadro inteiro ampliado até 1176x1568 com realce, deu 2,6 MB e foi aceito pelo Claude Desktop.
  - As descrições das ferramentas são curtas, porque são relidas a cada mensagem. Os detalhes ficam nesta seção.
  - O texto vai para o FIFO pela entrada padrão do `adb shell`, sem passar pelo shell da box.
  - **Hora:** o servidor manda `hora` antes do primeiro comando e sempre que o `estado` da box vier com `hora_valida: false` (por exemplo, depois de a box ser religada).
  - **Avisos automáticos** no texto do `medir`, do `capturar` e do `tirar_foto`. Os limiares são constantes no topo do arquivo:
    - `LIMIAR_SATURADO` = 5%: "saturado, baixe a luz".
    - `QUEDA_FOCO` = 40% abaixo da última medida na mesma região, zoom e modo (quadro único ou média): "foco caiu". A média tem a sua própria referência porque tira o ruído e baixa a nitidez (medido com a peça parada: 605 num quadro e 479 na média de 3; com a cena quase vazia, 51 e 25).
    - `DESLOC_MEXEU` = 1,5 px entre os quadros da média: "peça mexeu durante a captura".
  - Teste sem cliente: `.venv-mcp\Scripts\python mcp\estacao_mcp.py --teste` (dentro de `ferramentas`). Não muda nada na estação.
    - Primeiro sem a box: recorte, giro, ampliação, realce e PNG numa imagem sintética; alinhamento de um padrão deslocado (3, −2) px; os avisos.
      Também a super-resolução sintética, o alinhamento com a peça escorregando até 16 px e o `localizar_marcacao` num chip sintético de 3 linhas.
    - Depois na box: estado, placas, captura simples com medidas, captura com recorte, giro, ampliação e realce, `medir`, média alinhada de 3 quadros e uma rajada de 6 quadros sem espera.
- **Registro:** no Claude Desktop, em `%APPDATA%\Claude\claude_desktop_config.json`, com o servidor `estacao-microscopio`. No Claude Code, em `.mcp.json` na raiz do projeto. Depois de mudar o servidor, o Claude Desktop precisa ser reiniciado pela bandeja.

#### Ferramentas do MCP

| Ferramenta | Parâmetros | O que faz |
|---|---|---|
| `estado` | — | Estado da estação em JSON: placa, zoom, brilho, congelado, câmera, fps, `rotacao`, `quadro`, `foco`, `ocultar` (`ao_vivo` e `galeria`: 0 tudo, 1 sem dicas e info, 2 só a imagem), gravação, galeria. |
| `capturar` | `inteira`, `nome`, `recorte`, `realce`, `girar`, `ampliar`, `quadros` | Quadro atual, fora da galeria, com as medidas da região (ou do quadro inteiro) e os avisos. Salva em `dados\capturas\<nome>.png` o quadro como veio da box e mostra o quadro processado no PC. |
| `super_resolucao` | `recorte`, `fator` (2 ou 3), `quadros` (6 a 48, padrão 24), `passo` (1 a 10, padrão 3), `espera_botao` (padrão `true`), `girar`, `realce`, `comparar` (`nao`, `faixa` ou `lado`), `estimar`, `nome` | Rajada de quadros crus e reconstrução da região numa grade fator x mais fina (detalhe real, sem IA). Diz quantos quadros foram usados, a cobertura de fase, o toque medido e os avisos. Detalhes abaixo. |
| `localizar_marcacao` | — | Só texto: acha o chip e as linhas de texto no quadro inteiro e devolve o recorte de cada linha, em coordenadas relativas, pronto para `super_resolucao`. Substitui uma captura inteira (~410 tokens e mais de 2 s) para reposicionar a região. |
| `medir` | `recorte`, `inteira` | Só texto, uns 100 tokens: nitidez (variância do Laplaciano), brilho mediano, percentis 5 e 95, % de pixels saturados (≥250) e pretos (≤5), mais os avisos. |
| `ajustar` | `zoom` (1 a 4), `brilho` (0 a 100), `congelar` (true/false) | Muda a imagem ao vivo pelos mesmos comandos do controle. Só muda o que for informado e devolve o estado depois do ajuste. |
| `mostrar_regiao` | `recorte`, `segundos` (1 a 60, padrão 5) | Retângulo amarelo na TV, para o usuário posicionar a peça antes da captura. |
| `foco_assistido` | `ligar`, `recorte` (vazio = centro) | Liga ou desliga a barra de nitidez na TV. Devolve a nitidez atual e a máxima. |
| `tirar_foto` | `inteira`, `recorte`, `realce`, `girar`, `ampliar`, `quadros` | Foto na placa aberta, como o botão do microscópio. Com processamento, a galeria guarda a foto processada (e a cópia em `dados\galeria`), e o quadro inteiro sem processamento fica em `.originais`. |
| `anotar` | `placa`, `arquivo`, `texto`, `x`, `y` | Nota de texto num item. Com `x` e `y` (0 a 1), cria um pino na foto e liga a nota a ele. Aparece na galeria da estação como as notas do controle. Pino só em foto. |
| `editar_nota` | `placa`, `arquivo`, `nota`, `texto` | Troca o texto da nota (1, 2...), mantendo o pino e o áudio original. |
| `apagar_nota` | `placa`, `arquivo`, `nota` | Apaga a nota e o áudio dela. O pino sai junto se nenhuma outra nota usa ele, e as notas seguintes sobem um número. |
| `usar_placa` | `nome` | Abre a placa (cria se não existir). |
| `listar_placas` | — | Placas com a contagem de fotos, vídeos e anotações. |
| `itens_da_placa` | `placa` | Itens com pinos e notas, e a data de criação ("data desconhecida" quando a box ainda estava sem hora). |
| `ver_item` | `placa`, `arquivo`, `original`, `mostrar_pinos` | Puxa a foto da galeria e mostra, com os pinos numerados desenhados. |
| `baixar_nota` | `placa`, `arquivo`, `nota` | Baixa o WAV de uma nota de voz. |
| `escrever_na_tv` | `mensagem` | Aviso na tela por alguns segundos (até 80 caracteres). |
| `registro_da_placa` | `placa` | README da placa: itens com notas e leituras com IA, e o registro de tudo, inclusive o que foi apagado. |

**Parâmetros do `capturar` e do `tirar_foto`**, aplicados no PC nesta ordem:
- `inteira`: `false` = como está na tela (zoom e brilho). `true` = quadro inteiro da câmera, sem zoom nem brilho (na `tirar_foto`, o mesmo quadro que a estação guarda em `.originais`). Nos dois casos, o quadro vem na orientação da estação.
  - **A fonte muda as medidas:** com brilho 65, a tela soma ~42 níveis ao PNG (medido na mesma região: mediana 89 pela tela e 47 pelo quadro inteiro, com 0% e 8,7% de pretos). Com zoom acima de 1x, o mesmo recorte também enquadra regiões diferentes nas duas fontes. Por isso a primeira linha da resposta de `capturar`, `tirar_foto` e `medir` diz a fonte (`fonte: tela (zoom 1.0x, brilho 65)` ou `fonte: quadro inteiro`).
  - `mostrar_regiao` e `foco_assistido` usam sempre as coordenadas da tela.
- `quadros`: 1 a 8. Com mais de um, cada quadro é alinhado ao primeiro por correlação de fase (`cv2.phaseCorrelate` com janela de Hanning, deslocamento subpixel e `warpAffine` Lanczos), e depois sai a média, que tira o ruído do sensor. O texto traz o maior deslocamento encontrado. Cada quadro custa ~1 s pelo ADB (0,8 s são o ffmpeg na box gerando o PNG); 3 quadros levam ~4 s. A média do `capturar` é salva em `<nome>-media<N>.png`.
- **Medidas:** saem do quadro (ou da média) na região do `recorte`, antes do realce e da ampliação, para que sejam comparáveis com o `medir`.
- `recorte`: `"x0,y0,x1,y1"`, relativos de 0 a 1 no quadro como veio da box (o mesmo sistema dos pinos e da tela). Recortes menores que 8 px são recusados.
- `realce`: `true` aplica CLAHE (`clipLimit` 2, grade 8x8) só na luminância (L do Lab), para subir o contraste local sem mexer na cor.
- `girar`: 0, 90, 180 ou 270 graus, no sentido horário, como o `girar` da estação.
- `ampliar`: fator de 0,1 a 8, com Lanczos. O lado maior fica limitado a 1568 px, porque acima disso a API reduz a imagem antes de o modelo ver. O texto da resposta informa o fator aplicado.

**Fluxo sugerido para ler a marcação de um componente:**
1. `mostrar_regiao` no chip, para o usuário centralizar a peça. Se precisar, `foco_assistido` na mesma região, e o usuário foca olhando a barra na TV.
2. Zoom óptico do microscópio até a linha de interesse ocupar o quadro, porque a câmera só tem 640x480.
3. `medir` e `ajustar` (zoom e brilho) até a nitidez parar de subir e os saturados ficarem perto de 0%. Se aparecer "saturado, baixe a luz", o problema é a iluminação e não o brilho, que só desloca o Y depois da câmera.
4. `capturar` com `recorte` no chip, `quadros` 3 a 4 (com a peça parada), `girar` para deixar o texto na horizontal, `ampliar` e, se o contraste estiver baixo, `realce`.
5. Para guardar: `tirar_foto` com os mesmos parâmetros e `anotar` com a leitura.
6. Se algum caractere continuar duvidoso: `localizar_marcacao` para o recorte da linha e `super_resolucao` nele. A TV pede o OK, conta 3-2-1 e o usuário dá um toque leve na bancada durante a rajada.

#### Super-resolução por vários quadros (o "DLSS" da estação)

É a parte do DLSS que traz detalhe real: vários quadros, cada um com a peça deslocada uma fração de pixel, juntados numa grade mais fina. Não há rede neural que invente detalhe a partir de um quadro só, porque isso é perigoso para ler marcação (um "8" borrado pode virar um "B" nítido).

- **Disparo pelo usuário** (`espera_botao`, padrão): a rajada fica armada na TV, **sem prazo**, com "Aperte OK quando estiver pronto · VOLTAR cancela". OK, VERDE ou o botão do microscópio disparam; VOLTAR, HOME ou VERMELHO cancelam. Depois do OK vem uma contagem 3-2-1 e a coleta.
  - Uma chamada do MCP espera o OK por até 40 s (`ESPERA_CHAMADA_S`), porque o cliente corta chamadas longas. Sem OK nesse tempo, ela responde "armada" e a rajada continua na TV. A próxima chamada com o mesmo recorte, quadros e passo só busca o resultado (se o OK já veio, sai em ~6 s).
  - Um pedido com outros parâmetros troca a rajada armada. Se a estação reiniciar com uma rajada armada, a chamada seguinte avisa.
- **Retorno do toque na TV:** durante a coleta, a box mede o deslocamento da região em cada quadro novo contra o primeiro (perfis de coluna e linha em meia resolução, ~6 ms por quadro) e mostra "toque: leve demais", "bom" ou "forte demais" com o máximo em px. O veredito vai também para o `.json` e para a resposta. Faixa boa, provisória: de 1 a 5 px (`TOQUE_LEVE` e `TOQUE_FORTE` na box).
- **Box:** guarda os quadros crus do vídeo ao vivo (NV12, já girados, um a cada `passo`) em `/run/rajada.raw`, mais `/run/rajada.json` (tamanho, tempos, toque). São 24 quadros com passo 3 em ~2,4 s de coleta.
- **Tempo:** `estimar=true` devolve só a previsão. Medido com 24 quadros, 2x, região de 192x192: rajada ~5 s depois do OK (contagem, coleta e pull) e processamento ~5 s. A resposta traz o previsto e o medido.
- **PC** (`ferramentas\mcp\superres.py`):
  1. **Registro** contra o primeiro quadro (o mais perto do momento em que a região foi escolhida). Primeiro, a correlação de fase no quadro inteiro reduzido dá o deslocamento grosso. Acima de 8 px (meia margem), a janela da região acompanha a peça, presa dentro do quadro, para a região não sair do enquadramento. Depois, ECC euclidiano (translação e rotação, subpixel) na região. Quadros com correlação abaixo de 0,80 são descartados, e os quadros em que a própria região saiu do quadro são contados à parte. No teste sintético, o erro foi de no máximo 0,05 px.
  2. **Reconstrução:** cada pixel de cada quadro é carimbado (bilinear) na posição dele na grade fina, e a convolução normalizada gaussiana (σ = 0,3·fator) preenche entre as amostras.
  3. **Retroprojeção iterativa** (30 iterações): simula cada quadro a partir da estimativa e devolve o erro para a grade. Ela só converge para o que os quadros mostram.
  - A luminância passa pela super-resolução, e a cor vem da média alinhada ampliada.
- **Borrão suposto de 0,4·fator, fixo.** O borrão real da câmera (pixel, óptica e nitidez interna) não pode ser medido pelos próprios quadros: uma imagem mais nítida com borrão maior gera os mesmos quadros. Uma validação cruzada para escolhê-lo foi testada e errava nos dois sentidos. Supor borrão maior que o real cria halos que parecem traço, e menor só deixa a imagem menos nítida, por isso o valor é conservador.
- **Cobertura de fase:** fração das fator×fator posições de fração de pixel ocupadas pelos quadros. Parado dá 25% em 2x, e o ganho fica só de ruído e nitidez. Abaixo de 50%, a resposta pede o toque na bancada.
- **Peça escorregou:** acima de 5 px de deslocamento, a resposta avisa para conferir se a região inteira ficou na imagem.
- **`comparar`:** `lado` põe o Lanczos de um quadro ao lado (dobra a imagem), e `faixa` põe só o terço do meio do Lanczos embaixo. A resposta traz sempre a nitidez das duas.
- **Validação sintética**, com verdade conhecida: texto de marcação, 24 quadros, ruído σ 1,5 e PSNR contra a verdade.

  | Caso | Lanczos de 1 quadro | Super-resolução | Ganho |
  |---|---|---|---|
  | Parado, 2x | 24,18 dB | 27,33 dB | +3,2 dB (ruído e nitidez) |
  | Tremor ±1,5 px, 2x | 24,18 dB | 28,80 dB | +4,6 dB |
  | Tremor ±0,3 px, 2x | 24,18 dB | 28,73 dB | +4,6 dB |
  | Tremor, só 8 quadros, 2x | 24,18 dB | 28,23 dB | +4,1 dB |
  | Borrão real 30% menor que o suposto | 25,27 dB | 26,49 dB | +1,2 dB |
  | Borrão real 55% maior que o suposto | 22,40 dB | 23,74 dB | +1,3 dB |
  | Tremor, 3x | 23,31 dB | 26,31 dB | +3,0 dB |

  Nenhum caso ficou abaixo do Lanczos. Na imagem, "2115H31" e "BB8 0O", ilegíveis no Lanczos, ficam legíveis e sem halo. O `--teste` repete uma versão curta (12 quadros) e falha se o ganho com tremor cair abaixo de 2,5 dB ou não passar o do quadro parado.
- **Na câmera real** (2026-11-27, magnético HULYN 18OE-07NL, 24 quadros, 2x):

  | Toque medido | Veredito na TV | Cobertura de fase | Quadros usados |
  |---|---|---|---|
  | 0,0 a 0,1 px (sem toque) | leve demais | 25% | 24 de 24 |
  | 2,4 px | bom | 100% | 24 de 24 |
  | 4,5 px | bom | 75% | 24 de 24 |
  | 5,6 px | forte demais | 75% | 24 de 24 |

  Sem movimento, o resultado é a média, com menos ruído e um pouco mais nítido. Com o toque na faixa, os traços do "0" e do "7" ficam contínuos e sem halo. A faixa de 1 a 5 px ainda depende de mais testes de bancada com o toque da mão.
- **Coordenadas:** o recorte é no quadro inteiro (igual à tela com zoom 1). Com zoom na tela, a resposta avisa que o recorte não segue o zoom.

#### `localizar_marcacao` (`ferramentas\mcp\marcacao.py`)

- **Chip:** maior região quase retangular (preenchimento ≥ 70%, área ≥ 2% do quadro) escura e de cor longe da dominante, que é a da máscara da placa. Quando o chip enche o quadro, a cor dominante passa a ser a dele, e então vale só o escuro. Uma região que toca as quatro bordas é a cena, não um chip.
- **Chip não isolado** (por exemplo, o magnético HULYN em zoom óptico, com a máscara entre os pinos tão escura quanto o topo do chip): as linhas são procuradas no quadro inteiro, e a resposta diz isso.
- **Linhas:** top-hat branco e Otsu dão os traços claros, e o perfil de projeção nas duas direções dá a orientação (a de faixas mais marcadas). Cada faixa acima de 20% do máximo é uma linha, partida num vale interno abaixo de metade do menor pico vizinho (linhas próximas ou chip um pouco inclinado).
- **Fileira de pinos:** faixa colada na borda do chip (menos de 1,5 espessura). Sem chip isolado, faixa perto da borda do quadro (menos de 2 espessuras) e mais fina que 60% da linha mais grossa. A resposta marca essas faixas como "pode ser a fileira de pinos".
- No HULYN real, saem as 3 linhas (HULYN, 18OE-07NL, 2243) e as 2 fileiras de pinos marcadas.

### Ferramentas de IA: aumento de qualidade, leitura pelo Claude e README das placas (2026-11-28)

"Com IA" é o nome que o Arthur escolheu para o menu.
- **Aumentar qualidade:** é a reconstrução por vários quadros descrita acima (super-resolução), sem rede neural. O resultado só mostra o que os quadros têm.
- **Analisar:** é a leitura da marcação pelo Claude (Claude Code sem janela, no PC), com a certeza de cada linha e os caracteres duvidosos.

- **MENU "Ferramentas de IA"** (no ao vivo e na foto da galeria) abre um submenu com "Aumentar qualidade com IA" e "Analisar com IA". VOLTAR volta ao MENU de cima.
  - **No ao vivo:**
    - as duas opções ligam o assistente de foco (a barra de nitidez, que roda na box e não gasta tokens) e mostram "foque pela barra · OK fotografa · VOLTAR desiste";
    - zoom e mover continuam valendo para enquadrar;
    - OK, VERDE ou o botão do microscópio tiram a foto, e VOLTAR, HOME ou VERMELHO desistem, sem prazo;
    - o assistente desliga no fim, a não ser que já estivesse ligado antes;
    - depois da foto, "Aumentar" cria a ordem quando a rajada fica gravada, e "Analisar" cria a de aumento (se houver rajada) e a de leitura.
  - **Na galeria:** "Aumentar" vale para foto com rajada, sem ordem viva, que ainda não é a `_ia`. "Analisar" vale para qualquer foto, inclusive a `_ia`. Numa foto com rajada e ainda sem `_ia`, ele pede antes o aumento, e a leitura espera.
  - **Opção indisponível:** aparece apagada, com o motivo à direita. OK nela mostra o motivo.
  - **"Analisar" só com o PC atendendo.** "Aumentar" pode entrar na fila com o PC desligado, e o aviso diz que o pedido espera o PC.
- **Estado do PC na box** (`pc` em `/run/estacao.estado`):
  - **`cabo`:** `/sys/class/udc/*/state` igual a `configured`.
  - **`oficina`:** sinal de vida `oficina_viva claude=0|1 hora=<epoch>`, que a Oficina manda pelo FIFO a cada 3 s, sem log. Passa a `false` depois de 10 s sem sinal.
  - **`claude`:** o executável `claude` foi achado no PC.
  - **Relógio:** se ainda não vale (box religada), a box acerta pela hora do sinal.
  - **Motivos, em ordem:** "PC não conectado (cabo USB)", "Oficina fechada no PC", "Claude indisponível no PC".

- **Rajada junto com cada foto (box, `ferramentas\scripts\rajadas.py`):**
  - Ao tirar a foto, uma thread junta os 24 quadros seguintes do ao vivo (NV12, já girados, ~0,8 s) sem atrasar a foto. Medido com a coleta junto: foto em 1,15 a 1,22 s.
  - Grava `<placa>/.rajadas/<base da foto>.nv12.gz` (zlib nível 1) e `<base>.json`, com `n`, `w`, `h`, `formato`, `t`, o toque (`max_px`, `veredito`) e a tela no momento da foto (`recorte`, `brilho`, `rotacao`, `dims`).
  - A TV mostra por 2 s o veredito do toque, por exemplo "Rajada: toque bom (2.4 px)".
  - Ficam sem rajada: vídeos, fotos tiradas com a rajada do `super_resolucao` armada ou coletando, e fotos com menos de 1 GB livre em `/mnt/fotos` (a TV avisa uma vez).
  - Se a foto falha, a rajada é descartada. Uma foto nova durante a coleta encerra a anterior com os quadros que ela já tem.
  - Espaço: 8,3 MB por rajada (média de 4). Com 10,8 GB livres, cabem ~1300.
  - A pasta `.rajadas` fica dentro da placa, então renomear ou apagar a placa leva as rajadas junto. Apagar a foto apaga a rajada e as ordens dela (`placas.remove_midia`).
- **Ordem de serviço (box, `ferramentas\scripts\fila.py`):**
  - **Arquivo:** `/mnt/fotos/.fila/<id>.json` (id de 13 dígitos, em ms), com `tipo` (`aumento` ou `analise`; uma ordem antiga sem tipo vale como aumento), `placa`, `foto`, `fator` (2), `criada`, `atualizada` e `estado`. Fica na eMMC e sobrevive a desligar a box.
  - **Limite:** uma ordem viva de cada tipo por foto.
  - **"Apagar rajada"** (no MENU da foto): pede OK de novo em até 4 s (o MENU reabre já na opção). Apaga também a ordem de aumento que ainda está na fila. Com o aumento em processamento, a opção não aparece.
  - **Estados:** `na_fila` → `processando` → `pronto` ou `erro` (com `motivo`). Só a box grava os arquivos. O PC muda o estado pelo FIFO, com `ordem_pega`, `ordem_pronta` e `ordem_erro`. Uma ordem em `processando` sem notícia por 10 min volta para `na_fila` (a box confere a cada 30 s).
  - **Na TV, bolinha na miniatura da grade:** cinza na fila, laranja processando, verde pronta, vermelha erro. Mostra a ordem viva mais recente, senão a última.
  - **Na TV, cabeçalho da foto:** o estado do aumento ("· na fila", "· processando", "· melhorada", "· erro: <motivo>") e o da leitura ("· leitura na fila", "· lendo com IA", "· lida com IA", "· erro na leitura: <motivo>").
  - **Custo na tela:** a fila só é relida quando a pasta muda (17 ms). Os selos de 30 fotos custam 1,7 ms por desenho (mediana, medido na box).
- **Resultado (box):**
  - `ordem_pronta <id>` lê `/data/oficina-resultado.png` e `.json` e confere que é um PNG de até 4096 px.
  - Grava o item novo `<base da foto>_ia.png` na mesma placa, com uma nota de texto automática, por exemplo "Aumento de resolução 2x · 24/24 quadros · cobertura 25% · 8 s". A TV avisa "Foto 0012 melhorada · 8 s".
  - A foto e o `.originais` dela ficam intactos. Pedir de novo troca o `_ia.png` e a nota.
  - A rajada não sai sozinha, só pelo MENU.
- **Leitura com IA:**
  - **No PC:** a Oficina pega a ordem de análise (só depois que o aumento da mesma foto terminou). Ela puxa a `_ia.png` se existir, senão a própria foto, e roda o Claude Code sem janela (`nucleo\analise.py`):
    - `claude -p "<prompt>" --output-format json --tools Read --allowedTools Read --setting-sources "" --strict-mcp-config --disable-slash-commands --no-session-persistence`;
    - roda na pasta de trabalho só com `imagem.png`, sem plugins, hooks nem MCP, com limite de 180 s;
    - usa a assinatura do Arthur. `--bare` não serve, porque exige chave de API.
  - **Prompt:** pede só JSON, `{"linhas": [{"texto", "certeza": "alta|media|baixa", "duvidosos"}], "componente", "observacoes"}`, sem completar o que estiver cortado.
  - **Validação:** a Oficina valida a leitura com as mesmas regras da box (`placas.valida_analise`):
    - até 8 linhas de até 80 caracteres, e a certeza é obrigatória;
    - os textos longos são cortados numa palavra inteira, com "…".
  - **Envio:** a leitura vai para `/data/oficina-analise.json`, com `imagem_lida`, `modelo`, `segundos`, `tokens_entrada`, `tokens_saida`, `custo_usd` e `quando`. Depois a Oficina manda `ordem_pronta`.
  - **Erros:** Claude ausente, fim do tempo, `is_error` (login vencido, sem internet) ou resposta sem JSON viram `ordem_erro` com o motivo.
  - **Na box:** `ordem_pronta` de análise confere o arquivo (até 64 KB) e chama `placas.adiciona_analise`:
    - o registro completo entra em `analises` no `.anot.json` do item pedido;
    - a nota "Leitura com IA: L1 / L2 (?) / L3" entra na lista de notas (com "(?)" depois das linhas de certeza baixa);
    - uma linha entra no registro da placa;
    - a TV avisa "Leitura 0012: …".
  - **Medido** (IC Plus IP101GR, lido certo): pedido no ao vivo → foto e rajada 3 s → aumento 8 s → leitura 15,7 s (~10 mil tokens de entrada, quase todos de cache; ~1 mil de saída; US$ 0,055 equivalentes na assinatura; `claude-opus-5-5`). Leitura de uma `_ia` pela galeria: 13 s.
- **README de cada placa** (`placas.py`, escrito pela box, funciona com o PC desligado):
  - **`<placa>/.registro.log`:** uma linha por evento, `AAAA-MM-DD HH:MM  texto`, nunca reescrita. Sem hora válida, a data sai como `(sem hora)`.
  - **`<placa>/README.md`:** refeito a cada evento. Tem o cabeçalho (data de criação e contagem de fotos, melhoradas e vídeos), "Itens" (cada item com as notas e a última leitura com IA, com certeza, duvidosos, componente e observações; a `_ia` aparece debaixo da original; se a imagem lida foi apagada, a leitura marca "(apagada)") e "Registro" (o log inteiro).
  - **Eventos:**
    - placa criada, renomeada ou apagada;
    - foto tirada e rajada guardada (com o toque);
    - vídeo gravado;
    - nota adicionada, editada ou apagada;
    - foto girada;
    - aumento e leitura pedidos, prontos ou com erro;
    - rajada apagada;
    - item apagado, com as notas e a leitura que ele tinha.
  - **Placas antigas:** a estação, ao iniciar, dá a uma placa sem registro a linha "registro iniciado (N fotos, M melhoradas com IA e K vídeos)".
  - **Escrita concorrente:** a estação escreve de várias threads, por isso há uma trava (`RLock`) em volta do registro e do README.
  - **No chat:** a ferramenta `registro_da_placa` do MCP devolve o README, para achar a informação de novo depois.
- **Oficina (PC, `ferramentas\oficina`, projeto uv com `.venv` próprio):**
  - **Atalho `Oficina` na área de trabalho**, criado por `criar-atalho.ps1` com o ícone `icone.ico`. Abre a janela (`janela_app.py`: pywebview com o HTML embutido e `js_api`, sem servidor HTTP), que já começa a atender a fila. O `netstat` não mostra nenhuma porta do processo.
  - **Uma instância só,** pela trava `%LOCALAPPDATA%\Oficina\oficina.trava`. Abrir de novo não faz nada.
  - **A janela mostra:**
    - a box ligada ou desligada (consultada a cada 3 s);
    - a fila e a ordem em processamento, com a camada atual;
    - as prontas da sessão (até 20):
      - **aumento:** antes e depois lado a lado, quadros usados, cobertura e tempo. O "antes" é o primeiro quadro da rajada, com o mesmo recorte e o mesmo brilho da tela;
      - **leitura:** o texto lido e a imagem lida.
  - **Sem janela:** `.venv\Scripts\python oficina.py --atender` (até Ctrl+C) ou `--uma` (uma ordem e sai).
  - **Ciclo:**
    1. A cada 3 s, pelo ADB, procura a ordem mais antiga na fila e manda `ordem_pega`. Uma leitura cuja foto ainda tem um aumento vivo espera. Uma thread à parte manda o sinal de vida a cada 3 s, mesmo durante o processamento.
    2. **Aumento:** puxa a rajada e filtra, envia o PNG e o relatório e manda `ordem_pronta`.
    3. **Leitura:** puxa a imagem, roda o Claude, envia a leitura e manda `ordem_pronta`.
    - Se a rajada sumiu ou a peça mexeu demais, manda `ordem_erro` com o motivo. Se o cabo cai no meio, a ordem fica como está e volta para a fila pela regra dos 10 min.
    - Os arquivos de trabalho ficam em `%LOCALAPPDATA%\Oficina\trabalho\<id>`.
- **Filtro em camadas** (`nucleo\filtro.py`, sobre `ferramentas\mcp\superres.py`):
  - Trabalha na região que a tela mostrava na foto, menos 16 px em cada borda do quadro, porque o registro descarta os quadros deslocados para fora da caixa.

  | Camada (nome na janela) | O que faz | Zoom 1× (sai 896×1216) | Zoom 2× (sai 480×640) |
  |---|---|---|---|
  | alinhar | registro (correlação de fase + ECC) e descarte | 0,46 s | 0,18 s |
  | reconstruir 2x | convolução normalizada e retroprojeção (30 iterações) | 6,48 s | 1,77 s |
  | cor | cor da média alinhada | 0,10 s | 0,03 s |
  | polir | CLAHE suave (1,5) e nitidez leve na luminância, depois o brilho da tela | 0,03 s | 0,00 s |
  | **ordem inteira, com o ADB** | | **8,0 s** | **2,9 s** |

  - Com menos de 4 quadros usados, a ordem termina em erro ("a peça saiu do enquadramento" ou "a peça mexeu demais").
  - A reconstrução calcula os índices e os pesos da grade uma vez por quadro (`superres._carimbos` e `_soma`) e usa ~400 MB de RAM no PC em zoom 1×.
- **Toque:** vale o mesmo da `super_resolucao`. Sem movimento, a cobertura fica em 25%, e o ganho é só de ruído e nitidez. O controle remoto não mexe a peça; o tremor vem do botão do microscópio, apertado com a mão.
- **Testes:** em `ferramentas\oficina`, `.venv\Scripts\python -m pytest -q`. São 145 testes: fila com os dois tipos, rajadas, ganchos, registro e README das placas, validação da leitura, filtro, atendente (aumento e leitura), leitor com um `claude` falso e a API da janela.
- **SHA256 dos arquivos:**

  | Arquivo | SHA256 |
  |---|---|
  | `ferramentas\scripts\estacao.py` | `e955de64047a9b8f1e27b49e4e9159179e95057a85a9971d6387f62f4d01e12a` |
  | `ferramentas\scripts\placas.py` | `46e0841dfcfdee77d51307042ec4c9fcde94bca6662a90f2a85759247b97a3d5` |
  | `ferramentas\scripts\rajadas.py` | `da171038cc148fb3a8c70b4e7e396020d9ec3e894c7ebe7011fda41058ef16c0` |
  | `ferramentas\scripts\fila.py` | `3dc04aac8a0011e3157f1d6af3cc28f7be0204c98760b36b19c089d7b6f257be` |
  | `ferramentas\scripts\mapa_botoes.py` | `87f72ee830094922cfdfa80150ebfd6fc7d052f520d8600ee90a6d3696de6332` |
  | `ferramentas\scripts\teclado.py` | `cd69d28681c67a41b0710f64355dac006e98f66ce2fb9c044588f83438020f2d` |
  | `ferramentas\scripts\tela.py` | `696171d5d00776d6f8791b7d6a6f477ccaf08a1771077d15ab3242d30d0c3d5f` |
  | `ferramentas\scripts\disp_layer.py` | `4d88f0d12090678a02cadc83921d1ba8e86b718c6ada68c93622e8e6bca3577f` |
  | `ferramentas\scripts\captura_tela.ps1` | `e884703e9259d787ef5935dc89ad7c2e7afedbc63890268a53b3c2b2c0d9ce29` |
  | `ferramentas\estacao\rootfs\etc\estacao\botoes.json` | `25add8ed1f8a597046dc8aa69406a72dea3b90538b7f68087482438c0ef70cca` |
  | `ferramentas\estacao\rootfs\etc\rc.adbd` | `c2c8126515637891164fec1086cd578794edcaaac3499cb9a686c55aab494fcd` |
  | `ferramentas\estacao\rootfs\usr\local\bin\galeria-json` | `d83fe8eb3cea534e909fbf68282d1c936dd5f83178da3b1dc41610daa5e0928e` |
  | `controle\mapa-botoes.xlsx` | `3f367c12c521acf5734ae37c47e3c85879bc0776f95b2d1a6f8fd9401e22870c` |
  | `ferramentas\mcp\superres.py` | `a71956d63bdaf9c57c4674b727138f25774d8c900c66b6264f3d7dd3ef5de7f7` |
  | `ferramentas\mcp\estacao_mcp.py` | `8155ea9b6f5e6f40b089e0323db8376516fa69330cd68b06390ab1f97a084d53` |
  | `ferramentas\testes\bateria_box.py` | `1021faa423518fc4149f8e9893686ad1b6869a9b49631c686c5744528bcf18cd` |
  | `ferramentas\oficina\oficina.py` | `87de45855c51846b71f4507bac42b1711b7129d36348c5df8bb6aa4429eef802` |
  | `ferramentas\oficina\janela_app.py` | `ce99743ea9a3ca4769dfb2ce4c99b18ab9f433fdda97a7b219d11ca7bd8ff704` |
  | `ferramentas\oficina\nucleo\__init__.py` | `9c45b3793a8c9c38877ecc5e0a6fda123f9ca5ed0f9a96bd1df8824bcc07636e` |
  | `ferramentas\oficina\nucleo\analise.py` | `56da9a450963d5e7da2c871075bfb1388735f8f3e3eb368e5554c83fe2b83847` |
  | `ferramentas\oficina\nucleo\atendente.py` | `64dee89f8bf76f252118b4066eb1c4ef8e6d9db05956cffc29bac8022d3cb57e` |
  | `ferramentas\oficina\nucleo\box.py` | `31c811aad8e13d4df9997e31e263e520d31494053438dbddd04df9fb99533b58` |
  | `ferramentas\oficina\nucleo\filtro.py` | `5fe3d0568217f7b8c46d4881186b0de7dad3f3846507e816f0bce006310b3915` |
  | `ferramentas\oficina\nucleo\trava.py` | `ff42088880e824d956aee9593c5737bfabfa978bddf7048ed26633a30a484e39` |
  | `ferramentas\oficina\janela\api.py` | `7f8bbf213e0de8b530974f128ae50448ef1d7e27118dcbb5e5e1e31da2765526` |
  | `ferramentas\oficina\janela\ui\index.html` | `11da94bc17079cb30d02f37b80a8de6f81d006646b4e299dc69c2990ca859151` |
  | `ferramentas\oficina\janela\ui\app.css` | `b0f54e73e0e0e973d8dab8ef7ca3daee3216cbafa7bc9ce5009f6d4dc6cf124c` |
  | `ferramentas\oficina\janela\ui\app.js` | `932e9671fda5495aafdf231b21f97abe9683670f45e695798732c78fc05a3c78` |
  | `ferramentas\oficina\icone.ico` | `0c38915e1b6e97056a15a9cb8cb320dfb295c199d077885776b9a34036a3434e` |
  | `ferramentas\oficina\criar-atalho.ps1` | `05eedbfe957f73d32aa04922a705d38f25c4691b1a887445a552398597215b1b` |
  | `ferramentas\oficina\pyproject.toml` | `31b756ba8cce80f73dc67e08d40da0b22976f9759aed61ef23edd3cf8a87a2e2` |
  | `ferramentas\oficina\uv.lock` | `6bd030c97002aee9fb93751aaa469cebed1e4f6cdf411d387f8f596db080acb5` |

- **Dependências da Oficina,** todas do PyPI (`files.pythonhosted.org`), com Python 3.14.7. O `uv.lock` guarda os hashes, e o `uv sync` confere cada um.

  | Pacote | Versão | Arquivo | SHA256 |
  |---|---|---|---|
  | bottle | 0.13.4 | `bottle-0.13.4-py2.py3-none-any.whl` | `045684fbd2764eac9cdeb824861d1551d113e8b683d8d26e296898d3dd99a12e` |
  | cffi | 2.1.1 | `cffi-2.1.1-cp314-cp314-win_amd64.whl` | `3222ba5d678f80a030e6afbcc33dc1ae5cb45facabb61cee2c7016b8432fde48` |
  | clr-loader | 0.3.1 | `clr_loader-0.3.1-py3-none-any.whl` | `cbad189de20d202a7d621956b0fc38049e13c9bf7ca2923441eff725cd121aa1` |
  | colorama | 0.4.6 | `colorama-0.4.6-py2.py3-none-any.whl` | `4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6` |
  | iniconfig | 2.3.1 | `iniconfig-2.3.1-py3-none-any.whl` | `9121e2c1fdb355232495be3194c8dfe87ccc2d5dee45947b78e68f499790d7a7` |
  | numpy | 2.5.5 | `numpy-2.5.5-cp314-cp314-win_amd64.whl` | `20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710` |
  | opencv-python-headless | 5.1.0.95 | `opencv_python_headless-5.1.0.95-cp37-abi3-win_amd64.whl` | `2fd11ce2e88feb28869ad5762a31546ce0062e7c55c130c425ccd3918a19e4fa` |
  | packaging | 26.4 | `packaging-26.4-py3-none-any.whl` | `81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2` |
  | pillow | 13.0.0 | `pillow-13.0.0-cp314-cp314-win_amd64.whl` | `f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a` |
  | pluggy | 1.7.0 | `pluggy-1.7.0-py3-none-any.whl` | `7dd7b0d8832ba3cb632c306926ded123429211b83641b35dc5c41ad2d34f9bec` |
  | proxy-tools | 0.1.0 | `proxy_tools-0.1.0.tar.gz` (só código-fonte; o uv monta a roda) | `ccb3751f529c047e2d8a58440d86b205303cf0fe8146f784d1cbcd94f0a28010` |
  | pycparser | 3.12 | `pycparser-3.12-py3-none-any.whl` | `a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e` |
  | pygments | 2.21.0 | `pygments-2.21.0-py3-none-any.whl` | `2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9` |
  | pytest | 9.2.0 | `pytest-9.2.0-py3-none-any.whl` | `07acdcf88ec174f907dc01af70bf52d49b014bbab03faeeade31c96b18c2e588` |
  | pythonnet | 3.2.1 | `pythonnet-3.2.1-cp311.cp312.cp313.cp314.cp315-none-any.whl` | `dd5668b74b0c903d9a24e1ba86f728fc490f8e919d56b3c24bf06739b9ee2b7f` |
  | pywebview | 6.2.1 | `pywebview-6.2.1-py3-none-any.whl` | `9d07275f53894ab4d5e2e0e996227193e7187dec276d9b624dccbce029216b46` |
  | typing-extensions | 4.16.0 | `typing_extensions-4.16.0-py3-none-any.whl` | `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8` |

### Tela: orientação do monitor, formato de vídeo e monitor (2026-12-01)

- **MENU → "Tela"** (no ao vivo; o nome interno é `monitor`, porque `tela` é a ação de ligar e desligar a imagem):
  - **Orientação:** OK passa para a próxima: horizontal → vertical → horizontal reversa → vertical reversa. Os graus contam o giro do monitor no sentido horário (0, 90, 180 e 270).
  - **Formato:** abre a lista com "automático" e os modos do driver (480p a 2160p30). Os que o EDID diz que o monitor aceita aparecem com ✓.
  - **Cor** (RGB ou YUV444) e **faixa** (limitada ou completa): OK alterna.
  - **Detectar monitor:** relê o EDID e mostra o nome e a resolução nativa, por exemplo "LG ULTRAGEAR · nativo 1920×1080 144 Hz", ou "O monitor não informou resoluções".
  - Os rótulos do submenu mostram o valor em uso, por exemplo "Orientação: vertical" e "Formato: 1920×1080 60 Hz · auto".
- **Confirmação em toda troca:** aparece no centro "Manter esta tela? OK mantém · VOLTAR volta", com a contagem.
  - Sem o OK, volta sozinha à anterior em 15 s.
  - Só o OK (ou `monitor confirma` pelo PC) grava em `/etc/estacao/config.json`, na chave `tela`: `{"orientacao": 0, "modo": "auto", "cor": "auto", "faixa": "auto"}`.
  - A orientação não troca com uma gravação de vídeo, uma rajada ou uma Ferramenta de IA armada.
- **Saída de emergência:** HOME cinco vezes em 3 s, em qualquer tela, com a mesma confirmação. Serve se a box subir num modo que o monitor de agora não mostra.
  - **Com EDID:** volta o formato (modo, cor e faixa) para o automático.
  - **Sem EDID** (o caso do adaptador VGA, em que o automático é o modo do boot): troca para o próximo modo de 1080p60 → 720p60 → 480p. Repetindo, dá para chegar num modo que o monitor mostre, mesmo com a tela preta.
- **Cor no automático:** vem do EDID. A box usa YUV444 só se o monitor declara YCbCr 4:4:4 na extensão CEA, e RGB nos outros casos. Um monitor sem a extensão é DVI e só entende RGB. Sem EDID, fica a cor do boot (YUV444).
- **A orientação não muda os arquivos:** fotos, vídeos, rajadas, pinos e regiões do PC continuam na orientação da imagem (o "girar" da imagem é outra coisa). Com o monitor em pé e a imagem em pé (480×640), o vídeo ocupa a largura toda.
- **Como funciona** (`ferramentas\scripts\tela.py`, puro e testado no PC):
  - **Interface:** é desenhada no tamanho lógico (1280×720 deitada, 720×1280 em pé) e girada pelo Pillow (`Image.transpose`) antes de ir para a camada, que é sempre 1280×720. O redesenho parcial (barra de foco e painel da rajada) gira só o pedaço e grava no retângulo físico (`tela.retangulo_fisico`).
  - **Vídeo:** todo quadro escrito na camada de vídeo é girado no mesmo ponto (`_escreve_video` → `tela.gira_nv12`: o plano Y como "L" e o UV como pares "LA", no Pillow, ~1 ms por quadro). Isso vale para o ao vivo, a foto da galeria, a reprodução de vídeo e a comparação.
    - A janela e o recorte do zoom vêm de `tela.janela_video`.
    - Medido: 29,9 fps nas quatro orientações.
    - Ao trocar de orientação, o último quadro exibido é regravado já girado, então a imagem congelada e a da comparação continuam na tela.
  - **Layouts:** todos usam `OV_W` e `OV_H`. Em pé:
    - o MENU mostra até 12 opções;
    - o teclado ocupa a largura toda;
    - a grade da galeria tem 2 colunas;
    - a ajuda tem uma coluna;
    - avisos e dicas quebram em linhas (`tela.quebra_linhas`).
  - **Contador:** o estado traz `fora_da_tela` (caixas desenhadas fora da tela, que deve ser 0).
  - **Formato de vídeo:** `disp_layer.le_dispositivo` e `aplica_dispositivo` (`DISP_DEVICE_GET_CONFIG` 0x15 e `SET_CONFIG` 0x14, estrutura `disp_device_config`).
    - A leitura na box devolve o que o boot configura: `[4, 10, 1, 0, 4, 257, 2, 2, 0, 8]` (HDMI, 1080p60, YUV444, faixa limitada).
    - A escrita lê, muda só modo, cor e faixa, e devolve a estrutura inteira.
    - Depois da troca, `xres`/`yres` seguem o modo, e as duas camadas são reconfiguradas.
  - **EDID** (`/sys/class/hdmi/hdmi/attr/edid`, 256 bytes com a extensão CEA): `tela.le_edid` dá o fabricante, o nome, o modo nativo e os VICs; `tela.escolhe_modo` escolhe o melhor modo do driver.
    - O monitor é lido na partida e quando o cabo HDMI volta (`rxsense` de 0 para 1, conferido a cada 2 s).
    - Com o formato em `auto` e um modo melhor para o monitor novo, a troca pede a confirmação.
  - **Monitores testados:**
    - **LG UltraGear direto no HDMI:** o EDID funciona (1920×1080 a 144 Hz, faixa de 60 a 144 Hz), e o automático escolhe 1080p60.
    - **Adaptador HDMI→VGA simples:** o EDID vem zerado, e o automático fica no modo do boot.
- **Print da tela:**
  - `captura_tela` (FIFO) grava `/run/tela.png` como a pessoa vê: o buffer de vídeo de verdade, desgirado (`tela.para_logico`), com a interface por cima.
  - `ferramentas\scripts\captura_tela.ps1` traz o PNG para `dados\capturas`.
  - É assim que os layouts são conferidos pelo PC.

### Como acessar e atualizar a box

- **Acesso:** cabo USB na porta OTG (primeiro a fonte, depois o cabo). Depois, `ferramentas\platform-tools\adb.exe shell "raiz '<comando>'"` (root). As aspas de fora são necessárias: sem elas, o que vem depois de um `;` roda fora do `raiz`. O Alpine fica em `/cache/alpine` (é a raiz `/` com a box rodando), e os scripts da estação ficam em `/root` e `/etc/rc.*`.
- **No Git Bash, use `MSYS_NO_PATHCONV=1`.** Sem isso, `/data/` vira `C:/Program Files/Git/data/`.
- **Atualizar a estação:** `adb push scripts/estacao.py /data/estacao.py` e depois `adb shell "raiz 'cp /data/estacao.py /root/estacao.py && pkill -f \"python3 /root/estacao.py\"'"`. O `microscopio.sh` reinicia em 2 s.
- O `adb shell` roda com PATH próprio, então chame os programas de `/usr/local/bin` pelo caminho completo.

### Placa no celular (EM ESPERA, para um update futuro)

A ideia: box → RJ45 → placa ESP32 com Ethernet → Wi-Fi com senha → navegador do celular, em duas redes separadas.

- **Placa escolhida:** JFL **ME-05 WB V2** (módulo Ethernet + Wi-Fi de central de alarme, PCI-527V0, 03/2023), com **ESP32-WROOM-32D**, PHY Ethernet com cristal, buck de entrada e botões BOOT/RESET.
- **Pinagem medida:**
  - A lata do módulo é o GND. A carcaça do RJ45 é isolada.
  - **CON1 = PROG**, com 4 pinos. O pino do lado do texto "PROG" é o GND. Os outros não vão direto ao módulo e devem passar por R6, R12 e R13.
  - **CON2 = CENTRAL:** p1 = + (vai direto ao C3, na entrada do buck), p4 = GND, p2 e p3 = dados.
  - No verso, perto do RJ45, há 6 pads de teste.
- **Próximo passo, quando sair da geladeira:**
  1. Alimentar pelo CON2 em 9 → 12 V, com limite de 150 mA.
  2. Ligar 3 fios ao ESP32-D devkit, que serve de conversor USB-serial pela COM5 (driver CP210x 11.5.0.417 instalado): GND na lata, TX0 no pino 35 do módulo, RX0 no pino 34. A ligação é reta, porque o chip do devkit fica parado com o EN no GND.
  3. Entrar em modo de gravação: segurar o BOOT, tocar o RESET e soltar o BOOT.
  4. Ler a placa **só para leitura**: chip, eFuses e cópia da flash. A cópia permite voltar ao firmware original.
- **Também disponível:** ESP32-S3 N16R8 (placa tipo S3-CAM, CH343 na COM4).

## Próximos passos (prioridade do Arthur, 2026-11-26)

0. **Tela: conferir na bancada.**
   - O monitor em pé de verdade: a legibilidade das letras em cada tela.
   - A volta automática da orientação sem apertar OK. Na bateria: `--so tela_orientacoes,tela_volta_sozinha`, sem tocar no controle.
   - O adaptador VGA com cada modo, e a cor RGB.
   **Ferramentas de IA: conferir na bancada.**
   - O desenho do submenu "Ferramentas de IA" e das opções apagadas com o motivo.
   - Os avisos na TV: "Na fila…", "Leitura 0012: …" e "PC não conectado (cabo USB)" com o cabo solto.
   - Uma foto real pelo botão do microscópio: toque "bom" e cobertura acima de 25%.
   - O selo e a bolinha na TV.
   - A Oficina atendendo com o cabo puxado no meio.
1. **TV box:**
   - Ajuda mais visual, com o desenho do controle gerado a partir de `mapa_botoes` (só código).
   - Testes do Arthur: áudio das notas pela P2, voz no barulho, mapa novo do controle.
   - Relógio sem energia: **congelado** até chegar um módulo RTC.
2. **Documentação:** este README. O post do projeto fica para o fim.
3. **App de bancada com IA** (repositório separado e público): uma página de anotações no estilo Notion por placa, mais um agente local que diagnostica e faz um relatório para o Claude ler quando chamado.
   - Decisões tomadas: layout com modos "Organizar" e "Bancada"; núcleo em Python com a tela web numa janela própria; MODs da comunidade; Ollama.
   - Próximo passo: o documento de visão geral.
4. **Placa no celular:** na geladeira (ver acima).

## Ferramentas no PC

- **Bateria de testes da box** (`ferramentas\testes\bateria_box.py`, só a biblioteca padrão). Em `ferramentas`, rode `oficina\.venv\Scripts\python testes\bateria_box.py`. As opções:
  - `--com-claude` inclui uma leitura real (~US$ 0,05 da assinatura);
  - `--sem-pc` pula o que precisa da Oficina;
  - `--so nome1,nome2` roda só alguns testes.
  - **O que ela faz:** usa a placa Teste-Bateria. No fim, volta a placa que estava aberta e manda a de teste para a lixeira. Cada teste confere o resultado em arquivo, estado ou log, sem olhar a TV.
  - **Os 28 testes:**
    - pytest e MCP `--teste`;
    - conexão, versões (md5 de 9 arquivos instalados contra o PC) e PC atendendo;
    - opções do MENU, rolagem com laço e submenu;
    - foco armado (cancelar e fotografar, com o aumento pela Oficina) e bloqueio do "Analisar" sem a Oficina, que é fechada e reaberta;
    - leitura com o Claude;
    - nota nova e edição pelo teclado (com acento e espaço);
    - README e registro, `galeria-json` e apagar pelo DEL 2x (com o registro das notas);
    - reconexão USB por software, rotação do log do `adbd` (com 1,2 MB de enchimento) e log da estação sem erros;
    - tela: as quatro orientações (print sem nada fora da tela e 29 fps ou mais), a volta sozinha em 15 s, a foto do mesmo tamanho com a tela em pé, a recusa com a Ferramenta de IA armada, a cor e o modo trocando e voltando, o EDID e a emergência com HOME 5x.
  - **Um OK no controle durante um teste de tela** confirma a troca e muda o resultado. A bateria percebe pelo log, restaura a tela e marca o teste como pulado.
  - **Resultado em 2026-11-28:** 20 ok e 1 pulado (sem `--com-claude`), em ~2,5 min. Com `--com-claude`, a leitura passou em 18,7 s.
  - **Testes de tela em 2026-12-01:** os 7 passaram, menos as 4 orientações e a volta sozinha, pulados por OKs no controle durante a rodada. Essas duas foram conferidas à parte (prints e fps), e a volta sozinha pela troca de cor.

- **Ambientes Python:**
  - `ferramentas\.venv-mcp`: servidor MCP.
  - `ferramentas\.venv-nlu`: treino da rede de voz, openpyxl, pyflakes.
  - `ferramentas\.venv-esp`: esptool 5.7.0 e pyserial.
  - `ferramentas\oficina\.venv`: Oficina (numpy, OpenCV, pywebview; ver "Ferramentas de IA").
- **Driver CP210x** 11.5.0.417, do Microsoft Update Catalog, com assinatura WHQL conferida. Fica em `ferramentas\drivers\cp210x\`. O site silabs.com bloqueia download automático.
- **Modelos do whisper** e do **RNNoise** (este testado e não adotado), com SHA256, em `ferramentas\whisper\` e `ferramentas\rnnoise\`.

- **Android platform-tools** (ADB), versão 37.0.3-16887417, baixado de `https://dl.google.com/android/repository/platform-tools-latest-windows.zip` em 2026-11-21.
  - SHA256 do zip: `89D108360A3BF2924D3BEA837239EDACCC22FD6FF5BEFD3787C4348A9FE4F09D`
  - Assinatura Authenticode de todos os `.exe` e `.dll`: válida, `CN=Google LLC`.
  - Local: `ferramentas\platform-tools\`

- **Certificados de teste públicos do AOSP** (branch `android10-release`), usados como referência para saber se o firmware foi assinado com test-keys. Local: `ferramentas\aosp-test-keys\`. SHA256 do certificado DER:
  - testkey (OTA): `A40DA80A59D170CAA950CF15C18C454D47A39B26989D8B640ECD745BA71BF5DC`
  - platform: `C8A2E9BCCF597C2FB6DC66BEE293FC13F2FC47EC77BC6B2B0D52C11F51192AB8`
  - media: `465983F7791F2ABEB43EA2CBDC7F21A8260B72BC08A55C839FC1A43BC741A81E`
  - shared: `28BBFE4A7B97E74681DC55C2FBB6CCB8D6C74963733F6AF6AE74D8C3A6E879FD`

## Como o ADB por USB foi liberado

Ajustes feitos pelo Arthur nas Opções do desenvolvedor:
- Verificação HDCP: nunca usar
- Desbloqueio OEM: ativado
- Depuração USB: ativada
- **USB0 debug mode: ativado.** Foi este ajuste que pôs a porta OTG em modo device.
- Verificar apps por USB: desativado
- Roteamento de áudio USB: desativado
- Forçar permissão de apps em armazenamento externo: ativado
- Forçar atividades a serem redimensionáveis: ativado

Depois disso: desconectar o cabo, conectar de novo e aceitar a chave RSA do PC na tela da box.

## Vídeo no Android original (lido em 2026-11-22)

- **Kernel BSP da Allwinner** 4.9.170, compilado em 4/11/2023 (`akrd2@R740XD`, Linaro GCC 5.3).
- **Pilha de vídeo:** o driver `disp` (disp2 da Allwinner) controla o display engine e o mixer, o driver `allwinner,sunxi-hdmi` controla o transmissor HDMI 2.0 (DesignWare) e o PHY, e a GPU Mali usa o módulo `mali_kbase`. No Android ficam por cima as HALs `hwcomposer.cupid.so` e `gralloc.cupid.so`.
- **Modo atual:** 1920x1080 a 60 Hz, modo TMDS HDMI, **YUV444**, 8 bits, faixa limitada, HDCP desligado. A interface é desenhada em 1280x720 e escalada para 1080p.
- **Configuração salva:** `persist.disp.device_config.hdmi=4,10,1,0,4,257`.
- **Atenção para o adaptador HDMI-VGA:** a saída está em YUV444. Adaptador barato de HDMI para VGA costuma exigir RGB, então pode ser necessário forçar RGB e um modo que o monitor aceite.
- **Device tree em execução:** copiada de `/sys/firmware/fdt` para `dados\devicetree\box.dtb` (128864 bytes, SHA256 `12D504BED0AE4B333BEA05B4779914C7882FF3F543921B139A6F814409F5CAE0`) e convertida em texto para `dados\devicetree\box.dts` (5344 linhas). A conversão foi feita com `ferramentas\dtb2dts.ps1`, um conversor escrito para este projeto, sem dependências.
- O módulo **`uvcvideo` já está carregado** no kernel. Também está carregado o `ssv6x5x`, driver do Wi-Fi.

## Inventário do Android original (2026-11-21, só leitura)

O inventário completo está em `dados\inventario\`.

**Estado de segurança da firmware**
- Build `userdebug` com fingerprint falso de Google: `google/walley/eros-p1:10/QP1A.191105.004/eng.akrd2.20231115.121205:userdebug/release-keys`. O fabricante informado é "Google".
- `/system/xbin/su` com setuid root e permissão de execução para todos (`-rwsr-sr-x root shell`). **Qualquer app vira root.** Testado: `su 0 id` retorna `uid=0`.
- SELinux em `Permissive`.
- Patch de segurança de 2019-12-05.

**`com.android.netservice` (backdoor provável)**
- App de sistema em `/system/app/netserevice-release` (o nome da pasta tem erro de grafia). O nome imita um pacote do AOSP, mas esse pacote não existe no AOSP.
- Roda como **uid `system`**, ou seja, é assinado com a chave de plataforma, e inicia no boot (`StartupBroadcast` em `BOOT_COMPLETED`).
- **Se atualizou sozinho**: `installerPackageName=com.android.netservice`, de 3.2.7 para 3.4.6, com `lastUpdateTime=2025-01-01 10:08`.
- Tem, entre outras, as permissões `INSTALL_PACKAGES`, `DELETE_PACKAGES`, `INJECT_EVENTS`, `MASTER_CLEAR`, `RECOVERY`, `CAMERA`, `RECORD_AUDIO`, `SEND_SMS`, `WRITE_SECURE_SETTINGS`, `CONTROL_VPN` e `INTERACT_ACROSS_USERS_FULL`.
- Serviço `com.ik.nebulasdk.SystemService`. O prefixo `com.ik` é o mesmo de `com.ik.blueatuopair` (`/system/priv-app/Bootwizard`).
- Com essa capacidade, ele funciona como instalador remoto de apps com privilégio de sistema. Não foi confirmado se é exatamente o BADBOX 2.0.

**Outros itens suspeitos ou desnecessários**
- `com.android.vending` em `/system/priv-app/Tubesky`: o nome de pacote é o da Play Store, mas a pasta não é.
- `com.droidlogic.otaupgrade`: atualizador OTA. "droidlogic" é o nome usado pela Amlogic, num firmware Allwinner.
- `com.simple.appstore.flymarket`: loja paralela, rodando em segundo plano.
- Instalados de fábrica em 2023-11-15: `com.charon.rocketfly` e `com.factorytools.factorystability`.
- IPTV e streaming: `com.iptv.sgxsfire`, `com.iptv.sgxhgt`, Netflix, Globoplay, Claro Now, Spotify, YouTube TV, Sofascore, Speedtest, Chrome e AirScreen.

## Backup da eMMC original (2026-11-22)

Arquivo `backup\backup-emmc-tvbox.7z`: 710 MiB, 7z com senha e nomes criptografados (`-mhe=on`). A senha está em `backup\SENHA.txt` e serve só para o antivírus não inspecionar o conteúdo. **Não executar no Windows nada que for extraído dele.**
- SHA256 do `.7z`: `e021d5089bde6df16367559d09c8db29a2724fd78ee85dd3e0af056beb821bc3`
- Conteúdo, com o SHA256 de cada imagem conferido em três pontos (leitura direta do dispositivo na box, arquivo na box e arquivo no PC):

| Imagem | Origem | Bytes | SHA256 |
|---|---|---|---|
| `mmcblk0_inicio-ate-UDISK.bin` | `mmcblk0`, do setor 0 até o início da `UDISK` (setor 6615040). Inclui GPT, boot0/u-boot, bootloader, env, boot, super, misc, recovery, cache, vbmeta*, metadata, private, frp e Reserve0 | 3386900480 | `b371f748483d4accea456a41a38362f395358fbf282c82980633ae0d1d9911c9` |
| `mmcblk0_gpt-secundaria.bin` | Últimos 33 setores do `mmcblk0` (GPT de backup) | 16896 | `7661ba089fe45808a8094abf3a864f3aa149cffbc0e60dbfe7771a3d7ec484c6` |
| `mmcblk0boot0.bin` | Área de boot 0 da eMMC | 4194304 | `bb9f8df6…3d3af8` |
| `mmcblk0boot1.bin` | Área de boot 1 da eMMC | 4194304 | `bb9f8df6…3d3af8` |

As duas áreas de boot têm o mesmo hash. Ele parece ser o hash de 4 MiB de zeros (ainda não confirmado), o que faria sentido: a Allwinner guarda o boot0 na área de usuário.

Método: `dd` como root na box, gravando em `/data/local/tmp/bk`, depois `adb pull` e `Get-FileHash`. A primeira tentativa, com `adb exec-out` redirecionado pelo Git Bash, travou em 659 MB e foi descartada. Detalhe deste `su`: ele junta os argumentos e repassa para `sh -c`, então se usa `su 0 comando` direto, sem `sh -c '...'`.

A partição `UDISK` (dados do usuário, 11,8 GB) ficou fora do backup de propósito.

## Observações

- O build do firmware é de 15/11/2023. A box recebeu atualização de firmware durante o uso, e atualização de firmware é justamente um dos caminhos de infecção do BADBOX 2.0.

- **VBUS da porta OTG ligado direto no 5 V da box (confirmado em 2026-11-22):** com o cabo A-A no PC, a box continuou ligada mesmo sem a fonte. Os 5 V do PC e da fonte da box ficam em paralelo. Para reiniciar, tirar a fonte **e** o cabo USB. Ao ligar, primeiro a fonte e depois o cabo. Antes de deixar o cabo ligado o tempo todo, colocar um Schottky em série no VBUS, com o anodo do lado do PC.
- **Ler `/sys/devices/platform/soc/usbc0/usb_host` troca a porta OTG para host** (e ler `usb_device` troca para device). O driver da Allwinner faz a troca na leitura. Foi assim que a conexão ADB caiu uma vez.
- **O kernel não tem funções de gadget USB serial nem de rede** (ACM, NCM, RNDIS, ECM). Só tem a FunctionFS (`CONFIG_USB_CONFIGFS_F_FS`), que é a usada pelo `adbd`.
