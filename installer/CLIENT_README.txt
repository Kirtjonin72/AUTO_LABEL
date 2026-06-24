AUTOLABEL — Client install notes
================================

Requirements
------------
- Windows 10/11 (64-bit) or macOS 12+ (Apple Silicon or Intel build)
- NVIDIA GPU recommended on Windows (CUDA runtime downloaded on first launch)
- Internet on first launch (AI engine download) and when selecting a model
- Free disk space: app (~50 MB) + AI engine (1–4 GB) + models you download (often 5–15 GB)

Installation (Windows)
----------------------
1. Run AUTOLABEL-Setup.exe.
2. If Windows SmartScreen appears: More info → Run anyway (installer is not code-signed yet).
3. Open AUTOLABEL from the Start menu.

First launch
------------
1. AUTOLABEL detects your hardware (NVIDIA GPU and driver version).
2. With a compatible NVIDIA GPU: downloads CUDA acceleration components (~3.5 GB).
3. Without a compatible GPU: downloads a lighter CPU engine (~1 GB).
4. Components are stored in %LOCALAPPDATA%\AUTOLABEL\runtime\ and persist across app updates.
5. AI model weights are NOT included. They download when you select a model in Create or the Editor.
6. Enter your own contact email in Create → Web (required for Wikimedia downloads).

Data location
-------------
- User projects/settings: %LOCALAPPDATA%\AUTOLABEL\user_data
- AI engine (downloaded): %LOCALAPPDATA%\AUTOLABEL\runtime\
- Model weights (on demand): %LOCALAPPDATA%\AUTOLABEL\checkpoints\

Uninstalling AUTOLABEL removes the program and all data under
%LOCALAPPDATA%\AUTOLABEL\ (projects, runtime, models, logs).

Logs (support)
--------------
- %LOCALAPPDATA%\AUTOLABEL\logs\backend.log

Offline / testing without CDN
-----------------------------
Set environment variable AUTOLABEL_RUNTIME_DIR to a folder containing the runtime zip files
(for example release\runtimes\ after running scripts\build_runtime_artifacts.ps1).

Legal
-----
Third-party model licenses are included under the licenses/ folder and in the app under Legal.

Support
-------
Contact your AUTOLABEL provider for beta feedback and issues.
