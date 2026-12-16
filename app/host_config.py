"""Explicit host/application configuration for writable paths.

Portable mode (the default) keeps settings and logs next to the inferred
install/source root from :func:`GUI.app.utils.paths.get_base_path`. Hosts that
need a user-data directory or extra plugin roots inject a :class:`HostConfig`
at bootstrap via :func:`set_host_config`.

A frozen macOS ``.app`` bundle is the one exception to the portable default:
writing inside the bundle breaks its signature and fails outright when the app
lives somewhere read-only or runs under quarantine translocation. Without an
explicit ``user_data_dir``, such a bundle uses
``~/Library/Application Support/<bundle id>`` for settings and
``~/Library/Logs/<bundle id>`` for logs (see :func:`macos_bundle_user_dirs`).
"""

from __future__ import annotations

import logging
import plistlib
import shutil
import tempfile
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from .utils.paths import get_base_path, get_plugins_dir as _legacy_plugins_dir

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_current: Optional["HostConfig"] = None
_legacy_settings_checked = False


def _bundle_identifier(contents_dir: Path) -> Optional[str]:
    """Return ``CFBundleIdentifier`` from ``Contents/Info.plist``, if readable."""
    try:
        with open(contents_dir / "Info.plist", "rb") as handle:
            value = plistlib.load(handle).get("CFBundleIdentifier")
    except Exception:
        return None
    value = str(value or "").strip()
    # The identifier becomes a single directory name under each Library root.
    if "/" in value or "\x00" in value or value in {".", ".."}:
        return None
    return value or None


def macos_bundle_user_dirs(
    platform_name: Optional[str] = None,
    frozen: Optional[bool] = None,
    executable: Optional[str] = None,
    home: Optional[Path] = None,
) -> Optional[Tuple[Path, Path]]:
    """Return ``(data_dir, logs_dir)`` for a frozen macOS ``.app``, else ``None``.

    Applies only when running frozen on macOS from ``<Name>.app/Contents/MacOS/``.
    The directory name is the bundle's ``CFBundleIdentifier`` (falling back to
    ``<Name>``), so it follows the identifier macOS already keys preferences on.

    Arguments default to the running process; pass them explicitly to evaluate
    the decision off-platform (tests).
    """
    name = (platform_name if platform_name is not None else sys.platform).lower()
    if name != "darwin":
        return None
    is_frozen = (
        frozen
        if frozen is not None
        else bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))
    )
    if not is_frozen:
        return None

    exe = Path(executable if executable is not None else sys.executable)
    macos_dir = exe.parent
    contents_dir = macos_dir.parent
    bundle_dir = contents_dir.parent
    if (
        macos_dir.name != "MacOS"
        or contents_dir.name != "Contents"
        or bundle_dir.suffix != ".app"
    ):
        return None

    folder = _bundle_identifier(contents_dir) or bundle_dir.stem
    if folder in {".", ".."}:
        folder = bundle_dir.name
    library = (home if home is not None else Path.home()) / "Library"
    return library / "Application Support" / folder, library / "Logs" / folder


def migrate_legacy_settings(legacy_file: Path, new_file: Path) -> bool:
    """Copy *legacy_file* to *new_file* once; never overwrite existing settings.

    Returns True when a copy was made. Failures are logged, not raised, so a
    broken legacy location never blocks startup.
    """
    if new_file.exists() or not legacy_file.is_file():
        return False
    try:
        new_file.parent.mkdir(parents=True, exist_ok=True)
        # Publish only a complete file. Linking instead of replacing preserves
        # settings created concurrently by another launch.
        with tempfile.TemporaryDirectory(dir=new_file.parent) as staging:
            staged = Path(staging) / new_file.name
            shutil.copyfile(legacy_file, staged)
            new_file.hardlink_to(staged)
    except FileExistsError:
        return False
    except Exception as exc:
        logger.warning(f"Could not migrate settings from {legacy_file}: {exc}")
        return False
    logger.info(f"Migrated settings from {legacy_file} to {new_file}")
    return True


@dataclass
class HostConfig:
    """Process-wide host layout: branding, data paths, and plugin roots.

    ``user_data_dir`` always wins when set. Otherwise settings and logs stay
    next to the install/source root, except in a frozen macOS ``.app`` where
    they move to the per-user Library folders (see :func:`macos_bundle_user_dirs`).
    """

    app_id: str = "gui"
    display_name: str = ""
    portable: bool = True
    user_data_dir: Optional[Path] = None
    plugin_roots: List[Path] = field(default_factory=list)

    def _macos_dirs(self) -> Optional[Tuple[Path, Path]]:
        if self.user_data_dir is not None:
            return None
        return macos_bundle_user_dirs()

    def data_dir(self) -> Path:
        """Directory for settings and other writable host files."""
        if self.user_data_dir is not None:
            return Path(self.user_data_dir)
        macos_dirs = self._macos_dirs()
        if macos_dirs is not None:
            return macos_dirs[0]
        return get_base_path()

    def settings_file(self) -> Path:
        """Path of ``settings.json``.

        In a frozen macOS bundle, a ``settings.json`` left next to the
        executable by a pre-6.1 build is copied over once on first use.
        """
        global _legacy_settings_checked
        target = self.data_dir() / "settings.json"
        if not _legacy_settings_checked and self._macos_dirs() is not None:
            _legacy_settings_checked = True
            migrate_legacy_settings(get_base_path() / "settings.json", target)
        return target

    def logs_dir(self) -> Path:
        """Directory for log files (``~/Library/Logs/<id>`` in a macOS bundle)."""
        macos_dirs = self._macos_dirs()
        if macos_dirs is not None:
            return macos_dirs[1]
        return self.data_dir() / "logs"

    def plugins_dir(self) -> Path:
        if self.plugin_roots:
            return Path(self.plugin_roots[0])
        return _legacy_plugins_dir()


def get_host_config() -> HostConfig:
    """Return the process host config, creating a portable adapter if unset."""
    global _current
    with _lock:
        if _current is None:
            _current = HostConfig()
        return _current


def set_host_config(config: Optional[HostConfig]) -> None:
    """Replace the process host config (``None`` restores the portable adapter)."""
    global _current
    with _lock:
        _current = config


__all__ = [
    "HostConfig",
    "get_host_config",
    "set_host_config",
    "macos_bundle_user_dirs",
    "migrate_legacy_settings",
]
