# Optional Dante receive service

Dante TX at the mixer/audio interface -> Inferno RX on LibreEcho ->
`dante-rx-pcm` -> the shared audio engine -> the Echo speaker.

This is for an already running LibreEcho system built with the Dante media
bus. It is receive-only, with two channels at 48 kHz. There is no Dante
microphone or return stream. No device joins the Dante network until the
owner enables and configures the service. No changes are made to AirPlay,
Sendspin, Bluetooth, or the voice assistant configuration.

The bridge converts interleaved S32_LE to S16_LE and only writes to
`/run/libreecho-audio/dante-media.pcm`. The engine remains the sole ALSA
owner and applies the speaker's own tuning, volume, announcement ducking,
and alarm priority. Silent input is not forwarded after a short tail.
If the engine cannot keep up, the bridge discards whole blocks instead
of building up latency in the receiver. This is not a calibrated
sample-aligned multiroom output: DAC drift, Wi-Fi, and amplifier startup
still need device measurements.

## Local service layout

The launcher is an ordinary opt-in LibreEcho local service. It expects
these files in its own service directory
(`/data/libreecho/local/services/dante-rx/`):

- `run`: executable copy of `dante-local-run.sh`.
- `dante-rx-pcm`: executable built from `dante_rx_pcm.c` for the speaker.
- `inferno2pipe`: separately supplied ARM Linux build of [Inferno v0.5.4](https://github.com/teodly/inferno/tree/v0.5.4).
  This source change does not add Inferno to the default image.
- `receiver.env`: owner-managed shell configuration, for example:

  ```sh
  INFERNO_NAME=Living-Room
  INFERNO_BIND_IP=192.0.2.21
  INFERNO_CLOCK_PATH=/run/dante-clock.sock
  INFERNO_RX_LATENCY_NS=20000000
  ```

Replace the example address with the Echo's interface on the Dante
network. The clock must already be provided by a compatible PTP
follower. This service does not start a clock or adjust the system time.
Start with the per-service `down` marker present. Local services must
be enabled in the control centre; removing `down` enables just this
receiver. Restoring `down` stops it without affecting LibreEcho audio.

With an ARM hard-float cross compiler, build the adapter on the host with
`arm-linux-gnueabihf-gcc -std=c99 -O2 -Wall -Wextra -static dante_rx_pcm.c -o dante-rx-pcm`.

## Validation

`python3 tools/mt8163-arm32/airplay/test_dante_rx.py` tests the real PCM
bridge and shared mixer on a Linux host with `cc`. It does not replace
hardware acceptance. On Radar and Biscuit, verify discovery and sustained
playback from a Dante transmitter, music interruption by an announcement
and an alarm, stop/restart, and recovery after Wi-Fi or clock loss before
relying on the service. Start with low listening volume.
