<p align="center">
  <img src="frontend/assets/icons/logo.png" alt="AUTOLABEL" width="160">
</p>

# AUTOLABEL

Local desktop app to **download images**, **label them with AI** (Florence-2, SAM 2.1 / SAM 3.1, CLIP), and **export datasets** in training formats (YOLO, VOC, masks, RLE, panoptic).

<p align="center">
  <a href="instructions.md">Docs</a>
  ·
  <a href="https://github.com/Kirtjonin72/AUTO_LABEL/releases">Download</a>
  ·
  <a href="https://github.com/Kirtjonin72/AUTO_LABEL/issues">Issues</a>
</p>

<p align="center">
  <img src="docs/editor.jpg" alt="Editor with a segmentation mask on a race car" width="900">
</p>

- **Frontend:** Flutter (Windows / Linux / macOS) — UI, editor, project management
- **Backend:** Python (FastAPI + WebSockets at `127.0.0.1:8765`) — models, pipelines, download agent, COCO persistence

Product docs, `.env` configuration, and detailed WebSocket API: [`instructions.md`](instructions.md).

## Download (Windows)

Get the Windows installer that matches this PC from [Releases](https://github.com/Kirtjonin72/AUTO_LABEL/releases): `AUTOLABEL-Setup-Windows-GPU.exe` for an NVIDIA GPU, or `AUTOLABEL-Setup-Windows-CPU.exe` otherwise. Each installer is a thin client (~50 MB); Florence, SAM, and the matching Python runtime are downloaded on first use. See [`installer/CLIENT_README.txt`](installer/CLIENT_README.txt) for install notes.

---

## Quick start (Windows)

### 1. Backend

The normal `run_windows.ps1` flow lets Flutter launch the backend and creates a
fresh authentication token for that app launch. To start both processes
manually, give them the same non-empty token:

```powershell
$env:AUTOLABEL_BACKEND_TOKEN = "replace-with-a-long-random-development-token"

# Terminal 1, from the repository root
. .\backend\.venv\Scripts\Activate.ps1
python -m backend.main

# Terminal 2, from frontend\ (set the same environment variable there)
flutter run -d windows
```

Run `backend\setup_env.ps1` once before the first backend start. If Flutter
launches the backend itself, do not set a token: it securely generates one in
memory and passes it to Python. If `AUTOLABEL_BACKEND_TOKEN` is already
non-empty in Flutter's `Platform.environment`, Flutter reuses that value, which
makes the two-terminal workflow possible.

Create `.env` at the repo root only for optional settings (HF token, CLIP, download tuning). **Web download searches Bing Images** for real photos, scrapes the source pages of accepted images for more of the same subject, de-duplicates them with a perceptual hash and filters them with CLIP. No account or API key is needed.

See [`instructions.md`](instructions.md) for full configuration.

### 2. Frontend

```powershell
cd frontend
powershell -ExecutionPolicy Bypass -File run_windows.ps1
```

The script kills stale processes on port 8765 and runs `flutter run -d windows`. Flutter starts the backend automatically via `BackendProcessManager` if it is not already running. A separately started backend is healthy only when it uses the same token as Flutter.

**After Python changes:** restart the backend (close the app or rerun `python -m backend.main` with the shared development token). Flutter hot reload does not reload Python.

---

## Repository structure

```
AUTOLABEL/
├── .env                      # Optional config (HF token, CLIP, download tuning)
├── instructions.md           # Architecture, .env, WebSocket, user flows
├── licenses/                 # Legal text (also copied to frontend/assets/licenses/)
├── checkpoints/              # SAM weights (gitignored; sam3.1_multiplex.pt optional)
├── user_data/                # Private projects (gitignored)
│   └── projects/{id}/
│       ├── project.json
│       ├── annotations.json
│       ├── dataset_index.db
│       └── exports/
├── backend/                  # Python server + AI
└── frontend/                 # Flutter app
    ├── lib/                  # Main Dart code
    ├── assets/               # Icons, bundled licenses
    └── run_windows.ps1       # Windows dev launcher
```

---

## How frontend and backend connect

```
┌─────────────────────────────────────────────────────────────┐
│  Flutter (Provider)                                         │
│  AppStateProvider ──► WebSocketService (serialized RPC)     │
│       │                                                     │
│       └──► BackendProcessManager                            │
│              spawns backend/.venv Python -m backend.main    │
└──────────────────────────┬──────────────────────────────────┘
                           │ ws://127.0.0.1:8765/ws
                           │ GET  /health
┌──────────────────────────▼──────────────────────────────────┐
│  FastAPI (backend/server/app.py)                            │
│  dispatch_command ──► ServiceContainer                      │
│       ├── ProjectService                                    │
│       ├── AnnotationService                                 │
│       ├── PipelineService ──► AIEngineFactory               │
│       └── GlobalMiningAgent ──► SmartRetrievalPipeline      │
└─────────────────────────────────────────────────────────────┘
```

- Every protected HTTP and WebSocket request carries the per-launch token in
  `X-Autolabel-Token`; the backend binds only to loopback and rejects
  unauthorized clients and non-loopback browser origins.
- Every WebSocket request is `{request_id, command, payload}`. Direct and
  streamed response envelopes echo that `request_id`; errors use stable
  `{type: "error", code, message, request_id}` envelopes.
- **Persistent socket:** editor commands (`load_dataset`, brush, SAM, projects…). One in-flight request at a time.
- **Ephemeral sockets:** each `run_agent`, `run_pipeline`, or model download opens a new connection for streaming progress events.

## Security and resource boundaries

- Project IDs are exactly 12 lowercase hexadecimal characters. Request-supplied
  file names must be basenames, and canonical child paths must remain beneath
  their allowed root, including after symlink resolution.
- Remote image resolution accepts only HTTP(S), resolves DNS to public
  addresses, validates every redirect (at most 10), streams to disk, and
  removes partial files on failure. `MINING_MAX_DOWNLOAD_BYTES` defaults to
  50 MiB and `MINING_DOWNLOAD_TIMEOUT` to 20 seconds (minimum 5).
- WebSocket messages are capped by `WEBSOCKET_MAX_MESSAGE_BYTES` (1 MiB
  default, 1 KiB minimum). Dataset pages are capped at 500 records; brush masks
  at 32,768 pixels per side and 100,000,000 pixels total.
- Only one resource-intensive agent, pipeline, or model-download job may run at
  once; competing work receives `JOB_BUSY`.
- Thin-release runtime ZIPs are checked against manifest SHA-256 values before
  extraction. The canonical backend executable is checked against its own
  manifest hash after installation and again before every launch.
- Python 3.12 dependencies are pinned in `backend/requirements*.txt` and
  constrained together by `backend/constraints.txt`. PyTorch/torchvision and
  Windows Triton stay platform-specific and are installed separately.

---

## Frontend (`frontend/lib/`)

### Entry point

| File | Role |
|------|------|
| `main.dart` | `runApp(AutolabelApp)` |
| `app.dart` | `MaterialApp`, dark theme, creates and disposes `AppStateProvider` |
| `ui/screens/home_screen.dart` | `NavigationRail` with 4 workspaces; calls `bootstrap()` on startup |

### `core/` — global constants and utilities

| File | Role |
|------|------|
| `constants.dart` | WS URL, SAM models, pipeline modes, export formats, `datasetPageSize` (500) |
| `editor_theme.dart` | Colors, typography, Label Studio–style `ThemeData` |
| `project_paths.dart` | Locates repo root, Python venv, `main.py`, backend log |

### `models/` — immutable data types

JSON ↔ Dart models for projects, annotations, agent progress, etc.

| File | Contents |
|------|----------|
| `autolabel_project.dart` | Project: id, folders, bbox/segmentation mode |
| `label_annotation.dart` | COCO box or polygon on the client |
| `dataset_image.dart` | Manifest entry (name, labeled, index) |
| `engine_config.dart` | Segmentation model, device, dtype |
| `agent_progress.dart` | Mining / labeling / error phases |
| `app_workspace.dart` | Enum: Projects, Create, Editor, Tools |

### `providers/` — global state

| File | Role |
|------|------|
| `app_state_provider.dart` | **App hub** (~2900 lines): active workspace, project, editor, agent, export, undo/redo, grid, dataset page queue, optimistic delete, etc. |

Main `AppStateProvider` responsibilities:

- Bootstrap: backend health, project list, WS reconnect
- Project CRUD and editor open
- Lazy dataset pagination + annotation cache (LRU 64)
- Editor tools: SAM click, brush, eraser, bbox, categories
- Create Dataset: agent, label-folder pipeline, stop download
- On-demand export sync

### `services/` — I/O and processes

| File | Role |
|------|------|
| `local_backend_auth.dart` | Per-launch token selection/generation and random request IDs |
| `websocket_service.dart` | Authenticated WS client: correlated RPC plus one-job streaming connections |
| `backend_process_manager.dart` | Start/stop Python, poll `/health`, write log, free port 8765 |
| `runtime_bootstrap_service.dart` | Download, safe extraction, and package/executable SHA-256 verification |
| `folder_picker_service.dart` | Native folder picker dialogs |

### `ui/workspaces/` — main screens

| File | Workspace |
|------|-----------|
| `projects_workspace.dart` | Project grid, create/open/delete |
| `create_dataset_workspace.dart` | Download / Label folder modes; responsive layout |
| `editor_workspace.dart` | Labeling editor container |
| `tools_workspace.dart` | Placeholder for future utilities |
| `legal_workspace.dart` / `licenses_screen.dart` | Legal notices and bundled third-party licenses |

### `ui/editor/` — image editor

| File | Role |
|------|------|
| `easy_label_editor.dart` | Main layout: sidebar, canvas, bottom bar, keyboard shortcuts |
| `label_canvas.dart` | Image + overlays; zoom/pan/draw gestures |
| `grid_explorer_page.dart` | Fullscreen grid, sorting, prefetch, delete |
| `editor_tool_rail.dart` | SAM / brush / bbox / eraser |
| `confirm_delete_image.dart` | Confirm delete image dialog |
| `delete_image_button.dart` | Reusable delete button |

### `ui/painters/` — GPU rendering

| File | Role |
|------|------|
| `annotation_overlay_painter.dart` | Draws boxes and polygons |
| `annotation_path_cache.dart` | `Path` cache for large polygons |
| `brush_stroke_painter.dart` | Brush preview |

### `ui/widgets/` — reusable components

| Widget | Use |
|--------|-----|
| `agent_control_panel.dart` | Agent: auto-labeling, prompt, sources, N, output folder, Stop |
| `label_folder_panel.dart` | Label an existing folder |
| `engine_config_panel.dart` | SAM model + pipeline mode |
| `export_format_panel.dart` | Format checkboxes + expandable help |
| `export_labels_button.dart` | Export labels / Update labels |
| `pipeline_prompt_fields.dart` | Prompt fields per pipeline |
| `label_with_info_row.dart` | Label row + ⓘ (YOLO TXT pattern) |
| `prompt_field.dart` | TextField with floating label |
| `progress_panel.dart` | Agent/pipeline progress bar |
| `create_project_dialog.dart` | Create project + grid cards |
| `project_settings_dialog.dart` | Folders, cover image |
| `sam_model_selector.dart` | SAM 2.x dropdown in editor |

### `utils/`

| File | Role |
|------|------|
| `annotation_hit_test.dart` | Box/polygon hit test under cursor (eraser) |

---

## Backend (`backend/`)

### Entry point

| File | Role |
|------|------|
| `main.py` | Uvicorn, logging, faulthandler → `logs/crash.log` |
| `config.py` | HOST/PORT, `user_data/` paths, `.env` variables |
| `server/app.py` | FastAPI + WebSocket endpoint `/ws` |
| `server/ws_handlers.py` | Command router → services |
| `server/service_container.py` | Lazy init: avoids importing torch until needed |

### `services/` — business logic

| Module | Role |
|--------|------|
| `project_service.py` | Project CRUD, cover, fast stats via SQLite |
| `annotation_service.py` | COCO load/save, brush/SAM/bbox, delete image, export sync, in-memory sessions |
| `annotation_store.py` | ~2s debounce when saving `annotations.json` (compact JSON) |
| `dataset_index.py` | SQLite `dataset_index.db`: paginated manifest, counts, incremental delete |
| `dataset_paths.py` | Resolves project vs legacy folder paths |
| `image_paths.py` | Picks `images/` vs root based on where more files live |
| `annotation_mode.py` | Bbox vs segmentation mode in COCO metadata |
| `project_storage.py` | Read/write `project.json` |
| `pipeline_service.py` | Orchestrates batch pipelines (detection/instance/semantic/panoptic) |
| `agent_service.py` | Mining agent: retrieval → CLIP → download → optional label |
| `types.py` | Request dataclasses (pipeline, agent) |

### `ai/` — models and tasks

| Module | Role |
|--------|------|
| `factory.py` | `AIEngineFactory`: lazy load Florence / SAM2 / SAM3, free VRAM |
| `registry.py` | Normalized model IDs |
| `types.py` | `EngineConfig` |
| `loaders/florence.py` | Load Florence-2 |
| `loaders/sam2.py` | Load an explicitly installed SAM 2.1 checkpoint |
| `loaders/sam3.py` | Load SAM 3.1 (`checkpoints/sam3.1_multiplex.pt`) |
| `florence_tasks.py` | Grounding, caption, VQA |
| `sam2_tasks.py` | Masks from boxes or points |
| `sam3_tasks.py` | Masks from text |
| `segmentation_tasks.py` | Shared segmentation helpers |
| `pipelines/prompt_segmentation.py` | Instance and semantic pipelines with their shared prompt-segmentation loop |
| `masks.py` | Contours, polygons, mask operations |
| `sam3_platform.py` | Platform detection / SAM3 paths |

### `pipelines/` — batch labeling

| Module | Mode |
|--------|------|
| `detection.py` | Florence-2 boxes only |
| `prompt_segmentation.py` | Instances (SAM2 boxes or SAM3 text) and per-pixel semantic classes |
| `panoptic.py` | Things + stuff, conflict matrix |
| `detection_prompts.py` / `prompts.py` | Prompts per mode |
| `io.py` | Read images, numbering, video frames (backend only) |

### `retrieval/` — download agent

| Module | Role |
|--------|------|
| `pipeline.py` | `WebImagePipeline`: search → download → normalize → dedup → CLIP until N, then scrape accepted images' pages for more |
| `clip_scorer.py` | CLIP similarity vs prompt, with negatives (drawings, logos, screenshots, maps…) |
| `image_quality.py` | Minimum size, JPEG normalization, degenerate-image check, dHash duplicates |
| `web/search.py` | Bing Images (Chrome TLS via `primp`), query variants, reciprocal rank fusion |
| `web/html_images.py` | Page image extraction: srcset/lazy/`<picture>`/og:image, boilerplate skipped |
| `web/fetch.py` | SSRF-safe downloads: DNS pinning, byte sniffing, retries, per-host limits, robots.txt |
| `web/urls.py` | Candidate model, URL normalization for dedup, icon/logo filter |

### `export/` — training formats

| Module | Format |
|--------|--------|
| `coco_builder.py` | Read/write COCO JSON (compact by default) |
| `dispatcher.py` | `sync_exports`: generates all selected formats |
| `registry.py` | Format IDs, pipeline defaults, on-disk cleanup |
| `yolo.py` / `yolo_import.py` | Export / import YOLO TXT |
| `voc.py` | Pascal VOC XML |
| `semantic_png.py` | Indexed PNG + preview |
| `rle.py` | RLE JSON |
| `panoptic_coco.py` | Panoptic COCO |
| `raster.py` | Rasterize polygons ↔ masks (brush/eraser) |

### `utils/`

| Module | Role |
|--------|------|
| `ai_executor.py` | Runs inference in thread pool (does not block event loop) |
| `image_io.py` | List images, directory stats, fingerprints |
| `coords.py` | Coordinate normalization |
| `path_safety.py` | Project ID, basename, canonical containment, and path comparison checks |

Security/refactor coverage lives in `backend/tests/test_local_auth_and_envelopes.py`,
`test_path_safety.py`, `test_project_service_security.py`,
`test_network_resource_hardening.py`, and `test_refactor_helpers.py`; Flutter
coverage includes `local_backend_auth_test.dart`,
`ephemeral_websocket_stream_test.dart`, and runtime bootstrap tests.

Repository-wide Python/Dart import and reference review found no dead source or
platform modules. Therefore no source or platform files were removed.

---

## Typical data flows

### Open project and label

1. UI: `ProjectsWorkspace` → `AppStateProvider.openProject()`
2. WS: `load_dataset` (500-image pages) → `AnnotationService`
3. Backend reuses fresh `dataset_index.db`; loads `annotations.json`
4. UI shows editor; per-image annotations via `get_image_annotations` (lazy)
5. Brush/SAM/bbox → WS → `AnnotationService._save_edits` → debounced COCO
6. User clicks **Export labels** → `sync_exports` → YOLO/VOC/mask folders…

### Download images with agent

1. UI: `AgentControlPanel` → `runAgent()` (ephemeral socket)
2. `GlobalMiningAgent` → `SmartRetrievalPipeline` + CLIP
3. Images saved to project folder; manifest synced
4. If auto-label ON → `PipelineService` batch labels
5. UI opens Editor when done

### Delete image (optimistic)

1. UI removes image immediately (`deleteDatasetImageAt`)
2. WS: `delete_dataset_image` → unlink file, COCO, SQLite index, export sidecars
3. On error → UI reverts state

---

## On-disk data

| Path | Contents |
|------|----------|
| `user_data/projects/{id}/annotations.json` | COCO source of truth (always private in project mode) |
| `user_data/projects/{id}/dataset_index.db` | SQLite manifest (fast with 100k+ images) |
| `user_data/projects/{id}/project.json` | Metadata, folder paths, annotation mode |
| User images folder | Pixels only; linked in project.json |
| User export folder | YOLO, VOC, masks… generated on demand |

---

## Useful scripts

| Script | Description |
|--------|-------------|
| `backend/setup_env.ps1` | Create venv, install deps, optional SAM3 |
| `backend/download_sam3_checkpoint.py` | Download `sam3.1_multiplex.pt` with `HF_TOKEN` |
| `frontend/run_windows.ps1` | Dev: kill port 8765 + `flutter run` |
| `frontend/install_flutter.ps1` | Install Flutter SDK |
| `frontend/flutter.ps1` | Local wrapper for `flutter` |

---

## Navigate the code by task

| I want to change… | Start here… |
|-------------------|-------------|
| Editor UI / hotkeys | `frontend/lib/ui/editor/easy_label_editor.dart` |
| Global state / WS flows | `frontend/lib/providers/app_state_provider.dart` |
| WebSocket commands | `backend/server/ws_handlers.py` |
| Save annotations / brush | `backend/services/annotation_service.py` |
| Download agent / Stop | `backend/services/agent_service.py` + `retrieval/pipeline.py` |
| Auto-label pipeline | `backend/pipelines/` + `pipeline_service.py` |
| Export YOLO/VOC/… | `backend/export/` |
| VRAM models | `backend/ai/factory.py` |
| Projects / index DB | `backend/services/project_service.py` + `dataset_index.py` |
| UI theme / colors | `frontend/lib/core/editor_theme.dart` |
| Environment config | `.env` + `backend/config.py` |

---

## Licenses

- App code: see repository
- Third-party models: [`licenses/THIRD_PARTY_NOTICES.md`](licenses/THIRD_PARTY_NOTICES.md)
- SAM 3.1: [`licenses/SAM-LICENSE.txt`](licenses/SAM-LICENSE.txt)

---

## More documentation

- [`instructions.md`](instructions.md) — full architecture, `.env` table, WebSocket API, known limitations
