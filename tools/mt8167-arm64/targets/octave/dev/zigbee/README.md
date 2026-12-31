# OCTAVE PRQ Zigbee: offline passive-map port

Status: **Passive RX tested, no bytes observed; active transport unverified**.
`rx.c --listen` opens UART2 read-only and temporarily sets its termios.
The Lidar bridge tests use loopback and emulated serial devices only.

## Stock default-state interpretation (offline only)

Run `python3 -B verify_rfkill.py /private/stock-boot_b.img` with Unicorn 2.1.4.
The pinned PRQ DT uses `shutdown-gpios` with flags zero for both lines. From
successful `default-state` read through pre-registration, the stock driver
records software block 0 for SWCLK and 1 for RESET. The separate set-block
callback inverts the block bit before the descriptor setter. With those bits
and non-inverted descriptors, the raw requests would be HIGH for SWCLK and
LOW for RESET. An inverted-descriptor control must reverse each result.

This does not establish that registration applies those defaults, the actual
line levels during a reset, or the subsequent userspace policy. In particular,
the sampled high GPIO1 is consistent with this callback, not evidence of a
wrong strap. Do not force GPIO1 low to satisfy the legacy hold check. Neither
this model nor the sampled high GPIO13 authorizes driving either line.

### Reset state writes versus block defaults

The PRQ stock `state` attribute is not the DT `default-state` field. After
successful parsing, the store handler (Image 0x747880) turns 0 into blocked
and 1 into unblocked. Replaying those values through the core (0x747468)
and actual driver callback gives raw requests 0 then 1 on the non-inverted
RESET descriptor. The verifier also models an inverted descriptor, rejects
state 2 and checks the early-return path for flags mask 6 at rfkill+0x118:
the store can report both bytes consumed without invoking the GPIO setter.

This models an already registered reset device, not index assignment. The
private stock init argument `-R /sys/class/rfkill/rfkill1/state` does not
prove the identity behind that index. The userspace delay is a request, not
measured pulse width. Do not translate this replay into a live reset.

## GPIO13 release hazard on the PRQ bias build

Do not pulse reset using a userspace GPIO request. In the reviewed 6.18.65
build, `linereq_free` stops edge detection and calls `gpiod_free`. The chip
uses `gpiochip_generic_free`, not a direction change. In `pin_free` the
pinmux callbacks `gpio_disable_free` and `free` are both absent for
`mtk_pctrl_common_probe`. Closing the FD therefore does not establish a
return to input. A process exit during assertion could leave RESET low even
when GPIO metadata subsequently reports the line as unused. An open-drain
request or a userspace cleanup handler alone is not a crash recovery plan.

`python3 -B test_reset_release.py /path/to/octave-usb-v14-id.img` checks
that exact packaged image against its reviewed pinmux table. A recognized
hazard prints HOLD and exits 1. Unknown images require fresh review; no
result approves a reset. Before any trial require a bounded release owner
independent of the listening process, verified direction and input readback,
and a recovery path on release failure. Keep SWCLK untouched. This is a
source and binary finding, not an electrical measurement.

## Read-only radio pad preflight

`radio_preflight.c` checks the PRQ kernel pad snapshot and GPIO v2 line
metadata without requesting lines or opening a UART. Exit 2 means incomplete
or invalid evidence, 1 means hold, 0 means a matching snapshot only. No
result authorizes reset. `used=0` does not imply a free mux or an undriven
external line. Test with `cc check_preflight.c -Wl,--wrap=ioctl -o check-pads`
and run `./check-pads` with assertions enabled in a disposable build directory.

On the flow-control build the SoC sampled both GPIO1 and GPIO13 high as
inputs with low output latches. The conservative GPIO1-low prerequisite
therefore failed. Stock SWCLK default-state 0 is logical metadata, not a
measurement of the trigger level or proof of its active polarity. Establish
normal startup strap behavior before considering a reset. Never infer that a
low latch drives an input low. The Lidar `reset_chip()` selects high for
normal startup and low for its bootloader. This conflicts with assuming low
is normal here; neither level is established for PRQ. `descriptor_bias`
reports GPIO v2 flags only. All three were unknown on the Studio. Do not
interpret unknown as disabled. The optional kernel `octave_radio_bias`
snapshot reports pull enable, pull direction (1 = up when enabled) and
input enable separately. None of these determines radio polarity.

## Radio startup evidence (offline)

The stock PRQ `zb_mux` calls its reset helper at 0x2daa after configuring
the reset path. The NLI connection handler can also call it at 0x4092
after the first connection opens the combined device with reset enabled.
The helper requests logical state 0, then 100 sleeps of 1000 us, then
logical state 1. These are rfkill requests, **not measured GPIO levels**.
Do not assume a fixed rfkill index or touch SWCLK. No reset runs in `rx.c`.

Run `python3 -B verify_stock.py /private/path/to/zb_mux [qemu-aarch64] /path/to/rx`
with `unicorn==2.1.4` in a disposable environment. The digest-pinned ARM
routines at 0x3c20 and 0x27b0 execute in emulation with mocked logging,
writes and delays. Synthetic HDLC frames exercise the real CRC and event
parser. `--replay-events` reads stdin only. It counts candidate IID2 boot
indications (command 6, property 0x72, byte 5 != 4, byte 10 == 0) and IID3
0x3c01 responses, not 0x3c00 requests. It requires canonical encodings and
at least 16 bytes after the boot property; it does not emit payloads.
`--replay-version` reads stdin only and reports the candidate unsigned
little-endian word from the final four bytes before FCS, matching the stock
boot logger argument. Missing candidates or inconsistent words yield null;
conflicts remain latched within the replay window. A candidate is not proof
of identity, and the adjacent random field is never reported. The existing
2.5 s / 64 KiB limits apply; agreement is only within the processed prefix.
The ordinary replay and listening JSON are unchanged. These tests establish
recognition, not the first packet on the wire, electrical polarity, radio
firmware version or network readiness. Never commit the vendor executable.

## UART profile check and optional flow-control bench test

`--check-pins` reads the PRQ device tree without opening the serial port.
It checks the UART default group reference, the exact RX-only or RX/CTS/RTS
child set and single-cell pinmux assignments. The group name `octave-zb-rx`
alone is misleading: the PRQ flow image also uses that name. The non-flow
listeners now reject that profile before UART open. Unknown profiles return 4.
This is a configuration check, not live pin ownership or permission to run
flow control; keep separate checks for the reviewed DT, mux and hardware.

The PRQ stock UART2 default group selects RX34, TX35, CTS5 and RTS6,
all function 1. The stock mux configures 921600 with CRTSCTS on the UART;
115200 is used for its PTYs. `--listen-dsr` uses 921600 without flow control.
`--listen-dsr-flow` requires all three RX/CTS/RTS cells, requests CRTSCTS,
checks termios readback, and reports counts only. No serial bytes are written.
**RTS is a physical output**, potentially driven as soon as the mux is selected.
Do not treat booting this variant as passive inspection or run it automatically.

For offline review only, include Linux `radio-flow.dtsi` after `radio-rx.dtsi`
in a disposable PRQ stage. Use `python3 -B check_radio_flow.py stock.dtb
baseline.dtb candidate.dtb` from Linux `libreecho/targets/octave/prq-dev` with
the known RX-only baseline and identical ramdisk. This checks stock pin selection
and rejects unrelated changes, including TX. It cannot establish line ownership,
voltage, handshake or radio identity. Recheck the final packaged DT separately.

## Stock transport selection

With `dissect.extfs==3.15` in a private virtual environment, run
`python stock_profile.py /path/to/verified-backup` (containing `partitions.json`
and `mmcblk0.img`). The tool reads five migration flags and the two system
slots' mux service declarations. No radio NVRAM or network database is needed.
On the PRQ backup all five flags indicated success and both slots mapped
UART2 to Thread 0 and Zigbee 2. The legacy NCP record predates migration.
Prioritize DSR mux validation rather than assuming Lidar direct ASH/EZSP.
The service interface numbers alone do not establish the wire framing.
No backup classification authorizes UART TX, resets, or firmware replacement.

## Reproducible host test

From the Platform repository root:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s tools/mt8167-arm64/targets/octave/dev/zigbee -p 'test_*.py' -v
```

Tests compile `tap-decode.c` with host gcc `-Wall -Wextra -Werror -O2` into a
TemporaryDirectory, then feed synthetic ASH/EZSP NCP-to-host bytes on stdin.
No real captures, credentials, firmware, radio interfaces or sockets are used.
The tests cover versions 7/8/14, bounded node tables, broken/cancelled/truncated
frames, ZDO neighbour links, route records, joins/leaves, and hostile strings.
Decoder JSON follows the Lidar passive map format consumed by the hub UI.

To decode an owner-provided offline NCP-to-host capture, compile the C file to
a scratch directory, then run `octave-tap tap-decode < capture.bin`. No other
subcommands exist. Offline time is fixed at 100, matching upstream replay:
`seen` is a replay clock, not a real timestamp. The default coordinator node is
synthetic initial state, not evidence a coordinator or radio was observed.

## Source provenance (local evidence only)

- Inspected Platform snapshot: `711d45819074a8c2d45e8277eb9829c321352b80`.
- Platform #373 merged at `f92e561fbbcee7f65204b3af933ad79217896441`.
- Latest local change to `tools/mt8167-arm64/efr32/zigbee_tap.h`:
  `d7479fd1f8b323e6eb2c74f993a8237bf0d14ce4` (ZHA pairing indicator).
- `zigbee_tap.h` is included directly from the shared efr32 directory;
  `test_tap.py` adapts its `test_zigbee_tap.py` passive decoder tests only.
  TCP bridge, PTY, LED and service tests are intentionally not carried over.
- `bridge-check.py` exercises the shared Lidar tests with PTYs in a disposable
  copy, changing the TCP bind to loopback only. No live radio or LAN listener.
- UI #627 is a supplied context identifier, not independently verified here.
  No UI files or image-builder target restrictions were modified.

## Stock OCTAVE board evidence

Source: owner-local stock `board15.dts`
SHA-256: `73656087ef4b0022ae715ab8d51faca1fffe5358fc30e504a1dc88c5888416f3`.

| Evidence | Observation | Boundary |
| --- | --- | --- |
| lines 1493-1506 | uart2 at 0x11007000, enabled, current-speed 0x1c200 | Does not prove tty numbering, ownership or physical connection |
| lines 2873-2879 | zigbee_swclk rfkill, GPIO controller phandle 0x13, offset 1, flags 0, default-state 0 | DT metadata; not permission to drive it |
| lines 2881-2887 | zigbee_reset rfkill, same controller, offset 13, flags 0, default-state 1 | DT metadata; reset polarity/timing unvalidated |
| lines 3050-3055 | amazon,zigbee_pti enabled, frame GPIO offset 0x62 | PTI is not the EZSP UART transport |

The Lidar tool in Platform #373 uses UART2, `/dev/ttyS2`, 115200 without
hardware flow control, SWCLK offset 1 and RESET offset 13. These overlap the
OCTAVE stock metadata, making the passive parser reusable; they do **not**
prove OCTAVE has the same populated radio, bootloader, firmware protocol,
reset pull-up behaviour, chip ordering or Linux GPIO numbering. In particular,
Lidar's held-reset lifetime requirement must not be assumed for OCTAVE.

## Remaining acceptance gates (not executed)

1. Confirm populated OCTAVE PRQ radio and firmware identity from owner evidence.
2. Prove UART and GPIO controller identities, pinctrl, reset lifetime and rfkill
   ownership before defining any OCTAVE hardware backend.
3. Resolve the existing Lidar-only image-builder, verifier and hubd contracts;
   no target restriction is bypassed by this offline port.
4. Independently review UI #627 status/API compatibility and actual packaging.
5. Require separately authorized hardware work for runtime/physical validation.

Stock `init.zb_mux.rc` maps `/dev/ttyMT2` to OpenThread interface 0 and
Zigbee interface 2, gated by migration. Both a dual-PAN RCP and an xNCP GBL
exist in the stock system. Neither identifies the currently running radio.
`test_mux.py` tests a candidate Spinel HDLC discriminator, not the vendor mux
or a Zigbee stack. Never assume that an HDLC frame is EZSP, send probes to
an unidentified interface, or replace radio firmware to resolve uncertainty.
