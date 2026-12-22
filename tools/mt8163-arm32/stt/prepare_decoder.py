#!/usr/bin/env python3
"""Exact upstream INT8 -> D0 decoder rewrite; Python standard library only.

This is deliberately not a general ONNX editor. The three protobuf wire edits
are guarded by whole-file input/output hashes and expected old bytes. No model
weights are stored here. See README.md for the graph semantics and provenance.
"""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import sys

UPSTREAM_SHA256 = "21e2a2acd961b3ac72f55be2f10f1a285e1b0b0ba010d7c0b6eab141411b163c"
D0_SHA256 = "c03d093958235e695c65ca330f45567cd927ba224df11857f93e996be9cea291"
UPSTREAM_SIZE = 539499
D0_SIZE = 539619

# Offsets are in the original file; apply in reverse order.
# 1. GraphProto length grows by 120 bytes (field 7 of ModelProto).
# 2. Insert Less/Where before Gather; change its index y -> corrected.
# 3. Append scalar INT64 initializers zero/init_id, both zero (before doc_string).
EDITS = (
    (24, bytes.fromhex("3ac4f420"), bytes.fromhex("3abcf520")),
    (28,
     b'\x0a\x85\x01\x0a\x22decoder.embedding.weight_quantized\x0a\x01y'
     b'\x12\x2c/decoder/embedding/Gather_output_0_quantized'
     b'\x1a\x19/decoder/embedding/Gather\x22\x06Gather'
     b'\x2a\x0b\x0a\x04axis\x18\x00\xa0\x01\x02',
     b'\x0a\x19\x0a\x01y\x0a\x04zero\x12\x08negative\x22\x04Less'
     b'\x0a\x28\x0a\x08negative\x0a\x07init_id\x0a\x01y'
     b'\x12\x09corrected\x22\x05Where'
     b'\x0a\x8d\x01\x0a\x22decoder.embedding.weight_quantized'
     b'\x0a\x09corrected\x12\x2c/decoder/embedding/Gather_output_0_quantized'
     b'\x1a\x19/decoder/embedding/Gather\x22\x06Gather'
     b'\x2a\x0b\x0a\x04axis\x18\x00\xa0\x01\x02'),
    (538867, b'',
     b'\x2a\x12\x10\x07\x42\x04zero\x4a\x08' + bytes(8) +
     b'\x2a\x15\x10\x07\x42\x07init_id\x4a\x08' + bytes(8)),
)


def verify_decoder(data, *, upstream=False):
    size, digest = (UPSTREAM_SIZE, UPSTREAM_SHA256) if upstream else (D0_SIZE, D0_SHA256)
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("decoder does not match pinned " + ("upstream INT8" if upstream else "D0"))


def corrected(data):
    verify_decoder(data, upstream=True)
    for offset, old, new in reversed(EDITS):
        if data[offset:offset + len(old)] != old:
            raise ValueError("decoder wire precondition changed")
        data = data[:offset] + new + data[offset + len(old):]
    verify_decoder(data)
    return data


def prepare(source, output):
    # A single bounded snapshot is checked before writing. Never overwrite an
    # existing output (including symlinks); failed writes remove only our file.
    if source.is_symlink() or not source.is_file():
        raise ValueError("decoder input must be a regular non-symlink file")
    with source.open('rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode) or source.is_symlink():
            raise ValueError("decoder input must be a regular non-symlink file")
        data = stream.read(UPSTREAM_SIZE + 1)
    data = corrected(data)
    with output.open('xb') as stream:
        try:
            os.fchmod(stream.fileno(), 0o644)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            output.unlink()
            raise
    verify_decoder(output.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        prepare(args.source, args.output)
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"D0 {D0_SHA256}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
