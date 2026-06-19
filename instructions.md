# Code guide

English documentation for every project module. See **[docs/CODEBASE.md](docs/CODEBASE.md)**.

---

## Project: High-Performance Local Auto-Labeling Desktop App (Flutter + Python)

AUTOLABEL is a local desktop app for automatic image labeling and dataset generation. **Flutter** provides the UI; **Python** (FastAPI + WebSockets on `127.0.0.1:8765`) runs AI pipelines, the mining agent, and the annotation backend.

Legacy files in the repo (`video_to_coco.py`, `coco_to_yolo.py`, etc.) are **read-only references** for proven math and export formats. The active product is the Flutter + Python codebase described below.

### CRITICAL CODE QUALITY & EXECUTION RULES
1. **Modular & legible code:** Decoupled modules and services; single-responsibility functions; avoid monoliths.
2. **Zero bloat:** No unnecessary boilerplate, repetitive comments, or speculative code.
3. **The 90% confidence rule:** If unsure about architecture, API shape, model integration, or edge cases — stop and ask before coding.

---

### TECH STACK & AI MODELS

Local AI runs in VRAM with **FP16** where supported:

| Role | Model | Usage |
|------|-------|--------|
| Detection / filtering | **Microsoft Florence-2 (base)** | Bounding boxes, phrase grounding; fixed as `florence-2-base` (no UI dropdown) |
| Segmentation (Create) | **SAM 2.1** or **SAM 3.1** | Pipeline / agent labeling |
| Segmentation (Editor click) | **SAM 2.1 only** | Point prompts in editor sidebar |
| Retrieval validation | **CLIP** (`openai/clip-vit-base-patch32` default) | Scores downloaded candidates against search prompt |

| Model | Checkpoints | Pipeline prompting | Editor (click) |
|-------|-------------|-------------------|----------------|
| **SAM 2.1** Tiny / Small / Base+ / Large | Auto-download from Meta URLs on first use | Florence-2 boxes → SAM masks; semantic/panoptic via auto-masks + Florence | Point prompts |
| **SAM 3.1** | Auto-download from Hugging Face on first use (`checkpoints/sam3.1_multiplex.pt`) | Direct **text prompts** for instance, semantic, and panoptic | **Not available** — Create/pipeline only |
| **None** | — | Detection only (Florence-2 boxes) | — |

**Default recommendation:** `sam2-small` — works out of the box without Hugging Face or a bundled SAM 3 checkpoint.

**SAM 3.1 note:** End users do not need a bundled checkpoint. Weights download on first use when SAM 3.1 is selected (same as SAM 2 / Florence / CLIP). `HF_TOKEN` is only needed on a dev machine if you run `download_sam3_checkpoint.py` manually for local testing.

**Dynamic lazy loading:** Models occupy 0 MB VRAM until requested. Changing engine config offloads the previous model (`del model`, `torch.cuda.empty_cache()`) before loading the next.

---

### MODEL LICENSES & THIRD-PARTY NOTICES

Read in app: **Tools → Legal & notices → Licenses & third-party notices**.

| Component | License | Notes |
|-----------|---------|-------|
| **SAM 3.1** weights | [SAM License](licenses/SAM-LICENSE.txt) | Include when redistributing bundled weights; no military use |
| **SAM 2.1** | Apache 2.0 | Checkpoints may download at runtime |
| **Florence-2** | Per Hugging Face model card | Detection and pipeline filtering |
| **CLIP** | Per Hugging Face model card | Retrieval semantic scoring |

Full notices: [`licenses/THIRD_PARTY_NOTICES.md`](licenses/THIRD_PARTY_NOTICES.md). Bundled copies also live under `frontend/assets/licenses/` for in-app display.

---

### ARCHITECTURE OVERVIEW

```
Flutter Desktop (Provider state)
    │
    ├── BackendProcessManager ── spawns backend/.venv python main.py
    │                              health: GET /health
    │                              logs: backend/logs/backend.log
    │
    ├── Persistent WebSocket ──── ws://127.0.0.1:8765/ws
    │       Editor RPCs (serialized, one in-flight)
    │
    └── Ephemeral WebSocket ───── same /ws URL, new connection per run
            run_agent / run_pipeline (streaming progress events)
```

**Backend version:** FastAPI app `0.4.0` — `/health`, `/`, WebSocket `/ws`.

**Four workspaces** (NavigationRail):

| Workspace | Purpose |
|-----------|---------|
| **Projects** | Create/open labeled datasets; private `user_data/projects/{id}/` storage |
| **Create Dataset** | Download agent and/or label-folder pipeline; engine + export config |
| **Editor** | Manual labeling, grid explorer, export sync |
| **Tools** | Legal notices (implemented); COCO↔YOLO / merge / rename (**Coming soon** placeholders) |

**Entry paths to Editor:** open a **project** from Projects, or finish **Create Dataset** (agent/pipeline auto-opens editor when images exist). Backend still supports legacy single-folder `load_dataset` by path; there is **no “Open folder” button** in the current editor UI.

---

### CONFIGURATION (`.env`)

Place `.env` at the repo root. Loaded by `backend/config.py` via `python-dotenv`.

Place `.env` at the repo root. Per-user mining contact is stored in `user_data/.env` (written by the app). Both are loaded by `backend/config.py` via `python-dotenv` (user file overrides root).

| Variable | Default / example | Purpose |
|----------|-------------------|---------|
| `HF_TOKEN` | — | SAM 3.1 bundling; Hugging Face dataset sources |
| `APP_CONTACT_EMAIL` | — | **Required for Wikimedia web download** — contact email in HTTP User-Agent (set in UI → `user_data/.env`) |
| `MINING_ENABLE_OPENVERSE` | `false` | Enable Openverse source (optional; avoid shared OAuth across clients) |
| `OPENVERSE_CLIENT_ID` | — | Openverse OAuth client ID (only if Openverse enabled) |
| `OPENVERSE_CLIENT_SECRET` | — | Openverse OAuth client secret |
| `OPENVERSE_API_BASE` | `https://api.openverse.org/v1` | Openverse API base URL |
| `OPENVERSE_SEARCH_DELAY_MS` | `200` | Delay between Openverse search pages (ms) |
| `MINING_HTTP_USER_AGENT` | — | Optional full User-Agent override |
| `WIKIMEDIA_THUMB_WIDTH` | `1200` | Wikimedia thumbnail width (px) for faster downloads |
| `WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS` | `3` | Max parallel Wikimedia file downloads (robot policy) |
| `WIKIMEDIA_API_REQUESTS_PER_MIN` | `180` | API search token bucket (~10% under 200/min limit) |
| `WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC` | `4.5` | File download rate (~5 req/s policy) |
| `WIKIMEDIA_URL_QUEUE_REFILL` | `10` | Refill URL queue when pending drops below this |
| `WIKIMEDIA_DOWNLOAD_WORKERS` | `3` | Download thread pool (governor may reduce on 429) |
| `MINING_SEARCH_BATCH_SIZE` | `50` | Wikimedia search batch (max 50/page) |
| `MINING_MAX_SEARCH_BATCHES` | `20` | Max search batches per run |
| `MINING_TURBO_MAX_SEARCH_BATCHES` | `50` | Max batches when Fast download is enabled |
| `MINING_TURBO_BATCH_MULTIPLIER` | `5` | Candidate multiplier when Fast download is enabled |
| `MINING_DOWNLOAD_WORKERS` | `8` | Parallel download workers (non-Wikimedia sources) |
| `MINING_DOWNLOAD_TIMEOUT` | `20` | Per-download timeout (seconds) |
| `RETRIEVAL_BATCH_MULTIPLIER` | `3` | Candidate batch sizing vs target N |
| `MINING_LOCAL_DIRS` | — | Comma/semicolon local image roots |
| `HF_MINING_DATASETS` | — | e.g. `cifar100,food101` |
| `MINING_ENABLE_FIFTYONE` | `false` | Enable FiftyOne source |
| `FIFTYONE_DATASET` | `coco-2017` | FiftyOne dataset name |
| `FIFTYONE_SPLIT` | `validation` | FiftyOne split |
| `RETRIEVAL_CLIP_ENABLE` | `true` | CLIP filter for mining (agent errors if disabled and CLIP required) |
| `RETRIEVAL_CLIP_MODEL` | `openai/clip-vit-base-patch32` | CLIP model id |
| `RETRIEVAL_CLIP_THRESHOLD` | `0.22` | Minimum similarity to accept image |
| `RETRIEVAL_CLIP_BATCH_SIZE` | `16` | CLIP batch size |
| `RETRIEVAL_CLIP_DEVICE` | `cuda` | CLIP device |
| `RETRIEVAL_CLIP_IMAGE_SIZE` | `224` | CLIP input size |

---

### CREATE DATASET WORKSPACE

Two modes (`CreateDatasetMode`), switched via segmented control:

| Mode | Panel | Behavior |
|------|-------|----------|
| **Download** | `AgentControlPanel` | Mining agent: search, download, optional auto-label |
| **Label folder** | `LabelFolderPanel` | Run pipeline on existing local folder in-place |

**Layout:** On wide screens, engine config + export formats split with the action panel. Column order swaps when **Auto labeling** is enabled.

**Active project banner:** When a project is selected, shows context and syncs pipeline mode, folders, and export dir from project metadata.

**Project annotation mode clamp:**
- Detection projects → pipeline mode locked to **detection**
- Segmentation projects → **instance / semantic / panoptic** only

**Engine config UI:** Segmentation model + pipeline mode. Detection model is fixed to Florence-2 base in code.

**Auto labeling switch:**
- **Off:** **Search prompt** field; button **Download images**; engine/export panels hidden (download-only layout)
- **On:** **Prompt / class name** (or panoptic **things** + **stuff** prompts); button **Download and label**; engine + export panels visible

**Help UI:** Info icon (ⓘ) next to **Create dataset** expands Wikimedia / panoptic help in an `InfoCallout` — same spacing pattern as export format rows (`LabelWithInfoRow`).

**Wikimedia contact email:** Required before web download. Stored locally as `APP_CONTACT_EMAIL` in `user_data/.env` and sent in the HTTP User-Agent. Rate limits apply per client IP, not a shared API key.

**Fast download:** Optional toggle skips CLIP filtering for higher throughput (less prompt accuracy).

**Retrieval sources:** Multi-select chips, drag-to-reorder, All/None (`RetrievalSourceSelector`). Hidden when only one source is available.

**Stop download:** **Stop** button visible during mining phase only. Cancels retrieval/download; if auto-labeling is on, labeling continues with images already downloaded.

**Post-run:** Agent/pipeline opens **Editor** when images exist. Partial download warnings surface in status if fewer than N images verified.

**Label folder:** Skips already-labeled images in-place; reports skipped count. When `folder_path == output_dir`, images are not copied — annotations written alongside existing files.

---

### MINING AGENT & RETRIEVAL (current implementation)

**Not** DuckDuckGo/Bing scraping. Implemented as **`GlobalMiningAgent`** + **`SmartRetrievalPipeline`**:

1. **Sources** (priority order, configurable via UI + `.env`):
   - **Wikimedia Commons** (default web source; requires user contact email; MediaWiki API; limits per client IP)
   - **Openverse** (optional; `MINING_ENABLE_OPENVERSE=true` + OAuth; API-only)
   - **Hugging Face datasets** (`HF_MINING_DATASETS`)
   - **Local directories** (`MINING_LOCAL_DIRS`)
   - **FiftyOne** (`MINING_ENABLE_FIFTYONE`, optional)

2. **Attribution:** Openverse downloads (when enabled) write `{n}.openverse.json` beside `{n}.jpg` with CC license metadata. Wikimedia images follow each file's Commons license.

3. **Validation:** **CLIP** semantic scoring against the search prompt (skippable via **Fast download**) + degenerate/solid-color rejects (`image_quality.py`).

4. **Download pool:** Async workers with timeouts; numbered filenames via `next_numbered_image_index`.

5. **Target N:** Verified counter increments on CLIP pass. Partial sets are allowed (warning in `agent_result`) unless stop yields zero images.

6. **GPU handover:** CLIP unloaded before SAM/Florence labeling; progress events for model loading and preload.

7. **Project routing:** With active project, mined images go to the project's **linked images folder**; master `annotations.json` stays in `user_data/projects/{id}/`. `sync_manifest_from_disk` runs after mining.

**Multi-client distribution:** Do **not** ship one shared `OPENVERSE_CLIENT_ID` to all desktop installs — they share a global OAuth quota. Wikimedia uses each client's IP and their own contact email (`APP_CONTACT_EMAIL` in `user_data/.env`). Optional Openverse is for single-tenant installs or a future central proxy.

8. **Temp cache:** Retrieval uses `tempfile` + cleanup — not a persistent mined-images purge API.

9. **Stray files:** `purge_stray_annotations` removes stray `annotations.json` from user export/images folders in project mode.

**Panoptic prompts (Create, auto-label on):** separate **Download prompt**, **Things prompt (instances)**, **Stuff prompt (semantic)** when mining + panoptic mode.

---

### PROJECTS WORKSPACE

- **Grid of project cards:** cover thumbnail, image count, labeled badge, detection/segmentation type, export path.
- **Create project:** name + **Detection (bbox)** or **Segmentation (mask)**; optional images/export folders under “Optional: set folders now”; auto-suggested names.
- **Project settings:** add/change images & export folders; custom cover or reset to first image (`cover_image_path`, `reset_cover`).
- **Delete project:** removes `user_data/projects/{id}/` only — **does not** delete user export folder files on disk.
- **Fast list:** `list_projects` reads `project.json` + cached stats / `dataset_index.db` (avoids full folder scan when index is fresh).
- **Stats refresh:** returning from Editor to Projects patches card counts from loaded editor state (background refresh).

**Private project storage:**
```
user_data/projects/{project_id}/
├── project.json
├── annotations.json          # Master COCO — always here
├── dataset_index.db            # SQLite manifest (paginated load, fast stats)
├── cover.jpg                   # Thumbnail
└── exports/                    # Default export dir if none chosen
```

**User-linked folders:**
```
your_images_folder/
├── 0001.jpg ...
└── images/ ...                 # Optional subfolder (backend picks richer layout)

your_export_folder/             # Optional override
├── labels/
└── ...
```

Create an **empty project** with only a name, then **Add images folder** from Editor or Project settings (Label Studio-style). `annotations.json` is **not** written to the export folder in project mode.

---

### EDITOR WORKSPACE

#### Loading & scale
- **Paginated dataset:** 500 images per WebSocket page (`datasetPageSize`); lazy page queue for navigation and grid.
- **Per-image annotations:** lazy fetch via `get_image_annotations`; LRU cache (64 images).
- **Background annotation load:** opening a project shows the editor immediately; full annotation index loads in background.
- **Empty project:** `needs_images_dir: true` — UI directs to **Project settings** to link an images folder.
- **Dataset index reuse:** fresh `dataset_index.db` skips full image rescan on open when fingerprints match.

#### Tools & hotkeys
| Input | Action |
|-------|--------|
| **SAM** (segmentation) | Click point → mask (`sam_point_mask`); SAM 2.x only in editor |
| **Brush** (segmentation) | Bresenham + circular stamp; radius 1–80; live preview |
| **Eraser** (segmentation) | Cycles with SAM/brush on **E**; subtracts from intersecting class masks |
| **Draw box** (detection) | Left drag; **E** toggles draw ↔ click-to-delete box |
| **1–9** | Select active class |
| **A / D** or arrows | Previous / next image (wrap) |
| **Del** | Delete current image (confirm dialog) |
| **M** | Clear all labels on current image |
| **Ctrl+Z / Ctrl+Y** | Undo / redo (client stack, max 50; restore via WS mutations) |
| **Middle mouse** | Pan |
| **Wheel** | Zoom (~1.12×) |

**Tool rail:** SAM, brush, draw box, eraser (`EditorToolRail`).

**Class management:** add / rename / delete categories (delete removes all annotations for that class and rebuilds indexes).

**Delete image:** optimistic UI — image removed immediately, grid updated, revert on server error. Backend: incremental SQLite index update, compact COCO save, export sidecar cleanup.

**Grid explorer** (`GridExplorerPage`): fullscreen thumbnail grid; sort natural / labeled first / unlabeled first; scroll position persisted; prefetch on scroll; delete from grid; labeled badges; returns selected index to editor.

**SAM preload:** background `preload_sam` on editor open for segmentation projects.

**Export sidebar:** compact `ExportFormatPanel` — **On disk** vs **Available formats** sections; per-format delete-from-disk; **Export labels** / **Update labels** button.

**Annotation modes:** locked to **bbox** or **segmentation** from project/`annotations.json` metadata — no mixing shapes.

---

### EXPORT SYSTEM

**Master store:** `annotations.json` (compact JSON, no indent) — debounced saves (~2s) via `AnnotationStore`.

**On-demand sync:** Training folders update only via **Export labels** / **Update labels** (`sync_exports`), not on every stroke.

| Context | Available formats | Default |
|---------|-------------------|---------|
| Pipeline detection | YOLO TXT, Pascal VOC | YOLO |
| Pipeline semantic | Semantic PNG, RLE JSON | Semantic PNG |
| Pipeline instance | YOLO seg TXT, binary masks, RLE JSON | YOLO |
| Pipeline panoptic | Panoptic COCO | Panoptic COCO |
| Editor bbox | YOLO TXT, Pascal VOC | — |
| Editor segmentation | YOLO, binary masks, RLE, **semantic PNG** | — |

**Export labels button states:** `Export labels` | `Update labels` | `No labels to export` | `Select export format(s)`.

**`remove_export_format`:** deletes on-disk artifacts for one format; master annotations untouched.

**Image delete:** removes per-image YOLO/VOC/mask sidecars via `remove_export_artifacts_for_image`.

#### Legacy single-folder layout (backend-supported)
```
dataset_folder/
├── images/0001.jpg ...
├── annotations.json
├── labels/                  # YOLO (if selected)
├── voc/                     # Pascal VOC
├── semantic_masks/          # Indexed PNG + *_preview.png
├── annotations_rle.json
├── instance_masks/          # Binary PNGs per instance
└── panoptic/                # panoptic PNG + panoptic.json
```

---

### WEBSOCKET API REFERENCE

**Persistent editor socket** (Flutter serializes requests — one in-flight RPC):

| Command | Purpose |
|---------|---------|
| `ping` | Health check |
| `update_engine_config` | VRAM model config |
| `list_retrieval_sources` | Source metadata for UI |
| `get_mining_contact` | Read Wikimedia contact email status |
| `set_mining_contact` | Save contact email to `user_data/.env` |
| `stop_agent` | Cancel mining download phase |
| `list_projects` | List all projects |
| `create_project` | Create project (name, mode, optional folders) |
| `update_project` | Update folders, cover, metadata |
| `delete_project` | Delete private project storage |
| `load_dataset` | Paginated manifest (`offset`, `limit`; page size 500) |
| `get_image_annotations` | Lazy per-image annotations |
| `create_annotation` / `update_annotation` / `delete_annotation` | Box/mask edits |
| `create_brush_mask` / `erase_brush_mask` | Brush / eraser |
| `add_category` / `rename_category` / `delete_category` | Class CRUD |
| `clear_image_annotations` | Clear one image |
| `delete_dataset_image` | Delete image file + COCO entry + export sidecars |
| `sync_exports` | Write training format folders |
| `remove_export_format` | Delete one format's on-disk export |
| `sam_point_mask` | Editor SAM click |
| `preload_sam` | Background SAM warm-up |

**Ephemeral streaming sockets** (new connection per job):

| Command | Events | Timeout |
|---------|--------|---------|
| `run_agent` | `agent_progress`, `agent_result`, `error` | ~45 min |
| `run_pipeline` | `pipeline_progress`, `pipeline_result`, `error` | ~2 hr |

**Payload conventions:** Flutter sends **local file path strings**; Python reads with OpenCV. Segmentation coordinates: flat JSON `[x1, y1, x2, y2, …]` normalized or pixel per handler.

---

### BACKEND SERVICES & PERFORMANCE

| Component | Role |
|-----------|------|
| `AnnotationService` | COCO load/save, brush/bbox/SAM, delete, export sync; session caches |
| `DatasetIndex` | SQLite manifest — paginated load, labeled counts, incremental delete |
| `ProjectService` | CRUD, fast list, cover generation, cached stats |
| `AgentService` | Mining agent, stop flag, CLIP + retrieval pipeline |
| `PipelineService` | Batch labeling (detection/instance/semantic/panoptic) |
| `AIEngineFactory` | Lazy model load/offload |
| `AnnotationStore` | Debounced compact COCO persistence |
| `run_in_ai_thread` | SAM/CLIP/pipeline off UI thread |

**Interactive edits:** `_save_edits` writes `annotations.json` only — no full export on every action.

**Pipeline batch save:** incremental COCO flush every 100 images during long runs.

**Brush rasterization:** `cv2.fillPoly` + `bitwise_or` so polygon winding does not break mask merge or eraser intersection.

---

### PIPELINE MODES (Create / agent)

| Mode | SAM 2.1 | SAM 3.1 |
|------|---------|---------|
| **Detection** | Florence-2 boxes → COCO | Same |
| **Instance** | Florence boxes → SAM masks | Text prompts → masks |
| **Semantic** | Auto-masks + Florence classify | Text prompts per class |
| **Panoptic** | Things + stuff prompts via Florence + conflict matrix | Text prompts for things + stuff |

**Video / frame extraction:** `PipelineRequest` supports `video_path` + `frame_stride` in backend — **no UI** yet.

---

### DEVELOPMENT PLAN (original phases — historical)

The app was built greenfield in phases:

1. **Phase 1:** Python backend + WebSocket + AIEngineFactory lazy loading
2. **Phase 2:** Pipelines (detection, instance, semantic, panoptic) + COCO/YOLO export
3. **Phase 3:** Internet mining agent — **evolved into CLIP + multi-source retrieval** (see above)
4. **Phase 4:** Flutter workspaces, process manager, Create Dataset UI
5. **Phase 5:** GPU canvas editor (CustomPainter), brush/SAM/bbox, undo, grid explorer

*Legacy note:* Phase 3 originally described DuckDuckGo scraping + Florence guardrails — replaced by Openverse/HF/local/FiftyOne + CLIP validation.

---

### FRONTEND MODULE MAP (key widgets)

| Area | Files |
|------|-------|
| State | `app_state_provider.dart`, `websocket_service.dart`, `backend_process_manager.dart` |
| Create | `create_dataset_workspace.dart`, `agent_control_panel.dart`, `label_folder_panel.dart`, `engine_config_panel.dart`, `export_format_panel.dart`, `retrieval_source_selector.dart` |
| Projects | `projects_workspace.dart`, `create_project_dialog.dart`, `project_settings_dialog.dart` |
| Editor | `easy_label_editor.dart`, `grid_explorer_page.dart`, `label_canvas.dart`, annotation painters |
| Shared UI | `label_with_info_row.dart`, `prompt_field.dart`, `pipeline_prompt_fields.dart`, `info_callout.dart`, `export_labels_button.dart` |
| Tools | `tools_workspace.dart`, `licenses_screen.dart` |

---

### BACKEND SETUP & DEV WORKFLOW (Windows)

**Backend:**
```powershell
cd backend
powershell -ExecutionPolicy Bypass -File setup_env.ps1
. .\.venv\Scripts\Activate.ps1
python main.py
```

**Frontend (recommended):**
```powershell
cd frontend
powershell -ExecutionPolicy Bypass -File run_windows.ps1
```
`run_windows.ps1` kills stale `autolabel` / port 8765 listeners, then `flutter run -d windows`.

**Other scripts:** `frontend/install_flutter.ps1`, `frontend/flutter.ps1`, `frontend/enable_developer_mode.ps1`.

**Checkpoints:**
- **All models (SAM 2.1, SAM 3.1, Florence-2, CLIP):** auto-download to `checkpoints/` on first use when selected in Create or the Editor — **never bundled in the installer**

**After Python changes:** restart backend (close/reopen app, or restart `python main.py`). Flutter **hot reload does not** reload Python. Use hot **restart** (`R`) after Dart structural changes.

**Logs:** `backend/logs/backend.log`, `backend/logs/crash.log`

---

### RELEASE BUILD (Windows + macOS installers)

**Goal:** Ship a thin client installer (~50 MB) with no developer `.env`, no `user_data/`, no model weights, and no embedded AI engine. On first launch the app detects NVIDIA GPU/drivers and downloads the matching runtime (CUDA or CPU) into `%LOCALAPPDATA%\AUTOLABEL\runtime\`.

**Before building:**
1. Remove personal paths from UI strings (no dev machine paths in hints).
2. Ensure repo root `.env` is **not** copied (build scripts denylist it).
3. **Do not bundle model weights** (SAM, Florence, CLIP, etc.). Clients download them on first use when selecting a model in Create or the Editor. The audit fails if `.pt` / `.bin` / `.safetensors` files appear in staging.
4. **Do not bundle the AI engine in the thin installer** — audit fails if `autolabel_backend/` is present unless you pass `-FullBundle` (QA only).

**Windows (on your dev PC):**
```powershell
# 1. Backend venv ready: backend\setup_env.ps1
# 2. Build runtime zips (cuda + cpu) and update manifest:
powershell -ExecutionPolicy Bypass -File scripts\build_runtime_artifacts.ps1 -Variant all
# Optional: publish zips and set download URLs:
#   $env:AUTOLABEL_RUNTIME_BASE_URL = "https://github.com/you/releases/download/v0.1.0"
#   powershell -ExecutionPolicy Bypass -File scripts\build_runtime_artifacts.ps1 -Variant all

# 3. Thin staging + audit + installer (requires Inno Setup 6):
powershell -ExecutionPolicy Bypass -File scripts\package_release.ps1 -BuildInstaller
# Output: release\staging\ (~50 MB) and release\AUTOLABEL-Setup.exe

# QA only — embed backend in installer (old ~5 GB layout):
powershell -ExecutionPolicy Bypass -File scripts\package_release.ps1 -FullBundle -BuildInstaller
```

**Local testing without CDN:** set `AUTOLABEL_RUNTIME_DIR` to `release\runtimes` before launching the installed app.

**macOS (on a Mac with Xcode + Flutter):**
```bash
chmod +x scripts/package_release.sh scripts/build_backend.sh scripts/audit_release.sh
./scripts/package_release.sh
# Output: release/staging-macos/ and release/AUTOLABEL-macOS.dmg
```

**Audit only:**
```powershell
powershell -ExecutionPolicy Bypass -File scripts\audit_release.ps1
```

**Client data paths (created on first run, never bundled):**
- Windows: `%LOCALAPPDATA%\AUTOLABEL\user_data`
- Windows runtime: `%LOCALAPPDATA%\AUTOLABEL\runtime\`
- Windows models: `%LOCALAPPDATA%\AUTOLABEL\checkpoints\`
- macOS: `~/Library/Application Support/AUTOLABEL/user_data`

**Thin install layout:**
```
{InstallDir}/
  autolabel.exe
  data/
  runtime_manifest.json
  licenses/
  CLIENT_README.txt
```

**Models (not in installer):** Downloaded on first use into `%LOCALAPPDATA%\AUTOLABEL\checkpoints\` when the user picks a model in Create or the Editor.

**SmartScreen:** Unsigned installers show "Windows protected your PC" — use More info → Run anyway, or sign with Authenticode when available.

**Code signing (optional):** Windows Authenticode / Apple Developer ID reduces OS security warnings.

---

### KNOWN LIMITATIONS & ROADMAP

| Item | Status |
|------|--------|
| Tools: COCO↔YOLO, merge/split, batch rename | UI placeholders only |
| Editor “Open folder” | Removed from UI; project-centric workflow |
| `detection_model` dropdown | Not exposed (fixed Florence-2 base) |
| SAM 3.1 in editor point-click | Create/pipeline only |
| Video → frames UI | Backend only |
| Automated test suite | No Flutter tests; no pytest suite in requirements |
| Legacy `video_to_coco.py` / `coco_to_yolo.py` | Not in repo; logic lives in `backend/export/` and pipelines |

---

### QUICK REFERENCE: WHAT TO RESTART WHEN

| Change | Action |
|--------|--------|
| Python backend code | Restart backend / reopen app |
| `.env` variables | Restart backend |
| Dart UI logic | Hot reload or hot restart |
| New Flutter assets / pubspec | Hot restart or full restart |
| SAM checkpoint added | Restart backend |
