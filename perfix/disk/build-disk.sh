#!/usr/bin/env bash
# Собирает perfix-disk.img из build/perfix/* для загрузки в Perfix.
#
# Требования: parted, e2fsprogs (mkfs.ext4), sudo (loop-устройство).
# Запуск из корня репозитория:
#     bash perfix/disk/build-disk.sh [выходной-образ]
set -euo pipefail

cd "$(dirname "$0")/../.."

IMAGE="${1:-perfix-disk.img}"
STAGE="$(mktemp -d)"
LOOP=""
MOUNTED=0

cleanup() {
    set +e
    if [ "$MOUNTED" = 1 ]; then sudo umount /mnt; fi
    if [ -n "$LOOP" ]; then sudo losetup -d "$LOOP"; fi
    rm -rf "$STAGE"
}
trap cleanup EXIT

if [ ! -d build/perfix ]; then
    echo "error: нет build/perfix; сначала соберите приложения" >&2
    exit 1
fi

mkdir -p "$STAGE/apps"
cp -r build/perfix/* "$STAGE/apps/"

rm -f "$IMAGE"
truncate -s 64M "$IMAGE"
parted -s "$IMAGE" mklabel msdos mkpart primary ext4 1MiB 100%

LOOP="$(sudo losetup -Pf --show "$IMAGE")"
sudo mkfs.ext4 -F -L QNQAPPS \
    -O ^64bit,^metadata_csum,^flex_bg,^dir_index,^has_journal \
    "${LOOP}p1"

sudo mount "${LOOP}p1" /mnt
MOUNTED=1
sudo mkdir -p /mnt/apps
sudo cp -r "$STAGE/apps/." /mnt/apps/

# Необязательно: TCC и заголовки для компиляции QnQ внутри Perfix.
# Распакуйте пакет tcc в perfix/compiler/usr (см. perfix/compiler/README.md).
if [ -d perfix/compiler/usr ]; then
    sudo mkdir -p /mnt/usr
    sudo cp -r perfix/compiler/usr/. /mnt/usr/
    sudo chmod 755 /mnt/usr/bin/tcc
fi

sudo chmod 755 /mnt/apps/*/*.elf
sudo sync
sudo umount /mnt
MOUNTED=0
sudo losetup -d "$LOOP"
LOOP=""

echo "готово: $IMAGE"
echo "запуск: qemu-system-i386 -m 128 -cdrom perfix-min.iso \\"
echo "  -drive file=$IMAGE,format=raw,if=ide,index=0 -boot order=d"
