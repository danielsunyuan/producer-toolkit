"""Offline regression for optional DeFormer 12-stem separation."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

from producer_toolkit.cli import main
from producer_toolkit.processor import DEFORMER_STEM_NAMES
from producer_toolkit.processor.deformer_processor import (
    RELEASE_CHECKPOINTS,
    extract_stems,
    resolve_checkpoint,
)


class DeformerWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name)
        self.source = self.root / "input.wav"
        tone = np.sin(np.arange(4410) * 0.1) * 0.1
        sf.write(str(self.source), np.column_stack([tone, tone]), 44100)
        self.original = self.source.read_bytes()
        self.output = self.root / "outputs"
        self.output.mkdir()
        self.sentinel = self.output / "unrelated.wav"
        self.sentinel.write_bytes(b"never delete me")
        self.ckpt = self.root / "deformer_s.pt"
        self.ckpt.write_bytes(b"fixture-checkpoint")

    def assert_preserved(self):
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(self.sentinel.read_bytes(), b"never delete me")
        self.assertFalse(list(self.output.glob(".ptk-*")))

    def fake_deformer(self, command, **kwargs):
        self.assertEqual(command[1:3], ["-m", "deformer.cli"])
        self.assertIn("--ckpt", command)
        out = Path(command[command.index("-o") + 1])
        destination = out / self.source.stem
        destination.mkdir(parents=True)
        for name in DEFORMER_STEM_NAMES:
            sf.write(str(destination / (name + ".wav")), np.zeros((4410, 2)), 44100)
        return subprocess.CompletedProcess(command, 0)

    @patch("producer_toolkit.processor.deformer_processor.require_deformer")
    @patch("producer_toolkit.processor.deformer_processor.subprocess.run")
    def test_twelve_stems_and_manifest(self, run, require):
        run.side_effect = self.fake_deformer
        extract_stems(self.source, self.output, analyze_features=False, ckpt=self.ckpt)
        self.assertEqual(len(list(self.output.glob("*.wav"))), 13)
        manifest = json.loads((self.output / "manifest.json").read_text())
        self.assertEqual(manifest["engine"], "deformer")
        self.assertEqual(manifest["model"], "deformer_s.pt")
        self.assertEqual(manifest["artifacts"], [name + ".wav" for name in DEFORMER_STEM_NAMES])
        self.assertEqual(len(DEFORMER_STEM_NAMES), 12)
        self.assertEqual(set(RELEASE_CHECKPOINTS), {"s", "m", "paper", "paper_adv"})
        require.assert_called_once()
        self.assert_preserved()

    @patch("producer_toolkit.processor.deformer_processor.require_deformer")
    @patch("producer_toolkit.processor.deformer_processor.subprocess.run")
    def test_missing_stem_does_not_publish(self, run, require):
        def incomplete(command, **kwargs):
            self.fake_deformer(command, **kwargs)
            job = Path(command[command.index("-o") + 1])
            (job / self.source.stem / "sitar.wav").unlink()
        run.side_effect = incomplete
        with self.assertRaisesRegex(RuntimeError, "sitar"):
            extract_stems(self.source, self.output, analyze_features=False, ckpt=self.ckpt)
        self.assertEqual(list(self.output.iterdir()), [self.sentinel])
        self.assert_preserved()

    @patch("producer_toolkit.processor.deformer_processor.require_deformer")
    @patch("producer_toolkit.processor.deformer_processor.subprocess.run", side_effect=subprocess.CalledProcessError(1, "deformer"))
    def test_failed_subprocess_preserves_files(self, run, require):
        with self.assertRaises(subprocess.CalledProcessError):
            extract_stems(self.source, self.output, analyze_features=False, ckpt=self.ckpt)
        self.assert_preserved()

    @patch("producer_toolkit.processor.deformer_processor.require_deformer")
    @patch("producer_toolkit.processor.deformer_processor.subprocess.run")
    def test_existing_stem_prevents_inference(self, run, require):
        (self.output / "vocals.wav").write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            extract_stems(self.source, self.output, ckpt=self.ckpt)
        run.assert_not_called()
        self.assertEqual((self.output / "vocals.wav").read_bytes(), b"existing")
        self.assert_preserved()

    def test_wrong_stem_count_rejected(self):
        with self.assertRaisesRegex(ValueError, "12"):
            extract_stems(self.source, self.output, stem_number=4, ckpt=self.ckpt)

    def test_resolve_checkpoint_uses_explicit_path(self):
        self.assertEqual(resolve_checkpoint(ckpt=self.ckpt), self.ckpt.resolve())

    def test_cli_engine_wiring_and_guards(self):
        with patch("producer_toolkit.processor.deformer_processor.require_deformer"), \
             patch("producer_toolkit.processor.deformer_processor.subprocess.run", side_effect=self.fake_deformer) as run:
            code = main([str(self.source), "-s", "--engine", "deformer", "--ckpt", str(self.ckpt),
                         "--no-analysis", "-o", str(self.root / "cli-out")])
            self.assertEqual(code, 0)
            stems = self.root / "cli-out" / (self.source.stem + "_deformer_stems")
            self.assertTrue((stems / "manifest.json").is_file())
            self.assertTrue((stems / "e_guitar.wav").is_file())
            self.assertIn("deformer.cli", run.call_args.args[0])

        with self.assertRaises(SystemExit) as raised:
            main([str(self.source), "-s", "--engine", "deformer", "-n", "4", "-o", str(self.root / "bad")])
        self.assertEqual(raised.exception.code, 2)

        with self.assertRaises(SystemExit) as raised:
            main([str(self.source), "-acca", "--engine", "deformer", "-o", str(self.root / "bad2")])
        self.assertEqual(raised.exception.code, 2)

        with self.assertRaises(SystemExit) as raised:
            main([str(self.source), "-s", "-n", "12", "-o", str(self.root / "bad3")])
        self.assertEqual(raised.exception.code, 2)

        with self.assertRaises(SystemExit) as raised:
            main([str(self.source), "-s", "--ckpt", str(self.ckpt), "-o", str(self.root / "bad4")])
        self.assertEqual(raised.exception.code, 2)

    def test_missing_optional_package_message(self):
        with patch("producer_toolkit.processor.deformer_processor.importlib.util.find_spec", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "optional dependency|CC-BY-NC"):
                extract_stems(self.source, self.output, analyze_features=False, ckpt=self.ckpt)

    @patch("producer_toolkit.processor.deformer_processor.require_deformer")
    def test_silent_input_never_starts_model(self, require):
        sf.write(str(self.source), np.zeros((4410, 2)), 44100)
        silent_bytes = self.source.read_bytes()
        with patch("producer_toolkit.processor.deformer_processor.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "silent|constant"):
                extract_stems(self.source, self.output, analyze_features=False, ckpt=self.ckpt)
            run.assert_not_called()
        self.assertEqual(self.source.read_bytes(), silent_bytes)
        self.assertEqual(self.sentinel.read_bytes(), b"never delete me")
        self.assertEqual(list(self.output.iterdir()), [self.sentinel])
