"""Microphone capture (16 kHz mono float32), open only while recording."""
from __future__ import annotations

import logging
import os
import queue
import threading
import time
import wave
from collections.abc import Callable

import numpy as np
import sounddevice as sd

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK = 512
FAKE_MIC_ENV = "SOFTSPOKEN_FAKE_MIC"


class RecorderError(RuntimeError):
    """The input device could not be opened."""


def list_input_devices() -> list[str]:
    """De-duplicated input device names of the default host API (the MME 'Sound Mapper'
    pseudo-device is the system default, already offered separately)."""
    try:
        host = sd.default.hostapi
        names: list[str] = []
        for d in sd.query_devices():
            name = d["name"]
            if (
                d["hostapi"] == host
                and d["max_input_channels"] > 0
                and not name.startswith("Microsoft Sound Mapper")
                and name not in names
            ):
                names.append(name)
        return names
    except Exception:
        log.exception("could not enumerate input devices")
        return []


def read_wav_mono(path: str) -> np.ndarray:
    """Read a 16-bit mono 16 kHz wav file as float32 in [-1, 1]."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1 or w.getframerate() != SAMPLE_RATE:
            raise ValueError(f"{path}: expected 16 kHz mono 16-bit wav")
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def _level(block: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(np.square(block)))) if block.size else 0.0
    db = 20.0 * np.log10(max(rms, 1e-9))
    return float(min(1.0, max(0.0, (db + 60.0) / 60.0)))


def _device_index(name: str | None) -> int | None:
    if name is None:
        return None
    host = sd.default.hostapi
    for i, d in enumerate(sd.query_devices()):
        if d["hostapi"] == host and d["max_input_channels"] > 0 and d["name"] == name:
            return i
    log.warning("input device %r not found, using default", name)
    return None


class Recorder:
    """Delivers 512-sample blocks to on_frames (worker thread) and levels to on_level."""

    def __init__(
        self,
        device: str | None,
        on_frames: Callable[[np.ndarray], None],
        on_level: Callable[[float], None],
    ) -> None:
        self._device = device
        self._on_frames = on_frames
        self._on_level = on_level
        self._q: queue.SimpleQueue[np.ndarray | None] = queue.SimpleQueue()
        self._stream: sd.InputStream | None = None
        self._consumer: threading.Thread | None = None
        self._fake: threading.Thread | None = None
        self._stop_fake = threading.Event()
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        fake = os.environ.get(FAKE_MIC_ENV)
        if fake:
            try:
                samples = read_wav_mono(fake)
            except Exception as e:
                raise RecorderError(f"fake mic unreadable: {e}") from e
        else:
            try:
                self._stream = sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="float32",
                    blocksize=BLOCK,
                    device=_device_index(self._device),
                    callback=self._callback,
                )
                self._stream.start()
            except Exception as e:
                self._close_stream()
                raise RecorderError(f"cannot open microphone: {e}") from e
        self._started = True
        self._consumer = threading.Thread(target=self._consume, name="rec-consumer", daemon=True)
        self._consumer.start()
        if fake:
            self._fake = threading.Thread(
                target=self._play, args=(samples,), name="fake-mic", daemon=True
            )
            self._fake.start()

    def stop(self) -> None:
        """Close the device and deliver all captured blocks before returning."""
        if not self._started:
            return
        self._started = False
        self._stop_fake.set()
        self._close_stream()
        if self._fake is not None:
            self._fake.join(timeout=2)
        self._q.put(None)
        if self._consumer is not None and self._consumer is not threading.current_thread():
            self._consumer.join(timeout=5)

    def _close_stream(self) -> None:
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                log.exception("error closing input stream")

    def _callback(self, indata: np.ndarray, frames: int, time_info: object, status: object) -> None:
        if status:
            log.debug("audio status: %s", status)
        self._push(indata[:, 0].copy())

    def _push(self, block: np.ndarray) -> None:
        try:
            self._on_level(_level(block))
        except Exception:
            log.exception("level callback failed")
        self._q.put(block)

    def _play(self, samples: np.ndarray) -> None:
        t0 = time.monotonic()
        for i in range(0, len(samples), BLOCK):
            due = t0 + (i + BLOCK) / SAMPLE_RATE
            if self._stop_fake.wait(max(0.0, due - time.monotonic())):
                return
            self._push(samples[i : i + BLOCK].copy())

    def _consume(self) -> None:
        while (block := self._q.get()) is not None:
            try:
                self._on_frames(block)
            except Exception:
                log.exception("frame handler failed")
