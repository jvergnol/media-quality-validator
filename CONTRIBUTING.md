# Contributing

Install uv, then run `uv sync --locked` to create the project virtual environment and install the locked development dependencies. Run `make check` with FFmpeg and FFprobe on PATH. Add deterministic synthetic fixtures for behavior changes. Explain limitations and avoid committing personal media or secrets.

CI uses a pinned Python helper to obtain FFmpeg and FFprobe inside the temporary runner environment; it does not install system packages. Local development requires FFmpeg and FFprobe on PATH.
