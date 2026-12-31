#!/bin/bash
# Only for QEMU virt. No board DTB, system partition, boot envelope or media.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
linux=$(realpath "${OCTAVE_LINUX:?set OCTAVE_LINUX}")
pin=52300e0a1df6f5184ce891d5337109cc27634d0e
export ARCH=arm64 CROSS_COMPILE=${CROSS_COMPILE:-aarch64-linux-gnu-}
mkdir "$1"
cd "$1"
mkdir src out
git -C "$linux" archive "$pin" | tar -xf - -C src
board=src/libreecho/targets/octave/prq-dev
(cd src && git apply --check libreecho/targets/octave/prq-dev/prq.patch && git apply libreecho/targets/octave/prq-dev/prq.patch)
cp "$board/octave-cs42526.c" src/sound/drivers/
k(){ make -s -C src O="$PWD/out" -j"${JOBS:-8}" "$@"; }
k mt8167_arm64_defconfig
bash "$board/configure.sh"
src/scripts/config --file out/.config -e SND_ALOOP -d INITRAMFS_FORCE --set-str INITRAMFS_SOURCE '' --set-str LOCALVERSION '-octave-v14-virt-only' --set-str CMDLINE 'console=ttyAMA0 rdinit=/init panic=1'
k olddefconfig
grep -x 'CONFIG_SND_ALOOP=y' out/.config
grep -x 'CONFIG_INITRAMFS_SOURCE=""' out/.config
k Image.gz
python3 "$here/virt-test.py" out/arch/arm64/boot/Image
