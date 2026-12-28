"""Separate into DeFormer's 12 instrument-family stems with the same publish safeguards as Demucs."""
from __future__ import annotations

import hashlib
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
# SHA-256 values published in checksums.sha256 at the pinned Hugging Face revision.
CHECKPOINT_SHA256 = {
    "deformer_s.pt": "b29e871046261030f0d8a589d7d5f6db57b5779897cd9c0c4ede0c9f18dd2718",
    "deformer_m.pt": "71e7349625f591af13ecfb2a6dee3411f80609be7066bb278826ef0952d6f7ae",
    "deformer_paper.pt": "817259d48fdd71925e966dde29cfc5a0f018b7733fe054d60080de37d0ad8b81",
    "deformer_paper_adv.pt": "5e7c18ff9bf9c1b5e515fb752f804f79cd1b717744fa0323ab06a58f7609ae98",
}
HF_REPO = "facebook/DeFormer"
HF_REVISION = "5e8783ca563f997dc697bc10c0241a1e42d63ee7"
# Upstream v1.0.1 release branch commit: adds --low-memory and Apple MPS inference.
DEFORMER_COMMIT = "23e0b72043e043aa1e42f971c7fc40c1489ec874"
INSTALL_COMMAND = (
    "python -m pip install --no-deps --force-reinstall "
    f"git+https://github.com/facebookresearch/DeFormer.git@{DEFORMER_COMMIT}"
)
INSTALL_HINT = (
    "DeFormer is an optional dependency (CC-BY-NC 4.0, non-commercial). "
    f"Install the supported version into this PTK environment with:\n  {INSTALL_COMMAND}\n"
    "See THIRD_PARTY.md for licensing."
)


def require_deformer():
    """Check for a DeFormer build with low-memory inference without importing PyTorch."""
    spec = importlib.util.find_spec("deformer")
    if spec is None:
        raise RuntimeError(INSTALL_HINT)
    locations = [Path(location) for location in (spec.submodule_search_locations or ())]
    if not any((location / "low_memory.py").is_file() for location in locations):
        raise RuntimeError(
            "The installed DeFormer lacks low-memory inference, which PTK needs. "
            f"Replace it with:\n  {INSTALL_COMMAND}"
        )


def default_cache_dir(models_dir=None) -> Path:
    if models_dir:
        return Path(models_dir).expanduser().resolve() / "deformer"
    root = Path(os.environ.get("PTK_CACHE_DIR", Path.home() / ".cache" / "ptk"))
    return root.expanduser().resolve() / "deformer"


def local_checkpoint(ckpt=None, model=None):
    """Return a user-supplied checkpoint, or None when a release file should be used."""
    if ckpt:
        chosen = ckpt
    elif model is None and os.environ.get("PTK_DEFORMER_CKPT"):
        chosen = os.environ["PTK_DEFORMER_CKPT"]
    else:
        return None
    path = Path(chosen).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"DeFormer checkpoint not found: {path}")
    return path


def verify_checkpoint(path: Path, filename: str) -> Path:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != CHECKPOINT_SHA256[filename]:
        raise RuntimeError(
            f"DeFormer checkpoint {path} does not match its published SHA-256. "
            "Remove that file and run the command again to download a fresh copy."
        )
    return path


def resolve_checkpoint(ckpt=None, model=None, models_dir=None) -> Path:
    """Resolve a local checkpoint path, downloading a release file when needed."""
    supplied = local_checkpoint(ckpt, model)
    if supplied is not None:
        return supplied
    model = model or "s"
    if model not in RELEASE_CHECKPOINTS:
        raise ValueError(f"Unknown DeFormer release model {model!r}; choose one of {sorted(RELEASE_CHECKPOINTS)}.")
    filename = RELEASE_CHECKPOINTS[model]
    cache = default_cache_dir(models_dir)
    local = cache / filename
    if local.is_file():
        return verify_checkpoint(local, filename)
    cache.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as error:
        raise RuntimeError(
            "huggingface_hub is required to download DeFormer checkpoints. "
            "Install it, or pass --ckpt /path/to/checkpoint.pt."
        ) from error
    print(f"Downloading DeFormer checkpoint {filename}…", flush=True)
    try:
        downloaded = hf_hub_download(HF_REPO, filename, revision=HF_REVISION, local_dir=str(cache))
    except Exception as error:
        raise RuntimeError(
            f"Could not download {filename} from Hugging Face {HF_REPO}. "
            "Check your network connection, or download it from "
            "https://huggingface.co/facebook/DeFormer and pass --ckpt. "
            f"Original error: {error}"
        ) from error
    path = Path(downloaded).expanduser().resolve()
    if not path.is_file():
        raise RuntimeError(f"Downloaded DeFormer checkpoint is missing: {path}")
    return verify_checkpoint(path, filename)


def extract_stems(audio_path, output_dir, stem_number=12, models_dir=None,
                  analyze_features=True, device="cpu", limits=None, ckpt=None, model=None):
    """Run DeFormer in job-owned storage and publish only complete, verified stems."""
    import numpy as np
    import soundfile as sf

    if stem_number != 12:
        raise ValueError("DeFormer separates exactly 12 instrument-family stems; use -n 12.")
    require_deformer()
    source = Path(audio_path).expanduser().resolve(strict=True)
    limits = limits or Limits()
    original = sf.info(str(source))
    limits.check_duration(original.duration)
    limits.check_size(source.stat().st_size)
    if original.frames == 0:
        raise ValueError("Input audio is empty.")
    if original.channels > 2:
        raise ValueError("DeFormer accepts mono or stereo audio; mix this file down to stereo first.")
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
    estimated_stems = math.ceil(original.duration * original.samplerate) * 2 * 4 * len(STEM_NAMES)
    limits.check_disk(destination, required=estimated_stems * 2)
    destination.mkdir(parents=True, exist_ok=True)
    names = list(STEM_NAMES)
    targets = [destination / (name + ".wav") for name in names] + [destination / "manifest.json"]
    with output_lock(destination):
        if any(path.exists() for path in targets):
            raise FileExistsError("Stem outputs already exist. Choose another output directory.")
        checkpoint = resolve_checkpoint(ckpt=ckpt, model=model, models_dir=models_dir)
        with tempfile.TemporaryDirectory(prefix=".ptk-stems-", dir=destination) as job:
            command = [
                sys.executable, "-m", "deformer.cli",
                "--ckpt", str(checkpoint),
                "-o", job,
                "--device", device,
                "--format", "wav",
                "--low-memory",
                str(source),
            ]
            try:
                subprocess.run(command, check=True, env=process_environment())
            except subprocess.CalledProcessError as error:
                raise RuntimeError(
                    f"DeFormer separation failed on {device} (exit {error.returncode}). "
                    "Check the output above; running out of memory is the usual cause. "
                    "Close other applications or choose another --device."
                ) from error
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
