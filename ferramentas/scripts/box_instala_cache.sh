#!/system/bin/sh
# Roda no Android como root. Copia o Alpine do chroot (/data/local/tmp/alpine) para /cache/alpine
# e aplica a configuração de boot da estação. Não altera partições: só cria arquivos na /cache.
set -e
umask 022  # o su do Android usa 077, e aí as pastas ficam fechadas para o usuário shell do adbd
SRC=/data/local/tmp/alpine
DST=/cache/alpine
STAGE=/data/local/tmp/stage

# Desmonta os bind mounts do chroot, para não copiar /dev, /proc, /sys e o repositório.
for m in repo sys proc dev; do
  grep -q " $SRC/$m " /proc/mounts && umount "$SRC/$m"
done

rm -rf "$DST"
mkdir -p "$DST"
cp -a "$SRC/." "$DST/"
rm -rf "$DST/repo" "$DST/var/cache/apk/"*

# Configuração de boot da estação
cp "$STAGE/rootfs/etc/inittab" "$STAGE/rootfs/etc/rc.estacao" "$STAGE/rootfs/etc/rc.desliga" "$DST/etc/"
chmod 755 "$DST/etc/rc.estacao" "$DST/etc/rc.desliga"
ln -sf /bin/busybox "$DST/sbin/init"
for f in microscopio.sh microscopio.py disp_layer.py disp_saida.py; do cp "$STAGE/$f" "$DST/root/"; done
chmod 755 "$DST/root/microscopio.sh"
mkdir -p "$DST/mnt/cache" "$DST/var/log" "$DST/dev" "$DST/proc" "$DST/sys" "$DST/run" "$DST/tmp"
: > "$DST/var/log/microscopio.log"

echo "alpine em $DST: $(du -sh $DST | cut -f1)"
ls -l "$DST/sbin/init" "$DST/etc/inittab" "$DST/etc/rc.estacao" "$DST/lib/modules/4.9.170/" "$DST/root/"
df -h /cache | tail -1
