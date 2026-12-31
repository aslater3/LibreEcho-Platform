#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH=$PWD/tools/usr/bin:$PATH LD_LIBRARY_PATH=$PWD/tools/usr/lib/x86_64-linux-gnu
end=$(printf '0x%x' $((0x44000000+$(stat -c%s ramdisk.xz))))
cpp -nostdinc -undef -D__DTS__ -DRD_END=$end -Isrc/include -Isrc/arch/arm64/boot/dts/mediatek -x assembler-with-cpp octave.dts | dtc -I dts -O dtb -o octave.dtb
fdtget octave.dtb /soc/mmc@11120000 status /soc/mmc@11130000 status /soc/mmc@11170000 status /soc/usb@11100000 dr_mode
fdtget -tx octave.dtb /soc/pinctrl@1000b000/mmc0-pins-default-0/pins-cmd-dat pinmux
