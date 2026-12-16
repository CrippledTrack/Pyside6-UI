"""
Toast notification manager for non-intrusive user feedback.

Manages multiple toast notifications.
"""
from __future__ import annotations

import logging
from typing import Any, Optional, TYPE_CHECKING
from ..bindings import QObject, QEvent

from ..themes.theme_manager import ThemeManager
from ....services.notification_service import NotificationService, NotificationType
from ..widgets.toast_notification import ToastNotification

if TYPE_CHECKING:
    from ..bindings import QWidget

logger = logging.getLogger(__name__)

DEFAULT_TOAST_DURATION_MS = 3000

# Minimum on-screen time per type when the caller does not pass a duration.
# Warnings and errors keep their longer floor even if the user's preferred
# duration is shorter; loading toasts are deliberately brief.
_TYPE_DURATION_FLOOR_MS = {
    "warning": 4000,
    "error": 5000,
}
_FIXED_TYPE_DURATION_MS = {
    "loading": 2000,
}


class ToastManager(QObject):
    """Manages multiple toast notifications.

    When a settings service is supplied, its toast preferences are honoured:
    ``get_toast_notifications_enabled()`` False hides toasts (history is still
    recorded), and ``get_toast_duration()`` is the default on-screen time for
    calls that do not pass an explicit ``duration``.
    """

    def __init__(
        self,
        theme_manager: ThemeManager,
        notification_service: NotificationService,
        parent_widget: Optional[QWidget] = None,
        settings_service: Optional[Any] = None,
    ) -> None:
        super().__init__(parent_widget)
        self.parent_widget = parent_widget
        self.theme_manager = theme_manager
        self.notification_service = notification_service
        self.settings_service = settings_service
        self.active_toasts: list[ToastNotification] = []
        # When True, NotificationShellBridge should not display again (we already will).
        self._suppress_bridge_display = False
        
        if self.parent_widget:
            self.parent_widget.installEventFilter(self)
            
    def eventFilter(self, obj: 'QObject', event: 'QEvent') -> bool:
        """Handle parent widget resize to reposition toasts."""
        # getattr: Qt can deliver events during teardown after Python state is gone.
        parent = getattr(self, "parent_widget", None)
        if parent is not None and obj == parent and event.type() == QEvent.Type.Resize:
            self._reposition_toasts(animate=False)
        return super().eventFilter(obj, event)

    def toasts_enabled(self) -> bool:
        """Return the user's toast preference (True without a settings service)."""
        if self.settings_service is None:
            return True
        try:
            return bool(self.settings_service.get_toast_notifications_enabled())
        except Exception as e:
            logger.debug(f"Could not read toast enabled setting: {e}")
            return True

    def resolve_duration(self, notification_type: str, duration: Optional[int]) -> int:
        """Return the on-screen time in ms; an explicit *duration* always wins."""
        if duration is not None:
            return int(duration)
        fixed = _FIXED_TYPE_DURATION_MS.get(notification_type)
        if fixed is not None:
            return fixed
        preferred = DEFAULT_TOAST_DURATION_MS
        if self.settings_service is not None:
            try:
                value = int(self.settings_service.get_toast_duration())
                if value > 0:
                    preferred = value
            except Exception as e:
                logger.debug(f"Could not read toast duration setting: {e}")
        return max(preferred, _TYPE_DURATION_FLOOR_MS.get(notification_type, 0))

    def show_toast(
        self,
        message: str,
        notification_type: str = "info",
        duration: Optional[int] = None,
    ) -> None:
        """Show a toast and record it in notification history (once)."""
        if self.notification_service:
            try:
                type_map = {
                    "info": NotificationType.INFO,
                    "success": NotificationType.SUCCESS,
                    "warning": NotificationType.WARNING,
                    "error": NotificationType.ERROR,
                    "loading": NotificationType.INFO,
                }
                service_type = type_map.get(notification_type, NotificationType.INFO)
                # Suppress bridge display so we don't toast twice for the same event.
                self._suppress_bridge_display = True
                try:
                    self.notification_service.add_notification(message, service_type)
                finally:
                    self._suppress_bridge_display = False
            except Exception as e:
                logger.error(f"Failed to add notification to history: {e}")
                self._suppress_bridge_display = False

        self.display_toast(message, notification_type, duration)

    def display_toast(
        self,
        message: str,
        notification_type: str = "info",
        duration: Optional[int] = None,
    ) -> None:
        """Show a toast visually without writing to notification history.

        Does nothing when the user has turned toast notifications off.
        """
        if not self.toasts_enabled():
            return
        duration = self.resolve_duration(notification_type, duration)
        max_toasts = 5
        while len(self.active_toasts) >= max_toasts:
            oldest = self.active_toasts.pop(0)
            oldest.close_toast()
            self._reposition_toasts(animate=True)

        toast = ToastNotification(
            message, notification_type, duration, self.parent_widget, self.theme_manager
        )

        target_y = 40
        for t in self.active_toasts:
            target_y += t.height() + 10

        toast.show_toast(self.parent_widget, target_y)
        self.active_toasts.append(toast)

        def remove_toast() -> None:
            if toast in self.active_toasts:
                self.active_toasts.remove(toast)
                self._reposition_toasts(animate=True)

        toast.toast_closed.connect(remove_toast)
        
    def _reposition_toasts(self, animate: bool = True) -> None:
        """Update positions of all active toasts."""
        if not self.parent_widget:
            return
            
        current_y = 40
        parent_width = self.parent_widget.width()
        
        for toast in self.active_toasts:
            target_x = parent_width - toast.width() - 15
            if animate:
                toast.update_position(target_x, current_y)
            else:
                # Direct move without animation (e.g., during rapid resize)
                if hasattr(toast, 'animation'):
                    toast.animation.stop()
                toast.move(target_x, current_y)
            current_y += toast.height() + 10
    
    def show_info(self, message: str, duration: Optional[int] = None) -> None:
        """Show info toast."""
        self.show_toast(message, "info", duration)

    def show_success(self, message: str, duration: Optional[int] = None) -> None:
        """Show success toast."""
        self.show_toast(message, "success", duration)

    def show_warning(self, message: str, duration: Optional[int] = None) -> None:
        """Show warning toast."""
        self.show_toast(message, "warning", duration)

    def show_error(self, message: str, duration: Optional[int] = None) -> None:
        """Show error toast."""
        self.show_toast(message, "error", duration)

    def show_loading(self, message: str, duration: Optional[int] = None) -> None:
        """Show loading toast."""
        self.show_toast(message, "loading", duration)
    
    def clear_all(self) -> None:
        """Clear all active toasts."""
        for toast in self.active_toasts.copy():
            toast.close_toast()
        self.active_toasts.clear()
    
    def refresh_theme(self) -> None:
        """Refresh all active toasts with current theme."""
        for toast in self.active_toasts:
            if hasattr(toast, 'apply_theme'):
                toast.apply_theme()
    
    def update_theme_manager(self, theme_manager: Optional["ThemeManager"]) -> None:
        """Update the theme manager reference."""
        self.theme_manager = theme_manager


__all__ = ['ToastManager']

