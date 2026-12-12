.PHONY: install test lint typecheck check
install:
	python -m pip install -e '.[dev]'
test:
	python -m pytest -q --cov=media_quality_validator --cov-report=term-missing
lint:
	ruff check src tests examples
	ruff format --check src tests examples
typecheck:
	mypy src
check: lint typecheck test
