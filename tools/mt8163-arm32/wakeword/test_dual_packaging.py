#!/usr/bin/env python3
"""Host regression tests for additive dual wakeword packaging (synthetic inputs)."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


stage = load("dual_stage", HERE / "stage_micro_wake_word.py")
builder = load("dual_image_builder", TOOLS / "build_recovery_image.py")
verifier = load("dual_image_verifier", TOOLS / "verify_recovery_image.py")


def model_fixture(root: Path, name: str) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / f"{name}.tflite").write_bytes(b"\0\0\0\0TFL3" + b"\0" * 1024)
    (directory / f"{name}.json").write_text(json.dumps({
        "type": "micro", "version": 2, "model": f"{name}.tflite",
        "micro": {"probability_cutoff": 0.9, "sliding_window_size": 5,
                  "feature_step_size": 10, "tensor_arena_size": 22348},
    }))


class DualModelStagingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="dual-model-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.models = self.root / "models"
        for name in ("alexa", "vad", "okay_nabu"):
            model_fixture(self.models, name)
        self.prefix = self.root / "prefix"
        for name in stage.RUNTIME_LICENSES:
            path = self.prefix / "share/licenses" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("synthetic license test fixture: " + name)
        self.target = self.root / "payload"
        # Explicitly use synthetic model hashes only in the success-fixture
        # cases. Production pins are exercised separately below.
        self.fixture_pins = {
            name: {extension: hashlib.sha256(
                (self.models / name / f"{name}.{extension}").read_bytes()).hexdigest()
                   for extension in ("json", "tflite")}
            for name in ("alexa", "vad")
        }

    def run_stage(self):
        with mock.patch.object(stage, "REVIEWED", self.fixture_pins):
            stage.stage(self.models, self.prefix, self.target)

    def test_stages_nested_models_and_all_licenses_without_touching_oww(self):
        old = self.target / "usr/local/share/libreecho/openwakeword/alexa_v0.1.onnx"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"existing ONNX model fixture")
        self.run_stage()
        self.assertEqual(old.read_bytes(), b"existing ONNX model fixture")
        for name in ("alexa", "vad", "okay_nabu"):
            for extension in ("json", "tflite"):
                installed = self.target / stage.MODEL_ROOT / name / f"{name}.{extension}"
                self.assertEqual(installed.read_bytes(),
                                 (self.models / name / installed.name).read_bytes())
                self.assertEqual(installed.stat().st_mode & 0o777, 0o644)
        license_root = self.target / stage.LICENSE_ROOT
        self.assertIn("Apache License", (license_root / "LICENSE.txt").read_text())
        self.assertIn("Open Home Foundation", (license_root / "NOTICE.txt").read_text())
        for name in stage.RUNTIME_LICENSES:
            self.assertTrue((license_root / "runtime" / name).is_file())

    def test_production_hashes_reject_substituted_model(self):
        with self.assertRaisesRegex(ValueError, "not the reviewed model"):
            stage.validate_models(self.models)

    def test_required_metadata_is_pinned_as_well_as_weights(self):
        path = self.models / "alexa/alexa.json"
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "alexa.json is not the reviewed"):
            self.run_stage()
        self.assertFalse(self.target.exists())

    def test_missing_pair_or_license_fails_before_staging(self):
        for path in (self.models / "vad/vad.tflite",
                     self.prefix / "share/licenses/TFLM-LICENSE.txt"):
            with self.subTest(path=path):
                data = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    self.run_stage()
                self.assertFalse(self.target.exists())
                path.write_bytes(data)

    def test_symlinked_model_or_license_is_rejected(self):
        for path in (self.models / "alexa/alexa.json",
                     self.prefix / "share/licenses/kissfft-COPYING.txt"):
            with self.subTest(path=path):
                data = path.read_bytes()
                original = self.root / "original"
                original.write_bytes(data)
                path.unlink()
                path.symlink_to(original)
                with self.assertRaisesRegex(ValueError, "not a regular file"):
                    self.run_stage()
                path.unlink()
                path.write_bytes(data)

    def test_optional_model_format_and_json_are_validated(self):
        path = self.models / "okay_nabu/okay_nabu.json"
        for data in ("broken JSON", "[]", json.dumps({"type": "micro"})):
            with self.subTest(data=data):
                path.write_text(data)
                with self.assertRaisesRegex(ValueError, "invalid microWakeWord"):
                    self.run_stage()


class DualWakewordImageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="dual-image-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.payload = self.root / "wakeword.squashfs"
        self.payload.write_bytes(b"synthetic payload identity fixture")
        self.feature = {
            "schema_version": 1, "feature_id": "wakeword", "format": "squashfs-lz4",
            "payload": {"filename": self.payload.name,
                        "sha256": hashlib.sha256(self.payload.read_bytes()).hexdigest(),
                        "size": self.payload.stat().st_size},
            "files": {},
        }
        self.oww_files = [
            "usr/local/sbin/libreecho-waked",
            *["usr/local/share/libreecho/openwakeword/" + name for name in (
                "melspectrogram.onnx", "embedding_model.onnx", "alexa_v0.1.onnx")],
            *["usr/local/share/licenses/libreecho-openwakeword/" + name for name in (
                "MODEL-LICENSE.txt", "CC-BY-NC-SA-4.0.txt", "runtime/RUNTIME-NOTICES.txt",
                "runtime/ONNX-Runtime-MIT.txt", "runtime/SpeexDSP-COPYING.txt")],
        ]
        self.micro_files = [
            stage.MODEL_ROOT + f"/{name}/{name}.{extension}"
            for name in ("alexa", "vad") for extension in ("json", "tflite")
        ] + [stage.LICENSE_ROOT + "/" + name for name in (
            "LICENSE.txt", "NOTICE.txt",
            *("runtime/" + name for name in stage.RUNTIME_LICENSES))]
        for path in self.oww_files:
            self.feature["files"][path] = {"sha256": "a" * 64}

    def build_manifest(self):
        path = self.root / "manifest.json"
        path.write_text(json.dumps(self.feature))
        manifest = {}
        builder.add_wakeword_external_payload(self.payload, path, manifest)
        return manifest["wakeword"]

    def add_micro(self, legacy=False):
        if not legacy:
            self.oww_files = [path.replace(
                "usr/local/share/libreecho/openwakeword/",
                "usr/local/share/libreecho/wakeword/openwakeword/") for path in self.oww_files]
            self.feature["files"] = {path.replace(
                "usr/local/share/libreecho/openwakeword/",
                "usr/local/share/libreecho/wakeword/openwakeword/"): record
                for path, record in self.feature["files"].items()}
        paths = self.micro_files if not legacy else [path.replace(
            "libreecho/wakeword/microwakeword/", "libreecho/openwakeword/microwakeword/")
            for path in self.micro_files]
        for path in paths:
            self.feature["files"][path] = {"sha256": "b" * 64}

    def test_existing_nested_dual_payload_remains_accepted(self):
        self.add_micro(legacy=True)
        manifest = self.build_manifest()
        verifier.validate_wakeword_backends(manifest, self.feature["files"])

    def test_mixed_roots_rejected_even_with_complete_models(self):
        self.add_micro()
        manifest = self.build_manifest()
        for path in (
            "usr/local/share/libreecho/openwakeword/alexa_v0.1.onnx",
            "usr/local/share/libreecho/openwakeword/microwakeword/vad/vad.json",
        ):
            with self.subTest(path=path):
                self.feature["files"][path] = {"sha256": "a" * 64}
                with self.assertRaisesRegex(SystemExit, "mixed wakeword"):
                    self.build_manifest()
                with self.assertRaisesRegex(SystemExit, "mixed wakeword"):
                    verifier.validate_wakeword_backends(manifest, self.feature["files"])
                del self.feature["files"][path]

    def test_new_oww_root_alone_cannot_downgrade_to_single_engine(self):
        self.add_micro()
        manifest = self.build_manifest()
        for path in self.micro_files:
            del self.feature["files"][path]
        with self.assertRaisesRegex(SystemExit, "dual wakeword feature member missing"):
            self.build_manifest()
        with self.assertRaisesRegex(SystemExit, "dual wakeword payload member missing"):
            verifier.validate_wakeword_backends(manifest, self.feature["files"])

    def test_legacy_contract_is_unchanged(self):
        manifest = self.build_manifest()
        self.assertEqual(manifest["engine"], "openwakeword-onnx")
        self.assertEqual(manifest["model_license"], "CC-BY-NC-SA-4.0")
        self.assertTrue(manifest["development_model"])
        self.assertNotIn("engines", manifest)
        verifier.validate_wakeword_backends(manifest, self.feature["files"])

    def test_dual_round_trip_preserves_legacy_metadata_and_records_both_licenses(self):
        legacy = self.build_manifest()
        self.add_micro()
        dual = self.build_manifest()
        for key in set(legacy) - {"payload"}:
            self.assertEqual(dual[key], legacy[key], key)
        self.assertEqual(dual["engines"], ["openwakeword-executorch", "microwakeword-tflm"])
        self.assertEqual(dual["model_licenses"]["microwakeword-tflm"], "Apache-2.0")
        verifier.validate_wakeword_backends(dual, self.feature["files"])

    def test_builder_and_verifier_reject_each_missing_micro_member(self):
        self.add_micro()
        manifest = self.build_manifest()
        for path in self.micro_files:
            with self.subTest(path=path):
                saved = self.feature["files"].pop(path)
                with self.assertRaisesRegex(SystemExit, "dual wakeword feature member missing"):
                    self.build_manifest()
                with self.assertRaisesRegex(SystemExit, "dual wakeword payload member missing"):
                    verifier.validate_wakeword_backends(manifest, self.feature["files"])
                self.feature["files"][path] = saved

    def test_dual_does_not_allow_missing_oww_models_or_notices(self):
        self.add_micro()
        for path in self.oww_files:
            with self.subTest(path=path):
                saved = self.feature["files"].pop(path)
                with self.assertRaisesRegex(SystemExit, "wakeword feature member missing"):
                    self.build_manifest()
                with self.assertRaisesRegex(SystemExit, "wakeword payload member missing"):
                    verifier.validate_wakeword_backends({}, self.feature["files"])
                self.feature["files"][path] = saved

    def test_verifier_rejects_downgraded_or_false_dual_advertisement(self):
        self.add_micro()
        manifest = self.build_manifest()
        for field in ("engines", "model_licenses"):
            changed = copy.deepcopy(manifest)
            del changed[field]
            with self.subTest(field=field), self.assertRaisesRegex(SystemExit, "backend/license"):
                verifier.validate_wakeword_backends(changed, self.feature["files"])
        with self.assertRaisesRegex(SystemExit, "backend/license"):
            verifier.validate_wakeword_backends(manifest,
                {path.replace("libreecho/wakeword/openwakeword/",
                              "libreecho/openwakeword/"): record
                 for path, record in self.feature["files"].items()
                 if path in self.oww_files})

    def test_payload_identity_and_unsafe_records_remain_fail_closed(self):
        self.add_micro()
        self.feature["files"]["../unsafe"] = {"sha256": "a" * 64}
        with self.assertRaisesRegex(SystemExit, "unsafe wakeword"):
            self.build_manifest()
        del self.feature["files"]["../unsafe"]
        self.payload.write_bytes(b"changed fixture")
        with self.assertRaisesRegex(SystemExit, "does not match"):
            self.build_manifest()


class DualBuildGlueTests(unittest.TestCase):
    def test_runtime_rejects_each_missing_mww_component_before_building(self):
        components = ("include/microwakeword/operators.h", "lib/libtflm-micro.a",
                      "lib/libmicrowakeword-frontend.a")
        with tempfile.TemporaryDirectory(prefix="dual-build-test-") as temporary:
            root = Path(temporary)
            prefix = root / "mww"
            for component in components:
                path = prefix / component
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"synthetic prefix fixture")
            env = dict(os.environ, LIBREECHO_WAKE_MWW_PREFIX=str(prefix),
                       LIBREECHO_WAKE_PTE_DIR=str(root / "pte"),
                       LIBREECHO_WAKE_RELINK_OUTPUT=str(root / "relink"))
            for component in components:
                path = prefix / component
                path.unlink()
                result = subprocess.run(
                    ["bash", str(HERE / "build_runtime.sh"), *([str(root)] * 5),
                     str(root / "output")], env=env, capture_output=True, text=True,
                    timeout=30)
                with self.subTest(component=component):
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("incomplete microWakeWord runtime prefix: " + component,
                                  result.stderr)
                    self.assertFalse((root / "output").exists())
                    self.assertFalse((root / "relink").exists())
                path.write_bytes(b"synthetic prefix fixture")

    def test_package_rejects_partial_dual_environment_before_staging(self):
        for supplied, missing in (("LIBREECHO_MWW_MODELS", "LIBREECHO_WAKE_MWW_PREFIX"),
                                  ("LIBREECHO_WAKE_MWW_PREFIX", "LIBREECHO_MWW_MODELS")):
            env = {key: value for key, value in os.environ.items()
                   if key not in ("LIBREECHO_MWW_MODELS", "LIBREECHO_WAKE_MWW_PREFIX")}
            env[supplied] = "/unused-fixture-path"
            result = subprocess.run(["bash", str(HERE / "package_feature.sh"),
                                     *(["unused-fixture"] * 6)],
                                    env=env, capture_output=True, text=True, timeout=30)
            with self.subTest(supplied=supplied):
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("dual packaging requires " + missing, result.stderr)

    def test_dual_build_preserves_et_inputs_and_exact_relink_snapshot(self):
        source = (HERE / "build_runtime.sh").read_text()
        for contract in (
            "wake_target=build/libreecho-waked-executorch-arm32",
            "wake_target=build/libreecho-waked-dual-arm32",
            'WAKE_ET_PREFIX="$ET_PREFIX" WAKE_PTE_DIR="$PTE_DIR"',
            'WAKE_TFLM_INCLUDE="$MWW_PREFIX/include"',
            'WAKE_TFLM_LIB="$MWW_PREFIX/lib/libtflm-micro.a"',
            'WAKE_TFLM_FRONTEND_LIB="$MWW_PREFIX/lib/libmicrowakeword-frontend.a"',
            '$(WAKE_DUAL_ARM_OBJECTS)',
            'install -m 0755 "$UI_SOURCE/$wake_target" "$OUTPUT"',
        ):
            self.assertIn(contract, source)


class DualRealPackagingTests(unittest.TestCase):
    """Optional real-ELF/model test; no substitutes for pinned public inputs."""

    def test_real_dual_and_legacy_payloads_match_their_manifests(self):
        variables = (
            "LIBREECHO_WAKE_TEST_DUAL_BINARY", "LIBREECHO_WAKE_TEST_LEGACY_BINARY",
            "LIBREECHO_WAKE_TEST_ONNX_MODELS", "LIBREECHO_WAKE_MWW_PREFIX",
            "LIBREECHO_MWW_MODELS", "LIBREECHO_PIPELINE_ROOT",
        )
        missing = [name for name in variables if not os.environ.get(name)]
        if missing:
            self.skipTest("real wake packaging inputs not supplied: " + ", ".join(missing))
        models = Path(os.environ["LIBREECHO_WAKE_TEST_ONNX_MODELS"])
        with tempfile.TemporaryDirectory(prefix="dual-real-package-") as temporary:
            root = Path(temporary)
            records = {}
            for backend in ("dual", "legacy"):
                env = dict(os.environ)
                if backend == "legacy":
                    for name in ("LIBREECHO_WAKE_MWW_PREFIX", "LIBREECHO_MWW_MODELS"):
                        env.pop(name, None)
                payload = root / f"{backend}.squashfs"
                manifest = root / f"{backend}.json"
                subprocess.run([
                    "bash", str(HERE / "package_feature.sh"),
                    env[f"LIBREECHO_WAKE_TEST_{backend.upper()}_BINARY"],
                    *[str(models / name) for name in (
                        "melspectrogram.onnx", "embedding_model.onnx", "alexa_v0.1.onnx")],
                    str(payload), str(manifest),
                ], env=env, check=True, capture_output=True, text=True, timeout=120)
                image = {}
                builder.add_wakeword_external_payload(payload, manifest, image)
                record = image["wakeword"]
                files = record["payload"]["files"]
                verifier.validate_wakeword_backends(record, files)
                extracted = root / backend
                subprocess.run(["unsquashfs", "-d", str(extracted), str(payload)],
                               check=True, capture_output=True, timeout=120)
                actual = {str(path.relative_to(extracted))
                          for path in extracted.rglob("*") if path.is_file()}
                self.assertEqual(actual, set(files))
                for relative, metadata in files.items():
                    path = extracted / relative
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                                     metadata["sha256"], relative)
                records[backend] = files
                self.assertEqual("engines" in record, backend == "dual")
            # Only the daemon and additive MWW files may differ. Existing model
            # and notice bytes must survive the real packaging boundary intact.
            for relative, metadata in records["legacy"].items():
                if relative != "usr/local/sbin/libreecho-waked":
                    relocated = relative.replace("libreecho/openwakeword/",
                                                 "libreecho/wakeword/openwakeword/")
                    self.assertEqual(records["dual"][relocated], metadata, relative)
            self.assertFalse(any(path.startswith("usr/local/share/libreecho/openwakeword/")
                                 for path in records["dual"]))
            for word in ("alexa", "vad"):
                for extension in ("json", "tflite"):
                    self.assertIn(f"{stage.MODEL_ROOT}/{word}/{word}.{extension}",
                                  records["dual"])
            self.assertGreater(len(records["dual"]), len(records["legacy"]))


class MicroWakeWordOperatorTests(unittest.TestCase):
    def test_generator_accepts_reviewed_list_and_rejects_duplicate(self):
        generator = load("dual_operators", HERE / "generate_micro_wake_word_operators.py")
        operators = generator.load_operators(HERE / "micro_wake_word_operators.config")
        self.assertEqual(len(operators), 20)
        with tempfile.TemporaryDirectory(prefix="dual-ops-test-") as temporary:
            root = Path(temporary)
            subprocess.run([sys.executable, str(HERE / "generate_micro_wake_word_operators.py"),
                            str(HERE / "micro_wake_word_operators.config"), str(root / "out")],
                           check=True, capture_output=True, text=True, timeout=30)
            self.assertTrue((root / "out/include/microwakeword/operators.h").is_file())
            config = root / "duplicate.config"
            config.write_text((HERE / "micro_wake_word_operators.config").read_text()
                              + "\n" + " ".join(operators[0]) + "\n")
            with self.assertRaises(ValueError):
                generator.load_operators(config)


if __name__ == "__main__":
    unittest.main(verbosity=2)
