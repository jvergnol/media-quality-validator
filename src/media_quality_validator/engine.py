"""Run local FFmpeg tools and evaluate measured media properties."""

from __future__ import annotations

import json
import logging
import math
import re
import subprocess
import time
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any, Literal

from .models import Check, Profile, Report

logger = logging.getLogger(__name__)


class MediaError(Exception):
    """An external tool could not inspect the file."""


def run(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    """Run a process without a shell, limiting its execution time."""
    try:
        return subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MediaError(f"Could not execute {args[0]}: {exc}") from exc


def number(value: Any) -> float | None:
    """Parse finite metadata values."""
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def rate(value: Any) -> float | None:
    """Parse FFprobe rational rates."""
    try:
        return float(Fraction(str(value)))
    except (ValueError, ZeroDivisionError):
        return None


def validate(path: Path, profile: Profile) -> Report:
    """Inspect and decode an asset and return individually explained checks."""
    start = time.monotonic()
    checks: list[Check] = []

    def add(
        name: str,
        status: Literal["pass", "fail", "warning"],
        expected: Any,
        actual: Any,
        recommendation: str = "",
    ) -> None:
        checks.append(
            Check(
                name=name,
                status=status,
                expected=expected,
                actual=actual,
                recommendation=recommendation,
            )
        )  # type: ignore[arg-type]

    def equal(name: str, expected: Any, actual: Any) -> None:
        if expected is not None:
            add(
                name,
                "warning" if actual is None else "pass" if expected == actual else "fail",
                expected,
                actual,
                "Re-encode to the configured specification if needed.",
            )

    def minimum(name: str, expected: float | None, actual: float | None) -> None:
        if expected is not None:
            add(
                name,
                "warning" if actual is None else "pass" if actual >= expected else "fail",
                f">= {expected}",
                actual,
                "Inspect the source or adjust the profile.",
            )

    def maximum(name: str, expected: float | None, actual: float | None) -> None:
        if expected is not None:
            add(
                name,
                "warning" if actual is None else "pass" if actual <= expected else "fail",
                f"<= {expected}",
                actual,
                "Inspect the source or adjust the profile.",
            )

    def finish() -> Report:
        status: Literal["pass", "fail", "warning"] = (
            "fail"
            if any(c.status == "fail" for c in checks)
            else "warning"
            if any(c.status == "warning" for c in checks)
            else "pass"
        )
        return Report(
            file=str(path),
            profile=profile.name,
            status=status,
            checks=checks,
            processing_seconds=round(time.monotonic() - start, 3),
        )

    if not path.is_file():
        add("file", "fail", "readable file", "missing", "Provide an existing file.")
        return finish()
    input_path = path.resolve()
    probe = run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(input_path)],
        profile.timeout_seconds,
    )
    if probe.returncode:
        add(
            "integrity",
            "fail",
            "readable media",
            probe.stderr.strip()[-1000:],
            "Replace or repair the source file.",
        )
        return finish()
    try:
        data = json.loads(probe.stdout)
    except ValueError as exc:
        raise MediaError("Invalid ffprobe JSON") from exc
    streams = data.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    for name, stream, required in (
        ("video_stream", video, profile.require_video),
        ("audio_stream", audio, profile.require_audio),
    ):
        add(
            name,
            "pass" if stream or not required else "fail",
            "present" if required else "optional",
            "present" if stream else "absent",
            "Include the required stream.",
        )
    fmt = data.get("format", {})
    if profile.container:
        actual_formats = fmt.get("format_name", "").split(",")
        add(
            "container",
            "pass" if profile.container in actual_formats else "fail",
            profile.container,
            actual_formats,
            "Remux into the requested container.",
        )
    duration = number(fmt.get("duration"))
    minimum("duration_min_seconds", profile.min_duration, duration)
    maximum("duration_max_seconds", profile.max_duration, duration)
    decode = run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            str(input_path),
            "-map",
            "0:v?",
            "-map",
            "0:a?",
            "-f",
            "null",
            "-",
        ],
        profile.timeout_seconds,
    )
    add(
        "integrity",
        "pass" if decode.returncode == 0 else "fail",
        "all selected streams decode",
        "decoded" if decode.returncode == 0 else decode.stderr.strip()[-1000:],
        "Replace or repair corrupted media.",
    )
    if video:
        equal("resolution_width", profile.width, video.get("width"))
        equal("resolution_height", profile.height, video.get("height"))
        width, height = video.get("width"), video.get("height")
        if profile.aspect_ratio is not None:
            aspect = width / height if width and height else None
            add(
                "aspect_ratio",
                "warning"
                if aspect is None
                else "pass"
                if abs(aspect - profile.aspect_ratio) <= 0.01
                else "fail",
                profile.aspect_ratio,
                aspect,
                "Scale or crop to the desired aspect ratio.",
            )
        fps = rate(video.get("avg_frame_rate"))
        if profile.fps is not None:
            add(
                "frame_rate",
                "warning"
                if fps is None
                else "pass"
                if abs(fps - profile.fps) <= profile.fps_tolerance
                else "fail",
                f"{profile.fps} ± {profile.fps_tolerance}",
                fps,
                "Convert to the target frame rate.",
            )
        equal("video_codec", profile.video_codec, video.get("codec_name"))
        equal("pixel_format", profile.pixel_format, video.get("pix_fmt"))
        minimum("video_bitrate_bps", profile.min_video_bitrate, number(video.get("bit_rate")))
        analyze_video(input_path, profile, add, video["index"])
    if audio:
        equal("audio_codec", profile.audio_codec, audio.get("codec_name"))
        equal(
            "sample_rate",
            profile.sample_rate,
            int(audio["sample_rate"]) if str(audio.get("sample_rate", "")).isdigit() else None,
        )
        equal("channels", profile.channels, audio.get("channels"))
        minimum("audio_bitrate_bps", profile.min_audio_bitrate, number(audio.get("bit_rate")))
        analyze_audio(input_path, profile, add, audio["index"])
    if video and audio:
        vd, ad = number(video.get("duration")), number(audio.get("duration"))
        maximum(
            "stream_duration_difference_seconds",
            profile.max_stream_duration_difference,
            abs(vd - ad) if vd is not None and ad is not None else None,
        )
        vs, aus = number(video.get("start_time")), number(audio.get("start_time"))
        maximum(
            "stream_start_difference_seconds",
            profile.max_start_time_difference,
            abs(vs - aus) if vs is not None and aus is not None else None,
        )
        add(
            "semantic_sync",
            "warning",
            "human review",
            "not evaluated",
            "Timestamp alignment does not establish lip sync; inspect content separately.",
        )
    logger.info("validation_finished file=%s checks=%d", path, len(checks))
    return finish()


def analyze_video(path: Path, profile: Profile, add: Any, stream_index: int) -> None:
    """Detect black and frozen intervals and estimate frame-timestamp variability."""
    result = run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-i",
            str(path),
            "-map",
            f"0:{stream_index}",
            "-vf",
            f"blackdetect=d={profile.black_seconds}:pix_th=0.10,freezedetect=n=-60dB:d={profile.freeze_seconds}",
            "-an",
            "-f",
            "null",
            "-",
        ],
        profile.timeout_seconds,
    )
    if result.returncode:
        add(
            "video_analysis",
            "warning",
            "successful analysis",
            result.stderr[-500:],
            "Inspect the video manually.",
        )
    else:
        black = len(re.findall(r"black_start:", result.stderr))
        frozen = len(re.findall(r"freeze_start:", result.stderr))
        add(
            "black_intervals",
            "fail" if black else "pass",
            0,
            black,
            "Review black intervals; intentional fades can trigger detection.",
        )
        add(
            "frozen_intervals",
            "fail" if frozen else "pass",
            0,
            frozen,
            "Review frozen intervals; static scenes can trigger detection.",
        )
    if not profile.detect_vfr:
        return
    frames = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            str(stream_index),
            "-read_intervals",
            f"%+#{profile.max_frames + 128}",
            "-show_entries",
            "frame=best_effort_timestamp_time",
            "-of",
            "json",
            str(path),
        ],
        profile.timeout_seconds,
    )
    if frames.returncode:
        add(
            "variable_frame_rate",
            "warning",
            "constant frame intervals",
            "unavailable",
            "Inspect frame timestamps manually.",
        )
        return
    try:
        records = json.loads(frames.stdout).get("frames", [])
        truncated = len(records) > profile.max_frames
        sampled = records[: profile.max_frames]
        times = [
            n for f in sampled if (n := number(f.get("best_effort_timestamp_time"))) is not None
        ]
    except (ValueError, TypeError):
        times, records = [], []
    intervals = [b - a for a, b in pairwise(times) if b > a]
    if len(intervals) < 2:
        add(
            "variable_frame_rate",
            "warning",
            "constant frame intervals",
            "insufficient timestamps",
            "Inspect frame timestamps manually.",
        )
        return
    mid = median(intervals)
    varied = any(abs(v - mid) > max(0.001, mid * 0.02) for v in intervals)
    add(
        "variable_frame_rate",
        "fail" if varied else "warning" if truncated else "pass",
        "constant frame intervals",
        {"variable": varied, "frames_sampled": len(times), "truncated": truncated},
        "Timestamp variation can be caused by time-base quantization; inspect before re-encoding.",
    )


def analyze_audio(path: Path, profile: Profile, add: Any, stream_index: int) -> None:
    """Measure integrated loudness, sample peak and silence via FFmpeg filters."""
    for kind, filters in (
        ("loudness", "ebur128=peak=none"),
        ("peak", "volumedetect"),
        (
            "silence",
            f"silencedetect=noise={profile.silence_threshold_db}dB:d={profile.silence_seconds}",
        ),
    ):
        result = run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-i",
                str(path),
                "-map",
                f"0:{stream_index}",
                "-af",
                filters,
                "-vn",
                "-f",
                "null",
                "-",
            ],
            profile.timeout_seconds,
        )
        if result.returncode:
            add(
                kind,
                "warning",
                "successful analysis",
                result.stderr[-500:],
                "Inspect audio manually.",
            )
            continue
        if kind == "loudness":
            matches = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", result.stderr)
            value = number(matches[-1]) if matches else None
            if value is not None and value <= -70:
                value = None  # EBU gate floor means silence or insufficient gated content.
            low, high = profile.min_lufs, profile.max_lufs
            status = (
                "warning"
                if value is None
                else "fail"
                if (low is not None and value < low) or (high is not None and value > high)
                else "pass"
            )
            add(
                "integrated_loudness_lufs",
                status,
                {"min": low, "max": high},
                value,
                "Measure a longer program or normalize to the chosen target.",
            )
        elif kind == "peak":
            match = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", result.stderr)
            value = number(match.group(1)) if match else None
            status = (
                "warning" if value is None else "fail" if value >= profile.max_peak_dbfs else "pass"
            )
            add(
                "sample_peak_dbfs",
                status,
                f"< {profile.max_peak_dbfs}",
                value,
                "Reduce level; sample peak is not a true-peak measurement.",
            )
        else:
            count = len(re.findall(r"silence_start:", result.stderr))
            add(
                "silence_intervals",
                "fail" if count else "pass",
                0,
                count,
                "Review detected silence; pauses may be intentional.",
            )
