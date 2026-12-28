"""Separate into DeFormer's 12 instrument-family stems with the same publish safeguards as Demucs."""
from __future__ import annotations

import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import __version__
from ..files import output_lock, publish
from ..limits import Limits
from ..runtime import process_environment

# Official release slot order from Meta FAIR DeFormer (CC-BY-NC 4.0).
STEM_NAMES = (
    "drums",
    "bass",
    "vocals",
    "piano",
    "ac_guitar",
    "e_guitar",
    "wind",
    "pitched_perc",
    "keys",
    "sitar",
    "sfx",
    "strings",
)

RELEASE_CHECKPOINTS = {
    "s": "deformer_s.pt",
    "m": "deformer_m.pt",
    "paper": "deformer_paper.pt",
    "paper_adv": "deformer_paper_adv.pt",
}
HF_REPO = "facebook/DeFormer"
INSTALL_HINT = (
    "DeFormer is an optional dependency (CC-BY-NC 4.0, non-commercial). Install with:\n"
    "  python -m pip install 'producer-toolkit[deformer]'\n"
    "or: python -m pip install 'git+https://github.com/facebookresearch/DeFormer.git'\n"
    "Then accept the model terms at https://huggingface.co/facebook/DeFormer if prompted, "
    "or pass --ckpt /path/to/checkpoint.pt. See THIRD_PARTY.md."
)


def require_deformer():
    if importlib.util.find_spec("deformer") is None:
        raise RuntimeError(INSTALL_HINT)


def default_cache_dir(models_dir=None) -> Path:
    if models_dir:
        return Path(models_dir).expanduser().resolve() / "deformer"
    root = Path(os.environ.get("PTK_CACHE_DIR", Path.home() / ".cache" / "ptk"))
    return root.expanduser().resolve() / "deformer"


def resolve_checkpoint(ckpt=None, model="s", models_dir=None) -> Path:
    """Resolve a local checkpoint path, downloading a release file when needed."""
    if ckpt:
        path = Path(ckpt).expanduser().resolve(strict=True)
        if not path.is_file():
            raise FileNotFoundError(f"DeFormer checkpoint not found: {path}")
        return path
    env = os.environ.get("PTK_DEFORMER_CKPT")
    if env:
        path = Path(env).expanduser().resolve(strict=True)
        if not path.is_file():
            raise FileNotFoundError(f"PTK_DEFORMER_CKPT is not a file: {path}")
        return path
    if model not in RELEASE_CHECKPOINTS:
        raise ValueError(f"Unknown DeFormer release model {model!r}; choose one of {sorted(RELEASE_CHECKPOINTS)}.")
    filename = RELEASE_CHECKPOINTS[model]
    cache = default_cache_dir(models_dir)
    cache.mkdir(parents=True, exist_ok=True)
    local = cache / filename
    if local.is_file() and local.stat().st_size > 0:
        return local
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as error:
        raise RuntimeError(
            "huggingface_hub is required to download DeFormer checkpoints. "
            "Install it, or pass --ckpt /path/to/checkpoint.pt."
        ) from error
    try:
        downloaded = hf_hub_download(HF_REPO, filename, local_dir=str(cache))
    except Exception as error:
        raise RuntimeError(
            f"Could not download {filename} from Hugging Face {HF_REPO}. "
            "Accept the model terms at https://huggingface.co/facebook/DeFormer, "
            "run `hf auth login` if access is gated, set HF_TOKEN, or pass --ckpt. "
            f"Original error: {error}"
        ) from error
    path = Path(downloaded).expanduser().resolve(strict=True)
    if not path.is_file():
        raise RuntimeError(f"Downloaded DeFormer checkpoint is missing: {path}")
    return path


def extract_stems(audio_path, output_dir, stem_number=12, models_dir=None,
                  analyze_features=True, device="cpu", limits=None, ckpt=None, model="s"):
    """Run DeFormer in job-owned storage and publish only complete, verified stems."""
    import numpy as np
    import soundfile as sf

    require_deformer()
    if stem_number != 12:
        raise ValueError("DeFormer separates exactly 12 instrument-family stems; use -n 12.")
    source = Path(audio_path).expanduser().resolve(strict=True)
    limits = limits or Limits()
    original = sf.info(str(source))
    limits.check_duration(original.duration)
    limits.check_size(source.stat().st_size)
    if original.frames == 0:
        raise ValueError("Input audio is empty.")
    first = None
    varying = False
    for block in sf.blocks(str(source), blocksize=65536, dtype="float64", always_2d=True):
        if not np.isfinite(block).all():
            raise ValueError("Input audio contains non-finite samples.")
        mono = block.mean(axis=1)
        if first is None:
            first = mono[0]
        varying = varying or bool(np.any(mono != first))
    if not varying:
        raise ValueError("Input audio is silent or constant after mixing to mono; separation needs a varying signal.")
    destination = Path(output_dir).expanduser().resolve()
    estimated_stems = math.ceil(original.duration * 44100) * 2 * 4 * len(STEM_NAMES)
    limits.check_disk(destination, required=estimated_stems * 2)
    destination.mkdir(parents=True, exist_ok=True)
    names = list(STEM_NAMES)
    targets = [destination / (name + ".wav") for name in names] + [destination / "manifest.json"]
    checkpoint = resolve_checkpoint(ckpt=ckpt, model=model, models_dir=models_dir)
    with output_lock(destination):
        if any(path.exists() for path in targets):
            raise FileExistsError("Stem outputs already exist. Choose another output directory.")
        with tempfile.TemporaryDirectory(prefix=".ptk-stems-", dir=destination) as job:
            command = [
                sys.executable, "-m", "deformer.cli",
                "--ckpt", str(checkpoint),
                "-o", job,
                "--device", device,
                "--format", "wav",
                str(source),
            ]
            environment = process_environment()
            if models_dir:
                environment["TORCH_HOME"] = str(Path(models_dir).expanduser().resolve())
            subprocess.run(command, check=True, env=environment)
            generated = Path(job) / source.stem
            reference = None
            for name in names:
                artifact = generated / (name + ".wav")
                if not artifact.is_file():
                    raise RuntimeError(f"DeFormer did not produce expected stem: {name}")
                limits.check_size(artifact.stat().st_size)
                metadata = sf.info(str(artifact))
                if metadata.frames == 0 or abs(metadata.duration - original.duration) > 0.05:
                    raise RuntimeError(f"Stem is empty or has wrong duration: {name}")
                signature = (metadata.frames, metadata.samplerate, metadata.channels)
                if reference is not None and signature != reference:
                    raise RuntimeError("Stem lengths, sample rates or channel counts do not match.")
                decoded_frames = 0
                for block in sf.blocks(str(artifact), blocksize=65536, always_2d=True):
                    if not np.isfinite(block).all():
                        raise RuntimeError(f"Stem contains non-finite samples: {name}")
                    decoded_frames += len(block)
                if decoded_frames != metadata.frames:
                    raise RuntimeError(f"Stem could not be fully decoded: {name}")
                reference = signature
            analysis = {"status": "disabled", "bpm": None, "key": None}
            if analyze_features:
                try:
                    from ..analyzer.audio_analyzer import analyze_audio
                    bpm, key = analyze_audio(str(source))
                    analysis = {
                        "status": "estimated" if bpm is not None and key is not None else "unknown",
                        "bpm": bpm,
                        "key": key,
                    }
                except Exception as error:
                    analysis = {"status": "unknown", "bpm": None, "key": None, "error": str(error)}
            manifest = {
                "schema_version": 1,
                "ptk_version": __version__,
                "source": str(source),
                "engine": "deformer",
                "model": checkpoint.name,
                "device": device,
                "analysis": analysis,
                "artifacts": [name + ".wav" for name in names],
                "frames": reference[0],
                "sample_rate": reference[1],
                "channels": reference[2],
            }
            (generated / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            created = []
            try:
                for target in targets:
                    limits.check_disk(destination, required=(generated / target.name).stat().st_size)
                    created.append(publish(generated / target.name, target))
            except BaseException:
                for path in created:
                    Path(path).unlink(missing_ok=True)
                raise
    return str(destination)
