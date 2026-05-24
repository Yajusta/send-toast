"""Configuration loading and resolution for SendToast.

Config file selected in this order (first match wins, no merging):
    1. Explicit path via --config (CLI)
    2. %APPDATA%\\SendToast\\config.yaml (user config)
    3. config.default.yaml bundled with the package

CLI flags (--icon, --sound, --urgency, ...) override individual fields of the
chosen file.

Relative paths for images/sounds are resolved in this order:
    1. Absolute: used as-is
    2. Relative to %APPDATA%\\SendToast\\ (user assets), if the file exists
    3. Relative to the package 'assets' directory (bundled fallback)
"""

from __future__ import annotations

import contextlib
import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

import yaml

VALID_URGENCIES = {"standard", "important"}


@dataclass
class TypeConfig:
    """Configuration for a notification type."""

    key: str
    icon: Optional[Path]
    image: Optional[Path]
    sound: Optional[Path]
    urgency: str
    display_name: str


@dataclass
class NotifConfig:
    """Full SendToast configuration."""

    app_name: str = "Send-Toast"
    sound_to_toast_delay: float = 0.1
    disable_default_sound: bool = False
    max_sound_duration: float = 60.0
    types: dict[str, TypeConfig] = field(default_factory=dict)
    config_path: Optional[Path] = None  # path of the loaded YAML file

    def get_type(self, key: str) -> TypeConfig:
        """Return a *copy* of the type config, falling back to 'info' if not found.

        Returning a copy lets callers safely apply overrides without mutating
        the shared config state stored on ``self.types``.
        """
        if key in self.types:
            return replace(self.types[key])
        if "info" in self.types:
            return replace(self.types["info"])
        return TypeConfig(
            key=key,
            icon=None,
            image=None,
            sound=None,
            urgency="standard",
            display_name=key,
        )


# -----------------------------------------------------------------------------
# Path resolution
# -----------------------------------------------------------------------------
def _package_assets_dir() -> Path:
    """The 'assets' directory bundled with the sendtoast package."""
    return Path(__file__).resolve().parent / "assets"


def _bundled_default_config_path() -> Path:
    """Path to config.default.yaml bundled with the package."""
    return Path(__file__).resolve().parent / "config.default.yaml"


def user_config_dir() -> Path:
    """User config / runtime directory — %APPDATA%\\SendToast on Windows."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        # Fallback for Linux/Mac during development
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return (Path(base).expanduser() / "SendToast").resolve()


def user_config_path() -> Path:
    """Path to the user's config.yaml inside the user config dir."""
    return user_config_dir() / "config.yaml"


def resolve_asset(raw: Optional[str]) -> Optional[Path]:
    """Resolve a relative asset path to an absolute Path.

    Search order:
      1. None / empty -> None
      2. Absolute path -> used as-is
      3. Relative to %APPDATA%\\SendToast\\ (if it exists there)
      4. Relative to the package assets directory
    Falls back to the package candidate (even if it does not exist) so
    downstream errors are explicit.
    """
    if not raw:
        return None

    p = Path(raw)
    if p.is_absolute():
        return p.resolve()

    with contextlib.suppress(OSError):
        user_candidate = (user_config_dir() / raw).resolve()
        if user_candidate.exists():
            return user_candidate
    return (_package_assets_dir() / raw).resolve()


# -----------------------------------------------------------------------------
# YAML parsing
# -----------------------------------------------------------------------------
def _as_str(value, ctx: str) -> Optional[str]:
    """Coerce a YAML scalar to str (or None). Rejects incompatible types.

    Booleans are rejected: YAML ``true``/``false`` accidentally landing in a
    string field (e.g. an asset path) would otherwise be coerced to the
    literal ``"True"``/``"False"`` and silently resolved to a non-existent
    asset. Numbers are still accepted (a numeric ``display_name`` is harmless).
    """
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        raise ValueError(f"Expected str/number for {ctx}, got bool: {value!r}")
    if isinstance(value, (int, float)):
        return str(value)
    raise ValueError(
        f"Expected str/scalar for {ctx}, got {type(value).__name__}: {value!r}"
    )


def _parse_config(data: dict, config_path: Optional[Path]) -> NotifConfig:
    if not isinstance(data, dict):
        raise ValueError("Config file must contain a YAML mapping at the root.")

    app_name = _as_str(data.get("app_name"), "app_name") or "Send-Toast"

    raw_delay = data.get("sound_to_toast_delay", 0.1)
    try:
        sound_to_toast_delay = max(0.0, float(raw_delay))
    except (TypeError, ValueError) as e:
        raise ValueError(
            f"'sound_to_toast_delay' must be a number, got: {raw_delay!r}"
        ) from e

    raw_dis = data.get("disable_default_sound", False)
    if not isinstance(raw_dis, bool):
        raise ValueError(f"'disable_default_sound' must be a boolean, got: {raw_dis!r}")
    disable_default_sound: bool = raw_dis

    raw_max = data.get("max_sound_duration", 60.0)
    try:
        max_sound_duration = max(0.0, float(raw_max))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"'max_sound_duration' must be a number, got: {raw_max!r}"
        ) from exc

    # Types
    raw_types = data.get("types") or {}
    if not isinstance(raw_types, dict):
        raise ValueError("Key 'types' must be a mapping.")
    types: dict[str, TypeConfig] = {}
    for key, raw in raw_types.items():
        if not isinstance(key, str):
            raise ValueError(
                f"Type key must be a string, got {type(key).__name__}: {key!r}. "
                'Quote numeric/boolean keys in YAML (e.g. "1": ...).'
            )
        raw = raw or {}
        if not isinstance(raw, dict):
            raise ValueError(
                f"Type '{key}' must be a mapping (got {type(raw).__name__})."
            )
        tkey = key
        urgency = (
            _as_str(raw.get("urgency"), f"types.{tkey}.urgency") or "standard"
        ).lower()
        if urgency not in VALID_URGENCIES:
            raise ValueError(
                f"Invalid urgency '{urgency}' for type '{tkey}'. "
                f"Allowed values: {sorted(VALID_URGENCIES)}"
            )
        types[tkey] = TypeConfig(
            key=tkey,
            icon=resolve_asset(_as_str(raw.get("icon"), f"types.{tkey}.icon")),
            image=resolve_asset(_as_str(raw.get("image"), f"types.{tkey}.image")),
            sound=resolve_asset(_as_str(raw.get("sound"), f"types.{tkey}.sound")),
            urgency=urgency,
            display_name=_as_str(raw.get("display_name"), f"types.{tkey}.display_name")
            or tkey,
        )

    return NotifConfig(
        app_name=app_name,
        sound_to_toast_delay=sound_to_toast_delay,
        disable_default_sound=disable_default_sound,
        max_sound_duration=max_sound_duration,
        types=types,
        config_path=config_path,
    )


def load_config(explicit_path: Optional[str] = None) -> NotifConfig:
    """Load configuration. Picks ONE file — no merging across files.

    Selection order:
      1. ``explicit_path`` (from --config); error if it does not exist.
      2. %APPDATA%\\SendToast\\config.yaml, if present.
      3. config.default.yaml bundled with the package.
    """
    if explicit_path:
        chosen_path = Path(explicit_path)
        if not chosen_path.exists():
            raise FileNotFoundError(f"Config file not found (--config={chosen_path}).")
    else:
        user_yaml = user_config_path()
        if user_yaml.exists():
            chosen_path = user_yaml
        else:
            chosen_path = _bundled_default_config_path()

    with chosen_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"File {chosen_path} must contain a YAML mapping at the root.")

    return _parse_config(data, config_path=chosen_path)
