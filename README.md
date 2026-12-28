# Producer Toolkit 1.2.0.dev0

**Development build.** PTK code is MIT-licensed, but the pretrained Demucs weights have unresolved licensing. See [third-party and model notes](THIRD_PARTY.md) before commercial use or redistribution. No weights or FFmpeg binaries are bundled.

Download reference audio and prepare aligned stems for music production. The canonical command is `ptk`; `u` and `pt` use the same implementation.

YouTube downloads require a current `yt-dlp[default]` (including its matching EJS solver) and Deno or Node 22+. PTK enables an available runtime automatically. The 1.1.1 repair was verified with yt-dlp 2026.10.26, EJS 0.8.0 and Node 25.2.1 by downloading Fine — Days Incomplete. To refresh the downloader in this checkout, use `.venv/bin/python -m pip install --upgrade 'yt-dlp[default]'` from the project directory.

## Install

Python 3.11 is the tested version. Install system FFmpeg and a JavaScript runtime (Deno or Node 22+) for YouTube extraction. On macOS with Homebrew:

```sh
brew install python@3.11 ffmpeg deno
git clone https://github.com/danielsunyuan/producer-toolkit.git
cd producer-toolkit
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --require-hashes -r requirements/macos-arm64-py311.txt
python -m pip install --no-deps .
ptk --help
ptk doctor
```

These reference dependencies target Apple Silicon macOS. On Linux x86-64 with glibc 2.28+, install Python 3.11, FFmpeg and Deno, then use `requirements/linux-amd64-py311.txt` in the same steps. See [dependency sets](requirements/README.md) for scope and regeneration. General `pip install .` resolves compatible versions for development rather than reproducing a locked configuration.

On Windows, install Python 3.11 and put FFmpeg/ffprobe and Deno or Node 22+ on PATH. From Command Prompt in the cloned repository:

```bat
scripts\windows\install.bat
scripts\windows\run_toolkit.bat --help
scripts\windows\run_toolkit.bat "C:\Music\song.wav" -s -n 2 -o "C:\Music\PTK"
```

The installer creates or reuses this checkout's `.venv`, installs PTK and runs diagnostics. It stops on failure and does not change system PATH. The launcher uses that environment and passes all arguments and the CLI exit status through; its defaults match `ptk`. Both scripts return without pausing. Run them from an existing Command Prompt to keep errors visible. Windows 10 CPU regression and generated-audio separation checks have passed; live-site downloads and GPU processing have not been verified on Windows.

Installation registers `ptk`, `u` and `pt`; check for existing commands before installing. The first separation downloads the pretrained htdemucs checkpoint. Processing runs locally; downloads and the initial model fetch require network access.

For development, use `python -m pip install -e .` instead. The optional `activate.sh` and `bin/` wrappers activate this checkout without replacing a global command. Existing Mac launchers remain available for the original local setup.

## Music workflow

```sh
# Single track → stereo 44.1 kHz / 24-bit WAV in Downloads
u "URL" -a

# URL → preserved source WAV + four aligned stems
ptk "URL" -s

# Local audio → four stems; original remains intact
ptk "/path/to/song.wav" -s -o "$HOME/Music/PTK"

# Vocals and accompaniment
ptk "/path/to/song.wav" -s -n 2 -o "$HOME/Music/PTK"
# Legacy aliases -acca and -inst both produce this two-stem pair.

# Optional 12-stem DeFormer (install it first; CC-BY-NC; see docs/INSTALL.md)
ptk "/path/to/song.wav" -s --engine deformer --device mps -o "$HOME/Music/PTK"

# Skip estimated BPM/key metadata
ptk "/path/to/song.wav" -s --no-analysis

# Estimate tempo/key without changing the file
ptk "/path/to/song.wav" --analyze

# Compatible MP4 (H.264/AAC), preserving the best resolution and frame rate
ptk "URL" -v

# Best source streams, without lossy conversion
ptk "URL" -v --video-quality best
```

CPU is the default for compatibility. `--device mps` and `--device cuda` are available for environments that support them; only explicitly tested configurations should be treated as verified.

Downloads use title plus source ID to reduce name collisions, and save only the media file by default. Add `--metadata` to also save a provenance JSON sidecar. Stem folders contain stable stem filenames and `manifest.json`. Outputs are never silently overwritten: choose another output directory for a rerun. Every requested stem must exist and have matching length, sample rate and channel count before success is reported. Only job-owned temporary storage is cleaned up.

BPM/key are estimates. Failed detection is `null`/`unknown`, not an invented 120 BPM or C. WAV conversion does not restore detail absent from the source. Separation requires a model checkpoint; the doctor command reports whether htdemucs and optional DeFormer checkpoints are cached without loading or downloading them.

Demucs remains the default engine (`-n 2` or `-n 4`). Optional DeFormer (`--engine deformer`) writes twelve aligned stems (`drums`, `bass`, `vocals`, `piano`, `ac_guitar`, `e_guitar`, `wind`, `pitched_perc`, `keys`, `sitar`, `sfx`, `strings`) into a `*_deformer_stems/` folder, so it can sit beside the Demucs `_stems/` folder for the same source. Choose a release with `--deformer-model` or a local file with `--ckpt`. DeFormer code and weights are CC-BY-NC 4.0; see [THIRD_PARTY.md](THIRD_PARTY.md) and [docs/INSTALL.md](docs/INSTALL.md#optional-deformer-12-stems).

Playlist-only inputs are rejected. A single video link with playlist parameters processes only that video. The local experimental transcript/playlist additions in the previous checkout have not been integrated into this release; those original files remain untouched. Spleeter and the unrelated legacy directory-tree flag are not part of this repaired CLI.

## Video quality modes

`ptk "URL" -v` defaults to **Compatible MP4** (`--video-quality compatible`):

- Select the highest available resolution and frame-rate tier, including 4K. Prefer an H.264 stream in that same tier and an AAC audio stream when available; do not fall back to lower resolution or frame rate merely to avoid conversion.
- Check the downloaded codecs with ffprobe. H.264 8-bit 4:2:0 (`yuv420p`) and AAC are copied. A compatible MP4 is kept unchanged; compatible streams in another container are remuxed without re-encoding.
- Otherwise convert only the incompatible streams: video uses software H.264 (`libx264`, CRF 18, slow preset, 8-bit 4:2:0), and audio uses AAC at 320 kb/s. Existing AAC audio is copied. Video dimensions and frame timing are retained; there is no forced frame rate, downscale or upscale. Silent sources remain silent.

Conversion takes extra time, may produce substantially larger files, and introduces a generation of loss in the streams that are encoded. H.264/AAC improves editor compatibility, but does not guarantee import into every editor/version. **Final Cut Pro import has not been verified.** HDR-to-SDR tone mapping is not implemented; use best-source mode to retain original HDR precision rather than relying on this 8-bit conversion for HDR delivery.

`ptk "URL" -v --video-quality best` selects **Best source quality**: keep the highest-tier source video and best available audio without lossy conversion. Split streams are merged into MKV using stream copy; a single muxed source keeps its container. The extension follows the actual container rather than forcing `.mp4`. AV1, VP9, Opus and other source formats may not import into some video editors. Supply an output directory so PTK can choose the appropriate filename/container.

Both modes keep the single-video policy and refuse media output collisions (and sidecar collisions when `--metadata` is enabled). Existing files are untouched. Downloaded intermediates belong to the temporary job and are removed after success/failure; choose best-source mode when you want a retained source-quality download. When requested with `--metadata`, the JSON sidecar records the mode, selected format IDs/codecs/resolution/frame rate, any lossless download merge, probed input/output properties, and per-stream copy/encoding decisions with conversion settings. Source-format metadata can be incomplete; the probed properties describe the actual downloaded media. Sidecars exclude stream URLs and authentication headers.

FFmpeg (including ffprobe, libx264 and AAC encoding support) is required. `--video-quality` is accepted only with `-v`; audio and stem commands retain their existing behavior.

## Verification

```sh
python -m unittest tests.test_safe_workflow tests.test_audio_analyzer tests.test_video_download -v
```

Offline regression tests verify preservation of unrelated files, missing/partial stems, failing subprocesses, sanitized downloader paths, playlist rejection, conflicting flags, and output collisions. They are separate from real-model and live-download smoke tests. The verified local configuration is macOS / Python 3.11 / CPU. A generated audio fixture has also exercised real two/four-stem inference; automated regression tests alone do not establish music separation quality or live-site reliability.

## How it works

The CLI selects a download, local analysis or separation operation. yt-dlp resolves a single source into job-specific temporary storage; FFmpeg converts audio. Demucs (default) or optional DeFormer runs through the same Python interpreter as PTK. SoundFile checks output metadata before files are published, while librosa provides optional tempo/key estimates. Exclusive file creation prevents silent replacement; failure cleanup removes only artifacts created by that job.

This project integrates pretrained Demucs models and can optionally call DeFormer; it does not train a separation model. There is no transcript mode, batch playlist mode or native Ableton project export. Use media you own or have permission to process.

See [testing instructions](tests/README.md), [verification results](docs/VERIFICATION.md) and [release notes](CHANGELOG.md).

Silent or constant input (including stereo that cancels when mixed to mono) is rejected before model loading. Audio containing NaN or infinity is also rejected. Very quiet, varying audio remains valid; no output files are created for rejected input.

Publication stages complete files privately, flushes them to disk and links them into place without replacing existing paths. This requires a local filesystem supporting hard links (such as APFS, NTFS or ext4). A stem folder is complete only when `manifest.json` is present. One PTK stem job owns a folder at a time. After an abrupt termination, hidden `.ptk-publish-*` files or a `.ptk-lock` may remain; use a fresh output folder, or inspect the recorded owner and confirm the job has stopped before manually removing its private leftovers. PTK does not automatically reclaim another job's files.

## Resource limits and source privacy

Defaults are one hour (`--max-duration 3600`), 2 GiB per media file/download job (`--max-size-mb 2048`), and a 1 GiB free-space reserve (`--min-free-mb 1024`). Raise limits explicitly for larger work. PTK checks local input and available metadata before expensive work, checks download size/free space during transfer, and checks decoded duration and completed media size before publication. Stem-space estimates include staging and publication copies. These checks are not operating-system quotas; conversions, model caches and other processes can require additional space.

HTTP(S) URLs with embedded usernames/passwords or control characters are rejected. Saved source URLs and download messages remove private query parameters/fragments; a valid YouTube video ID can remain. Local source paths still appear in stem manifests, so review manifests before sharing. PTK is a local tool, not a remotely exposed download service; no hosted-service URL/redirect isolation is claimed.

## Local desktop window

Run `ptk-gui` after installing PTK, or `python -m producer_toolkit.desktop`. Python must include Tk (the Python.org Windows installer includes it; use a Tk-enabled Python build on macOS/Linux).

Choose a source file or enter a URL, select an operation and output folder, then Run. The window uses the same CLI/backend, CPU defaults, validation and output safeguards. It shows live logs, runs one job at a time and preserves existing outputs. This first version has no in-window cancellation: wait for the job to finish before closing. For larger jobs or custom resource limits, use the CLI. The Twelve stems (DeFormer) operation also runs on CPU, which is slow; use the CLI with `--device mps` or `--device cuda` for GPU processing. It is a Python desktop interface, not a signed standalone application.
