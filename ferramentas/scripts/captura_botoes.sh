#!/bin/sh
# captura de botões do microscópio: inicia/para
case "$1" in
start)
  pkill -f "cat /dev/input/event2"; pkill -f "hexdump -v"
  dmesg -c >/dev/null
  echo 0x200 > /sys/module/uvcvideo/parameters/trace
  rm -f /run/cap_ev2.bin
  (cat /dev/input/event2 > /run/cap_ev2.bin &) 
  echo iniciado $(date +%T)
  ;;
stop)
  pkill -f "cat /dev/input/event2"
  echo 0 > /sys/module/uvcvideo/parameters/trace
  echo ===DMESG; dmesg
  echo ===EVENT2; hexdump -v -e '24/1 "%02x " "\n"' /run/cap_ev2.bin
  echo ===FIM $(date +%T)
  ;;
esac
