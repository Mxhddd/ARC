# ARC

This repository hosts the GhostHand automation assistant prototype.

## Documentation

- [GhostHand Automation Assistant Specification](docs/ghosthand-spec.md)

## Backend Local Service

The Python backend implements the local automation engine described in the
specification.  It exposes a FastAPI application with endpoints for
managing recipes, anchors, parameters, deny masks, runs, overlay control,
Fix Step diagnostics, local drafts, semantic perception, and background scheduling.

### Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
uvicorn ghosthand.main:app --reload --host 127.0.0.1 --port 8787
```

Run the test suite with:

```bash
pytest
```

### Desktop Shell (Tauri + React)

The `/desktop` folder hosts the multi-monitor aware GhostHand shell built
with Tauri, React, and Tailwind. It talks to the FastAPI backend over
`http://127.0.0.1:8787` and exposes controls for recipes, run history,
overlay toggles, Fix Step review, draft management, and scheduled jobs.

Install the JavaScript dependencies and start the application:

```bash
cd desktop
npm install
npm run tauri dev
```

For production builds run `npm run tauri build`, which will produce a
signed installer for Windows in `desktop/src-tauri/target/release/`.

### Packaging & distribution

The GhostHand engine is packaged into a standalone Windows directory using
PyInstaller.  The repo ships helper scripts that create the bundle and
stage required assets under `%LOCALAPPDATA%\GhostHand`.

```powershell
python -m pip install pyinstaller
python tools/build_engine.py
```

The script writes the distributable artefacts into `dist/ghosthand-engine`
and generates a versioned ZIP in `dist/`.  After running the Python build
invoke `npm run tauri build` to produce the desktop shell installer.  Both
payloads expect the FastAPI service to bind to `127.0.0.1` and respect the
local update toggle stored in `%LOCALAPPDATA%\GhostHand\settings.json`.

### Windows automation dependencies

For full perception and execution support install the optional desktop
extras on Windows:

```bash
pip install -e .[windows]
```

This pulls in `pywin32`, `pywinauto`, `uiautomation`, `PySide6`,
`onnxruntime`, and related packages used by the recorder, overlay renderer,
semantic perception, and scheduler.

Set `GHOSTHAND_SEMANTIC_MODEL` to the path of a Tiny VLM ONNX checkpoint to
enable semantic anchors.  The engine will otherwise fall back to multi-anchor
voting and deny-mask safety rules.
