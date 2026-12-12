"""Generate deterministic media with FFmpeg and verify actual outcomes."""

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from media_quality_validator.cli import app
from media_quality_validator.engine import MediaError, number, rate, run, validate
from media_quality_validator.models import Profile
from media_quality_validator.reporting import render


def make(path: Path, *args: str) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(path)], check=True, timeout=30)
    return path


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    root = tmp_path_factory.mktemp("media")
    video = ["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=25:duration=3"]
    audio = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3"]
    good = make(root / "good.mkv", *video, *audio, "-c:v", "mpeg4", "-c:a", "pcm_s16le")
    missing = make(root / "noaudio.mkv", *video, "-c:v", "mpeg4")
    black = make(
        root / "black.mkv",
        "-f",
        "lavfi",
        "-i",
        "color=black:size=160x90:rate=25:duration=3",
        "-c:v",
        "mpeg4",
    )
    silent = make(
        root / "silence.wav",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=48000:cl=mono",
        "-t",
        "3",
        "-c:a",
        "pcm_s16le",
    )
    clipped = make(root / "clipped.wav", *audio, "-af", "volume=20", "-c:a", "pcm_s16le")
    quiet = make(root / "quiet.wav", *audio, "-af", "volume=0.01", "-c:a", "pcm_s16le")
    mismatch = make(
        root / "mismatch.mp4",
        *video,
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=1",
        "-c:v",
        "mpeg4",
        "-c:a",
        "aac",
    )
    bad = root / "broken.mp4"
    bad.write_bytes(b"not a video")
    return locals()


def lookup(report, name):
    return next(c for c in report.checks if c.name == name)


def test_success_and_expected_properties(samples):
    report = validate(
        samples["good"],
        Profile(
            width=160,
            height=90,
            fps=25,
            video_codec="mpeg4",
            sample_rate=48000,
            aspect_ratio=160 / 90,
        ),
    )
    assert report.status == "warning"  # semantic sync requires human review
    for name in (
        "integrity",
        "resolution_width",
        "resolution_height",
        "frame_rate",
        "video_codec",
        "sample_rate",
        "variable_frame_rate",
    ):
        assert lookup(report, name).status == "pass"
    assert lookup(report, "semantic_sync").status == "warning"


def test_failures_and_missing_stream(samples):
    report = validate(samples["missing"], Profile(width=1920, fps=30))
    for name in ("audio_stream", "resolution_width", "frame_rate"):
        assert lookup(report, name).status == "fail"
    assert validate(samples["bad"], Profile()).status == "fail"
    assert validate(samples["bad"].parent / "absent", Profile()).status == "fail"


def test_black_frozen_silence_clipping_and_low_loudness(samples):
    video = validate(samples["black"], Profile(require_audio=False))
    assert lookup(video, "black_intervals").status == "fail"
    assert lookup(video, "frozen_intervals").status == "fail"
    audio_profile = Profile(require_video=False, min_lufs=-30)
    silent = validate(samples["silent"], audio_profile)
    assert lookup(silent, "silence_intervals").status == "fail"
    clipped = validate(samples["clipped"], audio_profile)
    assert lookup(clipped, "sample_peak_dbfs").status == "fail"
    quiet = validate(samples["quiet"], audio_profile)
    assert lookup(quiet, "integrated_loudness_lufs").status == "fail"


def test_stream_duration_difference(samples):
    report = validate(samples["mismatch"], Profile())
    assert lookup(report, "stream_duration_difference_seconds").status == "fail"


def test_reporting_and_cli(samples, tmp_path):
    report = validate(samples["good"], Profile())
    assert json.loads(render(report, "json"))["file"] == str(samples["good"])
    assert "<table>" in render(report, "html")
    assert "| Check | Status |" in render(report, "markdown")
    assert "[PASS]" in render(report, "terminal")
    report.file = "<script>"
    assert "&lt;script&gt;" in render(report, "html")
    with pytest.raises(ValueError):
        render(report, "bad")
    config = tmp_path / "profile.yaml"
    config.write_text("require_video: true\nrequire_audio: true\nwidth: 160\n")
    runner = CliRunner()
    out = tmp_path / "report.json"
    result = runner.invoke(
        app,
        [str(samples["good"]), "--profile", str(config), "--format", "json", "--output", str(out)],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text())["status"] == "warning"
    assert runner.invoke(app, [str(samples["bad"]), "--profile", str(config)]).exit_code == 1
    assert (
        runner.invoke(
            app, [str(samples["good"]), "--profile", str(config), "--format", "bad"]
        ).exit_code
        == 2
    )
    assert (
        runner.invoke(
            app, [str(samples["good"]), "--profile", str(config), "--output", str(config)]
        ).exit_code
        == 2
    )


def test_helpers_and_invalid_config():
    assert number("nan") is None
    assert number("invalid") is None
    assert rate("25/1") == 25
    assert rate("0/0") is None
    with pytest.raises(MediaError):
        run(["this-command-does-not-exist"], 1)
    with pytest.raises(ValueError):
        Profile(min_lufs=-10, max_lufs=-20)


def test_cli_rejects_hardlink_output(samples, tmp_path):
    """A distinct path to the same inode must not replace the input."""
    import os

    media = tmp_path / "input.wav"
    media.write_bytes(samples["silent"].read_bytes())
    alias = tmp_path / "report.txt"
    os.link(media, alias)
    original = media.read_bytes()
    profile = tmp_path / "profile.yaml"
    profile.write_text("require_video: false\n")
    result = CliRunner().invoke(
        app, [str(media), "--profile", str(profile), "--output", str(alias)]
    )
    assert result.exit_code == 2
    assert media.read_bytes() == original


def test_vfr_sampling_limit_produces_warning(samples):
    """The sampling cap must not report a partial scan as a full pass."""
    report = validate(samples["good"], Profile(max_frames=10))
    check = lookup(report, "variable_frame_rate")
    assert check.status == "warning"
    assert check.actual["truncated"] is True
    assert check.actual["frames_sampled"] == 10


def test_video_stream_after_audio(tmp_path):
    """FFprobe stream indices must select the same video as the metadata check."""
    media = make(
        tmp_path / "audio-first.mp4",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=160x90:rate=25:duration=2",
        "-map",
        "0:a",
        "-map",
        "1:v",
        "-c:a",
        "aac",
        "-c:v",
        "mpeg4",
    )
    report = validate(media, Profile())
    assert lookup(report, "variable_frame_rate").status == "pass"
    assert lookup(report, "video_stream").status == "pass"


def test_variable_frame_rate_detected(tmp_path):
    """Detect deliberately irregular presentation intervals."""
    media = make(
        tmp_path / "variable.mp4",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=160x90:rate=25:duration=3",
        "-vf",
        "select='not(mod(n,3))+not(mod(n,5))'",
        "-fps_mode",
        "vfr",
        "-c:v",
        "mpeg4",
    )
    check = lookup(validate(media, Profile(require_audio=False)), "variable_frame_rate")
    assert check.status == "fail"
    assert check.actual["variable"] is True
