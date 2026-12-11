# Task Manager (Python Only)

An Android-style **Task Manager** built **100% in Python** using the standard library (`ctypes` Win32 APIs, `http.server`, `sqlite3`, `json`, `subprocess`, and `unittest`) with a modern live Web UI—no Kotlin, no Android Studio, and zero `pip` installs required.

## Features

- **Per-Process CPU Utilization & Memory Monitoring**:
  - Measures live CPU utilization (%) and working-set memory (MB) for running processes, plus a rolling system CPU sparkline and RAM summary bar.
  - Supports three telemetry modes:
    1. **Live PC** (default on Windows): Uses Win32 `GetSystemTimes`, `CreateToolhelp32Snapshot`, `GetProcessTimes`, and `GetProcessMemoryInfo` via Python `ctypes` for real per-process CPU % and memory.
    2. **Android Demo**: Simulates realistic fluctuating Android processes (`com.render.craftgame`, `com.video.streambox`, `com.social.feedapp`, etc.) with Foreground/Service/Background/Cached states.
    3. **Android (ADB)**: Connects to an Android phone/emulator via `adb shell top` and force-stops packages with `adb shell am force-stop` when `adb` is available.
- **Automatic Process Termination Engine**:
  - Create per-process rules to terminate a target process automatically when:
    - **CPU exceeds threshold** (e.g., terminate `python.exe` or `com.video.streambox` whenever CPU >= 35%)
    - **Periodic interval** (e.g., every 1, 5, 15, or 30 minutes while active)
    - **Whenever in background** (Background or Cached state)
  - Protects Task Manager itself and critical OS processes from accidental termination.
  - Includes a **Spawn CPU Test Worker** button in **Live PC** mode to test live CPU % detection and automatic termination safely.
- **Termination Activity Log**:
  - Persists rules and every manual/automatic termination record locally in SQLite (`~/.taskmanager_py/taskmanager.db`) and preferences in JSON (`~/.taskmanager_py/preferences.json`).

## Project Structure

```text
Task Manager 2/
├── main.py
├── README.md
├── taskmanager/
│   ├── domain/
│   │   ├── cpu_math.py
│   │   ├── evaluator.py
│   │   └── models.py
│   ├── data/
│   │   ├── adb_telemetry.py
│   │   ├── demo_telemetry.py
│   │   ├── storage.py
│   │   └── win32_telemetry.py
│   ├── service/
│   │   └── monitor_service.py
│   └── web/
│       ├── server.py
│       └── static/
│           ├── app.js
│           ├── index.html
│           └── styles.css
└── tests/
    ├── test_cpu_math.py
    ├── test_evaluator.py
    ├── test_monitor_service.py
    ├── test_storage.py
    └── test_web_server.py
```

## Run Live Locally (Full PC + ADB + Demo)

```powershell
cd "c:\Users\harsh\OneDrive\Desktop\Desktop\Task Manager 2"
python main.py
```

Opens automatically in your browser on `http://127.0.0.1:8765` (use `python main.py --no-browser` to start without opening a tab).

## Host Directly on GitHub Pages (Static Demo)

The `docs/` folder contains a standalone browser version of the Android CPU simulation, auto-termination rule engine, and `localStorage` activity log so the UI can be hosted directly from GitHub Pages:

1. Push the `docs/` folder to your `main` branch.
2. On GitHub, open **Settings → Pages**.
3. Under **Build and deployment**, set **Source** to **Deploy from a branch**, select branch **`main`** and folder **`/docs`**, then click **Save**.
4. Your live demo will be available at `https://harshpatil17.github.io/TaskManager/`.

## Run Unit Tests

```powershell
python -m unittest discover -s tests -v
```
