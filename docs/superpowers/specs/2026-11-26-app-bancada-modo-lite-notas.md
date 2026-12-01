# Bancada Lite (ESP32): anotações para depois

Data: 2026-11-26. Situação: **ideia guardada**. Só começa depois que o modo pleno (app no PC, partes 1 a 5) estiver terminado e publicado. Não é design aprovado: na hora, passa pelo brainstorm normal.

## Ideia do Arthur

Depois de subir o repositório do app, fazer uma versão lite que rode no ESP32-S3. Se a meta for difícil demais, a régua baixa.

## Régua proposta

Um caderno de bancada offline com câmera e medições, gravando no **mesmo formato de pasta** do modo pleno (format 1). O cartão vai para o PC, o app pleno abre as mesmas páginas e o agente trabalha nelas. A IA fica no PC.

| Peça | No ESP32-S3 N16R8 (16 MB flash, 8 MB PSRAM, 240 MHz) |
|---|---|
| Páginas, blocos, histórico (format 1) | cabe: JSON no microSD |
| Câmera e captura como bloco | cabe: é o ponto forte da S3-CAM |
| Medições (ADC, serial do multímetro) | cabe |
| Tela de edição | cabe: a mesma UI em JS puro do modo pleno (~100 KB), servida para o navegador do celular |
| Agente de IA local | não cabe (no máximo um classificador pequeno com o ESP-DL) |
| MCP com o Claude | não direto; via PC, pelos arquivos |

Linguagem: Rust com esp-rs (esp-idf-svc), que ligaria com o "Rust reservado" do documento de visão geral.

## O que o modo pleno já deixa pronto

- O formato da pasta de dados é uma especificação independente de linguagem, documentada no README do app.
- A tela é JS puro, sem build: roda em qualquer navegador.
- `ui/api.js` é o único arquivo que fala com o Python. Na lite, troca-se só ele, para falar HTTP com o ESP32.

## Espelhar o microscópio no celular sem fio

- **Protocolo:** MJPEG por HTTP (`multipart/x-mixed-replace`), como no exemplo clássico da ESP32-CAM. O ESP32 cria uma rede Wi-Fi própria, sem internet, e o celular abre direto no navegador, sem app. A imagem ao vivo entra na página do modo Bancada da própria lite.
- **Gargalo: o USB, não o Wi-Fi.**
  - O microscópio é UVC e entra pela USB OTG do S3, que é **Full Speed (12 Mbit/s)**.
  - O driver host UVC da Espressif funciona no S3, mas o microscópio precisa aceitar Full Speed e **MJPEG** numa resolução modesta, por exemplo 640×480 a 15–30 fps.
- **Wi-Fi:** o S3 aguenta uns 30 a 60 KB por quadro, cerca de 10 a 20 fps no celular.
- **Módulo de upgrade, se o S3 não der conta:** ESP32-P4 com um ESP32-C6 ao lado para o Wi-Fi.
  - O P4 tem USB High Speed (480 Mbit/s) e codificador H.264 em hardware até 1080p30.
  - Em troca, é outra placa, e o ecossistema é menos maduro que o do S3.

## Primeiro teste quando a lite entrar na pauta (custo zero)

Com o microscópio ligado na estação da TV box, ler pelo ADB:

- a velocidade da conexão USB: `/sys/bus/usb/devices/*/speed`;
- os formatos e resoluções: `v4l2-ctl --list-formats-ext`.

Se ele aceitar MJPEG em 640×480, o S3 serve. Se só funcionar em High Speed, a lite nasce pedindo o P4.

## Segurança

Diferente do modo pleno, a lite precisa abrir uma porta: o servidor HTTP para o celular. O ideal é a rede própria do ESP32, sem internet e com senha. Vira um design à parte, com o mesmo cuidado do resto do projeto.
