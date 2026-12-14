#!/usr/bin/env python3
"""Validate and stage additive microWakeWord inputs into a wakeword payload.

Source models use the #341 per-word layout: alexa/alexa.{json,tflite}.
No downloads or license-policy changes occur here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

HERE = Path(__file__).resolve().parent
MODEL_ROOT = "usr/local/share/libreecho/openwakeword/microwakeword"
LICENSE_ROOT = "usr/local/share/licenses/libreecho-microwakeword"
RUNTIME_LICENSES = (
    "TFLM-LICENSE.txt", "flatbuffers-LICENSE.txt", "kissfft-COPYING.txt",
    "eyalroz-printf-LICENSE.txt",
)
# esphome/micro-wake-word-models 40ff33f57f8fc6ad71a75ef085abbf742495b225.
# Pin metadata too: tensor arenas and feature stepping affect the runtime.
REVIEWED = {
    "alexa": {
        "tflite": "9011a8155b04de858c48038529235cbc0e42e9fca05a55bf588cb80a653a723b",
        "json": "1d999798b35b1fe2606465b75ab840be51c1811d2909d5e620cefb6e96f8abd0",
    },
    "vad": {
        "tflite": "7aa4db6d5fb7c5358609f6931e7847d303c16a43d178638bc14104f50d7eff5f",
        "json": "bd8c9cd4350814f761e651685ae5196e2a56521aaf5670071ba742927de58ed7",
    },
}


def regular(path: Path) -> Path:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"microWakeWord input is not a regular file: {path}")
    return path


def validate_models(root: Path) -> list[Path]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"microWakeWord models root is missing or a symlink: {root}")
    files = []
    names = set()
    for entry in sorted(root.iterdir()):
        name = entry.name
        if (entry.is_symlink() or not entry.is_dir() or
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name)):
            raise ValueError(f"unsafe microWakeWord model directory: {entry}")
        names.add(name)
        for extension in ("json", "tflite"):
            path = regular(entry / f"{name}.{extension}")
            data = path.read_bytes()
            expected = REVIEWED.get(name, {}).get(extension)
            if expected and hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"microWakeWord {name}.{extension} is not the reviewed model")
            if extension == "tflite":
                if not 1024 <= len(data) <= 8388608 or data[4:8] != b"TFL3":
                    raise ValueError(f"invalid microWakeWord TFLite FlatBuffer: {path}")
            else:
                if len(data) > 65536:
                    raise ValueError(f"microWakeWord metadata is too large: {path}")
                try:
                    metadata = json.loads(data)
                except (ValueError, UnicodeDecodeError) as exc:
                    raise ValueError(f"invalid microWakeWord JSON: {path}") from exc
                if (not isinstance(metadata, dict) or metadata.get("type") != "micro" or
                        metadata.get("version") != 2 or
                        metadata.get("model") != f"{name}.tflite" or
                        not isinstance(metadata.get("micro"), dict)):
                    raise ValueError(f"invalid microWakeWord model metadata: {path}")
                micro = metadata["micro"]
                for key in ("tensor_arena_size", "feature_step_size", "sliding_window_size"):
                    if type(micro.get(key)) is not int or micro[key] <= 0:
                        raise ValueError(f"invalid microWakeWord {key}: {path}")
                cutoff = micro.get("probability_cutoff")
                if type(cutoff) not in (int, float) or not 0 < cutoff <= 1:
                    raise ValueError(f"invalid microWakeWord probability_cutoff: {path}")
            files.append(path)
    if not REVIEWED.keys() <= names:
        raise ValueError("required microWakeWord models are missing: alexa and vad")
    return files


def stage(models: Path, prefix: Path, target: Path) -> None:
    files = validate_models(models)
    if prefix.is_symlink() or not prefix.is_dir():
        raise ValueError(f"microWakeWord runtime prefix is missing or a symlink: {prefix}")
    licenses = [regular(prefix / "share/licenses" / name) for name in RUNTIME_LICENSES]
    licenses += [regular(HERE / "MICROWAKEWORD-LICENSE.txt"),
                 regular(HERE / "MICROWAKEWORD-NOTICE.txt")]
    for path in files:
        destination = target / MODEL_ROOT / path.parent.name / path.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        destination.chmod(0o644)
    for path in licenses:
        if path.parent == HERE:
            name = "LICENSE.txt" if path.name.endswith("-LICENSE.txt") else "NOTICE.txt"
        else:
            name = "runtime/" + path.name
        destination = target / LICENSE_ROOT / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        destination.chmod(0o644)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    try:
        stage(args.models, args.prefix, args.target)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
