"""Live chunking: cut a recording at VAD-detected pauses without altering the audio."""
from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np
import sherpa_onnx

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK = 512
MIN_CHUNK_S = 15.0
MAX_CHUNK_S = 28.0
MIN_GAP_S = 0.4
_MIN_HEAD = SAMPLE_RATE  # never emit a chunk shorter than 1 s


class Chunker:
    """Feed raw audio; chunks are contiguous slices, so chunks + finish() == all audio fed.

    The VAD only decides *where* silence is. Once >= 15 s is pending, the pending audio is cut in
    the middle of the longest silence of >= 0.4 s (sentence breaks pause longer than commas, and
    Parakeet capitalizes the first word of every chunk); at 28 s pending it is cut unconditionally.
    """

    def __init__(self, vad_model_path: str, on_chunk: Callable[[np.ndarray], None]) -> None:
        silero = sherpa_onnx.SileroVadModelConfig(
            model=str(vad_model_path),
            threshold=0.5,
            min_silence_duration=0.1,
            min_speech_duration=0.1,
            window_size=BLOCK,
            max_speech_duration=600.0,
        )
        cfg = sherpa_onnx.VadModelConfig(silero_vad=silero, sample_rate=SAMPLE_RATE, num_threads=1)
        self._vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=60)
        self._on_chunk = on_chunk
        self._pending: list[np.ndarray] = []
        self._base = 0  # absolute sample index where pending starts
        self._total = 0  # samples fed so far
        self._vad_tail = np.empty(0, dtype=np.float32)
        self._vad_pos = 0  # samples already given to the VAD
        self._run_start: int | None = None  # start of the current non-speech run
        self._gaps: list[tuple[int, int]] = []  # (length, midpoint) of finished qualifying silences

    @property
    def total_samples(self) -> int:
        return self._total

    def feed(self, frames: np.ndarray) -> None:
        frames = np.asarray(frames, dtype=np.float32)
        if frames.size == 0:
            return
        self._pending.append(frames)
        self._total += frames.size
        data = np.concatenate((self._vad_tail, frames)) if self._vad_tail.size else frames
        n = data.size // BLOCK * BLOCK
        for i in range(0, n, BLOCK):
            self._vad.accept_waveform(np.ascontiguousarray(data[i : i + BLOCK]))
            while not self._vad.empty():
                self._vad.pop()
            self._track(self._vad.is_speech_detected())
            self._vad_pos += BLOCK
            self._maybe_cut()
        self._vad_tail = data[n:].copy()

    def _track(self, speech: bool) -> None:
        if speech:
            if self._run_start is not None:
                length = self._vad_pos - self._run_start
                if length >= MIN_GAP_S * SAMPLE_RATE:
                    self._gaps.append((length, self._run_start + length // 2))
                self._run_start = None
            return
        if self._run_start is None:
            self._run_start = self._vad_pos

    def _best_gap(self) -> int | None:
        gaps = self._gaps
        if self._run_start is not None:
            length = self._vad_pos + BLOCK - self._run_start
            if length >= MIN_GAP_S * SAMPLE_RATE:
                gaps = [*gaps, (length, self._run_start + length // 2)]
        floor = self._base + _MIN_HEAD
        best = max(((n, mid) for n, mid in gaps if mid > floor), default=None)
        return best[1] if best else None

    def _maybe_cut(self) -> None:
        pending = self._total - self._base
        if pending < MIN_CHUNK_S * SAMPLE_RATE:
            return
        cut = self._best_gap()
        if cut is None:
            if pending < MAX_CHUNK_S * SAMPLE_RATE:
                return
            cut = self._base + int(MAX_CHUNK_S * SAMPLE_RATE)
        buf = np.concatenate(self._pending)
        n = cut - self._base
        self._pending = [buf[n:]]
        self._base = cut
        self._gaps = [g for g in self._gaps if g[1] > cut]
        self._on_chunk(buf[:n])

    def finish(self) -> np.ndarray:
        """Return the audio after the last cut and reset the chunker."""
        rest = np.concatenate(self._pending) if self._pending else np.empty(0, dtype=np.float32)
        self._pending = []
        self._vad.reset()
        self._vad_tail = np.empty(0, dtype=np.float32)
        self._base = self._total
        self._gaps = []
        self._run_start = None
        return rest
