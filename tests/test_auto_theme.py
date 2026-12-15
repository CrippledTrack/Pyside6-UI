"""System appearance must never overwrite explicit theme preferences."""

import os
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from GUI.app.services.settings_service import SettingsService
from GUI.app.ui.qt.bindings import QApplication, Qt
from GUI.app.ui.qt.theme_init import ThemeInitService
from GUI.app.ui.qt.themes.theme_manager import ThemeManager
from GUI.app.utils import imports


@pytest.fixture
def appearance(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    stylesheet, palette = app.styleSheet(), app.palette()
    monkeypatch.setattr(imports, "get_platforms_constants", lambda: Mock(DEFAULT_THEME=""))
    settings = SettingsService(tmp_path / "settings.json")
    service = ThemeInitService()
    service.on_theme_changed = Mock()
    yield service, settings
    app.setStyleSheet(stylesheet)
    app.setPalette(palette)


@pytest.mark.skipif(not hasattr(Qt, "ColorScheme"), reason="Requires Qt 6.5")
@pytest.mark.parametrize("modern", [False, True])
def test_only_known_appearances_switch_without_persisting(appearance, monkeypatch, modern):
    service, settings = appearance
    monkeypatch.setattr(settings, "get_new_ui_enabled", lambda: modern)
    monkeypatch.setattr(ThemeManager, "detect_system_dark_mode", lambda self: False)
    manager = service.initialize(Mock(), settings)
    assert manager.get_current_theme() == "light"
    assert not settings.get_theme_preference()
    service._on_color_scheme_changed(Qt.ColorScheme.Dark)
    service._on_color_scheme_changed(Qt.ColorScheme.Unknown)
    service._on_color_scheme_changed(None)
    assert manager.get_current_theme() == "dark"
    service.on_theme_changed.assert_called_once_with("dark")
    service._on_color_scheme_changed(Qt.ColorScheme.Light)
    assert manager.get_current_theme() == "light"
    assert not settings.get_theme_preference()
    assert manager.apply_theme("light")
    service._on_color_scheme_changed(Qt.ColorScheme.Dark)
    assert manager.get_current_theme() == settings.get_theme_preference() == "light"


def test_unknown_startup_preserves_native_appearance(appearance, monkeypatch):
    service, settings = appearance
    monkeypatch.setattr(ThemeManager, "detect_system_dark_mode", lambda self: None)
    apply = Mock()
    monkeypatch.setattr(ThemeManager, "apply_theme", apply)
    service.initialize(Mock(), settings)
    apply.assert_not_called()
    assert not settings.get_theme_preference()


@pytest.mark.skipif(not hasattr(Qt, "ColorScheme"), reason="Requires Qt 6.5")
def test_saved_theme_and_host_default_stay_fixed(appearance, monkeypatch):
    service, settings = appearance
    monkeypatch.setattr(imports, "get_platforms_constants", lambda: Mock(DEFAULT_THEME="blue"))
    manager = service.initialize(Mock(), settings)
    service._on_color_scheme_changed(Qt.ColorScheme.Light)
    assert manager.get_current_theme() == "blue"
    assert not settings.get_theme_preference()
    settings.save_theme_preference("dark")
    manager = service.initialize(Mock(), settings)
    service._on_color_scheme_changed(Qt.ColorScheme.Light)
    assert manager.get_current_theme() == "dark"
