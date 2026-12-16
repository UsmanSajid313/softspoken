"""User configuration (config.json next to the project root)."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields

from . import paths

log = logging.getLogger(__name__)


@dataclass
class Config:
    hotkey: str = "ctrl+win"
    model: str = "parakeet-tdt-0.6b-v2-int8"
    input_device: str | None = None
    sounds: bool = True
    trailing_space: bool = True
    restore_clipboard: bool = True
    hold_threshold_ms: int = 350
    max_recording_s: int = 600
    num_threads: int = 0
    idle_unload_min: int = 0
    autostart: bool = True


# Minimum accepted value for integer fields.
_INT_MIN = {
    "hold_threshold_ms": 0,
    "max_recording_s": 1,
    "num_threads": 0,
    "idle_unload_min": 0,
}


def _valid(name: str, value: object, default: object) -> bool:
    if name == "input_device":
        return value is None or isinstance(value, str)
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool) and value >= _INT_MIN[name]
    if isinstance(default, str):
        return isinstance(value, str) and bool(value.strip())
    return False


def load_config() -> Config:
    """Read config.json; write defaults if missing; fall back to defaults if unreadable."""
    path = paths.CONFIG_PATH
    if not path.exists():
        cfg = Config()
        try:
            save_config(cfg)
        except OSError:
            log.exception("could not write default config")
        return cfg
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("config root is not an object")
    except (OSError, ValueError):
        log.exception("config unreadable, using defaults")
        return Config()
    defaults = Config()
    values: dict[str, object] = {}
    for f in fields(Config):
        if f.name not in raw:
            continue
        default = getattr(defaults, f.name)
        if _valid(f.name, raw[f.name], default):
            values[f.name] = raw[f.name]
        else:
            log.warning("bad config value for %r: %r (using default)", f.name, raw[f.name])
    return Config(**values)


def save_config(cfg: Config) -> None:
    path = paths.CONFIG_PATH
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(asdict(cfg), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
