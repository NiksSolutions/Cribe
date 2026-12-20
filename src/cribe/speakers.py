"""Who speaks when on one audio track, and a voice fingerprint per speaker."""

import os
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from cribe.config import Config

_RATE = 16_000
# Speaker separation runs on the CPU. One thread (sherpa-onnx's default) took
# 147 s for 12 minutes of speech on an M-series Mac, 8 threads 40 s.
_THREADS = min(8, os.cpu_count() or 1)
# Audio per speaker that goes into the fingerprint; more adds time, not accuracy.
_FINGERPRINT_SECONDS = 60.0


@dataclass(frozen=True)
class SpeakerSpan:
    start: float  # seconds from the start of the track
    end: float
    speaker: int  # the model's own number, stable within one track only


@dataclass(frozen=True)
class Diarization:
    spans: list[SpeakerSpan]
    fingerprints: dict[int, list[float]]  # speaker number -> voice embedding


class SpeakerError(Exception):
    pass


class SpeakerModel(Protocol):
    def diarize(self, audio: Path) -> Diarization: ...


@dataclass(frozen=True)
class SherpaSpeakers:
    """Speaker separation with sherpa-onnx: pyannote segmentation, then clustering
    of voice embeddings. Runs on the CPU, without a network."""

    segmentation_model: Path
    embedding_model: Path
    # Voices closer than this count as one person: higher means fewer speakers.
    threshold: float = 0.5

    def diarize(self, audio: Path) -> Diarization:
        import numpy as np
        import sherpa_onnx

        samples = _read_mono(audio)
        if len(samples) < _RATE // 2:
            return Diarization([], {})

        embedding = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(self.embedding_model), num_threads=_THREADS
        )
        config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=str(self.segmentation_model)
                ),
                num_threads=_THREADS,
            ),
            embedding=embedding,
            clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=self.threshold),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        if not config.validate():
            raise SpeakerError("the speaker models could not be loaded; check their paths")
        found = sherpa_onnx.OfflineSpeakerDiarization(config).process(samples)
        spans = [SpeakerSpan(s.start, s.end, s.speaker) for s in found.sort_by_start_time()]

        extractor = sherpa_onnx.SpeakerEmbeddingExtractor(embedding)
        fingerprints: dict[int, list[float]] = {}
        for speaker in {span.speaker for span in spans}:
            # Longest stretches first: they are the cleanest samples of a voice.
            own = sorted((s for s in spans if s.speaker == speaker), key=lambda s: s.start - s.end)
            parts, seconds = [], 0.0
            for span in own:
                if seconds >= _FINGERPRINT_SECONDS:
                    break
                parts.append(samples[int(span.start * _RATE) : int(span.end * _RATE)])
                seconds += span.end - span.start
            stream = extractor.create_stream()
            stream.accept_waveform(_RATE, np.concatenate(parts))
            stream.input_finished()
            fingerprints[speaker] = [float(value) for value in extractor.compute(stream)]
        return Diarization(spans, fingerprints)


_CHUNK_FRAMES = 1 << 20


def _read_mono(audio: Path) -> Any:
    """The track as float samples at 16 kHz.

    Read piece by piece into one array of 4 bytes per sample (about 230 MB per
    hour): the model needs the whole track at once, but nothing larger is held.
    """
    import numpy as np

    with wave.open(str(audio), "rb") as track:
        if track.getsampwidth() != 2:
            raise SpeakerError(f"{audio.name}: expected 16 bit audio")
        rate, channels, frames = track.getframerate(), track.getnchannels(), track.getnframes()
        samples = np.empty(frames, dtype=np.float32)
        filled = 0
        while filled < frames:
            raw = np.frombuffer(track.readframes(_CHUNK_FRAMES), dtype=np.int16)
            if not len(raw):
                break  # the header promised more than the file holds
            piece = raw.reshape(-1, channels)
            count = len(piece)
            if channels == 1:
                samples[filled : filled + count] = piece[:, 0]
            else:
                samples[filled : filled + count] = piece.mean(axis=1, dtype=np.float32)
            filled += count
    samples = samples[:filled]
    samples /= 32768.0
    if rate != _RATE and len(samples):
        wanted = np.arange(0, len(samples), rate / _RATE)
        samples = np.interp(wanted, np.arange(len(samples)), samples).astype(np.float32)
    return samples


def make_speaker_model(config: Config) -> SpeakerModel | None:
    """The configured speaker model, or None when its files are not there."""
    if not (config.segmentation_model_path.exists() and config.embedding_model_path.exists()):
        return None
    return SherpaSpeakers(
        segmentation_model=config.segmentation_model_path,
        embedding_model=config.embedding_model_path,
        threshold=config.speaker_threshold,
    )
