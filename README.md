# Media Quality Validator

[![CI](https://github.com/jvergnol/media-quality-validator/actions/workflows/ci.yml/badge.svg)](https://github.com/jvergnol/media-quality-validator/actions/workflows/ci.yml) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![License](https://img.shields.io/badge/license-MIT-green)

A local, profile-driven technical inspection tool for audio, video, and AI-generated media. It runs FFprobe and FFmpeg, records explicit expected and measured values, and outputs reproducible reports. This repository is a new portfolio implementation, not a recovered legacy project. The CI badge becomes active after publication and the first successful workflow run.

## Problem

Media delivery needs objective checks that can be repeated across a batch or CI job. Manual inspection alone is slow, while format checks alone miss silent or damaged content. This tool combines metadata, full decoding and signal analysis while making uncertainty visible.

## Features

- Video dimensions, approximate aspect ratio, frame rate, codec, pixel format and bitrate.
- Audio codec, sample rate, channels, bitrate, integrated LUFS, sample peak and silence.
- Decoding integrity, missing streams, black and frozen intervals, and estimated variable frame rate.
- Duration, stream duration difference and start timestamp difference where metadata is available.
- YAML profiles and terminal, JSON, Markdown, or standalone HTML reports.
- Nonzero exit on failed checks; separate configuration/tool error code.

```mermaid
flowchart LR
  A[Media file] --> B[FFprobe metadata and timestamps]
  A --> C[FFmpeg decode and filters]
  D[YAML profile] --> E[Typed checks]
  B --> E
  C --> E
  E --> F[JSON / HTML / Markdown / terminal]
```

## Installation

Use Python 3.10+ and install FFmpeg and FFprobe through your operating system before proceeding. They must be available on `PATH`. Create an isolated environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

## Quick start and CLI

```bash
media-validate input.mp4 --profile profiles/youtube-landscape.yaml
media-validate input.mp4 --profile profiles/ai-video.yaml --format html --output report.html
media-validate input.wav --profile profiles/podcast.yaml --format json --output report.json
```

Exit code 0 means no failed check (warnings may still exist); 1 means at least one failed check; 2 means an execution or configuration error. A missing or corrupt input is a failed check. Output is never allowed to overwrite the input media or profile.

## Configuration

Profiles are examples, **not universal official platform requirements**. Copy and adjust a profile for your actual delivery agreement:

```yaml
name: My delivery
require_video: true
require_audio: true
width: 1920
height: 1080
fps: 30
fps_tolerance: 0.1
min_lufs: -18
max_lufs: -12
silence_seconds: 2
black_seconds: 0.5
freeze_seconds: 1
max_stream_duration_difference: 0.5
max_start_time_difference: 0.1
```

See `profiles/` and `models.py` for all options, including codec, pixel format, bitrate, channel, sample-rate and duration constraints. An absent optional requirement is not checked. Existing measurements unavailable in a container produce warnings instead of invented values.

## Sample output

```text
[PASS] video_stream: expected present; actual present.
[FAIL] resolution_width: expected 1920; actual 1280.
[WARNING] semantic_sync: expected human review; actual not evaluated.
```

Every check includes status, expected and actual values, and an actionable recommendation. The overall report also includes elapsed processing time.

## Testing

```bash
pytest -q --cov=media_quality_validator --cov-report=term-missing
ruff check src tests examples
ruff format --check src tests examples
mypy src
```

Integration tests synthesize their media locally with FFmpeg. They cover valid media, mismatched resolution and fps, absent audio, very low or clipped audio, silence, black and frozen video, malformed media and duration differences. Tests do not use external assets.

## Performance

A full decode plus separate filter passes reads input several times; processing time scales with duration and resolution. `timeout_seconds` limits each external operation, not the entire report. VFR analysis samples at most `max_frames` timestamps and warns when the limit is reached; this cap limits report memory. Large inputs may need a higher timeout or a separate job queue.

## Technical limitations

- Timestamp alignment and similar stream durations do **not** establish semantic or lip synchronization. Review audio and picture together; A/V reports include a warning to make this explicit.
- VFR detection is an estimate based on decoded frame presentation timestamps and tolerances. Timestamp quantization, edit lists, dropped frames and capped samples can affect the result.
- Black, silence and freeze filters identify intervals by thresholds; artistic pauses, black frames and static scenes can trigger them. They do not detect visual artifacts, semantic errors or AI hallucinations.
- Audio peak is a decoded **sample peak**, not an inter-sample true-peak measurement; 0 dBFS is treated as possible clipping, not proof of its cause. Loudness is an integrated EBU R128 measurement; short or silent clips can be below the gate and yield a warning.
- FFprobe does not always supply per-stream duration, bitrate or start time. Unavailable measurements are warnings. Display aspect ratio metadata, multiple audio/video tracks, frame content corruption without decoder errors, subtitle checks, full semantic AI evaluation and automated lip-sync detection are outside this MVP. The first audio and non-cover video stream are analyzed; decoder integrity maps all audio and video streams.
- A valid decode cannot guarantee the absence of every defect. FFmpeg filter behavior and codec availability depend on the installed build.

## Security

Use trusted media and keep FFmpeg updated. Media parsers process complex untrusted binary formats: run risky inputs under a least-privileged account with restricted filesystem and network access. This application invokes tools using argument arrays without a shell and places a timeout on each subprocess. Profiles are parsed with YAML safe loading. Reports escape HTML content. No cloud service or upload is used.

## Roadmap

Add packet-based stream timing when container metadata omits duration, more nuanced clipping analysis, selective track inspection and optional content-specific checks.

## License

MIT; see [LICENSE](LICENSE).

### Local demonstration

Run `python examples/demo.py` from the repository root. It synthesizes a three-second test pattern and tone and writes `demo-output/report.html`. Its warning about semantic synchronization is expected: no semantic test is performed. Generated demo files are ignored by Git.
