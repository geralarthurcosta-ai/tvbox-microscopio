#!/system/bin/sh
# Roda no Android como root. Instala o serviço de ADB no Alpine da /cache:
# adbd e bibliotecas em /cache/alpine/system, doas para o usuário shell (uid 2000) e os rc da estação.
set -e
umask 022  # o su do Android usa 077, e aí as pastas ficam fechadas para o usuário shell do adbd
A=/cache/alpine
STAGE=/data/local/tmp/stage

mkdir -p $A/system/bin $A/system/lib
cp $STAGE/adbd-system/bin/adbd $STAGE/adbd-system/bin/linker $A/system/bin/
cp $STAGE/adbd-system/lib/*.so $A/system/lib/
chmod 755 $A/system/bin/adbd $A/system/bin/linker
chmod 644 $A/system/lib/*.so
ln -sf /bin/sh $A/system/bin/sh

# Usuário shell (uid 2000), que é o usuário do adbd depois de derrubar privilégios
grep -q '^shell:' $A/etc/group  || echo 'shell:x:2000:' >> $A/etc/group
grep -q '^shell:' $A/etc/passwd || echo 'shell:x:2000:2000:adb shell:/data:/bin/sh' >> $A/etc/passwd
mkdir -p $A/data && chown 2000:2000 $A/data

# doas a partir do espelho offline (o apk confere as assinaturas)
for m in dev proc sys; do mkdir -p $A/$m; grep -q " $A/$m " /proc/mounts || mount --bind /$m $A/$m; done
mkdir -p $A/repo; grep -q " $A/repo " /proc/mounts || mount --bind $STAGE/repo $A/repo
chroot $A /sbin/apk update > /dev/null
chroot $A /sbin/apk add doas
echo 'permit nopass shell as root' > $A/etc/doas.conf
chmod 600 $A/etc/doas.conf

# Arquivos de boot da estação
cp $STAGE/rootfs/etc/inittab $STAGE/rootfs/etc/rc.estacao $STAGE/rootfs/etc/rc.desliga $STAGE/rootfs/etc/rc.adbd $A/etc/
chmod 755 $A/etc/rc.estacao $A/etc/rc.desliga $A/etc/rc.adbd

# Teste de ligação dinâmica: o linker do bionic acha todas as bibliotecas do adbd?
echo "--- teste do linker (sem subir o adbd)"
chroot $A /system/bin/linker --list /system/bin/adbd 2>&1 | head -40 || true

for m in repo sys proc dev; do umount $A/$m 2>/dev/null || true; done
echo "ok"
