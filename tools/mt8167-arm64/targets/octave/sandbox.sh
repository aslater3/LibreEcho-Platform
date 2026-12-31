#!/usr/bin/env bash
# Run from a NEW empty output directory. Inputs: clean Linux and UI checkouts.
set -euo pipefail
export LC_ALL=C ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
platform=$(dirname "$(realpath "$0")")
linux=$(realpath "$1"); ui=$(realpath "$2"); board=$linux/libreecho/targets/octave
[[ $(zig version) == 0.17.0 && $(cat "$ui/VERSION") == 0.15.0 ]]
mkdir out arm root
ln -s "$linux" src
mkdir -p root/dev root/usr/bin root/sbin root/usr/local/share/libreecho
# Never apply the global read-only policy to a reusable kernel checkout.
[[ -z $(git -C "$linux" status --porcelain) && -z $(git -C "$ui" status --porcelain) ]]
[[ ! -e src/sound/drivers/octave-cs42526.c ]]
git -C "$linux" apply --check "$board/diagnostic.patch"
git -C "$ui" apply --check ports/octave/hostname.patch
restore(){
 if [[ ${linked:-} == yes ]]; then unlink src/sound/drivers/octave-cs42526.c; fi
 if [[ ${web:-} == yes ]]; then git -C "$ui" apply -R ports/octave/hostname.patch; fi
 if [[ ${kernel:-} == yes ]]; then git -C "$linux" apply -R "$board/diagnostic.patch"; fi
}
trap restore EXIT
git -C "$linux" apply "$board/diagnostic.patch"; kernel=yes
git -C "$ui" apply ports/octave/hostname.patch; web=yes
ln -s "$board/octave-cs42526.c" src/sound/drivers/octave-cs42526.c; linked=yes
cc=(zig cc -target aarch64-linux-musl -Os -static -s)
"${cc[@]}" "$platform/sandbox-init.c" -o root/init
"${cc[@]}" "$platform/unpriv.c" -o root/sbin/octave-drop
for script in octave-ui octave-services octave-lease; do
 sh -n "$platform/$script"; install -m755 "$platform/$script" root/sbin/
done
python3 "$ui/ports/octave/test.py"
mkdir ui-build
cp -a "$ui"/{src,web,ports,tools,Makefile,VERSION} ui-build/
python3 "$ui/ports/octave/profile.py" ui-build
rev=$(git -C "$ui" rev-parse HEAD)
cp -a ui-build/web root/usr/local/share/libreecho/
mkdir -p root/bin root/etc
ln -s /bin/busybox root/bin/udhcpc
ln -s /sbin/octave-lease root/etc/udhcpc.script
make -s -C ui-build -j4 CROSS_COMPILE= BUILD="$PWD/arm" TARGET=octave CC='zig cc -target aarch64-linux-musl' CFLAGS='-Os -ffunction-sections -fdata-sections' LDFLAGS='-static -s -Wl,--gc-sections' CPPFLAGS=-D_DEFAULT_SOURCE SOURCE_COMMIT="$rev" SOURCE_DIRTY=true SOURCE_DIGEST="$(sha256sum ui-build/src/{backend_linux.c,api.c,http_config_worker.inc} ui-build/ports/octave/setup.h | sha256sum | cut -d' ' -f1)" "$PWD"/arm/libreecho-{web,networkd,timerd,logd}
"${cc[@]}" -I"$ui/src" -I"$ui/src/adapter" "$ui/ports/octave/audio.c" "$ui/src/adapter/adapter_server.c" "$ui/src/json.c" -o arm/libreecho-audiod
install -m755 arm/libreecho-* root/usr/bin/
for bin in root/init root/usr/bin/*; do readelf -h "$bin" | grep AArch64; done
(cd root; find . -print0 | sort -z | cpio --null -o --quiet -H newc --owner=0:0) >root.cpio
xz -c --check=crc32 root.cpio >ramdisk.xz
end=$(printf '0x%x' $((0x44000000+$(stat -c%s ramdisk.xz))))
cpp -nostdinc -undef -D__DTS__ -DRD_END="$end" -Isrc/include -Isrc/arch/arm64/boot/dts/mediatek -x assembler-with-cpp "$board/octave.dts" | dtc -I dts -O dtb -o octave.dtb
[[ $(fdtget octave.dtb /soc/i2c@1100b000/codec@4c compatible) == amzn,octave-cs42526-diag ]]
[[ $(fdtget octave.dtb /soc/audio-controller@11140000 status) == disabled ]]
[[ $(fdtget -tu octave.dtb /soc/mmc@11130000 bus-width) == 1 ]]
if fdtget octave.dtb /soc/mmc@11130000 cap-sdio-irq 2>/dev/null; then exit 1; fi
k(){ make -s -C "$linux" O="$PWD/out" -j"${JOBS:-4}" "$@"; }
k mt8167_arm64_defconfig
bash "$board/configure.sh"
k olddefconfig
for flag in SND SND_SOC_MT8516 MT7668_SDIO KEYBOARD_GPIO_POLLED INITRAMFS_FORCE MMC_MTK I2C_MT65XX; do grep -x "CONFIG_$flag=y" out/.config; done
for flag in BT DEVMEM MODULES SND_DUMMY SND_SOC_MT8516_AMAZON_LIDAR; do if grep -x "CONFIG_$flag=y" out/.config; then exit 1; fi; done
k Image.gz
image=out/arch/arm64/boot/Image
grep -aFq 'OCTAVE Muted DAC Volume' "$image"
(( $(stat -c%s "$image") < 0x2f80000 && end < 0x44400000 ))
rc=0
timeout 15 qemu-system-aarch64 -machine virt -cpu cortex-a53 -m 512M -nodefaults -display none -nic none -serial stdio -no-reboot -kernel "$image" >guest.log 2>&1 || rc=$?
[[ $rc == 124 ]] && ! grep -Eq 'Kernel panic|BUG:|Oops:' guest.log || { tail -20 guest.log; exit 1; }
grep -F 'OCTAVE sandbox PASS: ARM64 boot, audio refused absent codec' guest.log
tar -C root -czf octave-v10-userspace.tar.gz usr/bin usr/local/share/libreecho/web sbin
sha256sum "$image.gz" octave.dtb root/usr/bin/* octave-v10-userspace.tar.gz >component-sha256.txt
