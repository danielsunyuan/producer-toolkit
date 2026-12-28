"""Opt-in real DeFormer CPU inference on generated audio; no music-quality claim."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from producer_toolkit.limits import public_message
from producer_toolkit.processor import DEFORMER_STEM_NAMES
from producer_toolkit.runtime import process_environment

results = []
with tempfile.TemporaryDirectory(prefix="ptk-deformer-smoke-") as folder:
    root = Path(folder)
    source = root / "generated tone with spaces.wav"
    t = np.arange(44100) / 44100
    wave = .15 * np.sin(2 * np.pi * 440 * t) + .05 * np.sin(2 * np.pi * 880 * t)
    sf.write(source, np.column_stack([wave, wave]), 44100, subtype="PCM_24")
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    output = root / "output deformer"
    command = [
        sys.executable, "-m", "producer_toolkit", str(source),
        "-s", "--engine", "deformer", "-n", "12", "--no-analysis",
        "--deformer-model", os.environ.get("PTK_DEFORMER_SMOKE_MODEL", "s"),
        "-o", str(output),
    ]
    if os.environ.get("PTK_DEFORMER_CKPT"):
        command += ["--ckpt", os.environ["PTK_DEFORMER_CKPT"]]
    started = time.monotonic()
    log = root / "deformer.log"
    with log.open("w", encoding="utf-8") as stream:
        result = subprocess.run(
            command, cwd=root, env=process_environment(),
            stdout=stream, stderr=subprocess.STDOUT, timeout=3600,
        )
    if result.returncode:
        text = public_message(log.read_text(encoding="utf-8", errors="replace")[-8000:])
        print(text)
        if result.returncode in (-9, 137) or "SIGKILL" in text:
            print(
                "DeFormer smoke was killed (often Linux OOM). "
                "Weights load in under 1 GiB, but CPU inference can need >14 GiB RSS. "
                "Retry on a GPU host with --device cuda/mps, or raise the memory limit.",
                flush=True,
            )
        raise SystemExit(result.returncode)
    stems = output / (source.stem + "_deformer_stems")
    for name in DEFORMER_STEM_NAMES:
        samples, rate = sf.read(stems / (name + ".wav"), always_2d=True)
        assert samples.shape == (44100, 2) and rate == 44100 and np.isfinite(samples).all()
    manifest = json.loads((stems / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["engine"] == "deformer"
    assert len(manifest["artifacts"]) == 12
    assert not (stems / ".ptk-lock").exists()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original
    results.append({
        "engine": "deformer",
        "stems": 12,
        "seconds": round(time.monotonic() - started, 2),
        "decoded_aligned_finite": True,
        "source_unchanged": True,
        "model": manifest["model"],
    })
    print(json.dumps(results[-1]), flush=True)
print("Real DeFormer CPU smoke passed; generated fixture only.")
