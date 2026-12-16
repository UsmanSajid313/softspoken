"""Soft start/stop/cancel ticks: generated once into assets/, played asynchronously."""
from __future__ import annotations

import logging
import wave
import winsound
from pathlib import Path

import numpy as np

from softspoken.paths import ASSETS_DIR

log = logging.getLogger(__name__)

RATE = 44100
DURATION_S = 0.07
FADE_S = 0.010
PEAK = 10 ** (-18 / 20)  # -18 dBFS

# name -> (start Hz, end Hz)
_TICKS = {
    "start": (740.0, 990.0),   # rising
    "stop": (660.0, 660.0),
    "cancel": (520.0, 380.0),  # falling
}

_enabled = True


def _tick(f0: float, f1: float) -> bytes:
    n = int(RATE * DURATION_S)
    freq = np.linspace(f0, f1, n)
    phase = 2 * np.pi * np.cumsum(freq) / RATE
    wave_ = np.sin(phase)
    fade = int(RATE * FADE_S)
    env = np.ones(n)
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, fade))
    env[:fade] = ramp
    env[-fade:] = ramp[::-1]
    return (wave_ * env * PEAK * 32767).astype("<i2").tobytes()


def ensure_sounds(directory: Path | None = None) -> dict[str, Path]:
    """Create any missing sound files; return name -> path."""
    directory = Path(directory) if directory is not None else ASSETS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for name, (f0, f1) in _TICKS.items():
        path = directory / f"{name}.wav"
        paths[name] = path
        if path.exists():
            continue
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(_tick(f0, f1))
    return paths


def set_enabled(enabled: bool) -> None:
    global _enabled
    _enabled = enabled


def play(name: str) -> None:
    """Play a sound asynchronously if sounds are enabled."""
    if not _enabled:
        return
    path = ASSETS_DIR / f"{name}.wav"
    try:
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except RuntimeError:
        log.debug("could not play %s", path, exc_info=True)
