#!/system/bin/sh
# Levanta, só lendo, como o kernel expõe o controle IR, o display frontal e o LED.
echo "=== dispositivos de entrada"; cat /proc/bus/input/devices | grep -E '^N:|^H:|^B: KEY'
echo "=== drivers de plataforma suspeitos"; ls /sys/bus/platform/drivers | grep -iE 'ir|fd6|led|vfd|rgb' | tr '\n' ' '; echo
for d in fd655_dev rgbled_ctl_dev sunxi-ir sunxi-ir-rx; do
  p=/sys/bus/platform/drivers/$d; [ -d $p ] || continue
  echo "--- $d"; ls -l $p | grep -v -E 'bind|uevent'
done
echo "=== /dev"; ls -l /dev | grep -iE 'fd6|led|vfd|ir|rgb|panel'
echo "=== /sys/class"; ls /sys/class | tr '\n' ' '; echo
for c in leds fd655 vfd rgbled; do [ -d /sys/class/$c ] && { echo "--- /sys/class/$c"; ls /sys/class/$c; }; done
echo "=== quem usa esses dispositivos"
for p in /proc/[0-9]*; do
  ls -l $p/fd 2>/dev/null | grep -qiE 'fd655|rgbled|led|vfd' && echo "$(cat $p/cmdline | tr '\0' ' ') -> $(ls -l $p/fd | grep -iE 'fd655|rgbled|led|vfd' | awk '{print $NF}' | tr '\n' ' ')"
done
echo "=== serviços init ligados"; getprop | grep -iE 'init.svc.*(led|fd6|vfd|ir|panel|display)'
