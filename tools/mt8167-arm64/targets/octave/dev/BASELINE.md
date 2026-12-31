# OCTAVE PRQ v13 development reference

This directory is separate from the non-installable CI sandbox. The companion
LibreEcho-Linux `libreecho/targets/octave/prq-dev` overlay is pinned at
`52300e0a1df6f5184ce891d5337109cc27634d0e`; use LibreEcho-UI
`0f7790db962a860856f551fc0a9ce68f0075dd4e` (0.15.0) for the muted adapter.
The hardware-tested v13 image had SHA-256
`2cb3a844b2241e2efd31ae0b233100c53551a555b4ad23132caf609ea3300026`.
This is a source checkpoint, not a binary reproduction or a release.

These are staging inputs. Work in an isolated directory. Retain the private
BusyBox, adbd, loaders, WPA and WLAN firmware, regulatory database, setup UI
and user volume separately. Do not copy a running root or provisioned state.
Use `init` at root and `octave-*` scripts in /sbin, executable. The gadget
serial is a fixed diagnostic label, not a factory serial. Root USB debugging
and HTTP 8080 are for an isolated trusted lab only. `services-build.sh`
requires OCTAVE_UI, Zig and staged root/bin and root/usr/bin. Discovery
requires Rust with aarch64-unknown-linux-musl. The package and tree scripts
expect staged Linux src, kernel out, tools, board DTS and private ramdisk.
No automatic install, filesystem creation or flash operations are provided.

`private-headers.py` requires a fresh non-Git OCTAVE_PRIVATE directory path,
OCTAVE_DATA_UUID_FILE from the matching existing volume, OCTAVE_BACKUP
(verified original PRQ disk file) and OCTAVE_STOCK_DTS (verified board15).
Build validate.c and sense.c with `-I"$OCTAVE_PRIVATE"` as static ARM64
`octave-storage` and `octave-sense`. Never publish the headers. The v11
volume marker and gate are intentional; upgrades do not reformat /data.

`OCTAVE_LINUX=... OCTAVE_UI=... python3 audio-test.py` exercises the muted
codec with simulated bus failures. Thermistors 0/9/12/13 returned plausible
uncalibrated samples on one PRQ; no CPU/voice-coil temperature attribution,
shutdown protection or sustained-load approval follows. Off-state fault and
OTW inputs cannot establish powered fault handling. Audio output stays off.
