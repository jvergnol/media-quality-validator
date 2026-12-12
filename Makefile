.PHONY: install test lint typecheck check
install:
	uv sync --locked
test:
	uv run --locked pytest -q --cov=media_quality_validator --cov-report=term-missing
lint:
	uv run --locked ruff check src tests examples
	uv run --locked ruff format --check src tests examples
typecheck:
	uv run --locked mypy src
check: lint typecheck test
