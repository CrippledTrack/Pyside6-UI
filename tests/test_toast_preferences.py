"""Offscreen Qt tests: ToastManager honours the user's toast preferences."""

from __future__ import annotations

import os
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from GUI.app.services.notification_service import NotificationService
from GUI.app.ui.qt.bindings import QMainWindow
from GUI.app.ui.qt.controllers.toast_manager import ToastManager
from GUI.app.ui.qt.themes.theme_manager import ThemeManager


class _Settings:
    def __init__(self, enabled: bool = True, duration: int = 3000) -> None:
        self.enabled = enabled
        self.duration = duration

    def get_toast_notifications_enabled(self) -> bool:
        return self.enabled

    def get_toast_duration(self) -> int:
        return self.duration


def _manager(settings: Any = None) -> tuple[ToastManager, NotificationService]:
    from GUI.app.ui.qt.bindings import QApplication

    if QApplication.instance() is None:
        QApplication([])
    window = QMainWindow()
    service = NotificationService()
    manager = ToastManager(
        ThemeManager(settings_service=None),
        service,
        parent_widget=window,
        settings_service=settings,
    )
    manager._test_window = window  # keep the parent alive for the test
    return manager, service


def test_disabled_toasts_still_record_history() -> None:
    manager, service = _manager(_Settings(enabled=False))
    manager.show_success("saved")
    assert manager.active_toasts == []
    assert [n.message for n in service.get_notifications()] == ["saved"]


def test_enabled_toasts_use_preferred_duration() -> None:
    manager, _ = _manager(_Settings(duration=7000))
    manager.show_info("hello")
    assert len(manager.active_toasts) == 1
    assert manager.active_toasts[0].duration == 7000
    manager.clear_all()


def test_explicit_duration_wins_over_preference() -> None:
    manager, _ = _manager(_Settings(duration=7000))
    manager.show_success("done", duration=1500)
    assert manager.active_toasts[0].duration == 1500
    manager.clear_all()


def test_resolve_duration_keeps_type_floors() -> None:
    manager, _ = _manager(_Settings(duration=1000))
    assert manager.resolve_duration("info", None) == 1000
    assert manager.resolve_duration("warning", None) == 4000
    assert manager.resolve_duration("error", None) == 5000
    assert manager.resolve_duration("loading", None) == 2000


def test_without_settings_service_defaults_apply() -> None:
    manager, _ = _manager(None)
    assert manager.toasts_enabled() is True
    assert manager.resolve_duration("info", None) == 3000
    assert manager.resolve_duration("error", None) == 5000
