# Architecture

Softspoken is a small Python 3.12 app (~3k lines) that talks to Windows directly through `ctypes`. It has
no Electron, no Qt and no PyTorch. Speech recognition is [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
running NVIDIA Parakeet TDT 0.6B (INT8 ONNX) on the CPU.

## Design decisions

| Topic | Choice | Why |
|---|---|---|
| Model | Parakeet TDT 0.6B, INT8 ONNX (v2 English / v3 multilingual) | Top-tier open ASR accuracy with built-in punctuation and capitalization. ~640 MB on disk, ~0.7–0.9 GB RAM |
| Runtime | sherpa-onnx (`nemo_transducer`, greedy search) | C++ engine with prebuilt Windows wheels, includes Silero VAD, no PyTorch. Decoding runs 4–30× faster than real time on laptop CPUs |
| Long dictations | Cut into chunks at VAD-detected pauses while still recording | Release-to-text time depends only on the last chunk, not the total length |
| Text insertion | Clipboard + `SendInput` Ctrl+V, then restore the previous clipboard | Works in every app. Typing character by character is slow and breaks with IMEs |
| UI | Tk click-through overlay + pystray tray icon | Tiny, ships with Python, nothing runs while idle |
| Packaging | PyInstaller one-folder build + Inno Setup per-user installer | No admin rights. User data in `%LOCALAPPDATA%\Softspoken` survives upgrades |

## Threads and data flow

```mermaid
flowchart LR
  hook[Keyboard hook thread<br/>WH_KEYBOARD_LL] -->|start / stop / cancel| engine
  engine[DictationEngine] --> rec[Recorder<br/>sounddevice 16 kHz]
  rec -->|frames| chunk[Chunker<br/>Silero VAD]
  chunk -->|chunks| asr[ASR worker<br/>Parakeet INT8]
  asr --> join[join + clean up] --> paste[Paste<br/>clipboard + SendInput + restore]
  engine -->|state / level / notice| ui[Tk main thread<br/>overlay]
  engine --> tray[pystray thread]
```

Threads: Tk main loop · keyboard hook with its own message loop · pystray · PortAudio callback · one ASR
worker · model loader (at startup). Background threads never touch Tk. They put a callable on a queue and wake
the Tk thread with a virtual event, so nothing polls while idle.

## Modules (`src/softspoken/`)

| Module | Responsibility |
|---|---|
| `app.py` | Entry point: single instance, logging, wires engine ↔ hotkeys ↔ overlay ↔ tray ↔ sounds |
| `engine.py` | State machine `LOADING → IDLE → RECORDING → TRANSCRIBING`. Owns the recorder, chunker and ASR worker. Emits notices (`no_speech`, `mic_error`, `paste_blocked`, …) |
| `hotkey.py` | Low-level keyboard hook and a pure, unit-tested `Gesture` state machine (hold, tap = hands-free, Esc, chord conflict). Stops the Start menu from opening after Ctrl+Win |
| `audio.py` | Recorder that opens the microphone only while recording; RMS level meter. `SOFTSPOKEN_FAKE_MIC=<wav>` feeds a file instead (for end-to-end tests) |
| `chunker.py` | Once ≥ 15 s is pending, cuts at the latest ≥ 0.4 s pause (hard cut at 28 s). Chunks are lossless slices of the recording |
| `asr.py` | sherpa-onnx recognizer, warm-up decode, thread-safe `transcribe()`. `ort_cpu.cfg` turns off ONNX Runtime spinning and the memory arena (less CPU and RAM) |
| `paste.py` | Clipboard snapshot/restore of all HGLOBAL formats, clipboard-history exclusion formats, `SendInput`, detection of elevated target windows (UIPI) |
| `overlay.py` | The pill: non-activating, click-through, DPI-aware; animates at ~30 fps only while visible |
| `tray.py` | Tray icon (drawn at runtime) and menu |
| `models.py` | Model registry + resumable-by-file downloader (`python -m softspoken.models <id>`) |
| `config.py` | `config.json` dataclass: unknown keys ignored, bad values fall back to defaults, atomic save |
| `paths.py` | Data location: the project folder when run from source, `%LOCALAPPDATA%\Softspoken` when packaged |
| `autostart.py` | `HKCU\...\Run` entry, kept in sync with the `autostart` setting |
| `sounds.py`, `winutil.py` | Generated start/stop ticks; DPI awareness, single-instance mutex, monitor work area |

## Resource budget

| Metric | Target |
|---|---|
| Idle CPU | ~0% (no timers or polling, microphone closed) |
| RAM with model loaded | ≤ 1 GB (≤ 120 MB after `idle_unload_min` unloads it) |
| Model load from a warm disk | ≤ 5 s |
| Release → paste, 5 s utterance | ≤ 0.6 s |
| Release → paste, 60 s dictation | ≤ 1.5 s (thanks to live chunking) |
