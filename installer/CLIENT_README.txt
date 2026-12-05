AUTOLABEL — Client install notes
================================

Requirements
------------
- Windows 10/11 (64-bit) or macOS 12+ (Apple Silicon or Intel build)
- Windows GPU installer: NVIDIA graphics card with a recent driver
- Windows CPU installer: no NVIDIA GPU (integrated graphics or CPU only)
- Internet on first launch (AI engine download) and when selecting a model
- Free disk space: app (~50 MB) + AI engine (CPU ~300 MB, NVIDIA GPU ~2.8 GB) + models you download (often 5–15 GB)

Installation (Windows)
----------------------
1. Run the installer that matches this PC:
   - AUTOLABEL-Setup-Windows-GPU.exe — NVIDIA dedicated GPU (CUDA). Does not work on AMD or Intel graphics.
   - AUTOLABEL-Setup-Windows-CPU.exe — no dedicated NVIDIA GPU.
2. If Windows SmartScreen appears: More info → Run anyway (installer is not code-signed yet).
3. Open AUTOLABEL from the Start menu.
   Installing one replaces the other. They share the same folder and app data.

First launch
------------
1. The GPU installer downloads the CUDA engine (~2.8 GB).
2. The CPU installer downloads the CPU engine (~300 MB).
3. The installer does not switch engines after install. To change, install the other setup.
4. Components are stored in %LOCALAPPDATA%\AUTOLABEL\runtime\ and persist across app updates.
5. AI model weights are NOT included. Install them from the Models page.
6. Web download searches Bing. No account is required.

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
Questions and bug reports: https://github.com/Kirtjonin72/AUTO_LABEL/issues
