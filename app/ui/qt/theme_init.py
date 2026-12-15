"""Theme initialization for the Qt UI backend."""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional


logger = logging.getLogger(__name__)


class ThemeInitService:
    """Initialize and register ThemeManager after QApplication is created."""

    def __init__(self) -> None:
        self._theme_manager: Any = None
        self.on_theme_changed: Optional[Callable[[str], None]] = None

    def initialize(self, container: Any, settings_service: Any) -> Any:
        from .themes.theme_manager import ThemeManager

        theme_manager = ThemeManager(settings_service=settings_service)
        container.register_singleton(ThemeManager, theme_manager)
        logger.info("ThemeManager registered in container")

        self._theme_manager = theme_manager

        saved_theme = settings_service.get_theme_preference()
        theme_manager.apply_auto_theme(saved_theme=saved_theme)
        self._follow_system_color_scheme()
        return theme_manager

    def _follow_system_color_scheme(self) -> None:
        """Re-resolve the theme when the OS switches between light and dark.

        Without this the auto theme is decided once at startup, so toggling the
        system appearance (routine on macOS, which can do it on a schedule)
        leaves the app on the old palette until it is restarted.
        """
        from .bindings import QApplication

        app = QApplication.instance()
        if app is None:
            return
        try:
            app.styleHints().colorSchemeChanged.connect(self._on_color_scheme_changed)
        except (AttributeError, RuntimeError) as e:
            # colorSchemeChanged arrived in Qt 6.5; older bindings just keep the
            # theme resolved at startup.
            logger.debug(f"Not following system color scheme changes: {e}")

    def _on_color_scheme_changed(self, scheme: Any) -> None:
        manager = self._theme_manager
        if manager is None or not manager.follow_system_theme:
            return
        name = manager.system_theme_name(scheme)
        if name is None or name == manager.get_current_theme():
            return
        if manager.settings_service.get_theme_preference():
            return
        if manager.apply_theme(name, persist=False) and self.on_theme_changed:
            self.on_theme_changed(name)


__all__ = ["ThemeInitService"]
