#!/usr/bin/env python3
"""Owner duck level and voice-turn hold through the real engine render path.

audio_engine.c is compiled in.  The driver writes <root>/master.volume,
<root>/duck.volume and <root>/voice.hold exactly as audiod/esphomed publish
them and drives the engine's own apply_duck_level(), apply_voice_hold() and
render_period(), on both the S16 and the wide (float) output chains:

- media ducked under a ready priority bus follows duck.volume: absent or
  invalid keeps the compiled ~25 percent, 0 mutes, 50 halves, 100 passes;
- voice.hold ducks media without any priority audio at all, and removing it
  restores full level;
- the alarm bus still mutes media outright even at duck.volume 100.
"""
import subprocess, sys, tempfile
from pathlib import Path
AIRPLAY = Path(__file__).resolve().parent
sys.path.insert(0, str(AIRPLAY))
from test_audio_period_buffer import PCM_HEADER  # noqa: E402
from test_radar_speaker_equivalence import MIXER_H, STUBS  # noqa: E402

DRIVER = r'''
#define _GNU_SOURCE
#define main libreecho_audio_engine_main
#include "STUBS.c"
#include "ENGINE"
#undef main
#include <stdlib.h>
#include <stdio.h>

static const char *root;
static int16_t output[PERIOD_SIZE * OUTPUT_CHANNELS];

static double rms_db(const int16_t *o) { double s = 0; size_t i;
    for (i = 0; i < PERIOD_SIZE; ++i) s += (double)o[i * 2] * o[i * 2];
    return 10 * log10(s / PERIOD_SIZE / (32768.0 * 32768.0) + 1e-30); }

static void put(const char *name, const char *text)
{
    char path[512]; FILE *f;
    snprintf(path, sizeof(path), "%s/%s", root, name);
    if (!text) { remove(path); return; }
    f = fopen(path, "w"); fputs(text, f); fclose(f);
}

static void put_level(const char *name, int value)
{
    char text[16];
    if (value < 0) { put(name, NULL); return; }
    snprintf(text, sizeof(text), "%d\n", value);
    put(name, text);
}

/* Render `periods` of a 1 kHz tone on the media bus at master 50.
 * `priority` keeps the system bus ready with silence (ducks without adding
 * signal), `alarm` does the same on the alarm bus (mutes), `hold` creates
 * and `unhold` removes <root>/voice.hold.  duck < 0 removes duck.volume.
 * Returns the last period's media level. */
static double run(int duck, int priority, int alarm, int hold, int periods)
{
    static struct source_bus sources[SOURCE_COUNT];
    struct puffin_dynamics dyn; struct speaker_dsp dsp;
    size_t pb = PERIOD_SIZE * INPUT_CHANNELS * sizeof(int16_t), i; int p; int32_t mg;
    double last = -300;
    avl_enabled = 0; music_avl_init(&music_avl_state); avl_gain = 1.0f;
    reply_current_q15 = -1;
    for (i = 0; i < SOURCE_COUNT; ++i) { free(sources[i].samples); memset(&sources[i], 0, sizeof(sources[i]));
        sources[i].fd = -1; sources[i].capacity = pb * 2; sources[i].samples = calloc(1, pb * 2); sources[i].gain_q15 = 32768; }
    put_level("master.volume", 50); put_level("duck.volume", duck);
    apply_reply_volume(root); apply_duck_level(root);
    if (hold) { put("voice.hold", "1"); apply_voice_hold(root); }
    puffin_dynamics_init(&dyn);
    speaker_dsp_init(&dsp, speaker_volume_percent(sources, 50));
    mg = logical_master_gain(50);
    for (p = 0; p < periods; ++p) {
        int16_t *dst = (int16_t *)sources[SOURCE_MEDIA].samples;
        sources[SOURCE_MEDIA].received = pb;
        for (i = 0; i < PERIOD_SIZE; ++i) { int16_t v = (int16_t)lrint(32768 * 0.2512 * sin(2 * M_PI * 1000.0 * (double)(p * PERIOD_SIZE + i) / 48000.0));
            dst[2 * i] = v; dst[2 * i + 1] = v; }
        if (priority) sources[SOURCE_SYSTEM].received = pb;
        if (alarm) sources[SOURCE_ALARM].received = pb;
        apply_duck_level(root); apply_voice_hold(root);
        speaker_dsp_set_volume(&dsp, speaker_volume_percent(sources, 50));
        render_period(sources, NULL, 0, output, &dyn, &dsp, logical_master_gain(50), &mg);
        last = rms_db(output);
    }
    put("duck.volume", NULL); put("voice.hold", NULL); apply_voice_hold(root);
    return last;
}

#define NEAR(a, b, tol) (fabs((a) - (b)) <= (tol))

static int chain(int wide)
{
    double ref, got;
    int fails = 0;
    const char *name = wide ? "wide" : "s16";

    wide_supported = wide ? 1 : 0;
    ref = run(-1, 0, 0, 0, 30);
    /* Compiled ~25 percent default: -12.0 dB. */
    got = run(-1, 1, 0, 0, 30);
    printf("%s media %.2f dB, ducked (default) %.2f dB\n", name, ref, got);
    if (!NEAR(got, ref - 12.0, 0.5)) { printf("FAIL %s: default duck not ~25%%\n", name); ++fails; }
    /* duck.volume 0 mutes ducked media outright. */
    got = run(0, 1, 0, 0, 30);
    if (!(got < -140.0)) { printf("FAIL %s: duck 0 not silent (%.1f dB)\n", name, got); ++fails; }
    /* duck.volume 50 halves (-6.0 dB), 100 passes. */
    got = run(50, 1, 0, 0, 30);
    printf("%s duck 50: %.2f dB\n", name, got);
    if (!NEAR(got, ref - 6.0, 0.5)) { printf("FAIL %s: duck 50 wrong\n", name); ++fails; }
    got = run(100, 1, 0, 0, 30);
    if (!NEAR(got, ref, 0.3)) { printf("FAIL %s: duck 100 not passthrough\n", name); ++fails; }
    /* Malformed or out-of-range content keeps the default. */
    {
        static const char *const bad[] = { "abc\n", "101\n", "-3\n", "50\n\n", " \n", "60x\n" };
        size_t k;
        for (k = 0; k < sizeof(bad) / sizeof(bad[0]); ++k) {
            put("duck.volume", bad[k]);
            if (read_percent_file(root, DUCK_VOLUME_FILE) != -1) { printf("FAIL: accepted duck.volume %s", bad[k]); ++fails; }
        }
        put("duck.volume", NULL);
    }
    /* voice.hold alone ducks media at the configured level... */
    got = run(50, 0, 0, 1, 30);
    printf("%s voice.hold at duck 50: %.2f dB\n", name, got);
    if (!NEAR(got, ref - 6.0, 0.5)) { printf("FAIL %s: voice.hold did not duck\n", name); ++fails; }
    /* ...and removing it restores full level. */
    got = run(50, 0, 0, 0, 30);
    if (!NEAR(got, ref, 0.3)) { printf("FAIL %s: voice.hold stuck after removal\n", name); ++fails; }
    /* The alarm bus still mutes media outright even at duck 100. */
    got = run(100, 0, 1, 0, 30);
    if (!(got < -140.0)) { printf("FAIL %s: alarm did not mute media (%.1f dB)\n", name, got); ++fails; }
    return fails;
}

int main(int argc, char **argv)
{
    int fails = 0;
    mixlog = fopen("/dev/null", "w");
    (void)argc;
    root = argv[1];
    fails += chain(0);
    fails += chain(1);
    return fails != 0;
}
'''

def main() -> None:
    with tempfile.TemporaryDirectory(prefix="duck-level-engine.") as tmp:
        work = Path(tmp)
        (work / "tinyalsa").mkdir()
        (work / "tinyalsa/mixer.h").write_text(MIXER_H)
        (work / "tinyalsa/pcm.h").write_text(PCM_HEADER)
        (work / "STUBS.c").write_text(STUBS)
        src = work / "duck.c"
        src.write_text(DRIVER.replace("ENGINE", str(AIRPLAY / "audio_engine.c")).replace("STUBS.c", str(work / "STUBS.c")))
        exe = work / "duck"
        subprocess.run(["cc", "-std=c99", "-O2", "-w", "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
                        "-I", str(work), "-I", str(AIRPLAY), str(src), "-lm", "-o", str(exe)], check=True, timeout=180)
        subprocess.run([str(exe), str(work)], check=True, timeout=300)
    print("duck_level_engine: default/custom/mute duck, malformed, voice.hold, alarm mute PASS")

if __name__ == "__main__":
    main()
