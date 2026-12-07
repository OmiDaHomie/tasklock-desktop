from __future__ import annotations

import os
import traceback
from datetime import datetime
from pathlib import Path

from tasklock_desktop.db import TaskLockRepository
from tasklock_desktop.ui_main import TaskLockMainWindow
from tasklock_desktop.win32_monitor import SingleInstanceGuard


def get_app_data_dir() -> Path:
    appdata = os.environ.get("LOCALAPPDATA") or str(Path.home())
    app_dir = Path(appdata) / "TaskLock"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def get_default_db_path() -> Path:
    return get_app_data_dir() / "tasklock.db"


def _log_startup_error(exc: BaseException) -> Path:
    log_path = get_app_data_dir() / "tasklock_error.log"
    tb = traceback.format_exc()
    timestamp = datetime.now().isoformat(timespec="seconds")
    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] Unhandled exception:\n{tb}\n")
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "TaskLock Desktop Error",
            f"TaskLock encountered an unexpected error:\n\n{exc}\n\nDetails logged to:\n{log_path}",
            parent=root,
        )
        root.destroy()
    except Exception:
        pass
    return log_path


def main() -> None:
    try:
        with SingleInstanceGuard() as guard:
            if not guard.is_primary:
                return
            repo = TaskLockRepository(get_default_db_path())
            try:
                app = TaskLockMainWindow(repo)
                app.mainloop()
            finally:
                repo.close()
    except Exception as exc:
        _log_startup_error(exc)
        raise


if __name__ == "__main__":
    main()
