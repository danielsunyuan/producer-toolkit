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

DeFormer is not installed by default (CC-BY-NC 4.0). PTK pins an upstream commit from the DeFormer 1.0.1 release branch that adds low-memory and Apple Silicon inference. Install it into the PTK environment without changing the locked dependencies:

```sh
python -m pip install --no-deps --force-reinstall git+https://github.com/facebookresearch/DeFormer.git@23e0b72043e043aa1e42f971c7fc40c1489ec874
```

The same pin is available as the `deformer` extra (`python -m pip install '.[deformer]'` from this checkout). Git must be on PATH for either command.

The first DeFormer run downloads the selected release checkpoint from Hugging Face into `~/.cache/ptk/deformer/` and checks its SHA-256. Override the cache with `PTK_CACHE_DIR`, or use your own file with `--ckpt` or `PTK_DEFORMER_CKPT`. An explicit `--deformer-model` takes precedence over `PTK_DEFORMER_CKPT`.

```sh
ptk "/path/to/song.wav" -s --engine deformer -o "$HOME/Music/PTK"
ptk doctor   # reports whether DeFormer and cached checkpoints are present
```

DeFormer-S (`--deformer-model s`, default) is the lightest release; `m` is the highest-scoring and larger. `paper` and `paper_adv` are the paper checkpoints. Input must be mono or stereo. Stems keep the input sample rate and are written as stereo float32 WAVs.

PTK always runs DeFormer in its low-memory mode. Upstream measured that mode at about 5–7 GiB of GPU memory, down from 23–25 GiB. On a 4-core Linux CPU, DeFormer-S peaked near 8 GiB of RAM and took about three minutes for one 4-second window, so use a GPU for full songs.

- **Apple Silicon:** use `--device mps`. PTK's pinned DeFormer enables its MPS path automatically. This path has not been run on an M1 by PTK.
- **Windows with NVIDIA:** the locked Windows set installs CPU-only PyTorch. To use `--device cuda`, replace it with a CUDA build that supports your GPU and driver, for example:

  ```bat
  .venv\Scripts\python -m pip install --force-reinstall --no-deps torch==2.15.0 --index-url https://download.pytorch.org/whl/cu132
  .venv\Scripts\python -c "import torch; print(torch.cuda.is_available())"
  ```

  Rerunning `install.bat` restores the CPU build. CUDA inference has not been run by PTK.

```sh
# Opt-in real inference smoke (generated tone only; not a music-quality check)
python tools/smoke_deformer.py        # cpu
python tools/smoke_deformer.py mps    # or cuda
```

## Analysis

Tempo and key are estimates. Unknown results remain unknown. WAV conversion does not restore detail absent from a compressed source.

Spleeter, transcript extraction and the older directory-tree utility are not supported by this CLI. The separate GUI prototype is not part of the installation.
