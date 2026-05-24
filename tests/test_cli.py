"""Tests for sendtoast.cli — full CLI coverage with mocked side effects."""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import sendtoast
from sendtoast import cli
from sendtoast.config import NotifConfig, TypeConfig


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------
def _make_config(
    types: dict[str, TypeConfig] | None = None,
    sound_to_toast_delay: float = 0.0,
    disable_default_sound: bool = False,
) -> NotifConfig:
    return NotifConfig(
        app_name="Test-App",
        sound_to_toast_delay=sound_to_toast_delay,
        disable_default_sound=disable_default_sound,
        types=types
        or {
            "info": TypeConfig("info", None, None, None, "standard", "Info"),
        },
        config_path=Path("/fake/config.yaml"),
    )


@pytest.fixture
def mocks(monkeypatch: pytest.MonkeyPatch, isolated_logging: Path):
    """Patch the side-effect functions used by cli.main."""
    m = MagicMock()
    m.show_toast = MagicMock(return_value=True)
    m.play_sound = MagicMock(return_value=False)
    monkeypatch.setattr(cli, "show_toast", m.show_toast)
    monkeypatch.setattr(cli, "play_sound", m.play_sound)
    return m


@pytest.fixture
def inject_config(monkeypatch: pytest.MonkeyPatch):
    """Factory: install a fake NotifConfig as cli.load_config's return value."""

    def _install(cfg: NotifConfig) -> None:
        monkeypatch.setattr(cli, "load_config", lambda _path=None: cfg)

    return _install


# -----------------------------------------------------------------------------
# Argument parser / version / help
# -----------------------------------------------------------------------------
class TestParser:
    def test_version_exits_zero(self, capsys: pytest.CaptureFixture[str]):
        with pytest.raises(SystemExit) as exc:
            cli.main(["--version"])
        assert exc.value.code == 0
        captured = capsys.readouterr()
        assert sendtoast.__version__ in captured.out

    def test_help_exits_zero(self):
        with pytest.raises(SystemExit) as exc:
            cli.main(["--help"])
        assert exc.value.code == 0

    def test_invalid_urgency_choice_rejected_by_argparse(self):
        with pytest.raises(SystemExit):
            cli.main(["--urgency", "loud"])


# -----------------------------------------------------------------------------
# Config errors
# -----------------------------------------------------------------------------
class TestConfigErrors:
    def test_missing_config_file_exits_1(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], isolated_logging: Path
    ):
        missing = tmp_path / "nope.yaml"
        rc = cli.main(["--config", str(missing)])
        assert rc == 1
        err = capsys.readouterr().err
        assert "[send-toast]" in err
        assert "nope.yaml" in err

    def test_invalid_config_exits_1(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        isolated_logging: Path,
    ):
        def _raise(_=None):
            raise ValueError("broken yaml")

        monkeypatch.setattr(cli, "load_config", _raise)
        rc = cli.main([])
        assert rc == 1
        err = capsys.readouterr().err
        assert "Failed to load config" in err


# -----------------------------------------------------------------------------
# --list
# -----------------------------------------------------------------------------
class TestListing:
    def test_list_prints_types(
        self,
        capsys: pytest.CaptureFixture[str],
        inject_config,
        isolated_logging: Path,
    ):
        types = {
            "info": TypeConfig("info", None, None, None, "standard", "Info Display"),
            "error": TypeConfig(
                "error", None, None, None, "important", "Error Display"
            ),
        }
        inject_config(_make_config(types=types))
        rc = cli.main(["--list"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "info" in out
        assert "Info Display" in out
        assert "error" in out
        assert "Error Display" in out


# -----------------------------------------------------------------------------
# Happy path / overrides
# -----------------------------------------------------------------------------
class TestHappyPath:
    def test_basic_flow(self, mocks, inject_config):
        inject_config(_make_config())
        rc = cli.main(["--message", "hello", "--type", "info"])
        assert rc == 0
        mocks.show_toast.assert_called_once()
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["message"] == "hello"
        assert kwargs["notif_type"].key == "info"
        assert kwargs["app_name"] == "Test-App"

    def test_show_toast_failure_exits_2(
        self, mocks, inject_config, capsys: pytest.CaptureFixture[str]
    ):
        mocks.show_toast.return_value = False
        inject_config(_make_config())
        rc = cli.main(["--message", "x"])
        assert rc == 2
        err = capsys.readouterr().err
        assert "Failed to display toast" in err

    def test_unknown_type_falls_back_to_info(self, mocks, inject_config):
        inject_config(_make_config())
        rc = cli.main(["--type", "ghost"])
        assert rc == 0
        kwargs = mocks.show_toast.call_args.kwargs
        # get_type returns the info type when key not found
        assert kwargs["notif_type"].key == "info"

    def test_no_type_defaults_to_info(self, mocks, inject_config):
        inject_config(_make_config())
        rc = cli.main([])
        assert rc == 0
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["notif_type"].key == "info"


# -----------------------------------------------------------------------------
# Sound flow
# -----------------------------------------------------------------------------
class TestSoundFlow:
    def test_no_sound_flag_skips_play(self, mocks, inject_config):
        inject_config(_make_config())
        cli.main(["--no-sound"])
        mocks.play_sound.assert_not_called()

    def test_no_sound_path_skips_play(self, mocks, inject_config):
        types = {
            "info": TypeConfig("info", None, None, None, "standard", "Info"),
        }
        inject_config(_make_config(types=types))
        cli.main([])
        mocks.play_sound.assert_not_called()

    def test_standard_urgency_calls_play(self, mocks, inject_config, tmp_path: Path):
        sound = tmp_path / "x.wav"
        sound.touch()
        types = {
            "info": TypeConfig("info", None, None, sound, "standard", "Info"),
        }
        inject_config(_make_config(types=types))
        cli.main([])
        mocks.play_sound.assert_called_once_with(sound, max_duration=60.0)

    def test_toast_shown_before_sound(self, mocks, inject_config, tmp_path: Path):
        sound = tmp_path / "x.wav"
        sound.touch()
        types = {
            "info": TypeConfig("info", None, None, sound, "standard", "Info"),
        }
        inject_config(_make_config(types=types))

        order: list[str] = []
        mocks.show_toast.side_effect = lambda **_kw: order.append("toast") or True
        mocks.play_sound.side_effect = lambda _p, **_kw: order.append("sound") or True

        cli.main([])
        assert order == ["toast", "sound"]


# -----------------------------------------------------------------------------
# CLI overrides
# -----------------------------------------------------------------------------
class TestOverrides:
    def test_icon_override(self, mocks, inject_config, tmp_path: Path):
        inject_config(_make_config())
        icon = tmp_path / "a.png"
        cli.main(["--icon", str(icon)])
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["notif_type"].icon == icon.resolve()

    def test_empty_icon_clears(self, mocks, inject_config):
        inject_config(_make_config())
        cli.main(["--icon", ""])
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["notif_type"].icon is None

    def test_image_override(self, mocks, inject_config, tmp_path: Path):
        inject_config(_make_config())
        img = tmp_path / "hero.png"
        cli.main(["--image", str(img)])
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["notif_type"].image == img.resolve()

    def test_sound_override(self, mocks, inject_config, tmp_path: Path):
        inject_config(_make_config())
        snd = tmp_path / "s.wav"
        cli.main(["--sound", str(snd), "--no-sound"])
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["notif_type"].sound == snd.resolve()

    def test_urgency_override_propagates(self, mocks, inject_config):
        inject_config(_make_config())
        cli.main(["--urgency", "important"])
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["notif_type"].urgency == "important"

    def test_display_name_override(self, mocks, inject_config):
        inject_config(_make_config())
        cli.main(["--display-name", "Custom Title"])
        kwargs = mocks.show_toast.call_args.kwargs
        assert kwargs["notif_type"].display_name == "Custom Title"


# -----------------------------------------------------------------------------
# Logging setup
# -----------------------------------------------------------------------------
class TestLogging:
    def test_verbose_adds_stream_handler(
        self, mocks, inject_config, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        inject_config(_make_config())
        cli.main(["--verbose"])
        handlers = logging.getLogger().handlers
        kinds = {type(h).__name__ for h in handlers}
        assert "StreamHandler" in kinds

    def test_log_dir_created(self, mocks, inject_config, isolated_logging: Path):
        inject_config(_make_config())
        cli.main([])
        assert isolated_logging.exists()
