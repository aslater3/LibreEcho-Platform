#!/usr/bin/env python3
"""D0 policy tests plus opt-in real upstream model/package integration.

CI runs the policy/rejection tests without downloading model weights. Set
LIBREECHO_STT_TEST_MODEL_ROOT for real-model tests. Packaging additionally uses
LIBREECHO_STT_TEST_STTD and LIBREECHO_PIPELINE_ROOT (real Product packager).
"""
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
sys.path.insert(0, str(HERE / 'stt'))
import prepare_decoder as decoder


def load_verifier():
    spec = importlib.util.spec_from_file_location('stt_test_verifier', HERE / 'verify_recovery_image.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


verifier = load_verifier()
DECODER = 'decoder-epoch-99-avg-1.int8.onnx'
MEMBER = 'usr/local/share/libreecho/stt/' + DECODER


def valid_files():
    files = {
        'usr/local/sbin/libreecho-sttd': {'sha256': '0' * 64},
        MEMBER: {'sha256': decoder.D0_SHA256},
        'usr/local/share/libreecho/stt/encoder-epoch-99-avg-1.int8.onnx':
            {'sha256': '3810755ce7c3ab26b42a8bcf39d191308fa27fb0f53358823ba46141d03b7eb3'},
        'usr/local/share/libreecho/stt/joiner-epoch-99-avg-1.int8.onnx':
            {'sha256': 'e085d73b593cf9b0707f370dbd656d58327d3fe36d80d849202ef81df02cb01e'},
        'usr/local/share/libreecho/stt/tokens.txt':
            {'sha256': '49e3c2646595fd907228b3c6787069658f67b17377c60aeb8619c4551b2316fb'},
        'usr/local/share/licenses/libreecho-stt-model/MODEL-LICENSE.md':
            {'sha256': '505f6b0e8a39f066a0794c4fb0b5689533d3bcd9d1dc5e5f47ccffeef1af9877'},
    }
    for name in ('RUNTIME-NOTICES.txt', 'ONNX-Runtime-MIT.txt',
                 'sherpa-onnx-Apache-2.0.txt', 'SpeexDSP-COPYING.txt'):
        files['usr/local/share/licenses/libreecho-stt-runtime/' + name] = {'sha256': '0' * 64}
    return files


class SttDecoderPolicyTests(unittest.TestCase):
    def test_verifier_d0_only_even_with_old_profile_environment(self):
        for profile in ('upstream', 'd0', 'anything'):
            with self.subTest(profile=profile), mock.patch.dict(os.environ, LIBREECHO_STT_DECODER_PROFILE=profile):
                verifier.validate_stt_payload_files(valid_files())
                for digest in (decoder.UPSTREAM_SHA256, 'f' * 64, '', decoder.D0_SHA256.upper()):
                    files = valid_files()
                    files[MEMBER]['sha256'] = digest
                    with self.assertRaises(SystemExit):
                        verifier.validate_stt_payload_files(files)

    def test_missing_and_malformed_manifest_rejected(self):
        for member in valid_files():
            files = valid_files()
            del files[member]
            with self.subTest(member=member), self.assertRaises(SystemExit):
                verifier.validate_stt_payload_files(files)
        for files in (None, {}, {MEMBER: None}):
            with self.assertRaises(SystemExit):
                verifier.validate_stt_payload_files(files)

    def test_arbitrary_bytes_rejected_without_output(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            source, output = root / 'input', root / 'output'
            source.write_bytes(b'not ONNX')
            with self.assertRaises(ValueError):
                decoder.prepare(source, output)
            self.assertFalse(output.exists())
            source.unlink()
            source.symlink_to(root / 'missing')
            with self.assertRaises(ValueError):
                decoder.prepare(source, output)
            self.assertFalse(output.exists())


class SttDecoderRealModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        value = os.environ.get('LIBREECHO_STT_TEST_MODEL_ROOT')
        if not value:
            raise unittest.SkipTest('set LIBREECHO_STT_TEST_MODEL_ROOT for real upstream model tests')
        cls.model = Path(value)
        cls.original = (cls.model / DECODER).read_bytes()
        decoder.verify_decoder(cls.original, upstream=True)

    def test_exact_repeatable_d0_and_source_unchanged(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            for name in ('a', 'b'):
                decoder.prepare(self.model / DECODER, root / name)
                decoder.verify_decoder((root / name).read_bytes())
                self.assertEqual((root / name).stat().st_mode & 0o777, 0o644)
            self.assertEqual((root / 'a').read_bytes(), (root / 'b').read_bytes())
            self.assertEqual((self.model / DECODER).read_bytes(), self.original)

    def test_wrong_inputs_and_tampered_transform_fail_closed(self):
        d0 = decoder.corrected(self.original)
        for blob in (d0, self.original[:-1], self.original + b'\0',
                     bytes([self.original[0] ^ 1]) + self.original[1:],
                     (self.model / 'decoder-epoch-99-avg-1.onnx').read_bytes()):
            with self.subTest(size=len(blob)), self.assertRaises(ValueError):
                decoder.corrected(blob)
        with mock.patch.object(decoder, 'EDITS', ()):
            with self.assertRaisesRegex(ValueError, 'pinned D0'):
                decoder.corrected(self.original)
        with mock.patch.object(decoder, 'EDITS', ((24, b'wrong', b''),)):
            with self.assertRaisesRegex(ValueError, 'precondition'):
                decoder.corrected(self.original)
        for blob in (self.original, d0[:-1], d0 + b'\0', d0[:100] + b'X' + d0[101:]):
            with self.assertRaises(ValueError):
                decoder.verify_decoder(blob)

    def test_never_overwrites_files_or_symlinks(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            output = root / 'existing'
            output.write_bytes(b'preserve')
            for path in (output, root / 'link'):
                if path != output:
                    path.symlink_to(output)
                with self.assertRaises(FileExistsError):
                    decoder.prepare(self.model / DECODER, path)
                self.assertEqual(output.read_bytes(), b'preserve')
            source_link = root / 'source-link'
            source_link.symlink_to(self.model / DECODER)
            with self.assertRaises(ValueError):
                decoder.prepare(source_link, root / 'new')

    def test_real_feature_package_and_rejection(self):
        sttd = os.environ.get('LIBREECHO_STT_TEST_STTD')
        pipeline = os.environ.get('LIBREECHO_PIPELINE_ROOT')
        if not sttd or not pipeline:
            self.skipTest('set LIBREECHO_STT_TEST_STTD and LIBREECHO_PIPELINE_ROOT for actual packaging')
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            # Execute the actual Product packager with its fixed diagnostic-log
            # path relocated; all packaging instructions remain unchanged.
            pipeline_copy = root / 'pipeline'
            pipeline_copy.mkdir()
            script = (Path(pipeline) / 'package_feature_payload.sh').read_text()
            script = script.replace('/tmp/libreecho-feature-mksquashfs.log',
                                    str(root / 'mksquashfs.log'))
            packager = pipeline_copy / 'package_feature_payload.sh'
            packager.write_text(script)
            packager.chmod(0o755)
            env = dict(os.environ, LIBREECHO_PIPELINE_ROOT=str(pipeline_copy), TMPDIR=str(root))
            payload, manifest = root / 'stt.squashfs', root / 'stt.manifest.json'
            command = ['bash', str(HERE / 'stt/package_feature.sh'), sttd,
                       str(self.model / 'encoder-epoch-99-avg-1.int8.onnx'),
                       str(self.model / DECODER),
                       str(self.model / 'joiner-epoch-99-avg-1.int8.onnx'),
                       str(self.model / 'tokens.txt'), str(self.model / 'README.md'),
                       str(payload), str(manifest)]
            result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            records = json.loads(manifest.read_text())
            verifier.validate_stt_payload_files(records['files'])
            self.assertEqual(records['files'][MEMBER]['sha256'], decoder.D0_SHA256)
            actual = subprocess.run(['unsquashfs', '-cat', str(payload), MEMBER],
                                    capture_output=True, timeout=60, check=True).stdout
            decoder.verify_decoder(actual)
            self.assertEqual(actual, decoder.corrected(self.original))
            # Manifest-only and actual-byte rejection are separate assertions.
            bad = copy.deepcopy(records['files'])
            bad[MEMBER]['sha256'] = decoder.UPSTREAM_SHA256
            with self.assertRaises(SystemExit):
                verifier.validate_stt_payload_files(bad)
            corrected_input = root / 'already-d0.onnx'
            corrected_input.write_bytes(actual)
            for invalid in (corrected_input, self.model / 'decoder-epoch-99-avg-1.onnx'):
                rejected = list(command)
                rejected[4] = str(invalid)
                rejected[-2:] = [str(root / 'rejected.squashfs'), str(root / 'rejected.json')]
                result = subprocess.run(rejected, env=env, capture_output=True, text=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('decoder is not the reviewed English int8 model', result.stderr)
                self.assertFalse((root / 'rejected.squashfs').exists())
                self.assertFalse((root / 'rejected.json').exists())


if __name__ == '__main__':
    unittest.main()
