#!/system/bin/sh
# Fase 1 (teste no Android): para o framework do Android e sobe o microscópio pelo Alpine em chroot.
# Rodar como root: su 0 sh /data/local/tmp/stage/box_start.sh
R=/data/local/tmp/alpine
monta() {
  mkdir -p "$2"
  grep -q " $2 " /proc/mounts || mount --bind "$1" "$2"
}
monta /dev  $R/dev
monta /proc $R/proc
monta /sys  $R/sys
for f in microscopio.sh microscopio.py disp_layer.py disp_saida.py; do
  cp /data/local/tmp/stage/$f $R/root/
done
stop
sleep 3
chroot $R /usr/bin/nohup /bin/sh /root/microscopio.sh > /dev/null 2>&1 &
echo "microscópio iniciado"
