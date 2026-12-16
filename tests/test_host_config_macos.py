"""Frozen macOS bundles keep settings and logs out of the .app."""

from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from GUI.app import host_config
from GUI.app.host_config import (
    HostConfig,
    macos_bundle_user_dirs,
    migrate_legacy_settings,
)


def _fake_bundle(root: Path, identifier: str | None = "com.acme.tool") -> Path:
    contents = root / "Tool.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    if identifier is not None:
        with open(contents / "Info.plist", "wb") as handle:
            plistlib.dump({"CFBundleIdentifier": identifier}, handle)
    exe = contents / "MacOS" / "Tool"
    exe.write_text("")
    return exe


def test_frozen_macos_bundle_uses_library_dirs(tmp_path: Path) -> None:
    exe = _fake_bundle(tmp_path)
    home = tmp_path / "home"
    dirs = macos_bundle_user_dirs("darwin", True, str(exe), home)
    assert dirs == (
        home / "Library" / "Application Support" / "com.acme.tool",
        home / "Library" / "Logs" / "com.acme.tool",
    )


def test_missing_identifier_falls_back_to_bundle_name(tmp_path: Path) -> None:
    exe = _fake_bundle(tmp_path, identifier=None)
    home = tmp_path / "home"
    data_dir, logs_dir = macos_bundle_user_dirs("darwin", True, str(exe), home)
    assert data_dir.name == "Tool"
    assert logs_dir.name == "Tool"


@pytest.mark.parametrize(
    "platform_name, frozen",
    [("linux", True), ("win32", True), ("darwin", False)],
)
def test_other_layouts_stay_portable(tmp_path: Path, platform_name: str, frozen: bool) -> None:
    exe = _fake_bundle(tmp_path)
    assert macos_bundle_user_dirs(platform_name, frozen, str(exe), tmp_path) is None


def test_frozen_macos_outside_app_bundle_stays_portable(tmp_path: Path) -> None:
    exe = tmp_path / "dist" / "Tool"
    assert macos_bundle_user_dirs("darwin", True, str(exe), tmp_path) is None


def test_explicit_user_data_dir_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        host_config,
        "macos_bundle_user_dirs",
        lambda: (tmp_path / "support", tmp_path / "logs-lib"),
    )
    cfg = HostConfig(user_data_dir=tmp_path / "explicit")
    assert cfg.data_dir() == tmp_path / "explicit"
    assert cfg.logs_dir() == tmp_path / "explicit" / "logs"


def test_default_config_in_bundle_uses_library_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    support, logs = tmp_path / "support", tmp_path / "logs-lib"
    legacy_root = tmp_path / "bundle-macos"
    legacy_root.mkdir()
    (legacy_root / "settings.json").write_text('{"theme": "legacy"}')

    monkeypatch.setattr(host_config, "macos_bundle_user_dirs", lambda: (support, logs))
    monkeypatch.setattr(host_config, "get_base_path", lambda: legacy_root)
    monkeypatch.setattr(host_config, "_legacy_settings_checked", False)

    cfg = HostConfig()
    assert cfg.data_dir() == support
    assert cfg.logs_dir() == logs
    assert cfg.settings_file() == support / "settings.json"
    assert (support / "settings.json").read_text() == '{"theme": "legacy"}'


def test_migration_never_overwrites(tmp_path: Path) -> None:
    legacy = tmp_path / "old" / "settings.json"
    legacy.parent.mkdir()
    legacy.write_text("old")
    new = tmp_path / "new" / "settings.json"

    assert migrate_legacy_settings(legacy, new) is True
    legacy.write_text("changed")
    assert migrate_legacy_settings(legacy, new) is False
    assert new.read_text() == "old"


def test_migration_without_legacy_file_is_noop(tmp_path: Path) -> None:
    new = tmp_path / "new" / "settings.json"
    assert migrate_legacy_settings(tmp_path / "missing.json", new) is False
    assert not new.exists()


def test_failed_copy_can_be_retried(tmp_path, monkeypatch):
    old, new = tmp_path / "old", tmp_path / "new"
    old.write_text('{"theme":"blue"}')

    def interrupt(source, destination):
        destination.write_text("{")
        raise OSError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(host_config.shutil, "copyfile", interrupt)
        assert not migrate_legacy_settings(old, new)
    assert not new.exists()
    assert migrate_legacy_settings(old, new)
    assert new.read_text() == old.read_text()


def test_concurrent_migration_preserves_newer_settings(tmp_path, monkeypatch):
    old, new = tmp_path / "old", tmp_path / "new"
    old.write_text("legacy")

    def concurrent_write(source, destination):
        destination.write_text(source.read_text())
        new.write_text("newer")

    monkeypatch.setattr(host_config.shutil, "copyfile", concurrent_write)
    assert not migrate_legacy_settings(old, new)
    assert new.read_text() == "newer"


@pytest.mark.parametrize("identifier", ["/tmp/other", "../other", "..", "."])
def test_bundle_identifier_must_be_one_directory_name(tmp_path, identifier):
    exe = _fake_bundle(tmp_path, identifier)
    library = tmp_path / "Library"
    assert macos_bundle_user_dirs("darwin", True, str(exe), tmp_path) == (
        library / "Application Support" / "Tool",
        library / "Logs" / "Tool",
    )
