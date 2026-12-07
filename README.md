# TaskLock Desktop (Windows)

A minimalist, dark-mode-first Windows desktop productivity app that blocks access to distracting `.exe` applications until all of today's scheduled tasks are marked complete — built with **zero third-party dependencies**.

> Looking for the Android companion app? See **[TaskLock (Android)](https://github.com/OmiDaHomie/tasklock-android)**.

---

## Key Features

- **Distraction Blocking Engine (`win32_monitor.py`):** Monitors active windows and running processes using native Win32 API bindings (`ctypes`), including process-alias handling (e.g., Steam / Riot launchers), debouncing, and a full-screen blocking overlay (`ui_overlay.py`).
- **Task & Habit Mechanics (`db.py`):** SQLite-backed daily tasks with priority ordering, estimated minutes, midnight rollover & archiving, recurring daily tasks, strict mode (blocks deleting tasks or unblocking apps while active), 30-day progress streaks, and RPG-style hero XP/reward loops.
- **Single-Instance Guard & App Discovery:** Prevents duplicate instances and automatically discovers installed desktop `.exe` candidates via Windows Registry (`winreg`) and Start Menu shortcuts.
- **Automated Unit Test Suite:** 16 `unittest` tests covering interception/debouncing, process aliases, schema migrations, midnight rollover, strict mode, hero stats/rewards, and single-instance locking.

---

## Architecture & Tradeoffs

- **Zero External Dependencies (Pure Python Standard Library):** Built exclusively on `tkinter`, `sqlite3`, `ctypes`, and `winreg` instead of Electron or PyQt.
  - *Tradeoff:* Tiny memory footprint, instant startup, zero supply-chain bloat, and no `pip install` required — trading some modern CSS-style widget polish for portability and reliability.
- **Modular Separation of Concerns:** Database/domain logic (`db.py`), Win32 OS monitoring (`win32_monitor.py`), theming (`theme.py`), and Tkinter views (`ui_main.py`, `ui_app_selector.py`, `ui_overlay.py`, `ui_progress.py`) are cleanly separated so the core blocker engine and repository are fully unit-testable without launching a GUI.

---

## Requirements

- Windows 10 / 11
- Python 3.10+ (standard library only)

---

## Run the App

```powershell
python main.py
```

Create a Desktop shortcut (optional):

```powershell
.\create_shortcut.ps1
```

## Run Unit Tests

```powershell
python -m unittest discover -s tests -v
```
