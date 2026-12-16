# Headless GUI tests

From the parent directory of `GUI/`, install the runtime dependencies and pytest with the CI constraints.

```bash
python -m pip install -c GUI/requirements-release.txt -r GUI/requirements.txt pytest
python -m pytest GUI/tests -q
```

From inside the GUI directory, use the shorter paths.

```bash
python -m pip install -c requirements-release.txt -r requirements.txt pytest
python -m pytest tests -q
```

These tests cover ServiceContainer DI (interface keys, no raw PluginRegistry),
final-RC daemon framing and saturated-worker cancellation, deferred close during
discovery, startup dependency blocks, configuration toggle preservation, local
stream inactivity timeouts, and tab identity across moves/removals,
services Qt-import hygiene, daemon protocol serialize/parse, LocalDaemonClient
``run_command`` / streaming drain and timeouts, plugin lifecycle (single-flight
construction, failed activation, post-unload events, identity, dependencies),
settings merge, skip-unchanged writes, future-schema handling, HostConfig paths,
tab labels vs plugin_id, overlapping-ownership lifecycle (loader signal, disable
shutdown order, daemon reader, theme custom-vs-builtin, notification unsubscribe,
thread-free daemon ping, theme apply callback, tab load error view),
PyInstaller hidden imports for dynamic UI maps, Linux Qt xcb deps (apt / dnf /
pacman detected by tool presence, not distro ID), and the current synchronous
dialog contracts. Theme JSON export stores stylesheets as line arrays and still loads
older string-form files. They do not start pkexec/sudo or require a display.

CI runs ``python -m pytest GUI/tests -q`` from `.github/workflows/build-gui.yml`.
