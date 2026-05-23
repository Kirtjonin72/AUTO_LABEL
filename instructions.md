# PRODUCT REQUIREMENTS DOCUMENT (PRD) FOR CURSOR AI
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

#### PHASE 3: THE ONE-PROMPT DATASET GENERATOR (THE AGENT)
Create an asynchronous Orchestrator Class `SinglePromptAgent` inside `agent_service.py` that handles the payload `{"prompt": string, "total_images": int, "engine_config": dict}`:
1. **Mandatory Constraint Integration:** The pipeline must enforce a strict numeric input `N` for the exact number of images to download.
2. **Strict Mining Loop:** - Triggers parallel asynchronous downloads from free public image APIs (Pexels/Unsplash).
   - Every downloaded image is instantly sent to **Florence-2** for a swift local zero-shot verification filter (e.g., VQA task: Checking if the target object exists).
   - **The Guardrail:** If an image passes, the verified counter increments. The downloading loop must dynamically terminate **the exact moment the verified counter hits the mandatory N requested images**. All unverified images are instantly purged from the disk.
3. **Hands-Free Processing:** Once exactly N images are verified, the agent automatically feeds them into the Phase 2 Florence-2 + SAM 2 pipeline using the text prompt as the labeling class. It streams real-time status telemetry frames (e.g., `{"status": "mining", "current": 12, "target": 50}`) back to Flutter.

#### PHASE 4: FLUTTER DESKTOP FOUNDATION & PROCESS MANAGEMENT
1. Initialize a clean, modular Flutter Desktop project using native state management (Provider or BLoC).
2. Build a native OS process manager in Dart: When Flutter boots, it must execute the new Python backend as a hidden background sidecar process and safely terminate it upon application closure.
3. **UI Engine Configurators:** Build dropdowns and toggles allowing the user to select the `detection_model` (Florence-2 variant), `segmentation_model` (SAM 2 variant / None), enter the mandatory `N` count field, and type the dataset prompt before executing an automated run.

#### PHASE 5: HARDWARE-ACCELERATED NATIVE CANVAS (EDITING SUITE)
Build a state-of-the-art interactive labeling editor in Flutter from scratch (replacing the legacy Matplotlib layout entirely):
1. Create a specialized Flutter view using `CustomPainter` and `GestureDetector`.
2. **Zero-Lag Overlay:** Render the image textures directly on the GPU, painting the AI-predicted bounding boxes or high-vertex polygons using native `Path` drawing.
3. **Human-in-the-Loop Tweaking:** Allow the user to zoom, pan, select individual vertices of a polygon, and drag them to adjust boundaries manually at +60 FPS. Changes must be emitted back via WebSockets to update the centralized Python COCO/YOLO database structure.

---

### TECH STACK DETAILS FOR DATA TRANSMISSION
Optimize WebSocket communication to minimize latency:
- **Commands:** Flutter sends local system string paths (preventing raw image byte transfer over sockets). Python reads paths directly using OpenCV.
- **Coordinates Payload:** Python sends minimal flat JSON point loops: `[x1, y1, x2, y2, ...]` normalized to image dimensions.

Let's begin by generating the brand-new Python backend folder layout, the local WebSocket server initialization, and the modular `AIEngineFactory` class for Phase 1. Keep it minimal, modular, and extremely clean. If you have any doubts before starting, apply the 90% Confidence Rule now.