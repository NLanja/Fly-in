all: install run

install:
	uv sync

run:
	uv run python main.py $(MAP)

debug:
	uv run python main.py pdb

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .venv

lint:
	uv run flake8 --exclude=".venv" .
	uv run mypy --warn-return-any --warn-unused-ignores --ignore-missing-imports --disallow-untyped-defs --check-untyped-defs .

lint-strict:
	uv run flake8 --exclude=".venv" .
	uv run mypy --strict .

.PHONY: all install run debug clean lint lint-strict
