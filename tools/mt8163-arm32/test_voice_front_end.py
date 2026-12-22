import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_recovery_image as builder
import verify_recovery_image as verifier


class VoiceFrontEnd(unittest.TestCase):
    @patch.dict(os.environ, {"LIBREECHO_VOICE_FRONT_END": "radar-v1"})
    def test_board_channel_and_member(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "etc/libreecho").mkdir(parents=True)
            manifest = {}
            for target, channel in [("biscuit", "dev"), ("radar_puffin", "stable")]:
                with self.assertRaises(ValueError):
                    builder.add_voice_front_end(root, manifest, target, channel)
            builder.add_voice_front_end(root, manifest, "radar_puffin", "dev")
            marker = "etc/libreecho/voice-front-end"
            data = (root / marker).read_bytes()
            self.assertEqual(data, b"radar-v1\n")
            items = {marker: verifier.Entry(marker, 0o100644, 0, 0, 0, data)}
            for target, channel, meta, error in [
                    ("biscuit", "dev", manifest, "unexpected"),
                    ("radar_puffin", "stable", manifest, "unexpected"),
                    ("radar_puffin", "dev", {}, "unexpected"),
                    ("radar_puffin", "dev", manifest, "missing front-end controls")]:
                with self.assertRaisesRegex(SystemExit, error):
                    verifier.validate_voice_front_end(items, meta, target, channel)
            with self.assertRaisesRegex(SystemExit, "lacks"):
                verifier.validate_voice_front_end({}, manifest, "radar_puffin", "dev")

    @patch.dict(os.environ, {"LIBREECHO_VOICE_FRONT_END": "off"})
    def test_default_absent(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = {}
            builder.add_voice_front_end(Path(td), manifest, "radar_puffin", "dev")
            self.assertFalse(manifest)
            self.assertFalse(list(Path(td).iterdir()))
            verifier.validate_voice_front_end({}, manifest, "radar_puffin", "dev")
