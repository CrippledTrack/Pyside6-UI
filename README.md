# Basic UI Application (Pyside6-UI)

Reusable Qt application framework with toolkit-neutral plugin contracts. This package is the `GUI/` git submodule ([Pyside6-UI](https://github.com/CrippledTrack/Pyside6-UI)).


Host apps may supply branding and plugins via an optional `app_plugins/` or `platforms/` tree next to `GUI/`. Those directories are **host integration**, not part of this framework.

For architecture, plugins, and generated API reference, use the [MkDocs site](#documentation) under `docs/`. This README is run/build only.

---

## How to run

**1. From the project root (with a `main.py` next to `GUI/`)**

- Windows (PowerShell): `py main.py`
- Linux/macOS: `python3 main.py`

Run from the directory that contains `main.py` and `GUI/`.

**2. As a module (no `main.py` required)**

```bash
python3 -m GUI    # Windows: py -m GUI
```

**3. Standalone (only the `GUI/` folder)**

```bash
cd GUI
python3 run.py    # Windows: py run.py
```

`run.py` adds the parent of `GUI/` to the path so the package imports. Optional: `run.py --dev` (enables runtime dev mode, which loads sample plugins under `GUI/plugins/`). On Linux, only the explicit `run.py --skip-qt-deps` flag skips the Qt xcb system-package check/install (`--dev` alone never bypasses it; you may chain both, e.g. `run.py --dev --skip-qt-deps`).

### Minimal `main.py` (option 1)

```
your-project/
  main.py
  GUI/
```

```python
import sys
from GUI.app.app import run

if __name__ == "__main__":
    raise SystemExit(run(sys.argv))
```

## Install dependencies

Run the following commands from the GUI directory using an activated virtual environment. The same files work on Linux, macOS, and Windows. Pip installs `pywin32` only on Windows.

| File | Purpose |
|---|---|
| `requirements.txt` | Run the application from source with PySide6 and psutil. |
| `requirements-build.txt` | Add PyInstaller for packaging. |
| `requirements-release.txt` | Constrain versions for CI tests and release builds. Use with `-c`. |
| `requirements-docs.txt` | Build the documentation independently of the Qt environment. |

Create and activate a virtual environment on Windows using PowerShell.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

On Linux or macOS, use the following commands.

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the runtime dependencies and start the application.

```bash
python -m pip install -r requirements.txt
python run.py
```

## Build a standalone binary (PyInstaller)

For a development build, install the runtime and packaging dependencies together.

```bash
python -m pip install -r requirements.txt -r requirements-build.txt
python scripts/build.py
```

To match the release jobs, use Python 3.12 and apply the version constraints during installation.

```bash
python -m pip install -c requirements-release.txt -r requirements.txt -r requirements-build.txt
python scripts/build.py --clean
```

The standalone entry point is `run.py`. From the parent directory, use `python GUI/scripts/build.py`. See `python scripts/build.py --help` for build options.

### macOS bundles

The build produces `dist/<Name>.app` (always one-directory; PyInstaller is deprecating one-file windowed bundles). After PyInstaller runs, the script patches `Info.plist` with the version, display name and OS floor, then re-applies and verifies the **ad-hoc** signature. A missing bundle, metadata error, or failed signature check stops the windowed build.

- Pass `--bundle-identifier com.yourcompany.yourapp` (or set `BUNDLE_IDENTIFIER` in host constants) instead of shipping the derived `com.example.*` placeholder. macOS keys preferences and permission grants off this value.
- `--icon` needs a `.icns` file on macOS; other formats are skipped with a warning.
- The bundle is ad-hoc signed and **not notarized**, so a copy downloaded from a release is quarantined. Clear it with `xattr -dr com.apple.quarantine <Name>.app`, or right-click → Open once.
- Archive the bundle with `ditto -c -k --sequesterRsrc --keepParent <Name>.app <Name>.zip`. Plain `zip -r` and GitHub's `upload-artifact` both drop symlinks and executable bits, which corrupts `Contents/Frameworks` and `Python.framework`.
- Only the runner's own architecture is built, because PySide6 does not reliably publish `universal2` wheels. CI releases an Apple-silicon bundle.
- A frozen `.app` keeps its writable files outside the bundle: `settings.json` goes in `~/Library/Application Support/<bundle id>/` and logs go in `~/Library/Logs/<bundle id>/`. A `settings.json` that an older build left next to the executable is copied over once. Hosts that inject a `HostConfig` with `user_data_dir` keep full control.

## Host plugin directories

When the **parent** of `GUI/` contains an `app_plugins` or `platforms` tree that looks like this framework’s plugin layout (`constants.py`, `core_plugins.py`, and/or `linux/` / `windows/`), the app loads constants and plugins from there. That supports test-bed or product hosts without forking the submodule.

If the parent has an unrelated folder with those names, do not run standalone from that location.

Sample plugins in `GUI/plugins/` are framework examples (loaded when runtime `is_dev_mode()` is on and the build is not frozen; force off with `GUI_LOAD_SAMPLE_PLUGINS=0`).

## Troubleshooting

`ModuleNotFoundError: No module named 'GUI'`:

- With `main.py` or `python -m GUI`: run from the directory that contains `GUI/`.
- Standalone: run `python run.py` from inside `GUI/`.

## Classic vs modern Qt UI

Leave `theme` in settings and `DEFAULT_THEME` in host constants blank to follow the system appearance. Only Light and Dark reports trigger a switch. Unknown leaves the current appearance unchanged. An existing saved theme stays fixed.

Themes live under `app/ui/qt/themes/` (not a top-level `themes/` package).

- **Modern UI** — per-theme stylesheets in `builtin_themes/` (`new_ui` in settings).
- **Classic UI** — still supported; prefer `GUI.app.ui.qt.themes.ui_mode` (`is_classic_ui`, `classic_stylesheet_for`).

## Plugin widget toolkit

Import Qt widgets from leaf modules under `app/ui/qt/widgets/` (the package `__init__` does not re-export). Optional helpers: `ProgressIndicator`, `StreamOutputPanel`, `LoadingOverlay`, `CardSection`, `HorizontalCard`, `InfoCard`. Prefer `GUI.app.ui.definitions` for backend-neutral chrome when writing plugins.

## Documentation

Generated with MkDocs + mkdocstrings (`docs/`, `mkdocs.yml`). Update **docstrings** and those pages when the API changes—do not maintain a parallel hand-written API reference here.

```bash
cd GUI
python -m pip install -r requirements-docs.txt
python -m mkdocs serve    # local preview
python -m mkdocs build    # writes site/ (gitignored)
```
