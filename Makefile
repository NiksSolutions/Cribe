.PHONY: lock setup check test capture models

# Installs the exact versions in constraints.txt, the ones the checks last passed with.
setup:
	python3.13 -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -c constraints.txt -e . --group dev

# Rewrites constraints.txt with the newest versions that fit pyproject.toml.
lock:
	rm -rf .lock-venv && python3.13 -m venv .lock-venv
	.lock-venv/bin/pip install -q . --group dev
	{ sed -n '/^#/p' constraints.txt; .lock-venv/bin/pip freeze --exclude cribe; } > constraints.new
	mv constraints.new constraints.txt && rm -rf .lock-venv

# The native helper that records microphone and system audio.
capture:
	./capture/build.sh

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
