#!/system/bin/sh
# Roda na box como root (su 0 sh box_chroot_setup.sh).
# Monta o Alpine em chroot dentro de /data/local/tmp/alpine e instala pacotes do espelho offline.
# Não grava nada nas partições de sistema: tudo fica em /data, e os bind mounts somem no reboot.
set -e
R=/data/local/tmp/alpine
T=/data/local/tmp/stage

if [ ! -f $R/etc/alpine-release ]; then
  mkdir -p $R
  tar -xzf $T/alpine-minirootfs.tar.gz -C $R
fi
echo "alpine $(cat $R/etc/alpine-release)"

monta() { # origem destino [opções]
  mkdir -p "$2"
  grep -q " $2 " /proc/mounts || mount ${3:-} --bind "$1" "$2"
}
monta /dev  $R/dev
monta /proc $R/proc
monta /sys  $R/sys
monta $T/repo $R/repo

printf '/repo/v3.24/main\n/repo/v3.24/community\n' > $R/etc/apk/repositories
echo "nameserver 127.0.0.1" > $R/etc/resolv.conf

chroot $R /sbin/apk update
chroot $R /sbin/apk add "$@"
echo "OK"
