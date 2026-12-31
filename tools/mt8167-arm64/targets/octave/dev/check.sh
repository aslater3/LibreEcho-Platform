#!/bin/bash
# Host tests; no ADB, no audio hardware and no persistent state.
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cc -std=c11 -O2 -Wall -Wextra -Werror -fsanitize=undefined,address -fno-omit-frame-pointer test.c -o "$work/test"
"$work/test"
python3 -B model.py
cc -std=c11 -O2 -Wall -Wextra -Werror -fsanitize=undefined,address -fno-omit-frame-pointer spatial/selftest.c -lm -o "$work/spatial"
"$work/spatial"
cc -std=c11 -O2 -Wall -Wextra -Werror -fsanitize=undefined,address -fno-omit-frame-pointer spatial/stream_test.c -lm -o "$work/stream"
"$work/stream"
if [[ -n ${OCTAVE_UI:-} && -n ${OCTAVE_LINUX:-} ]]; then
  python3 -B audio-test.py
fi
if [[ -n ${OCTAVE_BACKUP:-} ]]; then
  python3 -B board-contract.py
fi
if [[ -n ${ZIG:-} && -n ${QEMU_USER:-} ]]; then
  "$ZIG" cc -target aarch64-linux-musl -Os -static -Wall -Wextra -Werror test.c -o "$work/test-arm64"
  "$QEMU_USER" "$work/test-arm64"
  "$ZIG" cc -target aarch64-linux-musl -O2 -static -s -Wall -Wextra -Werror spatial/selftest.c -o "$work/spatial-arm64"
  "$QEMU_USER" "$work/spatial-arm64"
  "$ZIG" cc -target aarch64-linux-musl -O2 -UNDEBUG -static -s -Wall -Wextra -Werror spatial/stream_test.c -o "$work/stream-arm64"
  "$QEMU_USER" "$work/stream-arm64"
fi
if [[ $# -eq 1 ]]; then
  python3 -B virt-test.py "$1"
fi
