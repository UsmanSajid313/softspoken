from pathlib import Path

import pytest

from softspoken import models
from softspoken.asr import Transcriber
from softspoken.audio import read_wav_mono

DATA = Path(__file__).parent / "data"
MODEL = "parakeet-tdt-0.6b-v2-int8"

pytestmark = pytest.mark.skipif(not models.is_present(MODEL), reason="model not downloaded")


@pytest.fixture(scope="module")
def asr():
    t = Transcriber(MODEL, 0)
    t.load()
    yield t
    t.unload()


def test_short_wav(asr):
    text = asr.transcribe(read_wav_mono(str(DATA / "short.wav"))).lower()
    assert "quarterly report" in text
    assert "marketing team" in text


def test_empty_audio(asr):
    import numpy as np

    assert asr.transcribe(np.zeros(0, dtype=np.float32)) == ""


def test_unload_then_transcribe_fails(asr):
    t = Transcriber(MODEL, 1)
    with pytest.raises(RuntimeError):
        t.transcribe(read_wav_mono(str(DATA / "short.wav")))
