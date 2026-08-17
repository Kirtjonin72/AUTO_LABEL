# Codebase guide — AUTOLABEL

English documentation of **what each file and module does** in the active project (Flutter + Python).  
Does not cover legacy root scripts (`video_to_coco.py`, etc.) or `.venv` dependencies.

---

## Layout

```
AUTOLABEL/
├── frontend/lib/     → Desktop app (Flutter + Provider)
├── backend/          → Local FastAPI + WebSocket server (AI, agent, annotations)
├── user_data/        → User data (projects, .env, checkpoints)
└── docs/             → This guide
```

**General flow:** Flutter starts the Python backend, connects to
`127.0.0.1:8765`, and sends authenticated, correlated commands (label, edit,
download images, install models). The normal launch creates one in-memory
backend token; manual development can supply the same token to both processes.

---

## Frontend (`frontend/lib/`)

### Entry and app

| File | Purpose |
|------|---------|
| `main.dart` | Entry point: initializes Flutter and runs `AutolabelApp`. |
| `app.dart` | Root widget: creates `AppStateProvider`, dark theme, `HomeScreen`. Shuts down backend on dispose. |

### Global state

| File | Purpose |
|------|---------|
| `providers/app_state_provider.dart` | **UI brain.** Single `ChangeNotifier` for projects, active tab, AI engine config, prompts, web download, model install, editor (images, annotations, SAM, brush, undo), agent and pipeline. Talks to backend via `BackendWebSocketService`. |

**Internal sections of `AppStateProvider`:**

- **Bootstrap** — `bootstrap()`, `_startBackend()`: start Python runtime, wait for `/health`, connect WebSocket.
- **Models** — `refreshModelStatus`, `installModel`, `uninstallModel`: Models tab.
- **Create** — prompts, pipeline, web sources, `runAgent()`, `runLabelFolder()`.
- **Projects** — list, open, create, delete projects in `user_data`.
- **Editor** — paginated dataset, annotations, SAM click, box, brush, categories, export sync.
- **Grid explorer** — sort, scroll, image page prefetch.

### Core (shared utilities)

| File | Purpose |
|------|---------|
| `core/constants.dart` | Backend URLs, SAM model lists, pipeline modes, export formats (YOLO, VOC, etc.). |
| `core/project_paths.dart` | Install paths, `user_data`, logs, user-facing hints. |
| `core/editor_theme.dart` | Colors, typography, dark editor `ThemeData`. |
| `core/prompt_text.dart` | Normalizes class/prompt names (trim, spacing). Mirrors backend. |
| `core/category_colors.dart` | Hex palette per category. Synced with backend. |

### Data models (DTOs)

| File | Purpose |
|------|---------|
| `models/app_workspace.dart` | Tab enum: Projects, Create, Editor, Models, Tools, Controls, Legal. |
| `models/autolabel_project.dart` | Project metadata (name, folders, pipeline mode). |
| `models/engine_config.dart` | Active detection + segmentation + device in backend. |
| `models/model_install_status.dart` | Model row state on Models tab (installed, downloading, size). |
| `models/dataset_image.dart` | One dataset image with path and index. |
| `models/dataset_catalog.dart` | Paginated dataset index (total, pages). |
| `models/dataset_image_source.dart` | Image source: web or local folder. |
| `models/label_annotation.dart` | Annotation: bbox, RLE mask, category, id. |
| `models/editor_category.dart` | Thing/stuff category in editor. |
| `models/agent_progress.dart` | Download agent phase and progress. |
| `models/retrieval_source.dart` | Selectable web source (Wikimedia, etc.). |
| `models/grid_explorer_sort.dart` | Grid explorer sort order. |
| `models/runtime_manifest.dart` | Downloadable runtime manifest (CPU/CUDA). |

### Services

| File | Purpose |
|------|---------|
| `services/backend_process_manager.dart` | Spawns and monitors Python (`python -m backend.main`). |
| `services/local_backend_auth.dart` | Reuses `AUTOLABEL_BACKEND_TOKEN` from `Platform.environment`, or generates a secure per-launch token; creates request IDs. |
| `services/websocket_service.dart` | Authenticated WebSocket client: correlated request/response RPC + one-off job streams (agent, pipeline, model download). |
| `services/runtime_bootstrap_service.dart` | Downloads/safely extracts packaged runtimes and verifies archive and executable SHA-256 hashes. |
| `services/gpu_detection_service.dart` | Detects NVIDIA GPU for CUDA runtime selection. |
| `services/folder_picker_service.dart` | Native folder picker dialogs. |

### Screens

| File | Purpose |
|------|---------|
| `ui/screens/home_screen.dart` | Main layout: navigation rail + active workspace. |
| `ui/screens/licenses_screen.dart` | Third-party license list (from assets). |

### Workspaces (tabs)

| File | Purpose |
|------|---------|
| `ui/workspaces/projects_workspace.dart` | List/open projects; create/edit/delete. |
| `ui/workspaces/create_dataset_workspace.dart` | Web download + folder labeling; control panel. |
| `ui/workspaces/editor_workspace.dart` | Label editor container. |
| `ui/workspaces/models_workspace.dart` | Models tab: install/uninstall AI models. |
| `ui/workspaces/controls_workspace.dart` | Keyboard shortcuts and canvas guide. |
| `ui/workspaces/tools_workspace.dart` | “Coming soon” utilities placeholder. |
| `ui/workspaces/legal_workspace.dart` | Legal links and licenses screen. |

### Editor

| File | Purpose |
|------|---------|
| `ui/editor/easy_label_editor.dart` | Main editor: canvas, tool bar, thing/stuff prompts, export. |
| `ui/editor/editor_tool_rail.dart` | Side rail: SAM, brush, box, eraser. |
| `ui/editor/grid_explorer_page.dart` | Grid view of all images. |
| `ui/editor/category_color_picker.dart` | Per-category color picker. |
| `ui/editor/confirm_delete_image.dart` | Confirm delete image dialog. |
| `ui/editor/delete_image_button.dart` | Delete current image button. |

### Reusable widgets

| File | Purpose |
|------|---------|
| `ui/widgets/dataset_control_panel.dart` | Create panel: Wikimedia email, sources, prompts, model, export. |
| `ui/widgets/engine_config_panel.dart` | SAM model selector on Create. |
| `ui/widgets/sam_model_selector.dart` | SAM dropdown in editor (SAM 2 only). |
| `ui/widgets/model_manager_list.dart` | Install/Uninstall list per model category. |
| `ui/widgets/manage_models_link.dart` | “Manage models →” link + “(not installed)” suffixes. |
| `ui/widgets/mining_contact_field.dart` | Required Wikimedia contact email field. |
| `ui/widgets/export_format_panel.dart` | YOLO/VOC/etc. format checkboxes. |
| `ui/widgets/export_labels_button.dart` | Export/sync labels to disk button. |
| `ui/widgets/retrieval_source_selector.dart` | Reorderable web source list. |
| `ui/widgets/pipeline_prompt_fields.dart` | Prompt fields by pipeline mode. |
| `ui/widgets/prompt_field.dart` | Text field with counter. |
| `ui/widgets/prompt_help_text.dart` | Help copy for thing/stuff prompts. |
| `ui/widgets/progress_panel.dart` | Agent progress bar. |
| `ui/widgets/active_project_banner.dart` | Open project banner. |
| `ui/widgets/create_project_dialog.dart` | New project dialog. |
| `ui/widgets/project_settings_dialog.dart` | Edit project paths and name. |
| `ui/widgets/project_cover_image.dart` | Project cover thumbnail. |
| `ui/widgets/controls_reference.dart` | Visual keyboard shortcut reference. |
| `ui/widgets/label_canvas.dart` | Interactive canvas: zoom, pan, draw annotations. |
| `ui/widgets/label_with_info_row.dart` | Title row + expandable info button. |
| `ui/widgets/info_callout.dart` | Help text callout box. |
| `ui/widgets/prompt_info_button.dart` | (i) button for prompt help. |
| `ui/widgets/editor_dropdown.dart` | Styled editor dropdown. |

### Painters and UI utils

| File | Purpose |
|------|---------|
| `ui/painters/annotation_overlay_painter.dart` | Draws bboxes and masks over the image. |
| `ui/painters/annotation_path_cache.dart` | SVG path cache for masks (performance). |
| `ui/painters/brush_stroke_painter.dart` | Brush stroke preview. |
| `utils/annotation_hit_test.dart` | Hit-test which annotation is under the cursor. |

---

## Backend (`backend/`)

### Entry and configuration

| File | Purpose |
|------|---------|
| `main.py` | Starts Uvicorn; logging and crash handler. |
| `config.py` | Env vars: host, port, checkpoint paths, HF models, CLIP, User-Agent. |
| `runtime_paths.py` | Dev vs packaged install; log and data paths. |

### Server

| File | Purpose |
|------|---------|
| `server/app.py` | FastAPI app: local token auth (loopback-only origins), `/health`, mining contact, WebSocket `/ws`. |
| `server/ws_handlers.py` | **WebSocket command router.** Dispatches engine, projects, annotations, streaming (agent, pipeline, model download). |
| `server/service_container.py` | DI container: AI factory, project, annotation, agent, pipeline services. |

**Main WebSocket commands:**

- `list_models`, `download_model`, `uninstall_model` — model manager
- `run_agent`, `run_pipeline` — progress streaming
- `load_dataset`, `update_annotation`, `sam_point_mask` — editor
- `list_projects`, `create_project`, … — projects

### AI — registry and factory

| File | Purpose |
|------|---------|
| `ai/registry.py` | SAM2, SAM3, Florence specs (ids, checkpoints, configs). |
| `ai/factory.py` | `AIEngineFactory`: lazy load/unload models in VRAM from config. |
| `ai/types.py` | Shared AI engine types. |
| `ai/model_errors.py` | `ModelNotInstalledError` when model missing (no auto-download). |
| `ai/model_catalog.py` | List models, detect installed, explicit download/uninstall. |
| `ai/masks.py` | Mask conversion utilities. |

### AI — loaders (download and VRAM load)

| File | Purpose |
|------|---------|
| `ai/loaders/sam2.py` | SAM 2.1 checkpoint: require/download, predictor handle. |
| `ai/loaders/sam3.py` | SAM 3.1 checkpoint from Hugging Face. |
| `ai/loaders/florence.py` | Florence-2 detection and grounding (only if installed). |

### AI — per-model tasks

| File | Purpose |
|------|---------|
| `ai/sam2_tasks.py` | SAM2 segmentation: points, boxes, masks from Florence boxes. |
| `ai/sam3_tasks.py` | SAM3: text prompts, points, reusable image state. |
| `ai/florence_tasks.py` | Florence phrase grounding → detections. |
| `ai/segmentation_tasks.py` | Orchestrates instance/semantic/panoptic (SAM2+Florence or SAM3). |
| `ai/sam3_platform.py` | SAM3 platform/build compatibility. |

### Business services

| File | Purpose |
|------|---------|
| `services/agent_service.py` | Web download agent: search, CLIP filter, optional labeling. |
| `services/pipeline_service.py` | Labels a folder with the configured pipeline. |
| `services/annotation_service.py` | Annotation CRUD, dataset, categories, brush masks, safe image resolution and manifest sync. |
| `services/annotation_store.py` | JSON persistence of per-image annotations. |
| `services/project_service.py` | Project CRUD in `user_data/projects/`. |
| `services/project_storage.py` | Read/write `project.json`. |
| `services/dataset_index.py` | Paginated image index. |
| `services/dataset_paths.py` | Resolves project images/export paths. |
| `services/image_paths.py` | Image path utilities. |
| `services/mining_contact.py` | Wikimedia contact email in `user_data/.env`. |
| `services/pipeline_mode.py` | Normalizes pipeline mode (detection/instance/…). |
| `services/annotation_mode.py` | Bbox vs segmentation. |
| `services/category_colors.py` | Category colors (sync with Flutter). |
| `services/panoptic_categories.py` | Splits thing vs stuff categories. |
| `services/types.py` | Internal request/response dataclasses. |

### Labeling pipelines

| File | Purpose |
|------|---------|
| `pipelines/detection.py` | Florence-2 boxes only. |
| `pipelines/panoptic.py` | Combines stuff + things into panoptic layers. |
| `pipelines/categories.py` | Parses prompts → categories with ids. |
| `pipelines/prompts.py` | Class name normalization. |
| `pipelines/detection_prompts.py` | Florence prompt construction. |
| `pipelines/prompt_segmentation.py` | Instance and semantic pipelines plus their shared prompt-segmentation loop. |
| `pipelines/io.py` | Image I/O for pipelines. |

### Label export

| File | Purpose |
|------|---------|
| `export/dispatcher.py` | Picks exporter for requested format. |
| `export/registry.py` | Available format registry. |
| `export/yolo.py` | YOLO TXT export (+ import). |
| `export/voc.py` | Pascal VOC XML. |
| `export/semantic_png.py` | Semantic map PNG. |
| `export/rle.py` | RLE mask JSON. |
| `export/panoptic_coco.py` | Panoptic COCO. |
| `export/coco_builder.py`, `coco_helpers.py` | COCO utilities. |
| `export/raster.py` | Mask rasterization. |
| `export/yolo_import.py` | Import existing YOLO. |

### Web retrieval

| File | Purpose |
|------|---------|
| `retrieval/registry.py` | Available sources and UI metadata. |
| `retrieval/pipeline.py` | Search → download → validation pipeline. |
| `retrieval/validator.py` | Filters candidates (size, aspect ratio, duplicates). |
| `retrieval/clip_scorer.py` | CLIP similarity: prompt vs image. |
| `retrieval/resolver.py` | Resolves final image URL. |
| `retrieval/http_client.py` | HTTP client with proper User-Agent. |
| `retrieval/wikimedia_rate_governor.py` | Rate-limits Wikimedia requests per IP. |
| `retrieval/image_quality.py` | Minimum resolution checks. |
| `retrieval/openverse_auth.py` | Openverse OAuth (optional). |
| `retrieval/openverse_metadata.py` | Openverse metadata. |
| `retrieval/base.py` | Base image source interface. |
| `retrieval/sources/wikimedia.py` | Wikimedia Commons MediaWiki API. |
| `retrieval/sources/openverse.py` | Openverse API. |
| `retrieval/sources/huggingface.py` | HF datasets (optional). |
| `retrieval/sources/local_directory.py` | Local folder as source. |
| `retrieval/sources/fiftyone_source.py` | FiftyOne integration (optional). |

### Utilities

| File | Purpose |
|------|---------|
| `utils/ai_executor.py` | Single thread for PyTorch/CUDA (avoids Windows crashes). |
| `utils/path_safety.py` | Validates project IDs/basenames and enforces canonical containment under allowed roots. |

---

## Important conventions

1. **No silent model download during labeling.** Missing model → clear error → Models tab → Install.
2. **Per-launch local authentication:** protected HTTP requests and every
   WebSocket upgrade carry `X-Autolabel-Token`. Flutter generates the token
   once unless `Platform.environment['AUTOLABEL_BACKEND_TOKEN']` is non-empty.
3. **Correlated envelopes:** requests are
   `{request_id, command, payload}`; direct responses and every streamed event
   echo `request_id`, including stable error envelopes.
4. **Two WebSocket patterns:** one persistent (editor RPC), ephemeral streams (agent/pipeline/download).
5. **SAM 3 is Create/pipeline only;** editor uses SAM 2 point clicks.
6. **Wikimedia email** required for web download; stored in `user_data/.env`.

## Security, limits, and dependencies

- Project IDs accept only 12 lowercase hex characters. Request file names must
  be basenames. Paths derived under a managed root are canonicalized and must
  remain inside it even through symlinks.
- Remote URLs are HTTP(S)-only, cannot contain credentials, must resolve to
  public addresses, and are revalidated at every redirect (maximum 10).
  Downloads stream to disk and partial files are removed on failure.
- `WEBSOCKET_MAX_MESSAGE_BYTES` defaults to 1 MiB (minimum 1 KiB).
  `MINING_MAX_DOWNLOAD_BYTES` defaults to 50 MiB (minimum 1 KiB), and
  `MINING_DOWNLOAD_TIMEOUT` defaults to 20 seconds (minimum 5).
- Dataset pages are capped at 500. Brush masks are capped at 32,768 pixels per
  side and 100,000,000 pixels total. One global resource-intensive job may run
  at once; competing agent/pipeline/model-download jobs receive `JOB_BUSY`.
- Runtime archives are SHA-256 checked before extraction. Safe canonical
  runtime paths and the backend executable's separate manifest hash are checked
  after installation and again before launch.
- Python 3.12 direct dependencies are pinned in `requirements.txt` and
  `requirements-dev.txt` and constrained as a verified set by
  `constraints.txt`. PyTorch/torchvision and Windows Triton remain
  platform-specific.

## Manual development startup

Run `backend/setup_env.ps1` once. For the usual flow, run
`frontend/run_windows.ps1`; Flutter generates a token and starts Python.
For two manual terminals, set the same non-empty token in each:

```powershell
# Terminal 1, repository root
$env:AUTOLABEL_BACKEND_TOKEN = "replace-with-a-long-random-development-token"
. .\backend\.venv\Scripts\Activate.ps1
python -m backend.main

# Terminal 2
cd frontend
$env:AUTOLABEL_BACKEND_TOKEN = "replace-with-a-long-random-development-token"
flutter run -d windows
```

## Tests and repository review

Backend coverage includes `test_local_auth_and_envelopes.py`,
`test_path_safety.py`, `test_project_service_security.py`,
`test_network_resource_hardening.py`, and `test_refactor_helpers.py`. Flutter
coverage includes local auth, correlated ephemeral streams, and runtime
bootstrap/integrity tests.

The Tools workspace currently contains only future-utility placeholder copy.
Legal notices and bundled third-party licenses live in the separate Legal
workspace. A repository-wide import/reference review found no dead Python or
Dart source modules and no dead Flutter platform files, so no source or
platform files were removed.

---

## Where to start reading

| To understand… | Start with… |
|----------------|-------------|
| App startup | `main.dart` → `app.dart` → `app_state_provider.bootstrap()` |
| Main UI | `home_screen.dart` + the workspace for your tab |
| Flutter ↔ Python | `websocket_service.dart` + `ws_handlers.py` |
| Auto-labeling | `pipeline_service.py` → `pipelines/*` → `segmentation_tasks.py` |
| Image download | `agent_service.py` → `retrieval/*` |
| Manual editor | `easy_label_editor.dart` + `annotation_service.py` |
| AI models | `model_catalog.py` + `ai/factory.py` + loaders |
