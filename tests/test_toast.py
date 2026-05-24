"""Smoke tests for sendtoast.toast — mock windows-toasts heavily."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from sendtoast import toast
from sendtoast.config import TypeConfig


# -----------------------------------------------------------------------------
# _sanitize_aumid_part
# -----------------------------------------------------------------------------
class TestSanitizeAumid:
    def test_spaces_become_dashes(self):
        assert toast._sanitize_aumid_part("Send Toast") == "Send-Toast"

    def test_colon_and_slash_replaced(self):
        assert toast._sanitize_aumid_part("a:b/c") == "a-b-c"

    def test_empty_after_strip_returns_x(self):
        assert toast._sanitize_aumid_part("...") == "x"
        assert toast._sanitize_aumid_part("---") == "x"

    def test_valid_chars_preserved(self):
        assert toast._sanitize_aumid_part("App.v1-beta") == "App.v1-beta"

    def test_unicode_replaced(self):
        # Non-ASCII alpha is replaced with '-', then leading/trailing '-' stripped.
        assert toast._sanitize_aumid_part("éxèl") == "x-l"


# -----------------------------------------------------------------------------
# _existing
# -----------------------------------------------------------------------------
class TestExisting:
    def test_none_returns_none(self):
        assert toast._existing(None) is None

    def test_missing_returns_none(self, tmp_path: Path, caplog: pytest.LogCaptureFixture):
        with caplog.at_level("WARNING"):
            result = toast._existing(tmp_path / "ghost.png")
        assert result is None
        assert "Asset file not found" in caplog.text

    def test_existing_returned(self, assets_dir: Path):
        result = toast._existing(assets_dir / "info.png")
        assert result == assets_dir / "info.png"


# -----------------------------------------------------------------------------
# is_available / import_error
# -----------------------------------------------------------------------------
class TestModuleInfo:
    def test_is_available_bool(self):
        assert isinstance(toast.is_available(), bool)

    def test_import_error_none_or_exception(self):
        err = toast.import_error()
        assert err is None or isinstance(err, Exception)


# -----------------------------------------------------------------------------
# show_toast — fallback paths
# -----------------------------------------------------------------------------
class TestShowToastUnavailable:
    def test_returns_false_when_backend_unavailable(
        self, disable_toast_backend, caplog: pytest.LogCaptureFixture
    ):
        nt = TypeConfig("info", None, None, None, "standard", "Info")
        with caplog.at_level("ERROR"):
            ok = toast.show_toast(message="hi", notif_type=nt)
        assert ok is False
        assert "Cannot display toast" in caplog.text


# -----------------------------------------------------------------------------
# show_toast — happy path with mocked windows-toasts classes
# -----------------------------------------------------------------------------
@pytest.fixture
def fake_toast_lib(monkeypatch: pytest.MonkeyPatch, no_winreg):
    """Replace windows-toasts classes inside the toast module with mocks."""
    fake = MagicMock()
    fake.Toast = MagicMock()
    fake.WindowsToaster = MagicMock()
    fake.InteractableWindowsToaster = MagicMock()
    fake.ToastDisplayImage = MagicMock()
    fake.ToastImagePosition = MagicMock()
    fake.ToastScenario = MagicMock()
    fake.ToastScenario.Reminder = "Reminder"
    fake.ToastScenario.Default = "Default"
    fake.ToastDuration = MagicMock()
    fake.ToastDuration.Long = "Long"
    fake.ToastAudio = MagicMock()

    monkeypatch.setattr(toast, "_TOASTS_AVAILABLE", True)
    monkeypatch.setattr(toast, "Toast", fake.Toast, raising=False)
    monkeypatch.setattr(toast, "WindowsToaster", fake.WindowsToaster, raising=False)
    monkeypatch.setattr(
        toast, "InteractableWindowsToaster", fake.InteractableWindowsToaster, raising=False
    )
    monkeypatch.setattr(toast, "ToastDisplayImage", fake.ToastDisplayImage, raising=False)
    monkeypatch.setattr(toast, "ToastImagePosition", fake.ToastImagePosition, raising=False)
    monkeypatch.setattr(toast, "ToastScenario", fake.ToastScenario, raising=False)
    monkeypatch.setattr(toast, "ToastDuration", fake.ToastDuration, raising=False)
    monkeypatch.setattr(toast, "_ToastAudio", fake.ToastAudio, raising=False)
    return fake


class TestShowToastHappyPath:
    def test_minimal_call_succeeds(self, fake_toast_lib):
        nt = TypeConfig("info", None, None, None, "standard", "Info")
        ok = toast.show_toast(message="hi", notif_type=nt, app_name="Send-Toast")
        assert ok is True
        fake_toast_lib.WindowsToaster.assert_called_once()
        fake_toast_lib.InteractableWindowsToaster.assert_not_called()
        toaster_instance = fake_toast_lib.WindowsToaster.return_value
        toaster_instance.show_toast.assert_called_once()

    def test_image_uses_interactable_toaster(self, fake_toast_lib, assets_dir: Path):
        nt = TypeConfig(
            "x", None, assets_dir / "default.png", None, "standard", "X",
        )
        ok = toast.show_toast(message="hi", notif_type=nt)
        assert ok is True
        fake_toast_lib.InteractableWindowsToaster.assert_called_once()
        fake_toast_lib.WindowsToaster.assert_not_called()

    def test_important_urgency_sets_reminder_scenario(self, fake_toast_lib):
        nt = TypeConfig("e", None, None, None, "important", "Err")
        toast.show_toast(message="oops", notif_type=nt)
        toast_instance = fake_toast_lib.Toast.return_value
        assert toast_instance.scenario == "Reminder"

    def test_disable_default_sound_mutes_audio(self, fake_toast_lib):
        nt = TypeConfig("i", None, None, None, "standard", "I")
        toast.show_toast(message="", notif_type=nt, disable_default_sound=True)
        fake_toast_lib.ToastAudio.assert_called_once_with(silent=True)

    def test_standard_without_disable_does_not_mute(self, fake_toast_lib):
        nt = TypeConfig("i", None, None, None, "standard", "I")
        toast.show_toast(message="", notif_type=nt, disable_default_sound=False)
        fake_toast_lib.ToastAudio.assert_not_called()

    def test_internal_exception_returns_false(
        self, fake_toast_lib, caplog: pytest.LogCaptureFixture
    ):
        fake_toast_lib.Toast.side_effect = RuntimeError("kaboom")
        nt = TypeConfig("i", None, None, None, "standard", "I")
        with caplog.at_level("ERROR"):
            ok = toast.show_toast(message="x", notif_type=nt)
        assert ok is False
        assert "Error displaying toast" in caplog.text

    def test_text_fields_set(self, fake_toast_lib):
        nt = TypeConfig("i", None, None, None, "standard", "Hello Title")
        toast.show_toast(message="Body", notif_type=nt)
        toast_instance = fake_toast_lib.Toast.return_value
        assert toast_instance.text_fields == ["Hello Title", "Body"]
