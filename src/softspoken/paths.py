"""Where Softspoken keeps its files.

- Source checkout: everything (models, logs, config) stays inside the project folder.
- Packaged app (PyInstaller): program files next to the .exe, user data in %LOCALAPPDATA%\\Softspoken,
  so the app works from a read-only install folder and upgrades never touch models or settings.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))

if FROZEN:
    APP_DIR = Path(sys.executable).resolve().parent
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Softspoken"
else:
    APP_DIR = Path(__file__).resolve().parents[2]
    DATA_DIR = APP_DIR

MODELS_DIR = DATA_DIR / "models"
LOGS_DIR = DATA_DIR / "logs"
ASSETS_DIR = DATA_DIR / "assets"
CONFIG_PATH = DATA_DIR / "config.json"
