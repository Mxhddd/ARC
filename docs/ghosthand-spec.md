# GhostHand Automation Assistant Specification

## 1. Platform & System Requirements

- **Operating systems:** Windows 10 21H2+ and Windows 11 (x64).
- **User permissions:** Runs as a standard user. To handle UAC prompts, relaunch the app with elevation instead of interacting with secure desktop.
- **Display:** Multi-monitor and mixed DPI aware (100–300%). Must support high-contrast and dark mode.
- **Resource budgets:**
  - CPU-only with ≤ 15% sustained usage.
  - Memory ≤ 400 MB idle and ≤ 1 GB under load.
  - Disk footprint ≤ 300 MB including OCR data.
- **Network:** Offline by default with an optional, user-triggered manual update check toggle.

## 2. Security, Privacy & Compliance

- Operates locally; no telemetry or outbound network calls unless the user enables updates.
- Stores data in SQLite and JSON recipe files under `%LOCALAPPDATA%\GhostHand` with optional AES-GCM encryption for sensitive fields.
- Shows an overlay banner when targeting authentication or payment fields and provides a "confirm-before-submit" gate in Safe mode.
- Provides a single-click purge that erases the database, cache, and logs.
- Avoids storing credentials in the MVP; if required later, use Windows Credential Manager.
- Maintains AV/EDR friendliness: no DLL injection or cross-process code execution; relies on official UIA and SendInput APIs only.

## 3. Architecture Overview (Perceive → Plan → Act)

- **Desktop shell:** Tauri with React and Tailwind (preferred) or Electron as fallback.
- **Local service (engine):** Python 3.11 with FastAPI (or Node with Express) communicating via `http://127.0.0.1:<random_port>` and CORS limited to `app://tauri.localhost`.
- **Overlay renderer:** Transparent, click-through topmost window (`WS_EX_TRANSPARENT` + `WS_EX_LAYERED`) that draws green boxes and labels. Implemented with PySide6 or a lightweight Rust Tauri plugin.

### Perceive

- UIA via `pywinauto`/`uiautomation`.
- OCR using Tesseract (`pytesseract`).
- Vision components with OpenCV ORB or template matching.
- Optional tiny VLM (ONNX MobileCLIP/OpenCLIP) for semantic detection (feature-gated and off by default).

### Anchor Fusion

- Collects tree/text/icon/semantic anchors, producing scored candidates with geometry.
- Applies multi-anchor voting requiring at least two anchor types above thresholds.
- Implements no-click masks to block dangerous controls unless explicitly confirmed.

### Plan

- Uses an Action Graph DSL with preconditions/postconditions.
- Supports step types: find, focus, click, type, hotkey, wait_text, wait_uia, verify_text, verify_file, screenshot, copy, paste.
- Parameters allow `${invoice_id}`, `${date}`, etc., with substitution at runtime and default recipe values.
- Modes: shadow (simulate), assist (confirm each), safe (confirm risky), full (no prompts), plus a panic hotkey (`Ctrl+Alt+P`).

### Act

- Prefers UIA patterns (Invoke/Value/Selection/Grid/ExpandCollapse/Scroll) before falling back to SendInput via `pyautogui`/`pywin32`.
- Smart waits with explicit waits, timeouts, and backoff to avoid fixed sleeps.
- On failure, opens a Fix Step dialog with top candidates and screenshots; chosen updates persist anchors.

## 4. Core Modules & Responsibilities

### Recorder

- Window/region selection combining UIA handles and screen bounds.
- Captures screenshots (MSS/DXGI) and input events (`pyautogui`/`keyboard`).
- Infers steps (click/type/hotkey/wait/verify) from the event stream.
- Produces initial anchors: tree (UIA), text (OCR), icon (ORB descriptor).
- Saves draft recipes as `.ghosthand.json`.

### Anchor Extractor

- **UIA:** Query by Role/Name/AutomationId; fetch bounding rectangle and patterns.
- **OCR:** Run Tesseract with `oem=1`, `psm=6/11`; allow multi-language packs and string normalization via `rapidfuzz`.
- **Vision:** OpenCV ORB (`nfeatures≈1000` with tuned thresholds) and template matching for common icons.
- **Tiny VLM:** Optional ONNX/DirectML MobileCLIP/OpenCLIP to localize controls via text prompts.

### Anchor Fusion & Scoring

- Score formula: `score = 0.5*S_tree + 0.2*S_text + 0.2*S_icon + 0.1*S_sem + geometry_bonus(relative_to=label/last_target)`.
- Requires multi-anchor voting with at least two anchor types.
- Maintains a no-click mask to denylist dangerous actions unless explicitly confirmed.

### Action Graph DSL

- Encodes step types, preconditions, postconditions, and parameters.
- Supports operational modes with panic hotkey for immediate cancellation.

### Executor

- Prefers UIA interaction before SendInput fallback.
- Implements smart waits and error recovery through Fix Step dialog updates.

### Recipe Manager

- CRUD, search, duplicate, version, import/export `.ghosthand.json`.
- Validates schema and offers dry-run previews with overlays.

### Scheduler (MVP-lite / v0.2)

- Provides local loop execution or Windows Task Scheduler XML export.
- Runs in Assist/Safe mode by default.

### Additional Behaviors

- Near-operator search locates text boxes within N pixels of a label anchor.
- Locale packs supply label synonyms (e.g., `Save/Guardar/Speichern/Sauvegarder`).
- Configurable no-click masks (e.g., `Delete`, `Purchase`).

## 5. Data Model (SQLite)

- `recipes(id, name, version, json, created_at, updated_at)`
- `anchors(id, recipe_id, step_id, kind, data_blob, quality_score, updated_at)` where `kind ∈ {tree, text, icon, sem}`
- `runs(id, recipe_id, started_at, mode, status, duration_ms, steps_ok, steps_fail, log_path)`
- `params(id, recipe_id, key, default_value)`
- `locales(id, lang, synonyms_json)` for label synonyms
- Log files are JSONL per run capturing timestamp, step ID, candidates, selection, duration, and errors.

## 6. Performance & Reliability Targets

- Target localization < 250 ms median per step (with warm caches).
- End-to-end step < 1.0 s including waits (excluding network-bound steps).
- Repeatability ≥ 95% success across 20 unchanged runs.
- Generalization ≥ 80% success across 10 perturbed scenarios (layout shifts, synonyms, resized windows).
- Teach time ≤ 60 s for a 5-step recipe.
- OCR accuracy ≥ 90% for common UI fonts with English data and `psm=6/11`.
- Cache anchors per app keyed by process/window fingerprint to reduce latency.

## 7. UX & Accessibility Requirements

- Overlay uses high-contrast green boxes and labels; click-through by default with `Ctrl` to capture clicks for Fix Step.
- Modes: Assist (default), Safe (confirm destructive actions), Shadow (demo), Full (power users).
- Panic key (`Ctrl+Alt+P`) cancels inputs and dims overlays.
- Fix Step UX shows last screenshot, top candidate anchors, confidence, and justification (tree/text/icon hits); accepting persists updates.
- Multi-DPI support by computing scaling per monitor and normalizing coordinates using physical pixels and UIA bounds.

## 8. Packaging & Distribution

- Package Tauri/Electron app with Python engine via PyInstaller into a single folder installer.
- Optional code signing to reduce SmartScreen warnings; provide clear guidance if unsigned.
- Install to `%LOCALAPPDATA%\Programs\GhostHand\` with data under `%LOCALAPPDATA%\GhostHand\`.
- Manual downloads for updates (MVP) with future in-app "Check for updates" toggle (disabled by default).

## 9. Testing & QA Matrix

- **Functional suites:**
  - UIA-heavy apps: Notepad, Word, Excel, Edge/Chrome dialogs.
  - Vision-heavy apps: Adobe Reader toolbar, custom Electron apps with weak UIA.
  - Web portals: login (no 2FA), date filter, download buttons, table pagination.
- **Scenarios:**
  - Light/dark mode, window resizing, locale variations (e.g., `Save/Guardar/Speichern`).
  - Mixed DPI setups (laptop + external monitor).
  - High-contrast mode toggles.
  - Network slowness to validate smart waits.
- **Benchmarks:**
  - Measure per-step latency, OCR hit rate, anchor fusion confidence, and success rate across runs.
  - Track false positives on dangerous controls and ensure confirm-before-submit blocks them.

## 10. Risks & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| UI changes break flows | High | Multi-anchor voting, pre/postconditions, Fix Step UI, per-app caches |
| OCR misreads (fonts/blur) | Medium | Preprocess (grayscale, adaptive threshold, deskew); fall back to UIA; enlarge ROIs |
| Mixed DPI mis-clicks | Medium | Monitor-aware scaling; prefer UIA Invoke/Value; careful coordinate conversion |
| Anti-bot/ToS conflicts | Medium | Keep human-in-loop confirmation; avoid CAPTCHA bypass; target personal automation |
| Performance on low-end PCs | Medium | Cache anchors, reduce capture FPS, lazy-load OCR data, optional "performance mode" |
| AV false positives | Low | Avoid injection; sign builds when possible; document behavior |

## 11. Roadmap Flags (Post-MVP)

- macOS support (AX APIs via PyObjC or Swift Tauri plugin) and Linux (AT-SPI).
- Scheduler UI around Windows Task Scheduler.
- LAN recipe sharing.
- Plugin API for custom detectors (date pickers, grids).
- Tiny VLM (quantized ONNX) behind a toggle for ambiguous buttons.
- Recipe marketplace (local import/export only).

## 12. Acceptance Gate (MVP "Done" Checklist)

- Save/Export Anywhere works across Word, Excel, Adobe Reader, Edge/Chrome with ≥ 95% repeatability and ≥ 80% minor-shift success.
- Batch Rename + Portal Download scenarios shipped.
- Shadow/Assist/Safe modes plus panic key operate reliably.
- Fix Step updates anchors and improves subsequent runs.
- No outbound network activity by default; Purge All successfully clears data.
- Installers validated on Windows 10 and Windows 11 with mixed-DPI verification.

## 13. Reference Implementation Overview

The `backend/ghosthand` package provides a reference Python 3.11
implementation of the local service.  It ships with:

- A FastAPI application exposing REST endpoints for recipes, anchors,
  runs, parameters, locale packs, and anchor scoring.
- SQLAlchemy models matching the SQLite schema described in Section 6.
- Service modules for anchor fusion, action planning, execution, overlay
  rendering, scheduling, and an event recorder pipeline.
- Automated tests covering anchor scoring and core CRUD flows to help
  validate behaviour changes.

This implementation focuses on the core data flows and orchestration
logic while keeping OS-dependent automation hooks swappable via
well-defined interfaces.
