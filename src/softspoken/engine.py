"""Dictation state machine: record -> chunk -> transcribe -> paste."""
from __future__ import annotations

import logging
import queue
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Literal

import numpy as np

from . import models, paste
from .asr import Transcriber
from .audio import Recorder, RecorderError
from .chunker import Chunker
from .config import Config

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
MIN_RECORDING_SAMPLES = int(0.25 * SAMPLE_RATE)
MIN_TAIL_SAMPLES = int(0.1 * SAMPLE_RATE)


class State(Enum):
    LOADING = "loading"
    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"


@dataclass(frozen=True)
class Notice:
    kind: Literal["no_speech", "mic_error", "paste_blocked", "model_loading", "model_error"]
    text: str


class _PlainBuffer:
    """Chunker stand-in used when the VAD model is unavailable: one piece, no live chunking."""

    def __init__(self) -> None:
        self._parts: list[np.ndarray] = []
        self.total_samples = 0

    def feed(self, frames: np.ndarray) -> None:
        self._parts.append(frames)
        self.total_samples += frames.size

    def finish(self) -> np.ndarray:
        out = np.concatenate(self._parts) if self._parts else np.empty(0, dtype=np.float32)
        self._parts = []
        return out


def postprocess(text: str, trailing_space: bool) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text + " " if text and trailing_space else text


class DictationEngine:
    def __init__(
        self,
        cfg: Config,
        on_state: Callable[[State], None],
        on_level: Callable[[float], None],
        on_notice: Callable[[Notice], None],
    ) -> None:
        self._cfg = cfg
        self._on_state = on_state
        self._on_level = on_level
        self._on_notice = on_notice

        self._lock = threading.Lock()
        self._state = State.LOADING
        self._sid = 0  # recording session; bumping it invalidates in-flight work
        self._texts: list[str] = []
        self._recorder: Recorder | None = None
        self._chunker: Chunker | _PlainBuffer | None = None
        self._max_timer: threading.Timer | None = None
        self._idle_timer: threading.Timer | None = None
        self._shutdown = False

        self._asr: Transcriber | None = None
        self._gen = 0  # model generation; a loader whose generation is stale discards its model
        self._loading = False
        self._show_loading = False  # a visible (LOADING state) load is in progress
        self._load_done = threading.Event()

        self._jobs: queue.SimpleQueue[tuple[str, int, np.ndarray] | None] = queue.SimpleQueue()
        self._worker = threading.Thread(target=self._work, name="asr-worker", daemon=True)

    # ------------------------------------------------------------------ public
    @property
    def state(self) -> State:
        return self._state

    def start(self) -> None:
        self._worker.start()
        with self._lock:
            self._begin_load_locked(visible=True)
            state = self._state
        self._emit_state(state)

    def begin_recording(self) -> None:
        with self._lock:
            if self._shutdown or self._state not in (State.IDLE, State.LOADING):
                return
            self._cancel_timer("_idle_timer")
            self._sid += 1
            sid = self._sid
            self._texts = []
            self._begin_load_locked(visible=False)
            chunker = self._make_chunker(sid)
            recorder = Recorder(self._cfg.input_device, chunker.feed, self._level)
            try:
                recorder.start()
            except RecorderError as e:
                log.error("%s", e)
                self._arm_idle_timer_locked()
                notice = Notice("mic_error", "Microphone unavailable")
            else:
                notice = None
                self._recorder, self._chunker = recorder, chunker
                self._state = State.RECORDING
                self._max_timer = threading.Timer(self._cfg.max_recording_s, self._auto_finish, (sid,))
                self._max_timer.daemon = True
                self._max_timer.start()
        if notice:
            self._emit_notice(notice)
        else:
            self._emit_state(State.RECORDING)

    def finish_recording(self) -> None:
        with self._lock:
            if self._state is not State.RECORDING:
                return
            sid = self._sid
            self._state = State.TRANSCRIBING
            recorder, chunker = self._recorder, self._chunker
            self._recorder = self._chunker = None
            self._cancel_timer("_max_timer")
            model_missing = self._asr is None
        self._emit_state(State.TRANSCRIBING)
        log.debug("finish_recording")
        if model_missing:
            self._emit_notice(Notice("model_loading", "Loading model…"))
        assert recorder is not None and chunker is not None
        recorder.stop()
        remainder = chunker.finish()
        if chunker.total_samples < MIN_RECORDING_SAMPLES:
            self._set_idle(sid)
            return
        self._jobs.put(("final", sid, remainder))

    def cancel(self) -> None:
        with self._lock:
            if self._state not in (State.RECORDING, State.TRANSCRIBING):
                return
            self._sid += 1
            recorder = self._recorder
            self._recorder = self._chunker = None
            self._cancel_timer("_max_timer")
            self._state = self._idle_state_locked()
            state = self._state
            self._arm_idle_timer_locked()
        self._emit_state(state)
        if recorder:
            recorder.stop()

    def set_input_device(self, name: str | None) -> None:
        self._cfg.input_device = name

    def reload_model(self) -> None:
        with self._lock:
            if self._shutdown:
                return
            self._cancel_timer("_idle_timer")
            old, self._asr = self._asr, None
            self._load_done.clear()
            self._begin_load_locked(visible=True, force=True)
            state = self._state
        if old:
            old.unload()
        self._emit_state(state)

    def shutdown(self) -> None:
        with self._lock:
            self._shutdown = True
            self._sid += 1
            recorder = self._recorder
            self._recorder = self._chunker = None
            for name in ("_max_timer", "_idle_timer"):
                self._cancel_timer(name)
            asr, self._asr = self._asr, None
            self._gen += 1
        self._jobs.put(None)
        if recorder:
            recorder.stop()
        if asr:
            asr.unload()

    # ------------------------------------------------------------------ helpers
    def _emit_state(self, state: State) -> None:
        try:
            self._on_state(state)
        except Exception:
            log.exception("on_state callback failed")

    def _emit_notice(self, notice: Notice) -> None:
        try:
            self._on_notice(notice)
        except Exception:
            log.exception("on_notice callback failed")

    def _level(self, value: float) -> None:
        if self._state is State.RECORDING:
            try:
                self._on_level(value)
            except Exception:
                log.exception("on_level callback failed")

    def _idle_state_locked(self) -> State:
        return State.LOADING if self._show_loading else State.IDLE

    def _cancel_timer(self, attr: str) -> None:
        t = getattr(self, attr)
        if t is not None:
            t.cancel()
            setattr(self, attr, None)

    def _make_chunker(self, sid: int) -> Chunker | _PlainBuffer:
        def on_chunk(audio: np.ndarray) -> None:
            self._jobs.put(("chunk", sid, audio))

        vad = models.vad_path()
        if vad.exists():
            try:
                return Chunker(str(vad), on_chunk)
            except Exception:
                log.exception("VAD unavailable; recording without live chunking")
        return _PlainBuffer()

    def _auto_finish(self, sid: int) -> None:
        if sid == self._sid:
            log.info("max recording length reached")
            self.finish_recording()

    def _set_idle(self, sid: int) -> None:
        with self._lock:
            if sid != self._sid or self._state is not State.TRANSCRIBING:
                return
            self._state = self._idle_state_locked()
            state = self._state
            self._arm_idle_timer_locked()
        self._emit_state(state)

    # -- model lifecycle
    def _begin_load_locked(self, visible: bool, force: bool = False) -> None:
        if self._asr is not None or (self._loading and not force):
            return
        self._gen += 1
        self._loading = True
        self._load_done.clear()
        if visible:
            self._show_loading = True
            if self._state is State.IDLE or self._state is State.LOADING:
                self._state = State.LOADING
        threading.Thread(
            target=self._load, args=(self._gen, self._cfg.model), name="model-loader", daemon=True
        ).start()

    def _load(self, gen: int, model_id: str) -> None:
        asr: Transcriber | None = None
        error: Notice | None = None
        try:
            if not models.is_present(model_id):
                models.ensure_model(
                    model_id, lambda m: self._emit_notice(Notice("model_loading", m))
                )
            asr = Transcriber(model_id, self._cfg.num_threads)
            asr.load()
        except Exception:
            log.exception("model load failed")
            error = Notice("model_error", "Model failed to load")
            asr = None
        state = None
        with self._lock:
            if gen != self._gen or self._shutdown:
                stale = asr
            else:
                stale = None
                self._asr = asr
                self._loading = False
                self._show_loading = False
                if self._state is State.LOADING:
                    self._state = State.IDLE
                    state = State.IDLE
                    self._arm_idle_timer_locked()
                self._load_done.set()
        if stale:
            stale.unload()
            return
        if error and gen == self._gen:
            self._emit_notice(error)
        if state:
            self._emit_state(state)

    def _arm_idle_timer_locked(self) -> None:
        self._cancel_timer("_idle_timer")
        minutes = self._cfg.idle_unload_min
        if minutes > 0 and self._asr is not None and not self._shutdown:
            self._idle_timer = threading.Timer(minutes * 60, self._idle_unload)
            self._idle_timer.daemon = True
            self._idle_timer.start()

    def _idle_unload(self) -> None:
        with self._lock:
            if self._state is not State.IDLE or self._asr is None:
                return
            asr, self._asr = self._asr, None
            self._load_done.clear()
            self._idle_timer = None
        log.info("idle: unloading model")
        asr.unload()

    # -- ASR worker
    def _work(self) -> None:
        while (job := self._jobs.get()) is not None:
            kind, sid, audio = job
            if sid != self._sid:
                continue
            try:
                self._process(kind, sid, audio)
            except Exception:
                log.exception("transcription failed")
                if sid == self._sid:
                    self._emit_notice(Notice("model_error", "Transcription failed"))
                    self._set_idle(sid)

    def _wait_model(self, sid: int) -> Transcriber | None:
        while not self._load_done.wait(0.2):
            if self._shutdown or sid != self._sid:
                return None
        return self._asr

    def _process(self, kind: str, sid: int, audio: np.ndarray) -> None:
        asr = self._wait_model(sid)
        if asr is None:
            if sid == self._sid and not self._shutdown:
                self._set_idle(sid)  # load failed (notice already emitted)
            return
        if kind == "chunk":
            text = asr.transcribe(audio)
            with self._lock:
                if sid == self._sid:
                    self._texts.append(text)
            return
        with self._lock:
            texts = list(self._texts)
        if audio.size >= MIN_TAIL_SAMPLES or not texts:
            texts.append(asr.transcribe(audio))
        text = postprocess(" ".join(t for t in texts if t), self._cfg.trailing_space)
        log.debug("transcribed %d chars", len(text))
        if sid != self._sid:
            return
        if not text.strip():
            self._emit_notice(Notice("no_speech", "No speech detected"))
        else:
            result = paste.paste_text(text, self._cfg.restore_clipboard)
            log.debug("paste result %s", result)
            if result == "blocked":
                self._emit_notice(Notice("paste_blocked", "Copied — paste with Ctrl+V"))
            elif result == "failed":
                self._emit_notice(Notice("paste_blocked", "Paste failed"))
        self._set_idle(sid)
