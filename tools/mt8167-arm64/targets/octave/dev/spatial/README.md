# OCTAVE spatial renderer — laboratory only

`render.h` implements a stateful 48 kHz PCM renderer. The input stride is fixed
at initialization: stereo; 5.1 (L R C LFE SL SR); or 5.1.4 (append TFL TFR TRL
TRR). These are decoded, normalized floating-point buses, not object metadata.
No Dolby, MPEG-H or 360RA decoding is implied. `render` consumes disjoint input
and output arrays. It writes up to 384 frames of signed, right-justified 24-bit
internal codes held in six 32-bit words (woofer, tweeter, right, top, left,
zero). Those codes are not a verified DAC sample alignment. Never pipe them
straight to a PCM device. No sound device, microphone or file I/O is present.

The renderer folds stereo common content to bass and centre, steers the
high-passed side signal through two delayed taps for ambience, and retains
native height content with the stereo effect off. It interpolates width and
room trim, preserving all filter state across block boundaries. The test profile uses
independently designed LR4 sections at 400 and 2400 Hz, retaining the 38 Hz
lab woofer high-pass. Relative delays in driver order are 0/8/16/0/16 samples
before limiting. These are not the net acoustic delays. The proposed shelf
boosts are excluded. Neither these filters nor the fixture limiter constitute
driver protection or measured stock parity.
Manual placement options trim the woofer only. No automatic room selection,
excursion model, calibrated EQ, voice-coil estimate or release approval.

Run `bash check.sh` in the parent, or compile `selftest.c` with `-O2 -lm`.
The self-test creates measurement signals only in memory, checks relative
response, mono invariance, stereo steering, LFE and surround isolation,
height steering, period continuity, output limits, sixth-slot silence, and
latched rejection of unhealthy and malformed inputs. It prints metrics only.

`stream.h` accepts fragmented interleaved S16_LE in the same channel order.
Each call accepts at most 384 frames worth of bytes. Consume only `out.frames`;
an incomplete frame stays pending until the next call. Signal end on the final
chunk. A partial final frame rejects that whole block. End, discontinuity
or a fault requires fresh initialization. No filter tail is synthesized.
`stream_test.c` compares every split offset against a frame-aligned float
reference, in memory only. Keep assertions enabled (`-UNDEBUG` for Zig).
