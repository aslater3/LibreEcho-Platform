# Dual wakeword Platform interface

This is additive packaging, not a change to feature policy, the default engine,
OTA semantics or model redistribution clearance. The companion UI change owns
init-service arguments and runtime compatibility for the new common model root.

## UI / Product handoff

- `build_runtime.sh` retains its six positional arguments and current ExecuTorch
  source/PTE/Speex checks. With no additional environment it builds the existing
  `build/libreecho-waked-executorch-arm32` target.
- Set `LIBREECHO_WAKE_MWW_PREFIX` to the output of
  `build_micro_wake_word.sh` to build `build/libreecho-waked-dual-arm32` instead.
  The UI Makefile must expose `WAKE_DUAL_ARM_OBJECTS` containing the exact
  `build/*.o` link inputs for the relink snapshot. The builder queries that
  variable rather than collecting stale object files.
- The UI #592 / #341 Makefile variables are unchanged:
  `WAKE_TFLM_INCLUDE=$prefix/include`,
  `WAKE_TFLM_LIB=$prefix/lib/libtflm-micro.a`,
  `WAKE_TFLM_FRONTEND_LIB=$prefix/lib/libmicrowakeword-frontend.a`.
  `WAKE_ET_PREFIX`, `WAKE_PTE_DIR`, and `ARM_SPEEX_PREFIX` remain supplied.
- `package_feature.sh` keeps its six positional arguments. Dual packaging is
  enabled only by supplying **both** `LIBREECHO_WAKE_MWW_PREFIX` and
  `LIBREECHO_MWW_MODELS`. The latter uses #341's per-word staging layout:
  `alexa/alexa.{json,tflite}`, `vad/vad.{json,tflite}`, etc.
- Both ONNX model hashes and their existing filenames are retained. New dual
  payloads install sibling engine directories below
  `usr/local/share/libreecho/wakeword/`: `openwakeword/` holds the three ONNX
  files, while `microwakeword/` holds `alexa/alexa.{json,tflite}`,
  `vad/vad.{json,tflite}` and any additional validated per-word pairs.
  UI #629 owns the companion init `--model-dir` and runtime lookup change;
  it must use this common root for new dual payloads and retain fallback for
  existing `usr/local/share/libreecho/openwakeword` payloads.
- With neither dual input supplied, packaging retains the legacy single-engine
  paths and six-argument contract unchanged. Already-built legacy single-engine
  and nested dual payload manifests remain accepted. Builder and independent
  verifier reject mixed old/new roots and partial dual model/license closures.
  Models are immutable feature-payload contents, replaced atomically on update:
  no on-device move script or owner-model-directory migration is required or
  performed. Persisted owner models must not be moved or deleted.
- The mandatory Alexa and VAD v2 models and JSON metadata are digest-pinned to
  `esphome/micro-wake-word-models` commit
  `40ff33f57f8fc6ad71a75ef085abbf742495b225`. Additional per-word pairs receive
  format/metadata validation; this is not a redistribution-clearance decision.
- Existing openWakeWord and ExecuTorch notices are preserved. The additive
  `libreecho-microwakeword` license directory contains the model Apache license
  and notice plus TFLM, flatbuffers, kissfft and eyalroz printf license texts
  from the built prefix. Product corresponding-source/relink offers must also
  retain all new source inputs, archive identities and these licenses.

## Runtime build interface (#341 / #401)

`build_micro_wake_word.sh` is adapted from Platform #341, reviewed at
`be207067843fcfa8ab56eaf6215373cf4bc6685c` (`refs/dual/review-mww`,
previously `refs/dual/mww`); no
ExecuTorch builder is removed. Its explicit arguments remain:

```sh
bash tools/mt8163-arm32/wakeword/build_micro_wake_word.sh \
  --tflm-source "$TFLM_SOURCE" --flatbuffers-source "$FLATBUFFERS_SOURCE" \
  --kissfft-source "$KISSFFT_SOURCE" --eyalroz-printf-source "$PRINTF_SOURCE" \
  --output "$MWW_PREFIX" --toolchain armhf --jobs "$JOBS"
```

Source staging and digest verification remain the Product build owner's job.
This helper works from private copies and staged dependencies, not downloads.
The optional `--tflm-commit` checks a Git source identity when one is supplied.

## Image contract

The existing `wakeword` manifest fields remain unchanged for backward
compatibility (including the legacy `engine` label). A payload containing the
MWW subtree additionally records:

```json
{
  "engines": ["openwakeword-executorch", "microwakeword-tflm"],
  "model_licenses": {
    "openwakeword-executorch": "CC-BY-NC-SA-4.0",
    "microwakeword-tflm": "Apache-2.0"
  }
}
```

Builder and independent verifier require both Alexa/VAD model pairs and all
micro runtime licenses. A partial MWW installation or advertised dual backend
without files fails closed. Legacy single-backend images remain accepted.
Existing `redistributable` exclusion and `community-noncommercial` requirements
are unchanged: a dual payload still contains the noncommercial OWW models.

## Local checks

```sh
python -m unittest discover -s tools/mt8163-arm32/wakeword -p 'test_*.py'
python -m unittest discover -s tools/mt8163-arm32 -p test_recovery_image_tools.py
python tools/mt8163-arm32/test_multi_target.py
```

The array-analysis tests require NumPy and SciPy. Multi-target DTB tests require
`dtc`; these are host test dependencies, not target runtime dependencies.

`test_build_micro_wake_word.py` additionally supports the existing explicit
`LIBREECHO_MWW_{TFLM_SOURCE,FLATBUFFERS_SOURCE,KISSFFT_SOURCE,EYALROZ_PRINTF_SOURCE,MODELS}`
inputs for two clean cross-builds and QEMU invocation. Its `MODELS` input is
the upstream flat `models/v2` directory, unlike the per-word packaging stage.
Missing staged inputs skip that optional integration test; a skip is not build
or QEMU execution evidence. Full Product image build, corresponding-source
closure and real hardware acceptance are separate owners/gates.

The maintained recovery suite also imports `DualRealPackagingTests`. To exercise
its real payload boundary, supply `LIBREECHO_WAKE_TEST_DUAL_BINARY`,
`LIBREECHO_WAKE_TEST_LEGACY_BINARY`, `LIBREECHO_WAKE_TEST_ONNX_MODELS` (the
existing three ONNX files), both dual packaging variables above and
`LIBREECHO_PIPELINE_ROOT`. It invokes both six-argument packaging paths, extracts
the actual SquashFS payloads, checks every file digest and the builder/verifier
backend records, and requires all legacy model/notice records to be unchanged.
Without those explicit inputs only this integration case skips; synthetic
positive/negative packaging and image-contract tests still run.

## Reconciliation ledger

Reviewed #375 at `06960c3f503bfb5846acb8ad3b24d24e1e5dc229` and #341 at
`be207067843fcfa8ab56eaf6215373cf4bc6685c`. Local integration is additive, not a
merge of #341's replacement-only product contract:

| Source | Inclusion / deliberate divergence |
| --- | --- |
| #341 `5357a395ef0482479ab10edc2d467bbdeccd899c` | Tom Grozev's runtime builder, generator, operator config, smoke loader and build test are retained byte-for-byte. This includes absolute-path canonicalization, private dependency staging/downloader stamps, deterministic archives and the installed headers/license interface. |
| #341 `be207067843fcfa8ab56eaf6215373cf4bc6685c` | Retain its Apache model license/notice and per-word input layout. Adapt model staging to sibling engine directories under `wakeword/` per [Tom's #375 layout review](https://github.com/aslater3/LibreEcho-Platform/pull/375#issuecomment-7714693314); additionally pin required JSON metadata and copy all four dependency license texts from the runtime prefix. Do not adopt its four-argument replacement packager, removal of OWW licenses/models, deletion of `build_runtime.sh`, or single-MWW image engine claim. |
| #341 `7a91962eb` companion init fixture | Not copied: it changes the runtime/startup contract for the replacement backend. The current branch delegates init/fixture behavior to UI, including the paired new common-root selection and legacy-payload fallback. |
| #375 `9a28fba47` and `06960c3f5` | Preserve Andy Slater's ExecuTorch integration and Nick Lange's single-matmul mel-program pin. No ET/PTE pin, existing Makefile variable, positional interface or default selection is removed. |
| Image contracts | Keep all existing required OWW members and legacy metadata; require complete MWW model/license closure only when present or advertised. The independent verifier rejects partial/downgraded advertisements. The Radar staging test compares actual legacy metadata with its historical baseline in addition to pinning the changed function. |

Original microWakeWord integration: Tom Grozev
(`1491414+TomGrozev@users.noreply.github.com`),
[Platform #341](https://github.com/aslater3/LibreEcho-Platform/pull/341),
source commits listed above. The noreply identity matches the source commit
and GitHub's public `TomGrozev` user ID. Nick Lange's #375 source history and
contribution are preserved, not replaced or squashed.
