"""Generate a small local test clip and an HTML inspection report."""

import subprocess
from pathlib import Path

from media_quality_validator.engine import validate
from media_quality_validator.models import Profile
from media_quality_validator.reporting import render


def main() -> None:
    """Create original synthetic assets in the ignored demo-output directory."""
    output = Path("demo-output")
    output.mkdir(exist_ok=True)
    video = output / "synthetic.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=25:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=3",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            str(video),
        ],
        check=True,
        timeout=30,
    )
    report = validate(video, Profile(name="Synthetic example", width=320, height=180, fps=25))
    destination = output / "report.html"
    destination.write_text(render(report, "html"), encoding="utf-8")
    print(f"Generated {video} and {destination}; status: {report.status}")


if __name__ == "__main__":
    main()
