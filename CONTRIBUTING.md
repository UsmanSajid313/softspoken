# Contributing

Thanks for helping! Bug reports with steps and a log excerpt (`logs\softspoken.log`) are as valuable as code.

## Development setup

```powershell
git clone https://github.com/UsmanSajid313/softspoken.git
cd softspoken
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Dev -NoShortcut -NoStart
```

Everything (uv, Python 3.12, `.venv`, the model) goes inside the project folder. Use `scripts\uv.cmd` instead of a
global `uv` so the project-local toolchain is used:

```powershell
scripts\uv.cmd run python -m softspoken        # run with a console (logs on stderr)
$env:SOFTSPOKEN_DEBUG = "1"                     # per-dictation timing lines
scripts\uv.cmd run pytest -q                    # tests (ASR/VAD tests are skipped until the model is downloaded)
```

`SOFTSPOKEN_FAKE_MIC=C:\path\to\speech.wav` replaces the microphone with a WAV file, which is handy for reproducing bugs.

## Building the Windows app

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

This writes to `dist\`: the `Softspoken\` folder, `Softspoken-<version>-portable.zip`, `Softspoken-<version>-Setup.exe`
(Inno Setup; installed per-user into `.tools\innosetup` if missing) and `SHA256SUMS.txt`.

## Releasing

1. Bump `version` in `pyproject.toml` and `src/softspoken/__init__.py`.
2. Commit, then tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
3. The **Release** workflow runs the tests, builds the installer and portable zip, and publishes a GitHub release.

## Guidelines

- Keep idle cost at zero: no polling loops or timers while nothing is happening.
- Win32 calls go through `ctypes` with explicit `argtypes`/`restype` (64-bit correctness).
- Add a test for behavior you change; the gesture logic and config parsing are pure and easy to test.
