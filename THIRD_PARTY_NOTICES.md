# Third-party notices

Softspoken's own code is MIT-licensed (see `LICENSE`). It builds on the following projects.

## Speech models (downloaded on first run, not shipped in this repository or the installer)

| Component | Author | License | Source |
|---|---|---|---|
| Parakeet TDT 0.6B v2 / v3 (INT8 ONNX export) | NVIDIA; ONNX conversion by the k2-fsa / sherpa-onnx project | CC-BY-4.0 | [nvidia/parakeet-tdt-0.6b-v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2), [nvidia/parakeet-tdt-0.6b-v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), [csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8) |
| Silero VAD | Silero Team | MIT | [snakers4/silero-vad](https://github.com/snakers4/silero-vad) |

## Libraries (bundled in the Windows build)

| Library | License | Source |
|---|---|---|
| sherpa-onnx | Apache-2.0 | <https://github.com/k2-fsa/sherpa-onnx> |
| ONNX Runtime | MIT | <https://github.com/microsoft/onnxruntime> |
| NumPy | BSD-3-Clause | <https://numpy.org> |
| python-sounddevice | MIT | <https://github.com/spatialaudio/python-sounddevice> |
| PortAudio | MIT-style (PortAudio license) | <https://www.portaudio.com> |
| pystray | LGPL-3.0 | <https://github.com/moses-palmer/pystray> |
| Pillow | MIT-CMU (HPND) | <https://python-pillow.org> |
| six (pystray dependency) | MIT | <https://github.com/benjaminp/six> |
| CPython, including Tcl/Tk | PSF License; Tcl/Tk BSD-style | <https://www.python.org> |
| PyInstaller bootloader | GPL-2.0 with a bootloader exception that allows distributing bundled apps under any license | <https://pyinstaller.org> |

pystray is LGPL-3.0. In the Windows build it is included as unmodified Python modules that can be replaced. Its
full source is available at the link above, and you can always run Softspoken from source instead.
