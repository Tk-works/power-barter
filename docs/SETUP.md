# Local toolchain setup (Windows)

You're on Windows, so everything below is native — no WSL needed. WSL only becomes worth it if you hit weird USB-driver issues flashing the ESP32-S3 later, which is uncommon.

## 1. Python

Install Python 3.11 (matches what this simulation was tested against):

```powershell
winget install Python.Python.3.11
```

Or download from python.org — just tick "Add python.exe to PATH" during install.

Verify:

```powershell
python --version
```

## 2. Editor: PyCharm (already installed) + VS Code for firmware only

Use **PyCharm** for everything Python — Phases 1-6 and 8-10 (simulation, coordination engine, backend, dashboard). It has better refactoring, debugging, and interpreter/venv management than VS Code out of the box, and its Git integration (commit/diff/branch/merge UI) is solid — it's a GUI over the same git CLI, so the repo itself is editor-agnostic.

Point PyCharm at the project's `.venv` (Settings → Project → Python Interpreter → Add → Existing environment → `.venv\Scripts\python.exe`) once you've created it in step 4.

**PlatformIO** (needed for Phase 7 firmware only) doesn't have a native PyCharm plugin. Two options when you get there:
- Run PlatformIO Core from PyCharm's built-in terminal (`pio run`, `pio run -t upload`) — no GUI, works fine.
- Or install VS Code just for that phase, with the **PlatformIO IDE** extension. Not needed now — Phase 7 is a while off.

## 3. Git

```powershell
winget install Git.Git
```

Create a GitHub repo for this project now rather than later — given the phase count, you want history from day one, not from whenever you remember to `git init`.

## 4. Python project setup

From your project folder:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt` (repo root) currently has the Phase 1-2 essentials — numpy, pandas, matplotlib, scipy, pytest, pvlib (clear-sky PV model), requests (optional real-irradiance fetch). It has the later-phase libraries commented out; uncomment as we reach each phase rather than installing everything up front.

Run the tests and demos to confirm the environment works:

```powershell
python -m pytest -v
python -m simulation.engine
python -m simulation.community_engine
```

Run demos with `-m` from the repo root, not by pointing python directly at the file — that's what makes the `simulation.*` package imports resolve. You should see 19 tests pass and `phase1_household_demo.png` / `phase2_community_demo.png` appear in `simulation\`.

In PyCharm, right-click the repo root in the project tree → **Mark Directory as → Sources Root** once — after that, right-click → Run on any file inside `simulation/` works too, without needing `-m` from a terminal.

## 5. Firmware toolchain (Phase 7 — not needed yet, but for reference)

- **PlatformIO**, not the Arduino IDE — better dependency pinning, and the project config (`platformio.ini`) is plain text so it's git-friendly.
- Board target: `seeed_xiao_esp32s3` (built into PlatformIO's espressif32 platform).
- The XIAO ESP32S3 uses native USB (CDC), so Windows should recognise it without a separate driver install — unlike older boards that need CH340/CP210x drivers.
- LoRa: the XIAO ESP32S3 has no onboard LoRa radio, so you'll be pairing it with an external module (e.g. an SX1262/SX1276-based one, or Seeed's Wio-SX1262 expansion board). RadioLib is the library to use — it supports both chip families and is actively maintained.

## 6. What's not needed yet

Don't install FastAPI, the dashboard library, or PlatformIO's board packages until we hit the phase that needs them — the point of the phased requirements file is to keep your environment matched to what you're actually running, not accumulate everything up front.
