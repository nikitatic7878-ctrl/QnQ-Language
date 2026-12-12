#!/usr/bin/env bash
# Запуск Perfix с диском QnQ в QEMU.
# Положите рядом perfix-min.iso и qnq-apps.img (или .zip).
set -euo pipefail

cd "$(dirname "$0")/../.."

ISO="${PERFIX_ISO:-perfix-min.iso}"
DISK="${QNQ_DISK:-qnq-apps.img}"

if [ ! -f "$ISO" ]; then
    echo "error: нет $ISO (скачайте perfix-min.iso с GitHub releases Perfix)" >&2
    exit 1
fi

if [ ! -f "$DISK" ]; then
    if [ -f "$DISK.zip" ]; then
        unzip -o "$DISK.zip"
    else
        echo "error: нет $DISK; см. perfix/disk/README.md" >&2
        exit 1
    fi
fi

exec qemu-system-i386 -m 128 \
    -cdrom "$ISO" \
    -drive "file=$DISK,format=raw,if=ide,index=0" \
    -boot order=d
