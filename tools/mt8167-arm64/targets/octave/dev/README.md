# OCTAVE v14 — silent transport laboratory

This is a **virtual-only** six-channel test, not a Studio boot image. See
[BASELINE.md](BASELINE.md) for the independent v13 board checkpoint. No
system, user data, stock DSP, credentials or hardware access is needed to run
the virtual test. Do not flash its kernel. No test has an amplifier-on path.

## Run

- `bash check.sh` runs the sanitizer-enabled C tests and offline DSP tests.
  Use a normal Python 3 interpreter with assertions enabled. Set `TMPDIR` to
  writable scratch space. Set `ZIG` and `QEMU_USER` (qemu-aarch64) to add the
  static ARM64 packer test. Set `OCTAVE_UI` and `OCTAVE_LINUX` to absolute
  checkout paths for the existing codec mock tests. With the private inputs
  described in BASELINE.md, `OCTAVE_BACKUP` also enables `board-contract.py`.
- `OCTAVE_LINUX=/path/to/LibreEcho-Linux bash virt-kernel.sh /new/out/dir`
  exports the pinned companion Linux commit, applies the PRQ changes to the
  disposable copy and overrides **only that build** for virt, external initrd
  and snd-aloop. Requires ARM64 kernel cross tools, host kernel build tools,
  cpio, Zig and qemu-system-aarch64 (`QEMU` overrides the last executable).
  The output directory must not already exist. `bash check.sh /absolute/path/to/out/arch/arm64/boot/Image`
  reruns the virtual test with the host tests. The minimal guest deliberately
  has no network or wireless firmware; a regulatory.db warning is expected.
- `virt.c` is PID 1 and requires the test kernel suffix and an ALSA Loopback
  card. It cannot use a board codec. It tests 48 kHz with 256/384-frame
  periods and 16/32-bit little-endian containers, each with digital silence
  and distinct test-only slot tags. It checks captured words, padding, running
  state and pointer progress. This tests the ALSA path, not silicon DMA.

## Boundaries

`transport.h` takes five **post-render** driver words per frame and writes
six interleaved PCM words. It does not convert the 8.24 processing format
into an assumed DAC justification. `silent_period` latches faults, stale or
missing status, missing mute, unexpected enable, missing codec power-down,
malformed buffers and nonzero content. The guard in the guest is synthetic;
it is not a hardware shutdown system. `model.py` is an independent offline
routing experiment with example band filters, steering and soft saturation.
It has no output sink. Its constants are not speaker calibration. It does
not implement licensed codecs, auto-calibration or production protection.

### Evidence for the next hardware port

* The original PRQ multichannel HAL has five processed words and a six-word
  PCM frame. In the five-word branch the destination is cleared first and
  samples are copied in order. The stock correction-bank driver indices are
  woofer, tweeter, right mid, top mid, left mid. Slot 5 is padding. This is
  **software order**, not a measurement of DAC wiring. The device tree IDME
  speaker mix on the test board reports GGE for all three driver families;
  never assume the same on other units. Unknown/mixed vendors must be checked
  before using any driver-specific design.
* The input buses L/R/centre/LFE/top are not these output slots. Stereo needs
  bass management before an LFE-only spatial woofer route. Spatial bypass
  must not bypass driver EQ or protection. Room classification and the
  spatial toggle are distinct from object decoding. The board thermistors
  are not voice-coil temperature measurements.
* `board-contract.py` checks the stock PRQ pinmux against the Linux pin
  descriptions: MCK 67, DO1/2/3 71/70/69, LRCK 72 and BCK 73. Do not use
  alternate pins 17 and 22: the board requires them for mute and enable.
  Stock register names and the separate HDMI memory-interface descriptor
  agree on BASE/CUR/END, IRQ5 count, and 16-byte buffer alignment. At 48 kHz
  and two slots per data pin, candidate BCLKs are 1.536 and 3.072 MHz. These
  are calculations, not measurements. See the [MT8167 reference driver](https://github.com/SmileTabLabo/TAB-A05-SA_Source/blob/master/kernel-4.14/sound/soc/mediatek/mt8167/mt8167-afe-pcm.c)
  as a comparison, not a substitute for the Studio register sequence.
* The existing MT8516 playback FE is stereo DL1. Its wide TDM path is
  capture. Real HDMIO needs a distinct memory interface, interrupt, clocks
  and pin routing. Before hardware testing, verify the target's register
  masks, clock parents, clock phase, slot width and disable/unwind sequence.
  Keep mute asserted, amp off, output buffers zeroed and no capture. Check
  advancing DMA position and hardware clocks separately. Require independent
  routing, fault shutdown, crossover and per-driver limit evidence before
  considering audible tests.
