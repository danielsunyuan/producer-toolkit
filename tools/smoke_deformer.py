"""Opt-in real DeFormer inference on generated audio; no music-quality claim."""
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

device = sys.argv[1] if len(sys.argv) > 1 else "cpu"
model = os.environ.get("PTK_DEFORMER_SMOKE_MODEL")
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
        "--device", device, "-o", str(output),
    ]
    if model:
        command += ["--deformer-model", model]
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
        "device": device,
        "stems": 12,
        "seconds": round(time.monotonic() - started, 2),
        "decoded_aligned_finite": True,
        "source_unchanged": True,
        "model": manifest["model"],
    })
    print(json.dumps(results[-1]), flush=True)
print(f"Real DeFormer {device} smoke passed; generated fixture only.")
