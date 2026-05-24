"""Tests for sendtoast.config — full coverage of pure logic."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from sendtoast.config import (
    NotifConfig,
    TypeConfig,
    _as_str,
    _parse_config,
    resolve_asset,
    load_config,
    user_config_dir,
    user_config_path,
)


# -----------------------------------------------------------------------------
# _as_str
# -----------------------------------------------------------------------------
class TestAsStr:
    def test_none_returns_none(self):
        assert _as_str(None, "x") is None

    def test_str_returns_str(self):
        assert _as_str("foo", "x") == "foo"

    def test_int_coerces(self):
        assert _as_str(42, "x") == "42"

    def test_float_coerces(self):
        assert _as_str(3.14, "x") == "3.14"

    def test_bool_rejected(self):
        with pytest.raises(ValueError, match="bool"):
            _as_str(True, "x")

    def test_list_raises(self):
        with pytest.raises(ValueError, match="Expected str/scalar for x"):
            _as_str(["a"], "x")

    def test_dict_raises(self):
        with pytest.raises(ValueError, match="Expected str/scalar"):
            _as_str({"a": 1}, "x")


# -----------------------------------------------------------------------------
# resolve_asset
# -----------------------------------------------------------------------------
class TestResolveAsset:
    def test_none_returns_none(self):
        assert resolve_asset(None) is None

    def test_empty_returns_none(self):
        assert resolve_asset("") is None

    def test_absolute_path_returned_resolved(self, tmp_path: Path):
        abs_path = tmp_path / "x.png"
        result = resolve_asset(str(abs_path))
        assert result == abs_path.resolve()

    def test_relative_with_user_dir_existing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        # File present under %APPDATA%/SendToast → returned.
        monkeypatch.setenv("APPDATA", str(tmp_path))
        sendtoast_dir = tmp_path / "SendToast"
        sendtoast_dir.mkdir()
        (sendtoast_dir / "icon.png").write_bytes(b"x")
        result = resolve_asset("icon.png")
        assert result == (sendtoast_dir / "icon.png").resolve()

    def test_relative_missing_in_user_dir_falls_back_to_package(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        # %APPDATA%/SendToast does not contain info.png → fallback to bundled.
        result = resolve_asset("info.png")
        assert result is not None
        assert result.exists()
        assert result.name == "info.png"
        # Falls back to the package assets dir, not %APPDATA%.
        assert tmp_path not in result.parents

    def test_relative_unknown_returns_package_candidate_even_if_missing(self):
        result = resolve_asset("does_not_exist.png")
        assert result is not None
        assert result.name == "does_not_exist.png"
        assert not result.exists()


# -----------------------------------------------------------------------------
# _parse_config
# -----------------------------------------------------------------------------
class TestParseConfig:
    def test_non_dict_root_raises(self):
        with pytest.raises(ValueError, match="must contain a YAML mapping"):
            _parse_config(["not", "a", "dict"], None)  # type: ignore[arg-type]

    def test_empty_dict_uses_defaults(self):
        cfg = _parse_config({}, None)
        assert cfg.app_name == "Send-Toast"
        assert cfg.sound_to_toast_delay == 0.1
        assert cfg.disable_default_sound is False
        assert cfg.types == {}

    def test_custom_app_name(self):
        cfg = _parse_config({"app_name": "Custom"}, None)
        assert cfg.app_name == "Custom"

    def test_negative_delay_clamped_to_zero(self):
        cfg = _parse_config({"sound_to_toast_delay": -1.5}, None)
        assert cfg.sound_to_toast_delay == 0.0

    def test_string_numeric_delay_parsed(self):
        cfg = _parse_config({"sound_to_toast_delay": "0.2"}, None)
        assert cfg.sound_to_toast_delay == 0.2

    def test_invalid_delay_raises(self):
        with pytest.raises(ValueError, match="sound_to_toast_delay"):
            _parse_config({"sound_to_toast_delay": "abc"}, None)

    def test_non_bool_disable_default_sound_raises(self):
        with pytest.raises(ValueError, match="disable_default_sound"):
            _parse_config({"disable_default_sound": "yes"}, None)

    def test_types_non_mapping_raises(self):
        with pytest.raises(ValueError, match="types.*mapping"):
            _parse_config({"types": ["info"]}, None)

    def test_type_entry_non_dict_raises(self):
        with pytest.raises(ValueError, match="Type 'info' must be a mapping"):
            _parse_config({"types": {"info": "not_a_dict"}}, None)

    def test_urgency_lowercased(self):
        cfg = _parse_config(
            {"types": {"x": {"urgency": "IMPORTANT", "display_name": "X"}}},
            None,
        )
        assert cfg.types["x"].urgency == "important"

    def test_invalid_urgency_raises_with_valid_list(self):
        with pytest.raises(ValueError, match="Invalid urgency 'loud'"):
            _parse_config({"types": {"x": {"urgency": "loud"}}}, None)

    def test_display_name_defaults_to_key(self):
        cfg = _parse_config({"types": {"foo": {"urgency": "standard"}}}, None)
        assert cfg.types["foo"].display_name == "foo"

    def test_type_with_all_none_fields_valid(self):
        cfg = _parse_config({"types": {"x": {}}}, None)
        t = cfg.types["x"]
        assert t.key == "x"
        assert t.urgency == "standard"
        assert t.icon is None
        assert t.image is None
        assert t.sound is None

    def test_type_with_null_entry_treated_as_empty(self):
        # YAML `info:` (no children) gives None — code treats it as {}.
        cfg = _parse_config({"types": {"info": None}}, None)
        assert cfg.types["info"].urgency == "standard"

    def test_config_path_preserved(self, tmp_path: Path):
        path = tmp_path / "x.yaml"
        cfg = _parse_config({}, path)
        assert cfg.config_path == path


# -----------------------------------------------------------------------------
# NotifConfig.get_type
# -----------------------------------------------------------------------------
class TestGetType:
    def _build(self, **types: TypeConfig) -> NotifConfig:
        return NotifConfig(types=dict(types))

    def test_existing_key_returned(self):
        info = TypeConfig("info", None, None, None, "standard", "Info")
        cfg = self._build(info=info)
        result = cfg.get_type("info")
        # get_type returns a copy so callers cannot mutate shared state.
        assert result == info
        assert result is not info

    def test_existing_key_mutation_does_not_affect_source(self):
        info = TypeConfig("info", None, None, None, "standard", "Info")
        cfg = self._build(info=info)
        result = cfg.get_type("info")
        result.display_name = "Mutated"
        assert cfg.types["info"].display_name == "Info"

    def test_missing_falls_back_to_info_copy(self):
        info = TypeConfig("info", None, None, None, "standard", "Info")
        cfg = self._build(info=info)
        result = cfg.get_type("nope")
        # Falls back to info content. A copy is returned so mutating the
        # CLI-resolved type does not pollute cfg.types['info'].
        assert result == info
        assert result is not info

    def test_missing_falls_back_to_info_mutation_isolated(self):
        info = TypeConfig("info", None, None, None, "standard", "Info")
        cfg = self._build(info=info)
        result = cfg.get_type("ghost")
        result.icon = None  # representative mutation
        result.display_name = "Mutated"
        assert cfg.types["info"].display_name == "Info"

    def test_missing_no_info_returns_placeholder(self):
        cfg = self._build()
        result = cfg.get_type("ghost")
        assert result.key == "ghost"
        assert result.urgency == "standard"
        assert result.icon is None


# -----------------------------------------------------------------------------
# load_config
# -----------------------------------------------------------------------------
class TestLoadConfig:
    def test_explicit_missing_raises(self, tmp_path: Path):
        missing = tmp_path / "nope.yaml"
        with pytest.raises(FileNotFoundError, match="--config"):
            load_config(str(missing))

    def test_explicit_loads_file(
        self,
        fixtures_dir: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        # Isolate APPDATA so we don't pick up a real user config.
        monkeypatch.setenv("APPDATA", str(tmp_path))
        cfg = load_config(str(fixtures_dir / "minimal.yaml"))
        assert cfg.app_name == "Minimal-App"
        assert "info" in cfg.types

    def test_explicit_wins_over_user_config(
        self,
        fixtures_dir: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        # Place a user config that should be ignored when --config is given.
        monkeypatch.setenv("APPDATA", str(tmp_path))
        user_dir = tmp_path / "SendToast"
        user_dir.mkdir()
        (user_dir / "config.yaml").write_text(
            "app_name: user-loaded\n", encoding="utf-8"
        )
        cfg = load_config(str(fixtures_dir / "minimal.yaml"))
        assert cfg.app_name == "Minimal-App"

    def test_user_config_used_when_present(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        user_dir = tmp_path / "SendToast"
        user_dir.mkdir()
        user_yaml = user_dir / "config.yaml"
        user_yaml.write_text("app_name: from-user\n", encoding="utf-8")
        cfg = load_config(None)
        assert cfg.app_name == "from-user"
        assert cfg.config_path == user_yaml

    def test_falls_back_to_bundled_default(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        bundled_default_yaml: Path,
    ):
        # No user config under APPDATA → uses bundled default.
        monkeypatch.setenv("APPDATA", str(tmp_path))
        cfg = load_config(None)
        assert cfg.config_path == bundled_default_yaml
        assert "info" in cfg.types

    def test_empty_yaml_treated_as_defaults(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        empty = tmp_path / "empty.yaml"
        empty.write_text("", encoding="utf-8")
        cfg = load_config(str(empty))
        assert cfg.app_name == "Send-Toast"
        assert cfg.types == {}

    def test_root_list_yaml_raises(
        self, fixtures_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        with pytest.raises(ValueError, match="must contain a YAML mapping"):
            load_config(str(fixtures_dir / "invalid_root_list.yaml"))

    def test_invalid_urgency_propagates(
        self, fixtures_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        with pytest.raises(ValueError, match="Invalid urgency"):
            load_config(str(fixtures_dir / "invalid_urgency.yaml"))

    def test_full_yaml_parsed(
        self, fixtures_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        cfg = load_config(str(fixtures_dir / "full.yaml"))
        assert cfg.app_name == "Full-App"
        assert cfg.sound_to_toast_delay == 0.2
        assert cfg.disable_default_sound is True
        assert cfg.types["needs_input"].urgency == "important"  # IMPORTANT lowered
        assert cfg.types["info"].urgency == "standard"
        # Relative icon falls back to the bundled assets dir.
        assert cfg.types["task_completed"].icon is not None


# -----------------------------------------------------------------------------
# user_config_dir / user_config_path
# -----------------------------------------------------------------------------
class TestUserConfigDir:
    def test_win32_uses_appdata_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setenv("APPDATA", str(tmp_path))
        result = user_config_dir()
        assert result == tmp_path / "SendToast"

    def test_win32_no_appdata_falls_back_to_home(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.delenv("APPDATA", raising=False)
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
        result = user_config_dir()
        assert result == tmp_path / "AppData" / "Roaming" / "SendToast"

    def test_user_config_path_is_yaml_in_user_dir(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setenv("APPDATA", str(tmp_path))
        assert user_config_path() == tmp_path / "SendToast" / "config.yaml"
