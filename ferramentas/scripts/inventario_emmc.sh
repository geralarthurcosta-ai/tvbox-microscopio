#!/bin/sh
# Inventário da eMMC, só leitura: tamanho, tipo de conteúdo (pela assinatura) e se está montada.
for n in $(seq 1 17); do
	d=/dev/mmcblk0p$n
	nome=$(sed -n "s/.*partitions=\([^ ]*\).*/\1/p" /proc/cmdline | tr ':' '\n' | grep "@mmcblk0p$n\$" | cut -d@ -f1)
	mb=$(( $(cat /sys/class/block/mmcblk0p$n/size) / 2048 ))
	cab=$(dd if=$d bs=4096 count=1 2>/dev/null | head -c 8 | od -An -c | tr -s ' ')
	ext4=$(dd if=$d bs=1 skip=1080 count=2 2>/dev/null | od -An -tx1 | tr -d ' ')
	nz=$(dd if=$d bs=1M count=4 2>/dev/null | tr -d '\000' | wc -c)
	tipo="?"
	case "$cab" in
		*A\ N\ D\ R\ O\ I\ D\ !*) tipo="imagem de boot Android (kernel+ramdisk)";;
		*A\ V\ B\ 0*) tipo="AVB vbmeta";;
	esac
	[ "$ext4" = "53ef" ] && tipo="ext4 ($(dd if=$d bs=1 skip=1144 count=16 2>/dev/null | tr -d '\000'))"
	[ "$nz" = 0 ] && [ "$tipo" = "?" ] && tipo="vazia nos primeiros 4 MB"
	montada=$(grep -q "^$d " /proc/mounts && grep "^$d " /proc/mounts | cut -d' ' -f2)
	printf '%-3s %-14s %6s MB  %-45s %s\n' "p$n" "$nome" "$mb" "$tipo" "${montada:+montada em $montada}"
done
