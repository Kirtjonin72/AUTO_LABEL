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
| **SAM 2.1** Tiny / Small / Base+ / Large | Explicit install from Models workspace | Florence-2 boxes → SAM masks; semantic/panoptic via auto-masks + Florence | Point prompts |
| **SAM 3.1** | Explicit install from Models workspace (`checkpoints/sam3.1_multiplex.pt`) | Direct **text prompts** for instance, semantic, and panoptic | **Not available** — Create/pipeline only |
| **None** | — | Detection only (Florence-2 boxes) | — |

**Default recommendation:** `sam2-small` — works out of the box without Hugging Face or a bundled SAM 3 checkpoint.

**SAM 3.1 note:** End users do not need a bundled checkpoint. Models are installed explicitly from the **Models** workspace; labeling does not silently download a missing model. `HF_TOKEN` is only needed where the selected Hugging Face resource requires it or when a developer runs `download_sam3_checkpoint.py`.

**Dynamic lazy loading:** Models occupy 0 MB VRAM until requested. Changing engine config offloads the previous model (`del model`, `torch.cuda.empty_cache()`) before loading the next.

---

### MODEL LICENSES & THIRD-PARTY NOTICES

Read in app: **Legal → Licenses & third-party notices**. The separate
**Tools** workspace is currently only a placeholder for future utilities.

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
    ├── BackendProcessManager ── spawns backend/.venv python -m backend.main
    │                              health: GET /health
    │                              logs: backend/logs/backend.log
    │
    ├── Persistent WebSocket ──── ws://127.0.0.1:8765/ws
    │       Editor RPCs (serialized, one in-flight)
    │
    └── Ephemeral WebSocket ───── same /ws URL, new connection per run
            run_agent / run_pipeline (streaming progress events)
```

**Backend version:** FastAPI app `0.4.0` — `/`, protected `/health`, protected
mining-contact settings, and protected WebSocket `/ws`.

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

Place `.env` at the repo root. Per-user mining contact is stored in `user_data/.env` (written by the app). Both are loaded by `backend/config.py` via `python-dotenv` (user file overrides root).

| Variable | Default / example | Purpose |
|----------|-------------------|---------|
| `AUTOLABEL_BACKEND_TOKEN` | generated per Flutter launch | Required local API token. For manual two-terminal development, set the same non-empty value before starting Python and Flutter; do not persist a production token. |
| `WEBSOCKET_MAX_MESSAGE_BYTES` | `1048576` | Maximum UTF-8 WebSocket message size; clamped to at least 1 KiB |
| `HF_TOKEN` | — | SAM 3.1 checkpoint download (gated repo) |
| `MINING_DOWNLOAD_WORKERS` | `16` | Parallel download workers (page scraping has its own 2 workers) |
| `MINING_PER_HOST_CONNECTIONS` | `4` | Max simultaneous requests to one host |
| `MINING_DOWNLOAD_TIMEOUT` | `20` | Per-request timeout (seconds) |
| `MINING_MAX_DOWNLOAD_BYTES` | `52428800` | Maximum bytes accepted for one remote image (50 MiB; minimum 1 KiB) |
| `MINING_MAX_PAGE_BYTES` | `3145728` | Maximum HTML bytes read when scraping a source page |
| `MINING_MIN_IMAGE_SIDE` | `256` | Reject images whose shorter side is smaller (px) |
| `MINING_SEARCH_PAGES` | `8` | Bing result pages fetched per query variant |
| `MINING_MAX_PAGES_TO_SCAN` | `40` | Source pages scraped per run for more images |
| `MINING_IMAGES_PER_PAGE` | `12` | Images taken from each scraped page |
| `MINING_CANDIDATE_BUDGET_FACTOR` | `25` | Max candidates tried = max(200, N × factor) |
| `MINING_DUPLICATE_HAMMING` | `6` | dHash distance at or below which two images are duplicates |
| `MINING_PHOTOS_ONLY` | `true` | Ask Bing for photos only (no clip art / line drawings) |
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

**Help UI:** Info icon (ⓘ) next to **Create dataset** expands web download / panoptic help in an `InfoCallout` — same spacing pattern as export format rows (`LabelWithInfoRow`).

**Fast download:** Optional toggle skips CLIP filtering for higher throughput (less prompt accuracy).

**Stop download:** **Stop** button visible during mining phase only. Cancels retrieval/download; if auto-labeling is on, labeling continues with images already downloaded.

**Post-run:** Agent/pipeline opens **Editor** when images exist. Partial download warnings surface in status if fewer than N images verified.

**Label folder:** Skips already-labeled images in-place; reports skipped count. When `folder_path == output_dir`, images are not copied — annotations written alongside existing files.

---

### MINING AGENT & RETRIEVAL (current implementation)

Implemented as **`GlobalMiningAgent`** + **`WebImagePipeline`** (`backend/retrieval/`), modelled on Firecrawl's search/scrape techniques but only for images:

1. **Search:** Bing Images (`web/search.py`) through `primp` with a Chrome TLS fingerprint (plain HTTP clients get results that ignore the query). The prompt is expanded into several variants (`photo`, `close up`, `outdoors`…), each paged, and every round is merged with reciprocal rank fusion (k=60).

2. **Page scraping:** When an image is accepted, its source page is queued; pages are only scraped once search candidates run low. Each page is fetched (robots.txt respected) and parsed (`web/html_images.py`): header/nav/footer/aside/ads are skipped, `srcset`/`data-src`/`<picture>`/`og:image` are read and the largest variant is picked. Those candidates jump the queue.

3. **Downloads:** `web/fetch.py` — DNS-pinned public IPs on every redirect hop (SSRF-safe), browser headers + Referer, byte sniffing (HTML error pages rejected), retries with backoff on timeouts/429/5xx, per-host connection limits, fallback to the search thumbnail.

4. **Quality:** min side 256 px, saved as real JPEG, degenerate-image check, perceptual-hash (dHash) dedup against the run **and** the existing dataset, then **CLIP** scoring against the prompt with negatives (drawing, logo, screenshot, text, map, diagram), skippable via **Fast download**.

5. **Provenance:** every accepted `{n}.jpg` gets a `{n}.source.json` with the image URL, page URL, title, query and CLIP score. Images keep their original copyright.

6. **Target N:** Verified counter increments on CLIP pass. Partial sets are allowed (warning in `agent_result`) unless stop yields zero images. Search and downloads start while CLIP is still loading.

7. **GPU handover:** CLIP unloaded before SAM/Florence labeling; progress events for model loading and preload. Project routing: with an active project, images go to the project's **linked images folder**; `sync_manifest_from_disk` runs after mining.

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
| Pipeline detection | YOLO TXT, XML | YOLO |
| Pipeline semantic | Semantic PNG, RLE JSON | Semantic PNG |
| Pipeline instance | YOLO seg TXT, binary masks, RLE JSON | YOLO |
| Pipeline panoptic | Panoptic COCO | Panoptic COCO |
| Editor bbox | YOLO TXT, XML | — |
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

All HTTP health/settings calls and WebSocket upgrades must include
`X-Autolabel-Token` with the current per-launch token. Flutter generates 32
secure random bytes once per process and passes the encoded token to the
backend. When Flutter starts with a non-empty `AUTOLABEL_BACKEND_TOKEN` in
`Platform.environment`, it reuses the trimmed value so a manually started
backend can share it. The backend binds to `127.0.0.1`; browser WebSocket
origins, when present, must also be loopback.

Every WebSocket request uses:
`{"request_id":"<random-id>","command":"<name>","payload":{...}}`. Every
direct response and every event in a streaming response echoes the same
`request_id`. Errors use a stable envelope:
`{"type":"error","code":"...","message":"...","request_id":"..."}`.
Malformed envelopes are rejected instead of being dispatched.

**Persistent editor socket** (Flutter serializes requests — one in-flight RPC):

| Command | Purpose |
|---------|---------|
| `ping` | Health check |
| `update_engine_config` | VRAM model config |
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

**Path and resource safety:** project IDs must be 12 lowercase hexadecimal
characters; request file names must be basenames; and canonical joined paths
must remain below their allowed root after symlink resolution. Remote downloads
allow HTTP(S) only, reject credentials and non-public DNS results, revalidate
each redirect (maximum 10), stream with byte/time limits, and delete partial
files after failure. Dataset responses return at most 500 entries. Brush masks
are limited to 32,768 pixels per dimension and 100,000,000 total pixels.
`GlobalJobGuard` permits only one resource-intensive agent, pipeline, or model
download at a time and returns `JOB_BUSY` to competing jobs.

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

*Legacy note:* Phase 3 originally described DuckDuckGo scraping + Florence guardrails — replaced by Bing Images search + source-page scraping + CLIP validation (`WebImagePipeline`).

---

### FRONTEND MODULE MAP (key widgets)

| Area | Files |
|------|-------|
| State | `app_state_provider.dart`, `websocket_service.dart`, `backend_process_manager.dart` |
| Create | `create_dataset_workspace.dart`, `agent_control_panel.dart`, `label_folder_panel.dart`, `engine_config_panel.dart`, `export_format_panel.dart` |
| Projects | `projects_workspace.dart`, `create_project_dialog.dart`, `project_settings_dialog.dart` |
| Editor | `easy_label_editor.dart`, `grid_explorer_page.dart`, `label_canvas.dart`, annotation painters |
| Shared UI | `label_with_info_row.dart`, `prompt_field.dart`, `pipeline_prompt_fields.dart`, `info_callout.dart`, `export_labels_button.dart` |
| Tools / Legal | `tools_workspace.dart` (placeholder), `legal_workspace.dart`, `licenses_screen.dart` |

---

### BACKEND SETUP & DEV WORKFLOW (Windows)

**Backend:**
```powershell
# One-time setup, from the repository root
powershell -ExecutionPolicy Bypass -File backend\setup_env.ps1

# Terminal 1
$env:AUTOLABEL_BACKEND_TOKEN = "replace-with-a-long-random-development-token"
. .\backend\.venv\Scripts\Activate.ps1
python -m backend.main
```

**Frontend, automatic backend (recommended):**
```powershell
cd frontend
powershell -ExecutionPolicy Bypass -File run_windows.ps1
```
`run_windows.ps1` kills stale `autolabel` / port 8765 listeners, then `flutter run -d windows`.

**Frontend with the manually started backend (Terminal 2):**
```powershell
cd frontend
$env:AUTOLABEL_BACKEND_TOKEN = "replace-with-a-long-random-development-token"
flutter run -d windows
```
The token must exactly match after trimming. Without the variable, Flutter
securely generates a different per-launch token and will not authenticate to
the manually started backend.

**Other scripts:** `frontend/install_flutter.ps1`, `frontend/flutter.ps1`, `frontend/enable_developer_mode.ps1`.

**Checkpoints:**
- **All models (SAM 2.1, SAM 3.1, Florence-2, CLIP):** installed explicitly from the Models workspace into `checkpoints/`; never bundled in the installer

**After Python changes:** restart backend (close/reopen app, or restart `python -m backend.main` with the shared token). Flutter **hot reload does not** reload Python. Use hot **restart** (`R`) after Dart structural changes.

**Logs:** `backend/logs/backend.log`, `backend/logs/crash.log`

---

### RELEASE BUILD (Windows + macOS installers)

**Goal:** Ship two thin client installers (~50 MB) with no developer `.env`, no `user_data/`, no model weights, and no embedded AI engine. `AUTOLABEL-Setup-Windows-GPU.exe` downloads the NVIDIA CUDA runtime on first launch. `AUTOLABEL-Setup-Windows-CPU.exe` downloads the CPU runtime. Both land in `%LOCALAPPDATA%\AUTOLABEL\runtime\`. A build without `runtime_channel.json` still detects an NVIDIA GPU automatically.

**Before building:**
1. Remove personal paths from UI strings (no dev machine paths in hints).
2. Ensure repo root `.env` is **not** copied (build scripts denylist it).
3. **Do not bundle model weights** (SAM, Florence, CLIP, etc.). Clients install them from the Models workspace. The audit fails if `.pt` / `.bin` / `.safetensors` files appear in staging.
4. **Do not bundle the AI engine in the thin installer** — audit fails if `autolabel_backend/` is present unless you pass `-FullBundle` (QA only).

**Windows (on your dev PC):**
```powershell
# 1. Backend venv ready: backend\setup_env.ps1
# 2. Build runtime zips (cuda + cpu) and update manifest:
powershell -ExecutionPolicy Bypass -File scripts\build_runtime_artifacts.ps1 -Variant all
# Optional: publish zips and set download URLs:
#   $env:AUTOLABEL_RUNTIME_BASE_URL = "https://github.com/you/releases/download/v0.1.0"
#   powershell -ExecutionPolicy Bypass -File scripts\build_runtime_artifacts.ps1 -Variant all

# 3. Thin staging + audit + both Windows installers (requires Inno Setup 6):
powershell -ExecutionPolicy Bypass -File scripts\package_release.ps1 -BuildInstaller
# Output: release\staging\ (~50 MB),
#   release\AUTOLABEL-Setup-Windows-GPU.exe  (pins the NVIDIA CUDA runtime)
#   release\AUTOLABEL-Setup-Windows-CPU.exe  (pins the CPU runtime)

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

**Runtime integrity:** each runtime manifest contains both the archive SHA-256
and the backend executable SHA-256. Flutter validates the archive before
extraction, rejects unsafe runtime folder names and paths outside the canonical
runtime root, validates the executable after extraction, stores both hashes in
installation metadata, and recomputes the executable hash before every launch.

**Dependency constraints:** development targets Python 3.12. Direct Python
dependencies are pinned in `backend/requirements.txt` and
`backend/requirements-dev.txt`, with the verified compatible set repeated in
`backend/constraints.txt`. PyTorch/torchvision and `triton-windows` are
platform/runtime-specific and intentionally remain outside that constraints
file.

**Models (not in installer):** Installed explicitly into `%LOCALAPPDATA%\AUTOLABEL\checkpoints\` from the Models workspace.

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
| Automated tests | Pytest security/refactor tests and Flutter service/runtime tests are present; heavy model inference remains manual |
| Legacy `video_to_coco.py` / `coco_to_yolo.py` | Not active modules; equivalent logic lives in `backend/export/` and pipelines |

Helper modules were consolidated back into their parent files: image
reconciliation lives in `services/annotation_service.py`, retrieval
orchestration in `services/agent_service.py`, the instance/semantic pipelines
with their shared loop in `pipelines/prompt_segmentation.py`, local auth in
`server/app.py`, bootstrap coordination in `providers/app_state_provider.dart`,
and stream correlation in `services/websocket_service.dart`. Coverage includes
local auth/envelopes, safe paths and project storage, SSRF/download/job limits,
extracted helpers, runtime integrity, and Flutter auth/stream behavior.

A repository-wide reference/import review found no dead Python or Dart source
modules and no dead Flutter platform files. No source or platform files were
removed.

---

### QUICK REFERENCE: WHAT TO RESTART WHEN

| Change | Action |
|--------|--------|
| Python backend code | Restart backend / reopen app |
| `.env` variables | Restart backend |
| Dart UI logic | Hot reload or hot restart |
| New Flutter assets / pubspec | Hot restart or full restart |
| SAM checkpoint added | Restart backend |
