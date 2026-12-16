from pathlib import Path

import numpy as np
import pytest

from softspoken import models
from softspoken.audio import read_wav_mono
from softspoken.chunker import Chunker

DATA = Path(__file__).parent / "data"
MODEL = "parakeet-tdt-0.6b-v2-int8"


@pytest.fixture(scope="module")
def vad():
    p = models.vad_path()
    if not p.exists():
        pytest.skip("silero_vad.onnx missing")
    return str(p)


def _run(vad, audio, step=512):
    chunks: list[np.ndarray] = []
    c = Chunker(vad, chunks.append)
    for i in range(0, len(audio), step):
        c.feed(audio[i : i + step])
    return chunks, c.finish()


def test_chunks_are_lossless_and_cut_in_silence(vad):
    audio = read_wav_mono(str(DATA / "long.wav"))
    chunks, rest = _run(vad, audio)
    assert len(chunks) >= 2
    joined = np.concatenate([*chunks, rest])
    assert len(joined) == len(audio)
    assert np.array_equal(joined, audio)
    cut = 0
    speech_rms = float(np.sqrt(np.mean(audio**2)))
    for ch in chunks:
        cut += len(ch)
        window = audio[max(0, cut - 1600) : cut + 1600]  # +-100 ms around the cut
        assert float(np.sqrt(np.mean(window**2))) < 0.1 * speech_rms


def test_uneven_feed_sizes_same_audio(vad):
    audio = read_wav_mono(str(DATA / "long.wav"))
    chunks, rest = _run(vad, audio, step=1000)
    assert np.array_equal(np.concatenate([*chunks, rest]), audio)


def test_short_recording_is_single_remainder(vad):
    audio = read_wav_mono(str(DATA / "short.wav"))
    chunks, rest = _run(vad, audio)
    assert chunks == []
    assert np.array_equal(rest, audio)


def test_chunk_transcripts_keep_words(vad):
    if not models.is_present(MODEL):
        pytest.skip("model not downloaded")
    from softspoken.asr import Transcriber

    asr = Transcriber(MODEL, 0)
    asr.load()
    try:
        chunks, rest = _run(vad, read_wav_mono(str(DATA / "long.wav")))
        text = " ".join(asr.transcribe(a) for a in [*chunks, rest]).lower()
    finally:
        asr.unload()
    assert "berlin" in text
    assert "engineers" in text
