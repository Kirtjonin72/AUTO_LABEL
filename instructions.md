
## Project: High-Performance Local Auto-Labeling Desktop App (Flutter + Python)
## Approach: 100% GREENFIELD DEVELOPMENT (Building completely from scratch)

You are an expert Systems Architect and Senior Full-Stack Developer. We are building a brand-new, ultra-efficient local desktop application for automatic image labeling and dataset generation using Flutter for the UI and Python (FastAPI/WebSockets) for the AI backend.

Do NOT attempt to refactor or modify the legacy code files in the directory. Instead, treat the legacy files strictly as a **read-only reference library** to copy proven math formulas and algorithms when instructed. We are creating a completely clean, modern codebase from scratch.

### 🚨 CRITICAL CODE QUALITY & EXECUTION RULES (READ THIS FIRST)
1. **Modular & Legible Code:** Write highly structured, decoupled code. Use clear variable names and follow standard design patterns (SOLID principles). Avoid monolithic files; split logic into dedicated modules and services.
2. **Zero Bloat / No Fluff:** Do NOT write unnecessary boilerplate, repetitive comments, or "just-in-case" code. Keep functions focused on a single responsibility. Write code that is production-ready, clean, and concise.
3. **The 90% Confidence Rule (Stop & Ask):** If you are not at least 90% sure about an architectural decision, an API implementation, a specific model integration parameter, or a potential edge case, **STOP GENERATING IMMEDIATELY**. Present your doubt clearly to the user, explain the tradeoffs, and ask for clarification before writing any code.

---

### TECH STACK & AI MODELS COOPERATION
The local AI compute architecture relies on complementary open-source vision foundation models deployed in local VRAM using FP16 (Half-Precision) quantization to optimize resources:

1. **Microsoft Florence-2 (Base or Large):** Acts as the "Brain". Used for zero-shot text understanding, image filtering (via Visual Question Answering / Captioning), open-vocabulary detection, and bounding box generation (via Phrase Grounding).

2. **Meta SAM 2.1 or SAM 3.1 (user-selectable):** Acts as the "Geometric Surgeon" for segmentation. The backend routes to the correct model based on `engine_config.segmentation_model`.

| Model | Checkpoints | Pipeline prompting | Editor (click) |
|-------|-------------|-------------------|----------------|
| **SAM 2.1** Tiny / Small / Base+ / Large | Auto-download from Meta public URLs on first use | Florence-2 boxes → SAM masks; semantic/panoptic via auto-masks + Florence classification | Point prompts |
| **SAM 3.1** | Bundled `checkpoints/sam3.1_multiplex.pt` (developer build with `HF_TOKEN`) | Direct **text prompts** for instance, semantic, and panoptic | Point prompts |
| **None** | — | Detection only (Florence-2 boxes, no masks) | — |

**Default recommendation:** `sam2-small` — works out of the box without Hugging Face access or a bundled SAM 3 checkpoint.

**SAM 3.1 build note:** End users do not need `HF_TOKEN`. Only the developer uses it once to download and bundle `sam3.1_multiplex.pt` via `backend/download_sam3_checkpoint.py` or `setup_env.ps1`.

---

### MODEL LICENSES & THIRD-PARTY NOTICES
AUTOLABEL ships attribution and license text for bundled models. Users can read them in the app under **Tools → Legal & notices → Licenses & third-party notices**.

| Component | License | Notes |
|-----------|---------|-------|
| **SAM 3.1** weights | [SAM License](licenses/SAM-LICENSE.txt) | Include license copy when redistributing bundled weights; no military/warfare use |
| **SAM 2.1** code & weights | Apache 2.0 | Checkpoints may be downloaded at runtime or bundled by the distributor |
| **Florence-2** | Per model card on Hugging Face | Used for detection and filtering |

Full notices: [`licenses/THIRD_PARTY_NOTICES.md`](licenses/THIRD_PARTY_NOTICES.md). This is for transparency and attribution, not legal advice.

---

### DEVELOPMENT PLAN & IMPLEMENTATION PHASES (FROM SCRATCH)

#### PHASE 1: BRAND-NEW PYTHON BACKEND & DYNAMIC AI FACTORY
1. Initialize a completely new Python directory structure with a lightweight FastAPI and WebSocket server (`127.0.0.1`).
2. Build a modular `AIEngineFactory` class to orchestrate models:
   - Implement **Dynamic Lazy Loading**: Models must occupy 0 MB of VRAM until explicitly requested by a WebSocket command.
   - When a user changes configurations via the UI, the factory must safely offload the old model from VRAM (`del model`, `torch.cuda.empty_cache()`) before loading the requested one to prevent memory crashes.

#### PHASE 2: FLEXIBLE AUTO-LABELING PIPELINES & REUSE LOGIC
Create a clean execution service that ingests local file paths and routing parameters based on a dynamic `engine_config` payload received via WebSocket:
- **Object Detection Only:** Runs Florence-2 and saves normalized bounding boxes directly into a fresh COCO JSON / YOLO format structure.
- **Instance Segmentation:** With **SAM 3.1**, segments directly from text prompts. With **SAM 2.1**, feeds Florence-2 bounding boxes as `box prompts` into SAM and converts masks into polygon vectors via OpenCV contours (`cv2.findContours`).
- **Semantic Segmentation:** With **SAM 3.1**, text prompts per class. With **SAM 2.1**, automatic grid masks classified by Florence-2.
- **Panoptic Segmentation:** Two prompt fields — **things** (countable instances) and **stuff** (background regions). SAM 3.1 uses text; SAM 2.1 uses Florence + auto-masks with a pixel conflict matrix where instances overwrite semantic backgrounds.
- **Label folder (in-place):** When `folder_path` equals `output_dir`, images are not copied or renamed; `annotations.json` and `labels/` are written alongside the existing images.
*Note: Refer to the legacy `video_to_coco.py` and `coco_to_yolo.py` files only to replicate the frame extraction loops and export formats, but write the new logic in clean, async Python.*

#### PHASE 3: THE GLOBAL INTERNET MINING AGENT & GUARDRAIL FILTER (OPEN-WEB PIPELINE)
Build a brand-new, fully asynchronous `agent_service.py` component:
1. **Global Image Search Scraper:** The agent must utilize a lightweight internet search module (like `duckduckgo_search` or a dedicated Bing Image Search client). It must accept the user's raw text prompt and the mandatory target image count `N`.
2. **Asynchronous Stream Downloader:** Based on the extracted web URLs, the backend must launch an asynchronous pooling mechanism to download image files directly into a local temporary cache directory, handling broken links and timeouts gracefully.
3. **Strict Guardrail Filtering (Microsoft Florence-2):** Because the open web introduces massive visual noise (logos, unrelated graphics, corrupt files), every single downloaded image must be immediately evaluated by a local **Florence-2** instance (using VQA or Captioning tasks) to verify the target object's presence.
4. **The Strict N-Counter Target:** A local project counter increments only when Florence-2 marks an asset as "verified". The downloader loop must kill all active scraping threads and terminate **the exact microsecond the verified counter equals N**. All unverified cache images must be instantly deleted from local storage.
5. **Hands-Free AI Handover:** Once exactly N clean images are cached, the agent pushes the batch into the configured segmentation pipeline (SAM 2.1 or SAM 3.1) to compute the requested masks (Instance, Semantic, or Panoptic).

#### PHASE 4: FLUTTER DESKTOP FOUNDATION & PROCESS MANAGEMENT
1. Initialize a clean, modular Flutter Desktop project using native state management (Provider or BLoC).
2. Build a native OS process manager in Dart: When Flutter boots, it must execute the new Python backend as a hidden background sidecar process and safely terminate it upon application closure.
3. **Four independent workspaces** (NavigationRail): the app is split into separate sections that do not depend on each other:
   - **Projects:** Create and open labeled datasets. Start with **just a project name** (empty project, like Label Studio) or optionally set folders upfront. Each project stores `annotations.json` privately under `user_data/projects/{id}/`. Add an **images folder** later from the editor; exports go to your chosen folder or a default private `exports/` subfolder.
   - **Create Dataset:** Engine config (Florence-2 + SAM 2.1 / SAM 3.1), optional mining agent (download only or download + label), target `N`, output folder, and run progress. When the agent finishes, optionally open the result in the Editor.
   - **Editor:** Labeling workspace. Open a **project** from Projects, or use **Open folder** for legacy single-folder mode. The backend loads images from `images/` (or folder root) and labels from the private project store and/or `labels/*.txt` in the export folder. Images without labels can be annotated manually with **SAM point prompts** (click object → mask), brush, or eraser. Use **Update exported labels** to sync training exports to the export folder without writing `annotations.json` there.
   - **Tools:** Utilities (COCO ↔ YOLO, merge/split, batch rename — incremental) and **Licenses & third-party notices**.
4. **UI Engine Configurators (Create Dataset):** Dropdowns for `detection_model`, `segmentation_model` (none / SAM 2.1 variants / SAM 3.1), pipeline mode, prompts (`things_prompt` + `stuff_prompt` for panoptic), `N`, and dataset prompt before running the automated agent or label-folder pipeline.

#### PHASE 5: HARDWARE-ACCELERATED NATIVE CANVAS (EDITING SUITE)
Build a state-of-the-art interactive labeling editor in Flutter from scratch (replacing the legacy Matplotlib layout entirely):
1. Create a specialized Flutter view using `CustomPainter` and `GestureDetector`.
2. **Zero-Lag Overlay:** Render the image textures directly on the GPU, painting AI-predicted bounding boxes or high-vertex polygons using native `Path` drawing.
3. **Folder-first workflow:** The editor does not require running the agent first. `load_dataset` scans the chosen folder, imports YOLO labels if `annotations.json` is missing, and exposes every image for review.
4. **Human-in-the-Loop Tweaking (EASY_LABEL parity):** Match the legacy editor interaction model:
   - **Bbox mode** vs **segmentation mode** (inferred from polygon presence).
   - Left drag draws boxes; **E** toggles eraser (click to delete label under cursor).
   - **1–9** hotkeys select active class; **A/D** or arrows navigate with wrap.
   - **Middle mouse** pan, **wheel** zoom (~1.12×), dark Label Studio theme.
   - **Ctrl+Z / Ctrl+Y** undo/redo, **M** clears current image labels.
   - Clean polygon overlay (no vertex handles cluttering SAM masks).
5. **Empty-label support:** Images with no annotations still appear in the canvas so the user can label them from scratch.
6. **Coherent annotation modes:** The editor locks to **detection (bbox)** or **segmentation (mask)** based on `annotations.json` metadata and existing labels. Detection datasets only draw/view boxes; segmentation datasets only draw/view polygon masks (brush tool), never mixing shapes.
7. **Brush & eraser (segmentation):** Brush preview (Flutter `CustomPainter`) and backend mask commit share the same Bresenham + circular stamp algorithm. Each stroke is rasterized, merged with the existing class mask, then re-polygonized. Eraser subtracts from all category masks that intersect the stroke.
8. **On-demand export:** Edits persist to `annotations.json` immediately; training format folders update only via **Export labels** / **Update exported labels**.

---

### TECH STACK DETAILS FOR DATA TRANSMISSION
Optimize WebSocket communication to minimize latency:
- **Commands:** Flutter sends local system string paths (preventing raw image byte transfer over sockets). Python reads paths directly using OpenCV.
- **Coordinates Payload:** Python sends minimal flat JSON point loops: `[x1, y1, x2, y2, ...]` normalized to image dimensions.
- **Connection model:** One persistent `/ws` channel handles editor RPCs (`load_dataset`, brush, eraser, undo restore, etc.). Long-running **agent** and **pipeline** jobs open a dedicated WebSocket so streaming progress events do not collide with editor replies.

### DATASET FOLDER LAYOUT (Editor & Agent output)

#### Project mode (recommended)
```
user_data/projects/{project_id}/     # Private app storage (not in export folder)
├── project.json
├── annotations.json                 # Master COCO store — always here
├── cover.jpg                        # Thumbnail after images are added
└── exports/                         # Default export folder if none chosen

your_images_folder/                  # Linked later via "Add images folder"
├── 0001.jpg ...
└── images/ ...                      # Optional subfolder

your_export_folder/                  # Optional — override default exports/
├── labels/
└── ...
```

Create an **empty project** with only a name, then use **Add images folder** in the Editor (Label Studio-style). `annotations.json` is **not** written to the export folder in project mode.

#### Legacy single-folder mode (Open folder)
```
dataset_folder/
├── images/0001.jpg ...
├── annotations.json         # Master COCO store (same folder)
├── labels/                  # Optional — YOLO TXT (if selected)
├── voc/                     # Optional — Pascal VOC XML (detection)
├── semantic_masks/          # Optional — indexed PNG class maps (semantic)
├── annotations_rle.json     # Optional — RLE-encoded masks (semantic/instance)
├── instance_masks/          # Optional — one binary PNG per instance
└── panoptic/                # Optional — COCO panoptic PNG + panoptic.json
```

**Export format selection:** In **Create → Label export formats**, pick one or more training formats per pipeline mode. `annotations.json` is always written; other folders are generated only for checked formats.

**Interactive edits vs export:** Drawing boxes, brush strokes, SAM clicks, and eraser actions save only to the master `annotations.json` (fast). Training files (`labels/`, VOC, masks, etc.) are written when you click **Export labels** or **Update exported labels** in the Editor — not on every stroke.

| Pipeline mode | Available exports | Default |
|---------------|-------------------|---------|
| Detection | YOLO TXT, Pascal VOC | YOLO |
| Semantic | Indexed PNG, RLE JSON | Indexed PNG |
| Instance | YOLO seg TXT, binary masks, RLE JSON | YOLO |
| Panoptic | COCO Panoptic (PNG + JSON) | COCO Panoptic |

The Editor accepts any folder that contains images (in `images/` or at root). Labels are optional; missing labels mean manual annotation mode.

### IMPLEMENTATION STATUS (current build)

What is implemented today beyond the phase plan above:

#### Projects workspace
- Create a project with **name only** or with optional images/export folders upfront.
- Choose **Detection (bbox)** or **Segmentation (mask)** at creation; this sets the editor tool mode.
- Master store: `user_data/projects/{id}/annotations.json` — never copied to the export folder.
- Default export folder: `user_data/projects/{id}/exports/` unless overridden.
- **Add images folder** from the Editor when the project was created empty (Label Studio-style).
- Cover thumbnail generated when images are linked.
- Stray `annotations.json` files in user image/export folders are migrated or purged automatically.

#### Editor
- Open a **project** from Projects, or **Open folder** for legacy single-folder mode.
- Segmentation tools: **SAM point click**, **brush** (Bresenham + round stamps), **eraser brush** (raster subtract per category).
- Brush strokes merge into one mask per class; multiple strokes accumulate correctly.
- Detection tools: drag bbox, **E** eraser (click to delete box under cursor).
- **Export labels** / **Update exported labels** button toggles label based on whether exports already exist.
- Undo/redo, class hotkeys (1–9), A/D navigation, zoom/pan, clear image (**M**).
- Empty-project and loading/error states (no infinite spinner when dataset fails to load).

#### Backend performance & reliability
- **Persistent WebSocket** for editor RPCs (one connection, not one per stroke).
- **`_save_edits`**: interactive mutations write `annotations.json` only; no full export on every action.
- **`sync_exports`**: on-demand export to YOLO, VOC, semantic PNG, RLE, binary masks, or panoptic COCO.
- **Brush rasterization fix:** `_rasterize_segmentation` uses `cv2.fillPoly` + `bitwise_or` so polygon winding does not break mask merge or eraser intersection.

#### Create Dataset workspace
- Active project banner when a project is selected; pipeline/agent output can target that project.
- Pipeline and agent support `project_id` routing to private project storage.

#### Restart after backend changes
Interactive edits and brush fixes require a **backend restart** (close and reopen the app, or restart `python main.py`). Flutter hot reload alone does not reload Python code.

### BACKEND SETUP (Windows)
```powershell
cd backend
powershell -ExecutionPolicy Bypass -File setup_env.ps1
. .\.venv\Scripts\Activate.ps1
python main.py
```

- **SAM 2.1:** checkpoints download automatically to `checkpoints/` on first use.
- **SAM 3.1 (optional bundle):** set `HF_TOKEN` in `.env` and run `setup_env.ps1` or `python backend/download_sam3_checkpoint.py` before shipping the installer.