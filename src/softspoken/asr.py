"""Parakeet TDT transcription through sherpa-onnx (CPU)."""
from __future__ import annotations

import gc
import logging
import os
import threading
from pathlib import Path

import numpy as np
import sherpa_onnx

from . import models

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
# sherpa-onnx reads ONNX Runtime session options from "cpu:<config file>" (see ort_cpu.cfg).
PROVIDER = f"cpu:{Path(__file__).with_name('ort_cpu.cfg')}"


def auto_threads() -> int:
    return min(8, max(1, (os.cpu_count() or 2) // 2))


class Transcriber:
    def __init__(self, model_id: str, num_threads: int = 0) -> None:
        self._model_id = model_id
        self._threads = num_threads if num_threads > 0 else auto_threads()
        self._lock = threading.Lock()
        self._rec: sherpa_onnx.OfflineRecognizer | None = None

    @property
    def loaded(self) -> bool:
        return self._rec is not None

    def load(self) -> None:
        with self._lock:
            if self._rec is not None:
                return
            d = models.model_dir(self._model_id)
            self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=str(d / "encoder.int8.onnx"),
                decoder=str(d / "decoder.int8.onnx"),
                joiner=str(d / "joiner.int8.onnx"),
                tokens=str(d / "tokens.txt"),
                num_threads=self._threads,
                sample_rate=SAMPLE_RATE,
                decoding_method="greedy_search",
                provider=PROVIDER,
                model_type="nemo_transducer",
            )
            self._decode(np.zeros(SAMPLE_RATE, dtype=np.float32))  # warm-up
        log.info("model %s loaded (%d threads)", self._model_id, self._threads)

    def _decode(self, samples: np.ndarray) -> str:
        assert self._rec is not None
        stream = self._rec.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples)
        self._rec.decode_stream(stream)
        return stream.result.text.strip()

    def transcribe(self, samples: np.ndarray) -> str:
        """Transcribe mono float32 16 kHz audio."""
        samples = np.ascontiguousarray(samples, dtype=np.float32)
        if samples.size == 0:
            return ""
        with self._lock:
            if self._rec is None:
                raise RuntimeError("model not loaded")
            return self._decode(samples)

    def unload(self) -> None:
        with self._lock:
            self._rec = None
        gc.collect()
