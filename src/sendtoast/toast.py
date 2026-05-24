"""Windows toast display.

Uses the `windows-toasts` library (Windows 10/11). On other platforms or
if the library is missing, falls back to stub mode that only logs.
"""

from __future__ import annotations

import contextlib
import logging
import re
import sys
from pathlib import Path
from typing import Optional

from .config import TypeConfig

if sys.platform == "win32":
    import winreg  # type: ignore
else:
    winreg = None  # type: ignore

# AUMID accepts alphanumeric, '.', '-'. Everything else is replaced.
_AUMID_SAFE_RE = re.compile(r"[^A-Za-z0-9.\-]")


def _sanitize_aumid_part(value: str) -> str:
    """Sanitise an AUMID segment (spaces, ':', etc. replaced with '-')."""
    cleaned = _AUMID_SAFE_RE.sub("-", value).strip("-.")
    return cleaned or "x"


log = logging.getLogger(__name__)

# Lazy import — fail gracefully if not on Windows or library not installed.
# Code checks _TOASTS_AVAILABLE before any usage.
_TOASTS_AVAILABLE = False
_IMPORT_ERROR: Optional[Exception] = None

try:
    if sys.platform == "win32":
        from windows_toasts import (  # type: ignore
            Toast,
            WindowsToaster,
            InteractableWindowsToaster,
            ToastDisplayImage,
            ToastImagePosition,
            ToastScenario,
            ToastDuration,
        )

        _TOASTS_AVAILABLE = True
except Exception as e:  # pragma: no cover
    _IMPORT_ERROR = e
    # No log here: CLI logging is not yet configured at module import time.
    # Warning is emitted on the first usage attempt.

# ToastAudio is an optional import: depending on the windows-toasts version,
# the module may live in .toast_audio. Try multiple import paths.
_ToastAudio = None
if _TOASTS_AVAILABLE:
    try:
        from windows_toasts import ToastAudio as _ToastAudio  # type: ignore
    except Exception:
        try:
            from windows_toasts.toast_audio import ToastAudio as _ToastAudio  # type: ignore
        except Exception:
            _ToastAudio = None


def _log_import_error_once() -> None:
    """Emit the import warning on first usage (CLI logging ready by then)."""
    if _IMPORT_ERROR is not None:
        log.warning("windows-toasts unavailable: %s", _IMPORT_ERROR)


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------
def _existing(path: Optional[Path]) -> Optional[Path]:
    """Return path if it exists, otherwise None (and log a warning)."""
    if path is None:
        return None
    if not path.exists():
        log.warning("Asset file not found: %s", path)
        return None
    return path


_REGISTERED_AUMIDS: set[tuple[str, str, str]] = set()


def _app_icon_path() -> Optional[Path]:
    """Bundled icon shown next to the app name in the toast header.

    Prefers .ico (native Windows shell format), falls back to .png.
    """
    assets = Path(__file__).resolve().parent / "assets"
    for name in ("send-toast.ico", "send-toast.png"):
        candidate = assets / name
        if candidate.exists():
            return candidate
    return None


def _register_aumid(aumid: str, display_name: str, icon: Optional[Path]) -> None:
    """Register an AUMID under HKCU so Windows shows display_name in toasts.

    Without this, Windows shows the parent process name (e.g. "Invite de
    commandes"). Skips the write if the registry already holds the expected
    values, so repeated CLI invocations don't touch the registry.
    """
    if winreg is None:
        return

    key_path = rf"Software\Classes\AppUserModelId\{aumid}"

    def _read_existing() -> tuple[Optional[str], Optional[str]]:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ
            ) as k:
                try:
                    cur_name, _ = winreg.QueryValueEx(k, "DisplayName")
                except FileNotFoundError:
                    cur_name = None
                try:
                    cur_icon, _ = winreg.QueryValueEx(k, "IconUri")
                except FileNotFoundError:
                    cur_icon = None
                return cur_name, cur_icon
        except FileNotFoundError:
            return None, None

    try:
        # Path.exists() can raise OSError on Windows for restricted/network
        # paths — keep it inside the try so a probe failure never crashes
        # the toast pipeline.
        icon_str = str(icon) if (icon and icon.exists()) else ""
        cache_key = (aumid, display_name, icon_str)
        if cache_key in _REGISTERED_AUMIDS:
            return

        cur_name, cur_icon = _read_existing()
        if cur_name == display_name and (cur_icon or "") == icon_str:
            _REGISTERED_AUMIDS.add(cache_key)
            return
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, display_name)
            if icon_str:
                winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, icon_str)
        _REGISTERED_AUMIDS.add(cache_key)
    except OSError as e:
        log.debug("AUMID registration failed for %s: %s", aumid, e)


def _scenario_for(urgency: str):
    """Map an urgency level to a windows-toasts ToastScenario."""
    if not _TOASTS_AVAILABLE:
        return None
    if urgency == "important":
        # Reminder stays visible until the user acts on it
        return ToastScenario.Reminder
    return ToastScenario.Default


# -----------------------------------------------------------------------------
# Public API
# -----------------------------------------------------------------------------
def show_toast(
    *,
    message: str,
    notif_type: TypeConfig,
    app_name: str = "Send-Toast",
    disable_default_sound: bool = False,
) -> bool:
    """Display a Windows toast notification.

    Returns True on success, False otherwise (e.g. library missing or API
    error). Never raises: errors are logged and False is returned so that
    a hook calling the CLI is never blocked.
    """
    if not _TOASTS_AVAILABLE:
        _log_import_error_once()
        log.error(
            "Cannot display toast: windows-toasts unavailable (%s). "
            "message='%s' type='%s'",
            _IMPORT_ERROR,
            message,
            notif_type.key,
        )
        return False

    try:
        return _build_and_send_toast(
            app_name, notif_type, message, disable_default_sound
        )
    except Exception as e:
        log.exception("Error displaying toast: %s", e)
        return False


def _build_and_send_toast(app_name, notif_type, message, disable_default_sound):
    # Sanitise: AUMID only accepts [A-Za-z0-9.\-]; spaces or ':' would
    # crash WindowsToaster().
    toaster_name = _sanitize_aumid_part(app_name)

    # Hero placement only supported by InteractableWindowsToaster.
    type_img = _existing(notif_type.image)
    _register_aumid(toaster_name, app_name, _app_icon_path())
    toaster = (
        InteractableWindowsToaster(toaster_name, notifierAUMID=toaster_name)
        if type_img is not None
        else WindowsToaster(toaster_name)
    )
    toast = Toast()

    toast.text_fields = [notif_type.display_name, message]

    # Hero image at the top of the toast
    if type_img is not None:
        try:
            toast.AddImage(
                ToastDisplayImage.fromPath(
                    str(type_img), position=ToastImagePosition.Hero
                )
            )
        except Exception as e:
            log.warning("Failed to add hero image %s: %s", type_img, e)

    # App logo = type icon (shown to the left of the title)
    type_icon = _existing(notif_type.icon)
    if type_icon is not None:
        try:
            toast.AddImage(
                ToastDisplayImage.fromPath(
                    str(type_icon), position=ToastImagePosition.AppLogo
                )
            )
        except Exception as e:
            log.warning("Failed to add app logo %s: %s", type_icon, e)

    # Urgency -> scenario + duration
    scenario = _scenario_for(notif_type.urgency)
    if scenario is not None:
        toast.scenario = scenario

    if notif_type.urgency == "important":
        with contextlib.suppress(Exception):
            toast.duration = ToastDuration.Long
    if disable_default_sound:
        if _ToastAudio is not None:
            try:
                toast.audio = _ToastAudio(silent=True)
            except Exception as e:
                log.debug("Cannot mute toast via ToastAudio: %s", e)
        else:
            log.debug("ToastAudio unavailable: default Windows sound not muted.")

    toaster.show_toast(toast)
    return True


def is_available() -> bool:
    """True if toast display is possible on this environment."""
    return _TOASTS_AVAILABLE


def import_error() -> Optional[Exception]:
    """Return the windows-toasts import exception if any."""
    return _IMPORT_ERROR
