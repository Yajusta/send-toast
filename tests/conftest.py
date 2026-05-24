"""Shared pytest fixtures for sendtoast tests."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import pytest

import sendtoast
from sendtoast import cli, config, toast


FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def assets_dir() -> Path:
    """Path to the bundled assets directory."""
    return Path(sendtoast.__file__).parent / "assets"


@pytest.fixture
def bundled_default_yaml() -> Path:
    """Path to the bundled config.default.yaml."""
    return Path(sendtoast.__file__).parent / "config.default.yaml"


@pytest.fixture
def fixtures_dir() -> Path:
    """Directory containing YAML fixtures used across tests."""
    return FIXTURES_DIR


@pytest.fixture
def tmp_config_file(tmp_path: Path) -> Callable[[str], Path]:
    """Factory: write YAML content to a temp file and return its path."""

    counter = {"n": 0}

    def _make(content: str, name: str | None = None) -> Path:
        counter["n"] += 1
        target = tmp_path / (name or f"config_{counter['n']}.yaml")
        target.write_text(content, encoding="utf-8")
        return target

    return _make


@pytest.fixture
def isolated_appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect APPDATA to a tmp directory so no test touches the real one."""
    appdata = tmp_path / "AppData"
    appdata.mkdir()
    monkeypatch.setenv("APPDATA", str(appdata))
    return appdata


@pytest.fixture
def isolated_logging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect cli.user_config_dir to a tmp directory for log file isolation."""
    log_dir = tmp_path / "logs"
    monkeypatch.setattr(cli, "user_config_dir", lambda: log_dir)
    return log_dir


@pytest.fixture
def no_winreg(monkeypatch: pytest.MonkeyPatch) -> None:
    """Disable winreg in toast module so _register_aumid is a no-op."""
    monkeypatch.setattr(toast, "winreg", None)


@pytest.fixture
def disable_toast_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force _TOASTS_AVAILABLE to False to test the unavailable-backend branch."""
    monkeypatch.setattr(toast, "_TOASTS_AVAILABLE", False)
