"""Configuration and validation result models."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Profile(BaseModel):
    """Optional requirements and thresholds for one validation run."""

    model_config = ConfigDict(extra="forbid")

    name: str = "custom"
    require_video: bool = True
    require_audio: bool = True
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    aspect_ratio: float | None = Field(default=None, gt=0)
    fps: float | None = Field(default=None, gt=0)
    fps_tolerance: float = Field(default=0.1, ge=0)
    video_codec: str | None = None
    audio_codec: str | None = None
    container: str | None = None
    pixel_format: str | None = None
    sample_rate: int | None = Field(default=None, gt=0)
    channels: int | None = Field(default=None, gt=0)
    min_duration: float | None = Field(default=None, ge=0)
    max_duration: float | None = Field(default=None, gt=0)
    min_video_bitrate: int | None = Field(default=None, ge=0)
    min_audio_bitrate: int | None = Field(default=None, ge=0)
    min_lufs: float | None = None
    max_lufs: float | None = None
    max_peak_dbfs: float = 0.0
    silence_seconds: float = Field(default=2.0, gt=0)
    silence_threshold_db: float = -50.0
    black_seconds: float = Field(default=0.5, gt=0)
    freeze_seconds: float = Field(default=1.0, gt=0)
    max_stream_duration_difference: float = Field(default=0.5, ge=0)
    max_start_time_difference: float = Field(default=0.1, ge=0)
    detect_vfr: bool = True
    max_frames: int = Field(default=100000, gt=1, le=1000000)
    timeout_seconds: int = Field(default=120, gt=0, le=3600)

    @model_validator(mode="after")
    def valid_ranges(self) -> "Profile":
        """Reject contradictory ranges."""
        if (
            self.min_lufs is not None
            and self.max_lufs is not None
            and self.min_lufs > self.max_lufs
        ):
            raise ValueError("min_lufs must be <= max_lufs")
        if (
            self.min_duration is not None
            and self.max_duration is not None
            and self.min_duration > self.max_duration
        ):
            raise ValueError("min_duration must be <= max_duration")
        return self


class Check(BaseModel):
    """An individual check and its technical context."""

    name: str
    status: Literal["pass", "fail", "warning"]
    expected: Any
    actual: Any
    recommendation: str = ""


class Report(BaseModel):
    """Complete serializable outcome."""

    file: str
    profile: str
    status: Literal["pass", "fail", "warning"]
    checks: list[Check]
    processing_seconds: float
