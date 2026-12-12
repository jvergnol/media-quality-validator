# Contributing

Create a Python virtual environment and install `.[dev]`. Run `make check` with FFmpeg and FFprobe on PATH. Add deterministic synthetic fixtures for behavior changes. Explain limitations and avoid committing personal media or secrets.

CI requires FFmpeg and FFprobe to be preinstalled on the runner; the workflow checks their availability and does not install system packages.
