"""Smoke tests for sendtoast.sounds."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from sendtoast import sounds


class TestPlay:
    def test_none_returns_false(self):
        assert sounds.play(None) is False

    def test_missing_file_returns_false(self, tmp_path: Path):
        assert sounds.play(tmp_path / "ghost.wav") is False

    def test_wav_routes_to_winsound(
        self, monkeypatch: pytest.MonkeyPatch, assets_dir: Path
    ):
        called = MagicMock(return_value=None)
        monkeypatch.setattr(sounds, "_WINSOUND_AVAILABLE", True)
        fake_winsound = MagicMock()
        fake_winsound.PlaySound = called
        fake_winsound.SND_FILENAME = 2
        fake_winsound.SND_NODEFAULT = 4
        monkeypatch.setattr(sounds, "winsound", fake_winsound, raising=False)

        wav = assets_dir / "info.wav"
        assert sounds.play(wav) is True
        assert called.call_count >= 1
        args, _ = called.call_args_list[0]
        assert args[0] == str(wav)

    def test_mp3_routes_to_playsound(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        mp3 = tmp_path / "x.mp3"
        mp3.write_bytes(b"")
        monkeypatch.setattr(sounds, "_PLAYSOUND_AVAILABLE", True)
        snd = MagicMock()
        snd.is_alive.return_value = False
        ps = MagicMock(return_value=snd)
        monkeypatch.setattr(sounds, "_playsound", ps, raising=False)
        assert sounds.play(mp3) is True
        ps.assert_called_once_with(str(mp3), block=False)

    def test_winsound_unavailable_falls_back_to_playsound(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        wav = tmp_path / "x.wav"
        wav.write_bytes(b"")
        monkeypatch.setattr(sounds, "_WINSOUND_AVAILABLE", False)
        monkeypatch.setattr(sounds, "_PLAYSOUND_AVAILABLE", True)
        snd = MagicMock()
        snd.is_alive.return_value = False
        ps = MagicMock(return_value=snd)
        monkeypatch.setattr(sounds, "_playsound", ps, raising=False)
        assert sounds.play(wav) is True

    def test_unknown_extension_attempts_playsound(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        weird = tmp_path / "x.ogg"
        weird.write_bytes(b"")
        monkeypatch.setattr(sounds, "_PLAYSOUND_AVAILABLE", True)
        snd = MagicMock()
        snd.is_alive.return_value = False
        ps = MagicMock(return_value=snd)
        monkeypatch.setattr(sounds, "_playsound", ps, raising=False)
        assert sounds.play(weird) is True

    def test_playsound_unavailable_returns_false(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        mp3 = tmp_path / "x.mp3"
        mp3.write_bytes(b"")
        monkeypatch.setattr(sounds, "_PLAYSOUND_AVAILABLE", False)
        assert sounds.play(mp3) is False


class TestBackendsInfo:
    def test_returns_dict_with_expected_keys(self):
        info = sounds.backends_info()
        assert set(info.keys()) == {"winsound", "playsound", "playsound_error"}
        assert isinstance(info["winsound"], bool)
        assert isinstance(info["playsound"], bool)

    def test_is_available_returns_bool(self):
        assert isinstance(sounds.is_available(), bool)
