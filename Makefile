.PHONY: app app-standalone lock setup check test capture whisper models

# Installs the exact versions in constraints.txt, the ones the checks last passed with.
setup:
	python3.13 -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -c constraints.txt -e . --group dev --group app

# Rewrites constraints.txt with the newest versions that fit pyproject.toml.
lock:
	rm -rf .lock-venv && python3.13 -m venv .lock-venv
	.lock-venv/bin/pip install -q . --group dev --group app
	{ sed -n '/^#/p' constraints.txt; .lock-venv/bin/pip freeze --exclude cribe; } > constraints.new
	mv constraints.new constraints.txt && rm -rf .lock-venv

# Cribe.app in /Applications: start Cribe from Spotlight, Launchpad or the Dock.
# The app runs the code in this folder with this .venv, so both have to stay where
# they are; after moving the folder, run `make app` again. Changes to the code
# apply at the next start of the app, without rebuilding.
APP_DIR ?= /Applications
app: capture
	rm -rf build dist
	cd packaging && ../.venv/bin/python setup.py -q py2app --alias --dist-dir ../dist --bdist-base ../build
	rm -rf "$(APP_DIR)/Cribe.app" && ditto dist/Cribe.app "$(APP_DIR)/Cribe.app"
	@echo "Installed $(APP_DIR)/Cribe.app"

# A Cribe.app that carries Python and every library, for copying to another Mac.
app-standalone: capture whisper
	rm -rf build dist
	cd packaging && ../.venv/bin/python setup.py -q py2app --dist-dir ../dist --bdist-base ../build
	@echo "Built dist/Cribe.app"

# The native helper that records microphone and system audio.
capture:
	./capture/build.sh

# whisper.cpp built into the app (needs cmake), for Macs without Homebrew's.
whisper:
	./whisper/build.sh

# Voice activity and speaker models (about 35 MB), into Cribe's default model folder.
MODELS = $(HOME)/Library/Application Support/Cribe/models
SHERPA = https://github.com/k2-fsa/sherpa-onnx/releases/download
models:
	mkdir -p "$(MODELS)"
	cd "$(MODELS)" && curl -fsSL -O $(SHERPA)/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2 \
		&& tar xf sherpa-onnx-pyannote-segmentation-3-0.tar.bz2 \
		&& mv sherpa-onnx-pyannote-segmentation-3-0/model.onnx segmentation-pyannote-3-0.onnx \
		&& rm -rf sherpa-onnx-pyannote-segmentation-3-0 sherpa-onnx-pyannote-segmentation-3-0.tar.bz2
	cd "$(MODELS)" && curl -fsSL -O $(SHERPA)/speaker-recongition-models/3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx
	cd "$(MODELS)" && curl -fsSL -O https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin

check:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .
	.venv/bin/mypy
	.venv/bin/pytest -q

test:
	.venv/bin/pytest -q
