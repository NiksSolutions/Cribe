.PHONY: setup check test capture

# uv works too (`uv sync`); plain venv + pip needs nothing installed besides Python 3.13.
setup:
	python3.13 -m venv .venv
	.venv/bin/pip install -q -e . --group dev

# The native helper that records microphone and system audio.
capture:
	./capture/build.sh

check:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .
	.venv/bin/mypy
	.venv/bin/pytest -q

test:
	.venv/bin/pytest -q
