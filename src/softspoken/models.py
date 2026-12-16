"""Model registry and downloader."""
from __future__ import annotations

import logging
import os
import urllib.request
from collections.abc import Callable
from pathlib import Path

from .paths import MODELS_DIR

log = logging.getLogger(__name__)

_HF = "https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-{v}-int8/resolve/main/{f}"
FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
VAD_FILE = "silero_vad.onnx"
VAD_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"

MODELS: dict[str, str] = {
    "parakeet-tdt-0.6b-v2-int8": "v2",
    "parakeet-tdt-0.6b-v3-int8": "v3",
}

ProgressFn = Callable[[str], None]


def _check(model_id: str) -> str:
    try:
        return MODELS[model_id]
    except KeyError:
        raise ValueError(f"unknown model {model_id!r}; known: {', '.join(MODELS)}") from None


def model_dir(model_id: str) -> Path:
    _check(model_id)
    return MODELS_DIR / model_id


def vad_path() -> Path:
    return MODELS_DIR / VAD_FILE


def _present(p: Path) -> bool:
    try:
        return p.stat().st_size > 0
    except OSError:
        return False


def is_present(model_id: str) -> bool:
    d = model_dir(model_id)
    return all(_present(d / f) for f in FILES) and _present(vad_path())


def _download(url: str, dest: Path, progress: ProgressFn | None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "Softspoken"})
    log.info("downloading %s", url)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp, open(part, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            last = -1
            while True:
                block = resp.read(1 << 20)
                if not block:
                    break
                out.write(block)
                done += len(block)
                if progress and total:
                    pct = done * 100 // total // 5 * 5
                    if pct != last:
                        last = pct
                        progress(f"Downloading {dest.name} {pct}%")
            if total and done != total:
                raise OSError(f"incomplete download of {dest.name}: {done}/{total} bytes")
        os.replace(part, dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def ensure_model(model_id: str, progress: ProgressFn | None = None) -> None:
    """Download any missing file of the model (and the VAD); existing non-empty files are kept."""
    ver = _check(model_id)
    d = model_dir(model_id)
    todo = [(_HF.format(v=ver, f=f), d / f) for f in FILES]
    todo.append((VAD_URL, vad_path()))
    for url, dest in todo:
        if _present(dest):
            continue
        if progress:
            progress(f"Downloading {dest.name}")
        _download(url, dest, progress)


if __name__ == "__main__":  # python -m softspoken.models [model-id]: pre-download a model (used by setup.ps1)
    import sys

    model = sys.argv[1] if len(sys.argv) > 1 else next(iter(MODELS))
    if is_present(model):
        print(f"{model}: already present in {model_dir(model)}")
    else:
        ensure_model(model, lambda msg: print(msg, flush=True))
        print(f"{model}: ready in {model_dir(model)}")
