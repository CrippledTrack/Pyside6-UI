"""
Theme management system for the application.

This module handles loading, applying, and managing themes including
built-in themes and custom theme files. It provides automatic theme
detection based on system preferences.
"""

from __future__ import annotations

import importlib
import os
import json
import logging
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Dict, List, Optional, Any, TYPE_CHECKING
from ..bindings import QApplication, QPalette, QColor, Qt

# Try to get QT_NEW_UI_ENABLED_BY_DEFAULT from platform constants first, fallback to GUI constants
try:
    from ....utils.imports import get_platforms_constants
    platform_constants = get_platforms_constants()
    QT_NEW_UI_ENABLED_BY_DEFAULT = getattr(
        platform_constants, 'QT_NEW_UI_ENABLED_BY_DEFAULT', None
    )
    if QT_NEW_UI_ENABLED_BY_DEFAULT is None:
        from ....constants import QT_NEW_UI_ENABLED_BY_DEFAULT
except (ImportError, AttributeError):
    try:
        from ....constants import QT_NEW_UI_ENABLED_BY_DEFAULT
    except ImportError:
        # Fallback if constants not available
        QT_NEW_UI_ENABLED_BY_DEFAULT = True

# PERF: Builtin theme getter functions are imported lazily via their module path
# to avoid generating all 13 stylesheet strings at import time.
# See _BUILTIN_THEME_MODULES below.

if TYPE_CHECKING:
    from ....services.settings_service import SettingsService

logger = logging.getLogger(__name__)


def create_palette_from_data(palette_data: Dict[str, Any]) -> QPalette:
    """Create and return a QPalette object from palette data dictionary."""
    palette = QPalette()
    
    # Map color roles to their string representations
    color_roles = {
        'window': QPalette.ColorRole.Window,
        'window_text': QPalette.ColorRole.WindowText,
        'base': QPalette.ColorRole.Base,
        'alternate_base': QPalette.ColorRole.AlternateBase,
        'tool_tip_base': QPalette.ColorRole.ToolTipBase,
        'tool_tip_text': QPalette.ColorRole.ToolTipText,
        'text': QPalette.ColorRole.Text,
        'button': QPalette.ColorRole.Button,
        'button_text': QPalette.ColorRole.ButtonText,
        'bright_text': QPalette.ColorRole.BrightText,
        'link': QPalette.ColorRole.Link,
        'highlight': QPalette.ColorRole.Highlight,
        'highlighted_text': QPalette.ColorRole.HighlightedText
    }
    
    for role_name, color_value in palette_data.items():
        if role_name in color_roles:
            if isinstance(color_value, str):
                # Handle hex color strings
                color = QColor(color_value)
            elif isinstance(color_value, list) and len(color_value) >= 3:
                # Handle RGB/RGBA lists
                if len(color_value) == 3:
                    color = QColor(color_value[0], color_value[1], color_value[2])
                else:
                    color = QColor(color_value[0], color_value[1], color_value[2], color_value[3])
            else:
                continue
            
            palette.setColor(color_roles[role_name], color)
            
    return palette


def stylesheet_from_json_value(value: Any) -> str:
    """Normalize a file-form stylesheet to an in-memory QSS string.

    Older 6.0 exports store ``stylesheet`` as one JSON string. Newer writes
    store it as an array of lines so the file stays readable.
    """
    if isinstance(value, list):
        return "\n".join(str(line) for line in value)
    if value is None:
        return ""
    return str(value)


def stylesheet_to_json_value(value: Any) -> Any:
    """Convert an in-memory stylesheet to a JSON-friendly value.

    Multi-line QSS becomes a list of lines. A list is left as strings.
    """
    if isinstance(value, list):
        return [str(line) for line in value]
    if not isinstance(value, str):
        return value
    if "\n" in value:
        return value.splitlines()
    return value


def normalize_theme_stylesheet(theme_data: Dict[str, Any]) -> Dict[str, Any]:
    """Mutate *theme_data* so ``stylesheet`` is a string. Returns the same dict."""
    if "stylesheet" in theme_data:
        theme_data["stylesheet"] = stylesheet_from_json_value(theme_data["stylesheet"])
    return theme_data


def theme_data_for_json(theme_data: Dict[str, Any]) -> Dict[str, Any]:
    """Shallow copy of *theme_data* with ``stylesheet`` in file form (line array)."""
    payload = dict(theme_data)
    if "stylesheet" in payload:
        payload["stylesheet"] = stylesheet_to_json_value(payload["stylesheet"])
    return payload


# Mapping of builtin theme name -> submodule name under builtin_themes.
# Each module is imported only the first time its theme is accessed.
_BUILTIN_THEME_MODULES: Dict[str, str] = {
    "default":     "default",
    "dark":        "dark",
    "light":       "light",
    "blue":        "blue",
    "green":       "green",
    "purple":      "purple",
    "purple_dark": "purple_dark",
    "orange":      "orange",
    "red":         "red",
    "cyberpunk":   "cyberpunk",
    "minimal":     "minimal",
    "oled":        "oled",
    "legacy":      "legacy",
}


class ThemeManager:
    """Manages application themes including loading, saving, and applying themes"""
    
    def __init__(self, themes_dir: str = "themes", settings_service: Optional["SettingsService"] = None) -> None:
        self.themes_dir = Path(themes_dir)
        self._themes: Dict[str, Any] = {}
        self.builtin_theme_names: set = set()  # Track built-in theme names
        self.settings_service = settings_service
        self.current_theme = "default"
        self.follow_system_theme = False
        self._last_stylesheet = ""  # Track last applied stylesheet for refreshes
        # Capture initial system palette before any theme is applied
        self._initial_palette = QApplication.style().standardPalette()
        
        # PERF: Lazy theme factories — theme data is only generated when first accessed.
        # Maps theme name -> callable that returns the theme data dict.
        self._theme_factories: Dict[str, Callable[[], Dict[str, Any]]] = {}
        # Cache of sorted theme name list, invalidated on add/remove.
        self._sorted_names_cache: Optional[List[str]] = None
        
        # Check if we should use legacy theme manager
        self._use_legacy = False
        if self.settings_service:
            try:
                self._use_legacy = not self.settings_service.get_new_ui_enabled()
            except Exception:
                # If method doesn't exist, default to new UI
                self._use_legacy = False
        
        # Always load themes in main manager (single source of truth)
        self.load_builtin_themes()
        self.load_custom_themes()
    
    def load_builtin_themes(self) -> None:
        """Register built-in themes as lazy factories.
        
        Theme modules and stylesheet data are loaded only when a theme is
        first accessed (applied or previewed), so startup pays for the
        active theme only.
        """
        package = f"{__name__.rsplit('.', 1)[0]}.builtin_themes"

        def _make_factory(module_name: str) -> Callable[[], Dict[str, Any]]:
            def _factory() -> Dict[str, Any]:
                module = importlib.import_module(f"{package}.{module_name}")
                return module.get_theme()
            return _factory

        for name, module_name in _BUILTIN_THEME_MODULES.items():
            self._theme_factories[name] = _make_factory(module_name)
        self.builtin_theme_names = set(_BUILTIN_THEME_MODULES.keys())
        self._sorted_names_cache = None  # Invalidate name cache
    
    def is_builtin_theme(self, theme_name: str) -> bool:
        """Check if a theme is a built-in theme.
        
        Since there's only one set of themes, we check the main manager's
        built-in theme names.
        """
        # Ensure themes are loaded
        if not self.builtin_theme_names:
            self.load_builtin_themes()
        return theme_name in self.builtin_theme_names
    
    def load_custom_themes(self) -> None:
        """Load custom themes from the themes directory.
        """
        if not self.themes_dir.exists():
            return
        
        for theme_file in self.themes_dir.glob("*.json"):
            try:
                with open(theme_file, 'r', encoding='utf-8') as f:
                    theme_data = json.load(f)
                    if not isinstance(theme_data, dict):
                        raise ValueError("theme JSON must be an object")
                    normalize_theme_stylesheet(theme_data)
                    theme_name = theme_file.stem
                    self._theme_factories.pop(theme_name, None)
                    self._themes[theme_name] = theme_data
                    logger.info(f"Loaded custom theme: {theme_name}")
            except Exception as e:
                logger.error(f"Failed to load theme {theme_file.name}: {e}")
        self._sorted_names_cache = None  # Invalidate name cache
    
    def _resolve_theme(self, theme_name: str) -> Optional[Dict[str, Any]]:
        """Resolve a theme by name, materializing from a lazy factory if needed.
        
        Returns the theme data dict, or None if the theme does not exist.
        """
        if theme_name in self._themes:
            self._theme_factories.pop(theme_name, None)
            return self._themes[theme_name]
        if theme_name in self._theme_factories:
            data = self._theme_factories.pop(theme_name)()
            if theme_name not in self._themes:
                self._themes[theme_name] = data
            return self._themes[theme_name]
        return None

    def has_theme(self, theme_name: str) -> bool:
        """Return True if a theme is registered (materialized or pending factory)."""
        return self._has_theme(theme_name)

    def _has_theme(self, theme_name: str) -> bool:
        """Check if a theme is registered (materialized or pending lazy factory)."""
        return theme_name in self._themes or theme_name in self._theme_factories

    @property
    def themes(self) -> MappingProxyType:
        """Read-only view of currently materialized themes.

        Does not materialize pending lazy factories. Use ``get_theme_names``,
        ``has_theme``, or ``get_theme_data`` instead of iterating this for
        membership or a single theme.
        """
        if not self._themes and not self._theme_factories:
            self.load_builtin_themes()
            self.load_custom_themes()
        return MappingProxyType(self._themes)
    
    def save_custom_theme(self, theme_name: str, theme_data: Dict[str, Any]) -> bool:
        """Save a custom theme to file.
        """
        self.themes_dir.mkdir(parents=True, exist_ok=True)
        
        theme_path = self.themes_dir / f"{theme_name}.json"
        try:
            import os
            import tempfile
            temp_fd, temp_path = tempfile.mkstemp(dir=str(self.themes_dir), prefix=f".theme_{theme_name}_")
            try:
                stored = dict(theme_data)
                normalize_theme_stylesheet(stored)
                with os.fdopen(temp_fd, 'w', encoding='utf-8') as f:
                    json.dump(theme_data_for_json(stored), f, indent=2, ensure_ascii=False)
                os.replace(temp_path, theme_path)
            except Exception as e:
                if os.path.exists(temp_path):
                    try:
                        os.unlink(temp_path)
                    except Exception:
                        pass
                raise e
            self._theme_factories.pop(theme_name, None)
            self._themes[theme_name] = stored
            self._sorted_names_cache = None  # Invalidate name cache
            logger.info(f"Saved custom theme: {theme_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to save theme {theme_name}: {e}")
            return False
    
    def get_theme_names(self) -> List[str]:
        """Get list of available theme names.
        
        Returns themes from the main manager since there's only one set of themes
        (modern themes that get adapted for legacy UI).
        PERF: Result is cached and invalidated when themes are added/removed.
        """
        # Ensure themes are loaded
        if not self._themes and not self._theme_factories:
            self.load_builtin_themes()
            self.load_custom_themes()
        
        if self._sorted_names_cache is None:
            # Include both materialized and pending lazy themes
            all_names = set(self._themes.keys()) | set(self._theme_factories.keys())
            self._sorted_names_cache = sorted(all_names)
        return list(self._sorted_names_cache)
    
    def get_current_theme(self) -> str:
        """Get current theme name"""
        return getattr(self, 'current_theme', '')

    def get_theme_data(self, theme_name: Optional[str] = None) -> Dict[str, Any]:
        """Get the data dict for a theme.

        Args:
            theme_name: Theme to look up.  ``None`` (default) uses the current theme.

        Returns:
            Theme data dictionary (direct reference, not a copy), or ``{}``
            if the theme is not found.
        """
        if theme_name is None:
            theme_name = self.get_current_theme()
        return self._resolve_theme(theme_name) or {}

    def is_legacy_ui(self) -> bool:
        """Whether the UI is running in legacy (classic) mode."""
        return self._use_legacy
    
    def apply_theme(
        self, theme_name: str, new_ui_enabled: Optional[bool] = None, *, persist: bool = True
    ) -> bool:
        """Apply a theme to the application
        
        Args:
            theme_name: Name of the theme to apply
            persist: Save an explicit selection and stop following system changes.
            new_ui_enabled: If False, uses classic stylesheet generator.
                          If None, checks settings_service for the flag.
        """
        # Check settings service for flag if not explicitly provided
        if new_ui_enabled is None and self.settings_service:
            try:
                new_ui_enabled = self.settings_service.get_new_ui_enabled()
            except Exception:
                # If method doesn't exist or fails, use constant default
                new_ui_enabled = QT_NEW_UI_ENABLED_BY_DEFAULT
        elif new_ui_enabled is None:
            new_ui_enabled = QT_NEW_UI_ENABLED_BY_DEFAULT
        
        # Use classic stylesheet if old UI is enabled
        if not new_ui_enabled:
            self._use_legacy = True
            
            # Ensure themes are loaded
            if not self._themes and not self._theme_factories:
                self.load_builtin_themes()
                self.load_custom_themes()
            
            # Check if theme exists
            if not self._has_theme(theme_name):
                logger.error(f"Theme '{theme_name}' not found")
                return False
            
            try:
                theme_data = self._resolve_theme(theme_name)
                
                # Default theme = system styling
                if theme_name == "default" and not theme_data.get('stylesheet', '').strip():
                    self._apply_stylesheet('')
                    self._apply_palette({})
                else:
                    # Generate classic stylesheet from theme data
                    from .ui_mode import classic_stylesheet_for
                    classic_stylesheet = classic_stylesheet_for(self, theme_data)
                    self._apply_stylesheet(classic_stylesheet)
                    self._apply_palette(theme_data.get('palette', {}))
                
                self.current_theme = theme_name
                logger.info(f"Applied theme: {theme_name} (classic_ui=True)")
                
                if persist:
                    self._save_selection(theme_name)
                return True
            except Exception as e:
                logger.error(f"Failed to apply theme {theme_name}: {e}")
                return False
        
        # Use new theme manager
        # If we were using legacy, we need to switch back to new
        if self._use_legacy:
            # Make sure new themes are loaded
            if not self._themes and not self._theme_factories:
                self.load_builtin_themes()
                self.load_custom_themes()
            logger.info("Switched to new theme manager")
        
        self._use_legacy = False
        
        # Ensure themes are loaded
        if not self._themes and not self._theme_factories:
            self.load_builtin_themes()
            self.load_custom_themes()
        
        # Check if theme exists
        if not self._has_theme(theme_name):
            logger.error(f"Theme '{theme_name}' not found")
            return False
        
        try:
            theme_data = self._resolve_theme(theme_name)
            stylesheet = theme_data.get('stylesheet', '')
            
            self._apply_stylesheet(stylesheet)
            self._apply_palette(theme_data.get('palette', {}))
            self.current_theme = theme_name
            logger.info(f"Applied theme: {theme_name} (new_ui={new_ui_enabled})")
            
            if persist:
                self._save_selection(theme_name)
            return True
        except Exception as e:
            logger.error(f"Failed to apply theme {theme_name}: {e}")
            return False
    
    def _save_selection(self, theme_name: str) -> None:
        self.follow_system_theme = False
        if self.settings_service:
            try:
                self.settings_service.save_theme_preference(theme_name)
            except Exception as exc:
                logger.warning("Failed to save theme preference: %s", exc)

    @staticmethod
    def system_theme_name(scheme: Any) -> Optional[str]:
        colors = getattr(Qt, "ColorScheme", None)
        if colors is not None:
            if scheme == colors.Dark:
                return "dark"
            if scheme == colors.Light:
                return "light"
        return None

    def detect_system_dark_mode(self) -> Optional[bool]:
        """Return None if Qt cannot determine the system appearance."""
        try:
            name = self.system_theme_name(QApplication.styleHints().colorScheme())
        except (AttributeError, RuntimeError):
            return None
        return None if name is None else name == "dark"

    def apply_auto_theme(self, saved_theme: Optional[str] = None) -> str:
        """Detect and apply the appropriate theme ('dark' or 'light').
        
        Args:
            saved_theme: If provided, use this theme instead of auto-detection

        Returns the applied theme name.
        """
        # Ensure themes are loaded
        if not self._themes and not self._theme_factories:
            self.load_builtin_themes()
            self.load_custom_themes()
        
        self.follow_system_theme = False
        # Use saved theme preference if available
        if saved_theme and self._has_theme(saved_theme):
            theme_name = saved_theme
            logger.info(f"Applying saved theme preference: {theme_name}")
        else:
            # Check for DEFAULT_THEME constant override
            try:
                from ....utils.imports import get_platforms_constants
                platform_constants = get_platforms_constants()
                default_theme = getattr(platform_constants, 'DEFAULT_THEME', '')
            except Exception:
                default_theme = ''
            
            if default_theme and self._has_theme(default_theme):
                theme_name = default_theme
                logger.info(f"Applying constant default theme override: {theme_name}")
            else:
                # Auto-detect based on system preference
                is_dark = self.detect_system_dark_mode()
                self.follow_system_theme = True
                if is_dark is None:
                    # Leave the existing palette alone until Qt reports a known scheme.
                    return self.current_theme
                theme_name = "dark" if is_dark else "light"
                logger.info(f"Applying auto-detected theme: {theme_name}")
        
        # apply_theme will automatically check settings_service for new_ui_enabled
        self.apply_theme(theme_name, persist=False)
        return theme_name
    
    def _apply_stylesheet(self, stylesheet: str):
        """Apply stylesheet to the application.
        
        If stylesheet is empty, clears any existing stylesheet to reset to system defaults.
        """
        # Always set the stylesheet (empty string clears previous styles)
        app = QApplication.instance()
        normalized = stylesheet if stylesheet else ""
        was_empty = not self._last_stylesheet
        app.setStyleSheet(normalized)
        if not normalized and not was_empty:
            self._refresh_menus_after_stylesheet_clear(app)
        self._last_stylesheet = normalized
        try:
            from .. import style_map
            invalidate = getattr(style_map, "invalidate_text_role_colors", None)
            if callable(invalidate):
                invalidate()
        except Exception:
            pass

    def _refresh_menus_after_stylesheet_clear(self, app: QApplication) -> None:
        """Force menu bars to re-polish after clearing stylesheet."""
        try:
            from ..bindings import QMenuBar
        except Exception:
            return
        
        for widget in app.allWidgets():
            if isinstance(widget, QMenuBar):
                try:
                    style = widget.style()
                    style.unpolish(widget)
                    style.polish(widget)
                    widget.updateGeometry()
                    widget.update()
                except Exception:
                    continue
    
    def _apply_palette(self, palette_data: Dict[str, Any]):
        """Apply color palette to the application.
        
        If palette_data is empty, resets to the default system palette.
        """
        app = QApplication.instance()
        
        if not palette_data:
            # Reset to initial system palette if captured, otherwise standard palette
            palette = getattr(self, '_initial_palette', app.style().standardPalette())
            app.setPalette(palette)
            return
        
        palette = create_palette_from_data(palette_data)
        app.setPalette(palette)

    @staticmethod
    def parse_hex_color(hex_color: str) -> tuple[int, int, int]:
        """Parse hex color string to RGB tuple.
        
        Args:
            hex_color: Color in hex format (e.g., '#0078d4' or '0078d4')
            
        Returns:
            RGB tuple of integers (r, g, b)
        """
        if not hex_color:
            return (0, 120, 212)
        hex_color = hex_color.lstrip('#')
        if len(hex_color) == 3:
            hex_color = ''.join(c + c for c in hex_color)
        if len(hex_color) == 6:
            try:
                return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
            except ValueError:
                pass
        return (0, 120, 212)  # Default blue fallback

    @staticmethod
    def adjust_color(hex_color: str, factor: float) -> str:
        """Adjust a hex color brightness.
        
        Args:
            hex_color: Color in hex format (e.g., '#0078d4')
            factor: Brightness adjustment. > 1 lightens, < 1 darkens
            
        Returns:
            Adjusted color in hex format
        """
        hex_color_clean = hex_color.lstrip('#')
        if len(hex_color_clean) == 3:
            hex_color_clean = ''.join(c + c for c in hex_color_clean)
        if len(hex_color_clean) == 6:
            try:
                r, g, b = tuple(int(hex_color_clean[i:i+2], 16) for i in (0, 2, 4))
                if factor > 1:
                    r = min(255, int(r + (255 - r) * (factor - 1)))
                    g = min(255, int(g + (255 - g) * (factor - 1)))
                    b = min(255, int(b + (255 - b) * (factor - 1)))
                else:
                    r = int(r * factor)
                    g = int(g * factor)
                    b = int(b * factor)
                return f"#{r:02x}{g:02x}{b:02x}"
            except ValueError:
                pass
        return hex_color

    @staticmethod
    def adjust_notification_color(hex_color: str, notification_type: Any) -> str:
        """Parse hex color and adjust hue based on notification type.
        
        Args:
            hex_color: Base highlight color in hex format
            notification_type: The notification type to adjust for (string or NotificationType enum)
            
        Returns:
            Adjusted color in hex format
        """
        # Resolve enum to its string value if needed
        type_str = notification_type
        if hasattr(notification_type, 'value'):
            type_str = notification_type.value
        if isinstance(type_str, str):
            type_str = type_str.lower()
        else:
            type_str = str(type_str).lower()
            
        r, g, b = ThemeManager.parse_hex_color(hex_color)
        
        # Adjust hue based on type
        if type_str == "success":
            r, g, b = max(0, r - 30), min(255, g + 40), max(0, b - 30)
        elif type_str == "warning":
            r, g, b = min(255, r + 80), min(255, g + 30), max(0, b - 80)
        elif type_str == "error":
            r, g, b = min(255, r + 100), max(0, g - 60), max(0, b - 60)
        elif type_str == "loading":
            r, g, b = min(255, r + 20), max(0, g - 40), min(255, b + 40)
        # info/other keeps original highlight color
        
        return f"#{r:02x}{g:02x}{b:02x}"


__all__ = [
    'ThemeManager',
    'create_palette_from_data',
    'stylesheet_from_json_value',
    'stylesheet_to_json_value',
    'normalize_theme_stylesheet',
    'theme_data_for_json',
]

