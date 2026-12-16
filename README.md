<p align="center">
  <img src="assets/softspoken.png" width="96" alt="Softspoken icon">
</p>

<h1 align="center">Softspoken</h1>

<p align="center">
  <b>Offline push-to-talk dictation for Windows.</b><br>
  Hold a key, speak, let go: your words are typed wherever the cursor is.<br>
  Speech recognition runs entirely on your PC. No account, no cloud, no subscription.
</p>

<p align="center">
  <a href="https://github.com/UsmanSajid313/softspoken/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/UsmanSajid313/softspoken?label=download"></a>
  <a href="https://github.com/UsmanSajid313/softspoken/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/UsmanSajid313/softspoken/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Windows 10/11" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

<p align="center">
  <img src="docs/demo.gif" width="560" alt="The Softspoken pill while recording, transcribing and showing a message">
</p>

## Why

Cloud dictation tools send every word you say to a server and usually cost a monthly fee. Softspoken uses
[NVIDIA Parakeet TDT 0.6B](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2), one of the most accurate
open speech models, through [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), on an ordinary laptop
CPU. No GPU needed. The model is downloaded once, after that Softspoken works fully offline.

- **Works in any app**: browser, Word, Slack, VS Code, terminals. It pastes at the cursor, then puts your previous clipboard back.
- **Fast**: on a 4-core laptop CPU (Intel i7-1185G7) a ~35-second dictation is pasted about 1 second after you let go. Long dictations are transcribed in chunks while you are still speaking.
- **Punctuation and capitalization** come from the model; no "comma" or "period" commands needed.
- **Quiet**: it uses about 0% CPU when idle, the microphone is only open while you hold the key, and dictated text is kept out of Windows clipboard history.
- **25 European languages** with the optional multilingual model.

## Install

**Requirements:** Windows 10 or 11 (64-bit), a microphone, ~1.5 GB of free disk space and ~1 GB of free RAM.
An internet connection is needed only once, to download the speech model (~640 MB).

### Option 1: Installer (recommended)

1. Download `Softspoken-<version>-Setup.exe` from the [latest release](https://github.com/UsmanSajid313/softspoken/releases/latest).
2. Run it. It installs just for your user (no admin prompt) into `%LOCALAPPDATA%\Programs\Softspoken`.
3. Softspoken starts and a microphone icon appears in the system tray (it may be under the `^` arrow).
   On first start it downloads the speech model. The pill at the bottom of the screen shows progress, and the icon turns white when it is ready.

> **"Windows protected your PC"?** The installer isn't code-signed (signing certificates cost money), so
> Microsoft SmartScreen may warn about it. Click **More info → Run anyway**. You can check the file against
> `SHA256SUMS.txt` in the release, or build it yourself from source (below).

### Option 2: Portable zip

Download `Softspoken-<version>-portable.zip`, extract it anywhere, and run `Softspoken.exe`. Settings and the model
are kept in `%LOCALAPPDATA%\Softspoken`, so the extracted folder can be replaced to update.

### Option 3: From source

You need only `git` (or download the source zip). Setup fetches its own Python into the project folder and changes nothing system-wide:

```powershell
git clone https://github.com/UsmanSajid313/softspoken.git
cd softspoken
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

This installs Python 3.12 and the dependencies into `.tools\` and `.venv\`, downloads the model, adds a
Start Menu shortcut, and starts the app. When running from source, all data (model, logs, `config.json`) stays inside the project folder.

## Using it

Put the cursor in any text field, then:

| Gesture | What happens |
|---|---|
| **Hold Ctrl+Win**, speak, release | Records while held, then transcribes and pastes. |
| **Tap** Ctrl+Win (shorter than 0.35 s) | Hands-free: keeps recording (a lock shows on the pill). Tap again to finish. |
| **Esc** while recording or transcribing | Cancel. Nothing is pasted. |
| Another key while the hotkey is held | Cancels silently, so shortcuts like Ctrl+Win+→ still work. |

The pill at the bottom of the screen shows your voice level and a timer while recording and dots while transcribing.
It never steals focus. Recordings stop automatically after 10 minutes.

**Tray menu** (right-click the microphone icon): status · **Hotkey** (Ctrl+Win, Ctrl+Shift+Space, Right Ctrl, F9) ·
**Microphone** · **Sounds** · **Start with Windows** · **Open data folder** · **Quit**. Tray icon colors: gray = loading, white = ready, red = recording.

## Settings

`config.json` lives in the data folder (tray → **Open data folder**): `%LOCALAPPDATA%\Softspoken` for the
installer/portable app, or the project folder when running from source. Tray changes are saved automatically. Edit the file
by hand only while Softspoken is closed.

| Key | Default | Meaning |
|---|---|---|
| `hotkey` | `"ctrl+win"` | `+`-joined keys: `ctrl shift alt win lctrl rctrl lshift rshift lalt ralt space f1`…`f24 a`…`z 0`…`9` |
| `model` | `"parakeet-tdt-0.6b-v2-int8"` | Speech model (see below); downloaded on next start if missing |
| `input_device` | `null` | Microphone name; `null` = Windows default |
| `sounds` | `true` | Soft start/stop/cancel ticks |
| `trailing_space` | `true` | Add a space after pasted text |
| `restore_clipboard` | `true` | Put your previous clipboard back after pasting |
| `hold_threshold_ms` | `350` | Presses shorter than this start hands-free mode |
| `max_recording_s` | `600` | Auto-finish after this many seconds |
| `num_threads` | `0` | CPU threads for recognition; `0` = number of physical cores (max 8) |
| `idle_unload_min` | `0` | Free the model's ~0.8 GB of RAM after N idle minutes (`0` = never); it reloads on next use |
| `autostart` | `true` | Start with Windows |

### Models

| `model` | Languages | Notes |
|---|---|---|
| `parakeet-tdt-0.6b-v2-int8` (default) | English | Best English accuracy |
| `parakeet-tdt-0.6b-v3-int8` | 25 European languages, detected automatically | Slightly less accurate for English |

Both are ~640 MB, use ~0.7–0.9 GB of RAM once loaded, and run on the CPU.

## Privacy

- Audio is processed in memory on your PC and never saved or sent anywhere.
- The only network requests are the one-time model downloads from `huggingface.co` and `github.com`. There is no telemetry, no update checks and no account.
- Dictated text is marked so it is kept out of Windows clipboard history (Win+V) and cloud clipboard sync.

## Troubleshooting

| Problem | Fix |
|---|---|
| Text isn't pasted into an app running as administrator | Windows blocks this. The text is left on the clipboard (the pill says so); press Ctrl+V. |
| "Microphone unavailable" | Settings → Privacy & security → Microphone → allow **desktop apps**; check the device under tray → Microphone. |
| Nothing happens on the hotkey | Wait until the tray icon is white (model loaded), and make sure no other tool uses the same hotkey. |
| Model download failed | Check the connection and restart Softspoken; finished files are kept and only missing ones are downloaded again. |
| Anything else | Logs are in the data folder under `logs\softspoken.log`. Start with the environment variable `SOFTSPOKEN_DEBUG=1` for timing details, then [open an issue](https://github.com/UsmanSajid313/softspoken/issues). |

## Uninstall

- **Installer:** Settings → Apps → Softspoken → Uninstall. It asks whether to also delete the downloaded model and settings.
- **Portable / source:** turn off tray → Start with Windows, quit, then delete the folder and `%LOCALAPPDATA%\Softspoken` (portable) or the project folder (source).

## How it works

A low-level keyboard hook watches the hotkey. While you hold it, 16 kHz audio is recorded and Silero VAD
finds pauses so long dictations can be decoded in chunks while you speak. Parakeet (INT8 ONNX, via sherpa-onnx) turns
each chunk into text, and the result is pasted with a simulated Ctrl+V. The pill is a click-through Tk window, and the tray uses pystray.
It's about 3,000 lines of Python using the Win32 API through `ctypes`, with no Electron and no PyTorch.
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for details.

## Contributing

Issues and pull requests are welcome. To set up a development checkout, run tests and build the installer, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits and license

Softspoken is [MIT-licensed](LICENSE). It stands on the shoulders of
[NVIDIA Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) (CC-BY-4.0),
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0),
[Silero VAD](https://github.com/snakers4/silero-vad) (MIT) and others listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The push-to-talk interaction is inspired by commercial dictation apps such as Wispr Flow.
