"""Command-line interface for SendToast.

Typical usage:

    send-toast --message "Task done" --type task_completed

Exit codes:
    0 = OK
    1 = parameter / config error
    2 = toast display failed (logged)
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import logging.handlers
import sys
from typing import Optional

import yaml

from . import __version__
from .config import (
    NotifConfig,
    load_config,
    resolve_asset,
    user_config_dir,
)
from .sounds import play as play_sound
from .toast import show_toast


_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def _has_handler_of(root: logging.Logger, cls: type) -> bool:
    # Exact-type check: RotatingFileHandler is a subclass of StreamHandler in
    # the stdlib, so isinstance() would conflate the two.
    return any(type(h) is cls for h in root.handlers)


def _setup_logging(verbose: bool) -> None:
    """Configure root logging idempotently.

    Adds the rotating file handler on first call, the stream handler the first
    time ``--verbose`` is used, and only adjusts the level on subsequent
    calls. Using ``logging.basicConfig(force=True)`` would drop pytest's
    ``caplog`` handler and leak the previous rotating file handle.
    """
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    formatter = logging.Formatter(_LOG_FORMAT)

    # Always ensure the log directory exists so callers can rely on its
    # presence even when a rotating handler is already configured.
    try:
        log_dir = user_config_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        log_dir = None

    if log_dir is not None and not _has_handler_of(
        root, logging.handlers.RotatingFileHandler
    ):
        with contextlib.suppress(Exception):
            # Rotating: 512 KB per file, 3 backups -> 2 MB max on disk.
            file_handler = logging.handlers.RotatingFileHandler(
                log_dir / "send-toast.log",
                maxBytes=512 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)
    if verbose and not _has_handler_of(root, logging.StreamHandler):
        stream_handler = logging.StreamHandler(stream=sys.stderr)
        stream_handler.setFormatter(formatter)
        root.addHandler(stream_handler)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="send-toast",
        description="Send a Windows notification from the CLI.",
        epilog="Example: send-toast --message 'Build done' --type task_completed",
    )
    p.add_argument("--message", "-m", default="", help="Message text to display.")
    p.add_argument(
        "--type",
        "-t",
        dest="notif_type",
        help="Notification type (e.g. task_completed, needs_input, error, info).",
    )
    p.add_argument("--icon", help="Override type icon path (small logo left of title).")
    p.add_argument("--image", help="Override type hero image path (top of toast).")
    p.add_argument(
        "--sound", help="Override type sound path (WAV/MP3, or empty to silence)."
    )
    p.add_argument(
        "--urgency",
        choices=["standard", "important"],
        help="Override urgency level.",
    )
    p.add_argument(
        "--display-name",
        dest="display_name",
        help="Override notification display name.",
    )
    p.add_argument("--config", help="Path to an alternative YAML configuration file.")
    p.add_argument(
        "--no-sound", action="store_true", help="Disable sound for this notification."
    )
    p.add_argument(
        "--list", action="store_true", help="List configured types then exit."
    )
    p.add_argument("--verbose", "-v", action="store_true", help="Verbose mode (DEBUG).")
    p.add_argument("--version", action="version", version=f"send-toast {__version__}")
    return p


def _print_listing(cfg: NotifConfig) -> None:
    print(f"Config loaded from: {cfg.config_path}")
    print(f"App name          : {cfg.app_name}\n")
    print("Types:")
    for k, t in cfg.types.items():
        icon = (
            "(none)"
            if t.icon is None
            else (str(t.icon) if t.icon.exists() else f"{t.icon} (MISSING)")
        )
        image = (
            "(none)"
            if t.image is None
            else (str(t.image) if t.image.exists() else f"{t.image} (MISSING)")
        )
        sound = (
            "(none)"
            if t.sound is None
            else (str(t.sound) if t.sound.exists() else f"{t.sound} (MISSING)")
        )
        print(f"  - {k:15s} -> {t.display_name!r:30s} urgency={t.urgency:9s}")
        print(f"      icon={icon}")
        print(f"      image={image}")
        print(f"      sound={sound}")


def main(argv: Optional[list[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    _setup_logging(args.verbose)
    log = logging.getLogger("sendtoast.cli")

    try:
        cfg = load_config(args.config)
    except FileNotFoundError as e:
        print(f"[send-toast] {e}", file=sys.stderr)
        return 1
    except (ValueError, yaml.YAMLError) as e:
        print(f"[send-toast] Failed to load config: {e}", file=sys.stderr)
        return 1

    if args.list:
        _print_listing(cfg)
        return 0

    message: str = args.message
    notif_type_key = args.notif_type or "info"
    if notif_type_key not in cfg.types:
        parser.error(
            f"Unknown notification type: '{notif_type_key}'. "
            f"Known types: {', '.join(sorted(cfg.types.keys()))}"
        )
    notif_type = cfg.get_type(notif_type_key)

    # Apply CLI overrides. Relative paths resolve like YAML assets:
    # %APPDATA%\SendToast\ first, then bundled package assets dir.
    def _check_override(flag: str, raw: str, resolved):
        if resolved is not None and not resolved.exists():
            log.warning("--%s file not found: %r (resolved to %s)", flag, raw, resolved)

    if args.icon is not None:
        notif_type.icon = resolve_asset(args.icon)
        _check_override("icon", args.icon, notif_type.icon)
    if args.image is not None:
        notif_type.image = resolve_asset(args.image)
        _check_override("image", args.image, notif_type.image)
    if args.sound is not None:
        notif_type.sound = resolve_asset(args.sound)
        _check_override("sound", args.sound, notif_type.sound)
    if args.urgency is not None:
        notif_type.urgency = args.urgency
    if args.display_name is not None:
        notif_type.display_name = args.display_name

    log.info(
        "Notification: type=%s urgency=%s | %s",
        notif_type.key,
        notif_type.urgency,
        message,
    )

    # 1. Toast first: windows-toasts dispatches to the Windows shell and
    #    returns quickly, so the toast renders concurrently while we play
    #    the sound below.
    ok = show_toast(
        message=message,
        notif_type=notif_type,
        app_name=cfg.app_name,
        disable_default_sound=cfg.disable_default_sound,
    )

    # 2. Sound (blocking) unless --no-sound or no sound file configured.
    #    Blocking keeps the process alive for the full WAV duration, which is
    #    what winsound / playsound3 need to avoid premature cuts.
    if not args.no_sound and notif_type.sound is not None:
        try:
            played_sound = play_sound(
                notif_type.sound, max_duration=cfg.max_sound_duration
            )
        except KeyboardInterrupt:
            log.info("Sound interrupted by user (Ctrl+C).")
            return 0
        if not played_sound:
            log.warning(
                "Sound not played for type=%s (path=%s). See backends_info().",
                notif_type.key,
                notif_type.sound,
            )

    if not ok:
        log.error(
            "Failed to display toast (type=%s, urgency=%s).",
            notif_type.key,
            notif_type.urgency,
        )
        print(
            f"[send-toast] Failed to display toast. See log: "
            f"{user_config_dir() / 'send-toast.log'}",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
