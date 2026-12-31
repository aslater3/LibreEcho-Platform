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
room trim, preserving all filter state across block boundaries. Fourth-order
crossovers and an envelope limiter are illustrative, **not** driver protection.
Manual placement options trim the woofer only. No automatic room selection,
excursion model, calibrated EQ, voice-coil estimate or release approval.

Run `bash check.sh` in the parent, or compile `selftest.c` with `-O2 -lm`.
The self-test creates measurement signals only in memory, checks relative
response, mono invariance, stereo steering, LFE and surround isolation,
height steering, period continuity, output limits, sixth-slot silence, and
latched rejection of unhealthy and malformed inputs. It prints metrics only.
