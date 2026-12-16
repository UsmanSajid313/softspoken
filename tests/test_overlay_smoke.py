from __future__ import annotations

import time
import tkinter as tk
import wave

import numpy as np
import pytest

from softspoken.overlay import Overlay
from softspoken.sounds import RATE, ensure_sounds


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    r.withdraw()
    yield r
    r.destroy()


def pump(root: tk.Tk, seconds: float = 0.0, until=None) -> bool:
    end = time.monotonic() + max(seconds, 0.0 if until is None else 3.0)
    while time.monotonic() < end:
        root.update()
        if until is not None and until():
            return True
        time.sleep(0.005)
    root.update()
    return until() if until else True


def pending_after(root: tk.Tk) -> int:
    return len(root.tk.splitlist(root.tk.call("after", "info")))


def test_overlay_lifecycle(root):
    ov = Overlay(root)
    assert not ov.visible and ov.mode == "hidden"
    assert pending_after(root) == 0

    ov.show_recording()
    assert pump(root, until=lambda: ov.visible)
    assert ov.mode == "recording"
    for lvl in (0.0, 0.3, 0.9, 0.5):
        ov.set_level(lvl)
        pump(root, 0.06)
    ov.set_hands_free(True)
    pump(root, 0.05)
    assert pending_after(root) > 0

    ov.show_transcribing()
    pump(root, 0.1)
    assert ov.visible and ov.mode == "transcribing"

    ov.show_message("No speech detected", "no_speech", ms=200)
    pump(root, 0.05)
    assert ov.visible and ov.mode == "message" and ov.message_active
    assert pump(root, until=lambda: not ov.visible)
    assert ov.mode == "hidden"
    assert pending_after(root) == 0

    ov.show_recording()
    pump(root, 0.1)
    assert ov.visible
    ov.hide()
    assert pump(root, until=lambda: not ov.visible)
    assert pending_after(root) == 0

    ov.hide()  # idempotent while hidden
    assert pending_after(root) == 0


def test_ensure_sounds_valid_wavs(tmp_path):
    paths = ensure_sounds(tmp_path)
    assert set(paths) == {"start", "stop", "cancel"}
    mtimes = {n: p.stat().st_mtime_ns for n, p in paths.items()}
    for path in paths.values():
        with wave.open(str(path), "rb") as w:
            assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, RATE)
            assert abs(w.getnframes() / RATE - 0.07) < 0.005
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64)
        peak_db = 20 * np.log10(np.abs(data).max() / 32768)
        assert -20 < peak_db < -16
        assert abs(data[0]) < 100 and abs(data[-1]) < 100  # faded edges
    ensure_sounds(tmp_path)
    assert {n: p.stat().st_mtime_ns for n, p in paths.items()} == mtimes
