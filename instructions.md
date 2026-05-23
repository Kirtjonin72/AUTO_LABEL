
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
The local AI compute architecture relies on two complementary open-source vision foundation models deployed in local VRAM using FP16 (Half-Precision) quantization to optimize resources:
1. **Microsoft Florence-2 (Base or Large):** Acts as the "Brain". Used for zero-shot text understanding, image filtering (via Visual Question Answering / Captioning), and automatic Bounding Box generation (via Phrase Grounding).
2. **Meta SAM 2 (Hiera Tiny, Small, Base+, or Large):** Acts as the "Geometric Surgeon". It ingests the bounding boxes predicted by Florence-2 and produces pixel-perfect instance, semantic, or panoptic masks.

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
- **Full Auto (Detection + Instance Segmentation):** Feeds Florence-2 bounding boxes as `box prompts` into the requested SAM 2 variant. Converts binary masks into highly optimized coordinate vectors (Polygons) using OpenCV contours (`cv2.findContours`).
- **Semantic & Panoptic Segmentation:** Computes automatic grid masks via SAM 2, queries Florence-2 to classify segments into categories, and applies a native pixel conflict matrix where instances overwrite semantic backgrounds.
*Note: Refer to the legacy `video_to_coco.py` and `coco_to_yolo.py` files only to replicate the frame extraction loops and export formats, but write the new logic in clean, async Python.*

#### PHASE 3: THE GLOBAL INTERNET MINING AGENT & GUARDRAIL FILTER (OPEN-WEB PIPELINE)
Build a brand-new, fully asynchronous `agent_service.py` component:
1. **Global Image Search Scraper:** The agent must utilize a lightweight internet search module (like `duckduckgo_search` or a dedicated Bing Image Search client). It must accept the user's raw text prompt and the mandatory target image count `N`.
2. **Asynchronous Stream Downloader:** Based on the extracted web URLs, the backend must launch an asynchronous pooling mechanism to download image files directly into a local temporary cache directory, handling broken links and timeouts gracefully.
3. **Strict Guardrail Filtering (Microsoft Florence-2):** Because the open web introduces massive visual noise (logos, unrelated graphics, corrupt files), every single downloaded image must be immediately evaluated by a local **Florence-2** instance (using VQA or Captioning tasks) to verify the target object's presence.
4. **The Strict N-Counter Target:** A local project counter increments only when Florence-2 marks an asset as "verified". The downloader loop must kill all active scraping threads and terminate **the exact microsecond the verified counter equals N**. All unverified cache images must be instantly deleted from local storage.
5. **Hands-Free AI Handover:** Once exactly N clean images are cached, the agent bypasses the GUI and pushes the batch straight into the **SAM 2** factory pipeline to compute the requested local masks (Instance, Semantic, or Panoptic).

#### PHASE 4: FLUTTER DESKTOP FOUNDATION & PROCESS MANAGEMENT
1. Initialize a clean, modular Flutter Desktop project using native state management (Provider or BLoC).
2. Build a native OS process manager in Dart: When Flutter boots, it must execute the new Python backend as a hidden background sidecar process and safely terminate it upon application closure.
3. **Three independent workspaces** (NavigationRail): the app is split into separate sections that do not depend on each other:
   - **Create Dataset:** Engine config (Florence-2 / SAM 2), mining agent prompt, target `N`, output folder, and run progress. When the agent finishes, optionally open the result in the Editor.
   - **Segmentation:** Standalone labeling workspace. The user browses any local folder; the backend loads images from `images/` (or the folder root) and labels from `annotations.json` and/or `labels/*.txt` (YOLO). Images without labels can be annotated manually with **SAM point prompts** (click object → SAM 2 mask) or eraser to delete masks.
   - **Tools:** Utilities such as COCO ↔ YOLO converters, dataset merge/split, and batch rename (implemented incrementally).
4. **UI Engine Configurators (Create Dataset):** Dropdowns for `detection_model`, `segmentation_model`, pipeline mode, `N`, and dataset prompt before running the automated agent.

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

---

### TECH STACK DETAILS FOR DATA TRANSMISSION
Optimize WebSocket communication to minimize latency:
- **Commands:** Flutter sends local system string paths (preventing raw image byte transfer over sockets). Python reads paths directly using OpenCV.
- **Coordinates Payload:** Python sends minimal flat JSON point loops: `[x1, y1, x2, y2, ...]` normalized to image dimensions.

### DATASET FOLDER LAYOUT (Editor & Agent output)
```
dataset_folder/
├── images/0001.jpg ...
├── labels/0001.txt ...      # YOLO (optional if annotations.json exists)
└── annotations.json         # COCO-style master store (created on first load or by agent)
```
The Editor accepts any folder that contains images (in `images/` or at root). Labels are optional; missing labels mean manual annotation mode.