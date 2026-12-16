import json

import pytest

from softspoken import config, paths


@pytest.fixture
def cfg_path(tmp_path, monkeypatch):
    p = tmp_path / "config.json"
    monkeypatch.setattr(paths, "CONFIG_PATH", p)
    return p


def test_defaults_written_when_missing(cfg_path):
    cfg = config.load_config()
    assert cfg == config.Config()
    assert cfg.model == "parakeet-tdt-0.6b-v2-int8"
    assert cfg.autostart is True
    assert json.loads(cfg_path.read_text()) == config.Config().__dict__


def test_round_trip(cfg_path):
    cfg = config.Config(hotkey="f9", input_device="Mic", num_threads=3, sounds=False, idle_unload_min=5)
    config.save_config(cfg)
    assert config.load_config() == cfg
    assert not cfg_path.with_name("config.json.tmp").exists()


def test_corrupt_file_gives_defaults(cfg_path):
    cfg_path.write_text("{not json", encoding="utf-8")
    assert config.load_config() == config.Config()


def test_bad_values_and_unknown_keys(cfg_path):
    cfg_path.write_text(
        json.dumps({"hotkey": "f9", "sounds": "yes", "hold_threshold_ms": -5,
                    "max_recording_s": True, "bogus": 1, "input_device": 3}),
        encoding="utf-8",
    )
    cfg = config.load_config()
    assert cfg.hotkey == "f9"
    assert cfg.sounds is True
    assert cfg.hold_threshold_ms == 350
    assert cfg.max_recording_s == 600
    assert cfg.input_device is None
