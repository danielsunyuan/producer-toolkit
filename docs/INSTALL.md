# Installation and troubleshooting

Follow the [README installation steps](../README.md#install) for Python 3.11, system FFmpeg and a supported YouTube JavaScript runtime. Use an isolated environment so PTK does not alter other audio applications.

## Diagnose the active installation

```sh
ptk --version
ptk doctor
python -m pip check
```

Diagnostics print the selected interpreter, source directory, dependencies, FFmpeg, runtime and model-cache status. They do not download anything or run inference. If a different command is selected, activate the intended virtual environment and check `command -v ptk`.

## YouTube extraction

```sh
python -m pip install --upgrade 'yt-dlp[default]'
```

Keep yt-dlp and its EJS dependencies current and make Deno or Node 22+ available. Some sources require authentication or restrict downloading; successful extraction is source-dependent. Playlist-only inputs are unsupported.

## Stem separation

The first Demucs separation fetches the pretrained htdemucs checkpoint. Allow network access and check available disk space. If fetching fails, retry after resolving the reported connection error; do not delete unrelated cached models.

CPU is the default and tested path. MPS/CUDA are optional and require a compatible system; compatibility and speed are not guaranteed. Existing outputs are preserved: choose a fresh output directory to repeat a job.

### Optional DeFormer (12 stems)

DeFormer is not installed by default (CC-BY-NC 4.0). After installing PTK:

```sh
python -m pip install 'producer-toolkit[deformer]'
# or: python -m pip install 'git+https://github.com/facebookresearch/DeFormer.git'
```

Accept the model terms at https://huggingface.co/facebook/DeFormer if prompted. The first DeFormer run downloads a release checkpoint into `~/.cache/ptk/deformer/` (override with `PTK_CACHE_DIR`, `PTK_DEFORMER_CKPT`, or `--ckpt`). Example:

```sh
ptk "/path/to/song.wav" -s --engine deformer -n 12 --no-analysis -o "$HOME/Music/PTK"
ptk doctor   # reports whether DeFormer and cached checkpoints are present
```

Prefer `--device cuda` on an NVIDIA GPU (for example RTX 2080 Ti) or `--device mps` on Apple Silicon when available. CPU inference works for short clips but needs a large RAM budget: DeFormer-S was observed to exceed ~14 GiB RSS during a one-second CPU separation on Linux, so constrained containers may be OOM-killed even though the weights alone are ~176 MiB. DeFormer-S (`--deformer-model s`, default) is the lightest release; `m`, `paper`, and `paper_adv` are larger.

```sh
# Opt-in real inference smoke (generated tone only; not a music-quality check)
python tools/smoke_deformer.py
```

## Analysis

Tempo and key are estimates. Unknown results remain unknown. WAV conversion does not restore detail absent from a compressed source.

Spleeter, transcript extraction and the older directory-tree utility are not supported by this CLI. The separate GUI prototype is not part of the installation.
