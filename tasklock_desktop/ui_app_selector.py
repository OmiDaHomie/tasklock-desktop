from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Callable

from tasklock_desktop.db import TaskLockRepository
from tasklock_desktop.theme import (
    AMBER_CONTAINER,
    AMBER_WARNING,
    CRIMSON_CONTAINER,
    CRIMSON_LOCKED,
    FONT_FAMILY,
    INDIGO_ACCENT,
    OBSIDIAN_BG,
    SLATE_OUTLINE,
    SLATE_SURFACE,
    SLATE_SURFACE_VARIANT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    apply_window_icon,
    bind_canvas_mousewheel,
)
from tasklock_desktop.win32_monitor import DesktopAppCandidate, discover_desktop_apps


class AppSelectorDialog(tk.Toplevel):
    """Modal window for selecting which desktop executables (.exe) to block."""

    def __init__(
        self,
        master: tk.Misc,
        repository: TaskLockRepository,
        on_changed: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._repo = repository
        self._on_changed = on_changed

        self.title("TaskLock — App Blocklist")
        self.geometry("560x660")
        self.minsize(480, 520)
        self.configure(bg=OBSIDIAN_BG)
        apply_window_icon(self)
        self.transient(master)
        self.grab_set()

        self._search_var = tk.StringVar()
        self._search_var.trace_add("write", lambda *_: self._render_list())

        self._custom_exe_var = tk.StringVar()
        self._candidates: list[DesktopAppCandidate] = discover_desktop_apps()

        self._build_ui()
        self._render_list()

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=OBSIDIAN_BG, padx=20, pady=16)
        header.pack(fill="x")

        tk.Label(
            header,
            text="App Blocklist",
            font=(FONT_FAMILY, 16, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Select apps to lock while today's tasks are incomplete.",
            font=(FONT_FAMILY, 10),
            fg=TEXT_SECONDARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w", pady=(2, 0))

        # Search input
        search_frame = tk.Frame(
            self,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=12,
            pady=8,
        )
        search_frame.pack(fill="x", padx=20)
        tk.Label(
            search_frame,
            text="Search:",
            font=(FONT_FAMILY, 10),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        ).pack(side="left", padx=(0, 8))
        search_entry = tk.Entry(
            search_frame,
            textvariable=self._search_var,
            font=(FONT_FAMILY, 10),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
        )
        search_entry.pack(side="left", fill="x", expand=True)

        # Strict mode notice
        if self._repo.is_strict_mode_enabled() and self._repo.get_today_incomplete_count() > 0:
            notice = tk.Frame(
                self,
                bg=AMBER_CONTAINER,
                highlightbackground=AMBER_WARNING,
                highlightthickness=1,
                padx=12,
                pady=8,
            )
            notice.pack(fill="x", padx=20, pady=(10, 0))
            tk.Label(
                notice,
                text="Strict Mode active: you can add apps, but blocked apps cannot be removed until today's tasks are done.",
                font=(FONT_FAMILY, 9),
                fg=AMBER_WARNING,
                bg=AMBER_CONTAINER,
                wraplength=490,
                justify="left",
            ).pack(anchor="w")

        # Scrollable list area
        list_container = tk.Frame(self, bg=OBSIDIAN_BG, padx=20, pady=12)
        list_container.pack(fill="both", expand=True)

        self._canvas = tk.Canvas(
            list_container,
            bg=OBSIDIAN_BG,
            highlightthickness=0,
        )
        scrollbar = tk.Scrollbar(
            list_container, orient="vertical", command=self._canvas.yview
        )
        self._list_frame = tk.Frame(self._canvas, bg=OBSIDIAN_BG)

        self._list_frame.bind(
            "<Configure>",
            lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas_window = self._canvas.create_window(
            (0, 0), window=self._list_frame, anchor="nw"
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfigure(self._canvas_window, width=e.width),
        )
        self._canvas.configure(yscrollcommand=scrollbar.set)

        self._canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        bind_canvas_mousewheel(self, self._canvas)

        # Custom .exe entry footer
        footer = tk.Frame(
            self,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=16,
            pady=12,
        )
        footer.pack(fill="x", padx=20, pady=(0, 16))

        tk.Label(
            footer,
            text="Can't find an app? Add by name or .exe (e.g. obs64 or vlc):",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        ).pack(anchor="w", pady=(0, 6))

        add_row = tk.Frame(footer, bg=SLATE_SURFACE)
        add_row.pack(fill="x")

        custom_entry = tk.Entry(
            add_row,
            textvariable=self._custom_exe_var,
            font=(FONT_FAMILY, 10),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE_VARIANT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
        )
        custom_entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        custom_entry.bind("<Return>", lambda _e: self._add_custom_exe())

        tk.Button(
            add_row,
            text="Add & Block",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=INDIGO_ACCENT,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=6,
            command=self._add_custom_exe,
        ).pack(side="right")

    def _render_list(self) -> None:
        for child in self._list_frame.winfo_children():
            child.destroy()

        blocked_map = {a.process_name.lower(): a for a in self._repo.get_blocked_apps()}
        merged: dict[str, DesktopAppCandidate] = {
            c.process_name: c for c in self._candidates
        }
        for proc, item in blocked_map.items():
            if proc not in merged:
                merged[proc] = DesktopAppCandidate(
                    process_name=proc,
                    display_name=item.display_name,
                    source="Custom",
                )

        query = self._search_var.get().strip().lower()
        items = list(merged.values())
        if query:
            items = [
                c
                for c in items
                if query in c.display_name.lower() or query in c.process_name.lower()
            ]

        items.sort(
            key=lambda c: (
                0 if c.process_name in blocked_map else 1,
                0 if c.source == "Running" else 1,
                c.display_name.lower(),
            )
        )

        if not items:
            tk.Label(
                self._list_frame,
                text="No matching apps found.",
                font=(FONT_FAMILY, 10),
                fg=TEXT_SECONDARY,
                bg=OBSIDIAN_BG,
                pady=24,
            ).pack()
            return

        for app in items:
            is_blocked = app.process_name in blocked_map
            self._render_app_row(app, is_blocked)

    def _render_app_row(self, app: DesktopAppCandidate, is_blocked: bool) -> None:
        border = CRIMSON_LOCKED if is_blocked else SLATE_OUTLINE
        row = tk.Frame(
            self._list_frame,
            bg=SLATE_SURFACE,
            highlightbackground=border,
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        row.pack(fill="x", pady=4)

        left = tk.Frame(row, bg=SLATE_SURFACE)
        left.pack(side="left", fill="x", expand=True)

        tk.Label(
            left,
            text=app.display_name,
            font=(FONT_FAMILY, 11, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
            anchor="w",
        ).pack(anchor="w")
        source_label = {
            "Running": "Running now",
            "Installed": "Installed app",
            "Popular": "Popular app",
            "Custom": "Custom app",
        }.get(app.source, app.source)
        tk.Label(
            left,
            text=source_label,
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
            anchor="w",
        ).pack(anchor="w")

        btn_bg = CRIMSON_CONTAINER if is_blocked else SLATE_SURFACE_VARIANT
        btn_fg = CRIMSON_LOCKED if is_blocked else TEXT_SECONDARY
        btn_text = "Blocked" if is_blocked else "Block"

        tk.Button(
            row,
            text=btn_text,
            font=(FONT_FAMILY, 9, "bold"),
            fg=btn_fg,
            bg=btn_bg,
            relief="flat",
            cursor="hand2",
            width=10,
            pady=5,
            command=lambda a=app, b=is_blocked: self._toggle_app(a, not b),
        ).pack(side="right", padx=(8, 0))

    def _toggle_app(self, app: DesktopAppCandidate, should_block: bool) -> None:
        res = self._repo.set_app_blocked(app.process_name, app.display_name, should_block)
        if not res.allowed:
            messagebox.showwarning("Strict Mode", res.reason, parent=self)
            return
        self._on_changed()
        self._render_list()

    def _add_custom_exe(self) -> None:
        raw = self._custom_exe_var.get().strip()
        if not raw:
            return
        proc = self._repo.normalize_process_name(raw)
        display = proc.removesuffix(".exe").replace("_", " ").title()
        res = self._repo.set_app_blocked(proc, display, True)
        if not res.allowed:
            messagebox.showwarning("Strict Mode", res.reason, parent=self)
            return
        self._custom_exe_var.set("")
        self._on_changed()
        self._render_list()
