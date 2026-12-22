# Corrected D0 STT packaging (0.14.8 candidate)

## Contract

`package_feature.sh` keeps its eight positional arguments and takes the original
pinned upstream model files. It now **always** prepares corrected D0 internally.
Do not pass a pre-corrected decoder, use the old staging directory, apply the old
profile patch, or set `LIBREECHO_STT_DECODER_PROFILE`. There is no upstream-output
mode and no caller-supplied hash override. The recovery verifier permits D0 only.

The model is `sherpa-onnx-streaming-zipformer-en-20M-2023-02-17`:

| Decoder | Bytes | SHA-256 |
| --- | ---: | --- |
| Accepted upstream INT8 input | 539499 | `21e2a2acd961b3ac72f55be2f10f1a285e1b0b0ba010d7c0b6eab141411b163c` |
| Only prepared/package output (D0) | 539619 | `c03d093958235e695c65ca330f45567cd927ba224df11857f93e996be9cea291` |

Encoder, joiner, tokens and upstream README/license SHA-256 pins are unchanged
and enforced by the packager. The upstream directory is never modified. Model
weights are neither checked in nor downloaded by these tools/tests.

## Why these wire edits are correct for this pin

The upstream decoder's Gather consumes history token `y` directly. Negative
history must instead select the zero embedding, not the final embedding row.
For this exact quantized model row 0 dequantizes to all zeros, while the final
row is nonzero. D0 inserts `negative = Less(y, zero)` and
`corrected = Where(negative, init_id, y)`, changes Gather's index to `corrected`,
and adds INT64 scalar initializers `zero = 0` and `init_id = 0`.

`prepare_decoder.py` reproduces the reviewed ONNX serialization with three
stdlib-only byte edits (original-file offsets): graph-length prefix at 24,
first Gather at 28, and new initializers before graph doc_string at 538867.
The checked-in bytes contain only graph structure and two zero constants, not
weights. Existing weight payloads and all unrelated bytes remain unchanged.
Input size/hash, old splice bytes, and output size/hash all fail closed. This is
not a general model converter or a claim about arbitrary embeddings. It avoids
ONNX/protobuf/numpy version-dependent reserialization and has no target runtime
Python dependency. The D0 identity is byte-identical to the previously reviewed
D0 graph, not a new decoder variant.

## Product integration

Pin the Platform source to the commit carrying this change in the Product
component lock, including its `stt/prepare_decoder.py`. Invalidate any cached STT
payload built under the previous Platform pin; a cached old payload must not be
reused. No model pin change and no separate model-preparation dependency are
needed. Use a fresh output directory:

```sh
# Required values: PLATFORM_ROOT, PRODUCT_ROOT, STTD, MODEL_ROOT, OUTPUT_ROOT.
# STTD is the newly built static ARM32 daemon, not a host/test executable.
# MODEL_ROOT is the original pinned upstream directory, not corrected staging.
export LIBREECHO_PIPELINE_ROOT="$PRODUCT_ROOT/build"
mkdir -p "$OUTPUT_ROOT"
bash "$PLATFORM_ROOT/tools/mt8163-arm32/stt/package_feature.sh" \
  "$STTD" \
  "$MODEL_ROOT/encoder-epoch-99-avg-1.int8.onnx" \
  "$MODEL_ROOT/decoder-epoch-99-avg-1.int8.onnx" \
  "$MODEL_ROOT/joiner-epoch-99-avg-1.int8.onnx" \
  "$MODEL_ROOT/tokens.txt" "$MODEL_ROOT/README.md" \
  "$OUTPUT_ROOT/stt.squashfs" "$OUTPUT_ROOT/stt.manifest.json"
```

Feed those new payload/manifest paths into the existing external-STT image flow,
then run the recovery-image verifier from **the same pinned Platform checkout**.
It checks the STT manifest against fixed D0 policy independently of environment
or manifest-declared policy. Existing Product payload-content/hash verification
must still run: recovery-manifest checks alone are not proof of SquashFS bytes.
Keep original model notices and runtime licenses in the payload.

For an isolated decoder check (new output path required):

```sh
python3 "$PLATFORM_ROOT/tools/mt8163-arm32/stt/prepare_decoder.py" \
  "$MODEL_ROOT/decoder-epoch-99-avg-1.int8.onnx" "$OUTPUT_ROOT/d0.onnx"
```

Do not feed that isolated D0 output back into `package_feature.sh`.

## Tests and evidence boundaries

CI's normal `test_recovery_image_tools.py` runner imports the D0 policy tests.
Without externally supplied models it explicitly skips the real-model class;
this is not model-preparation evidence. To exercise **all seven** focused tests:

```sh
export LIBREECHO_STT_TEST_MODEL_ROOT="$MODEL_ROOT"
export LIBREECHO_STT_TEST_STTD="$STTD"
export LIBREECHO_PIPELINE_ROOT="$PRODUCT_ROOT/build"
python3 "$PLATFORM_ROOT/tools/mt8163-arm32/test_stt_decoder.py" -v
python3 "$PLATFORM_ROOT/tools/mt8163-arm32/test_recovery_image_tools.py"
```

The focused run checks repeated exact output, unchanged upstream bytes, output
mode, no overwrites/symlinks, FP32/already-D0/corrupt/truncated/extended inputs,
transform precondition/output-pin failures, fixed verifier policy (including
old environment settings), and actual SquashFS packaging/extraction. The
packaging test uses the real Product packager in an isolated temporary copy,
relocating only its fixed diagnostic-log path. It verifies extracted decoder
bytes independently of the generated manifest and rejects FP32/already-D0
packager inputs before payload creation. It requires `mksquashfs`, `unsquashfs`,
`file`, and `readelf`; no Python packages outside stdlib are needed.

Local observed result: seven focused tests passed with actual upstream model
and an existing static ARM32 daemon; broader host suite passed (213 tests,
20 explicitly skipped without pipeline/kernel/model fixtures). This proves
preparation and host packaging, not newly built daemon behavior, decoder
inference parity, a combined boot image, CI, publication or device acceptance.
Those remain separate Product/runtime validation gates.
