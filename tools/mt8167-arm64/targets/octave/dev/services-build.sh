#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
U="${OCTAVE_UI:?set OCTAVE_UI}"
[ "$(git -C "$U" rev-parse HEAD)" = 12bb440acc94430ec136c96987c474bfd336c09e ]
[ "$(cat "$U/VERSION")" = 0.15.0 ]
git -C "$U" diff --exit-code HEAD -- src config
Z="${ZIG:-zig}"
cc(){ "$Z" cc -target aarch64-linux-musl -Os -static -s -I"$U/src" -I"$U/src/adapter" "$@"; }
cc "$U"/src/{adapter/timed,log}.c -o root/usr/bin/libreecho-timed
cc '-DLE_BUTTOND_CONFIG="/data/libreecho/config/runtime.json"' "$U"/src/{adapter/buttond,adapter/buttond_timing,adapter/buttond_gesture,adapter/adapter_client,json,log}.c -o root/usr/bin/libreecho-buttond
install -Dm644 "$U/config/ntp.conf" root/etc/libreecho/ntp.conf
for n in ntpd hwclock; do ln -sfn busybox root/bin/$n;done
file root/usr/bin/libreecho-{timed,buttond}