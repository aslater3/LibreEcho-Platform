#!/usr/bin/env python3
"""Host checks for the Dante PCM bridge and the production mixer path."""

import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_audio_period_buffer import PCM_HEADER
from test_radar_speaker_equivalence import MIXER_H, STUBS

ROOT = Path(__file__).resolve().parent
BLOCK = 480
NORMAL = struct.pack("<ii", 123 << 16, -321 << 16) * BLOCK
QUIET = bytes(BLOCK * 8)

MIXER_TEST = r"""
#define _GNU_SOURCE
#define main libreecho_audio_engine_main
#include "STUBS.c"
#include "audio_engine.c"
#undef main
#include <assert.h>

static void set_audio(struct source_bus *bus, int16_t sample)
{
    bus->received = PERIOD_SIZE * INPUT_CHANNELS * sizeof(int16_t);
    bus->samples[0] = bus->samples[1] = sample;
    bus->gain_q15 = 32768;
}

int main(int argc, char **argv)
{
    struct source_bus buses[SOURCE_COUNT] = {0};
    assert(argc == 2);
    assert(setup_sources(buses, argv[1]) == 0);
    assert(strcmp(buses[SOURCE_DANTE].name, "dante-media") == 0);
    assert(buses[SOURCE_DANTE].fd != buses[SOURCE_MEDIA].fd);
    assert(ready_activity_mask(buses) == 0);
    avl_frame_q15 = 32768;
    reply_target_q15 = -1;
    set_audio(&buses[SOURCE_DANTE], 4096);
    assert(ready_activity_mask(buses) == PLAYBACK_BUS_MEDIA);
    assert(mix_sources_frame(buses, NULL, 0, 0) == 4096);
    set_audio(&buses[SOURCE_ANNOUNCEMENT], 2048);
    assert(mix_sources_frame(buses, NULL, 0, 0) ==
           2048 + ((4096 * media_duck_gain(32768)) >> 15));
    buses[SOURCE_DANTE].received = 0;
    assert(mix_sources_frame(buses, NULL, 0, 0) == 2048);
    set_audio(&buses[SOURCE_DANTE], 4096);
    buses[SOURCE_ANNOUNCEMENT].received = 0;
    set_audio(&buses[SOURCE_ALARM], 3072);
    assert(mix_sources_frame(buses, NULL, 0, 0) == 3072);
    close_sources(buses);
    return 0;
}
"""


class DanteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.work = Path(scratch.name)
        cls.bridge = cls.work / "bridge"
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                        str(ROOT / "dante_rx_pcm.c"), "-o", str(cls.bridge)],
                       timeout=20, check=True)

    def test_conversion_and_silence_gate(self):
        sink = self.work / "audio.pcm"
        os.mkfifo(sink)
        fd = os.open(sink, os.O_RDONLY | os.O_NONBLOCK)
        try:
            run = subprocess.run([self.bridge, sink], input=QUIET + NORMAL + QUIET,
                                 stderr=subprocess.PIPE, timeout=5)
            self.assertEqual(run.returncode, 1)
            self.assertIn(b"receiver stopped", run.stderr)
            self.assertEqual(os.read(fd, 100000),
                             struct.pack("<hh", 123, -321) * BLOCK + bytes(BLOCK * 4))
        finally:
            os.close(fd)

    def test_non_fifo_unchanged(self):
        plain = self.work / "plain"
        plain.write_bytes(b"untouched")
        for sink in (plain, self.work / "link"):
            if sink != plain:
                sink.symlink_to(plain)
            run = subprocess.run([self.bridge, sink], input=NORMAL,
                                 stderr=subprocess.PIPE, timeout=5)
            self.assertEqual(run.returncode, 1)
            self.assertEqual(plain.read_bytes(), b"untouched")

    def test_busy_mixer_does_not_block_receiver(self):
        sink = self.work / "busy.pcm"
        os.mkfifo(sink)
        fd = os.open(sink, os.O_RDONLY | os.O_NONBLOCK)
        try:
            run = subprocess.run([self.bridge, sink], input=NORMAL * 200,
                                 stderr=subprocess.PIPE, timeout=5)
            self.assertEqual(run.returncode, 1)
            self.assertEqual(run.stderr.count(b"dropping PCM"), 1)
        finally:
            os.close(fd)

    def test_shared_mixer_priority(self):
        (self.work / "tinyalsa").mkdir()
        (self.work / "tinyalsa/mixer.h").write_text(MIXER_H)
        (self.work / "tinyalsa/pcm.h").write_text(PCM_HEADER)
        (self.work / "STUBS.c").write_text(STUBS)
        source = self.work / "mix.c"
        source.write_text(MIXER_TEST)
        exe = self.work / "mix"
        subprocess.run(["cc", "-std=c99", "-O2", "-Wno-nonnull", "-ffunction-sections",
                        "-fdata-sections", "-Wl,--gc-sections", "-I", str(self.work),
                        "-I", str(ROOT), str(source), str(ROOT / "audio_sink.c"),
                        "-lm", "-o", str(exe)],
                       check=True, timeout=30)
        subprocess.run([exe, self.work / "engine"], check=True, timeout=5)


if __name__ == "__main__":
    unittest.main()
