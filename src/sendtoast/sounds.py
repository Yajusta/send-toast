"""Notification sound playback (WAV and MP3).

Playback is asynchronous under the hood so the CLI process stays responsive
to ``Ctrl+C`` and so a hard duration cap can stop runaway audio. WAV files go
through ``winsound`` on Windows; other formats route through ``playsound3``.

Outside Windows, winsound is unavailable and everything routes through
playsound3 (no-op without it).
"""

from __future__ import annotations

import contextlib
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

WAV_EXTS = {".wav", ".wave"}
_POLL_INTERVAL = 0.1

_WINSOUND_AVAILABLE = False
try:
    if sys.platform == "win32":
        import winsound  # type: ignore

        _WINSOUND_AVAILABLE = True
except Exception as e:
    log.warning("winsound unavailable: %s", e)

_PLAYSOUND_AVAILABLE = False
_PLAYSOUND_ERROR: Optional[Exception] = None
try:
    from playsound3 import playsound as _playsound  # type: ignore

    _PLAYSOUND_AVAILABLE = True
except Exception as e:
    _PLAYSOUND_ERROR = e
    log.debug("playsound3 unavailable: %s", _PLAYSOUND_ERROR)


def _play_wav(path: Path, max_duration: Optional[float]) -> bool:
    if not _WINSOUND_AVAILABLE:
        return False

    error: list[Exception] = []
    done = threading.Event()

    def _runner() -> None:
        try:
            winsound.PlaySound(
                str(path), winsound.SND_FILENAME | winsound.SND_NODEFAULT
            )
        except Exception as exc:
            error.append(exc)
        finally:
            done.set()

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()

    interrupted = False
    capped = False
    try:
        if not done.wait(timeout=max_duration):
            capped = True
    except KeyboardInterrupt:
        interrupted = True

    if interrupted or capped:
        with contextlib.suppress(Exception):
            winsound.PlaySound(None, 0)
        thread.join(timeout=1.0)
        if capped:
            log.info(
                "Sound %s stopped after %.1fs (max_sound_duration).",
                path,
                max_duration,
            )
        if interrupted:
            raise KeyboardInterrupt

    if error:
        log.warning("winsound failed for %s: %s", path, error[0], exc_info=error[0])
        return False
    return True


def _play_via_playsound(path: Path, max_duration: Optional[float]) -> bool:
    if not _PLAYSOUND_AVAILABLE:
        log.warning(
            "Playback unavailable: playsound3 not installed (%s).", _PLAYSOUND_ERROR
        )
        return False
    snd = None
    try:
        snd = _playsound(str(path), block=False)
        deadline = time.monotonic() + max_duration if max_duration is not None else None
        while snd.is_alive():
            if deadline is not None and time.monotonic() >= deadline:
                with contextlib.suppress(Exception):
                    snd.stop()
                log.info(
                    "Sound %s stopped after %.1fs (max_sound_duration).",
                    path,
                    max_duration,
                )
                break
            time.sleep(_POLL_INTERVAL)
        return True
    except KeyboardInterrupt:
        if snd is not None:
            with contextlib.suppress(Exception):
                snd.stop()
        raise
    except Exception as e:
        log.warning("playsound3 failed for %s: %s", path, e, exc_info=True)
        return False


def play(sound_path: Optional[Path], max_duration: Optional[float] = None) -> bool:
    """Play an audio file. Returns True on success.

    Blocks the caller until the sound ends, ``max_duration`` seconds elapse,
    or ``KeyboardInterrupt`` (Ctrl+C) is received. In both interrupt cases the
    underlying backend is stopped before returning/raising.
    """
    if sound_path is None:
        return False
    if not sound_path.exists():
        log.warning("Audio file not found: %s", sound_path)
        return False

    if max_duration is not None and max_duration <= 0:
        max_duration = None

    ext = sound_path.suffix.lower()
    if ext in WAV_EXTS:
        if _play_wav(sound_path, max_duration):
            return True
        return _play_via_playsound(sound_path, max_duration)
    return _play_via_playsound(sound_path, max_duration)


def is_available() -> bool:
    return _WINSOUND_AVAILABLE or _PLAYSOUND_AVAILABLE


def backends_info() -> dict:
    return {
        "winsound": _WINSOUND_AVAILABLE,
        "playsound": _PLAYSOUND_AVAILABLE,
        "playsound_error": str(_PLAYSOUND_ERROR) if _PLAYSOUND_ERROR else None,
    }
