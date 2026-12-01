#!/bin/sh
# Mantém a estação de microscópio rodando: se o programa sair, reinicia.
# Roda dentro do Alpine. A própria estação cuida de câmera desconectada (avisa na TV e tenta de novo).
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
LOG=/var/log/microscopio.log
cd /root || exit 1
while true; do
  python3 /root/estacao.py >> "$LOG" 2>&1
  echo "$(date '+%F %T') estacao.py saiu com código $?" >> "$LOG"
  sleep 2
done
