from __future__ import annotations

import sys
import tkinter as tk
from datetime import date
from tkinter import messagebox
from typing import Optional

from tasklock_desktop.db import HeroStats, RewardItem, TaskItem, TaskLockRepository
from tasklock_desktop.theme import (
    AMBER_CONTAINER,
    AMBER_WARNING,
    CRIMSON_CONTAINER,
    CRIMSON_LOCKED,
    EMERALD_CONTAINER,
    EMERALD_UNLOCKED,
    FONT_FAMILY,
    HABITICA_VIOLET,
    HABITICA_VIOLET_CONTAINER,
    HABITICA_VIOLET_HOVER,
    HP_CRIMSON,
    HP_CRIMSON_CONTAINER,
    INDIGO_ACCENT,
    INDIGO_CONTAINER,
    INDIGO_HOVER,
    OBSIDIAN_BG,
    RPG_GOLD,
    RPG_GOLD_CONTAINER,
    SLATE_OUTLINE,
    SLATE_SURFACE,
    SLATE_SURFACE_VARIANT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    XP_AMBER,
    apply_window_icon,
    bind_canvas_mousewheel,
)
from tasklock_desktop.ui_app_selector import AppSelectorDialog
from tasklock_desktop.ui_overlay import BlockedOverlayWindow
from tasklock_desktop.ui_progress import MonthlyProgressCard
from tasklock_desktop.win32_monitor import (
    BlockerEngine,
    get_foreground_window_info,
    minimize_window,
    terminate_process_family,
)


class TaskEditorDialog(tk.Toplevel):
    """Modal dialog for adding or editing a daily task."""

    PRIORITY_OPTIONS = (
        (0, "Low", TEXT_SECONDARY, SLATE_SURFACE_VARIANT),
        (1, "Normal", INDIGO_ACCENT, INDIGO_CONTAINER),
        (2, "High", AMBER_WARNING, AMBER_CONTAINER),
    )
    ESTIMATE_OPTIONS = (
        (None, "None"),
        (5, "5m"),
        (15, "15m"),
        (25, "25m"),
        (45, "45m"),
    )

    def __init__(
        self,
        master: tk.Misc,
        dialog_title: str,
        initial_title: str = "",
        initial_description: str = "",
        initial_priority: int = 1,
        initial_is_recurring: bool = False,
        initial_estimated_minutes: Optional[int] = None,
        on_save: Optional[callable] = None,
    ) -> None:
        super().__init__(master)
        self._on_save = on_save

        self.title(dialog_title)
        self.geometry("440x435")
        self.resizable(False, False)
        self.configure(bg=OBSIDIAN_BG)
        apply_window_icon(self)
        self.transient(master)
        self.grab_set()
        self.bind("<Escape>", lambda _e: self.destroy())

        self._title_var = tk.StringVar(value=initial_title)
        self._desc_var = tk.StringVar(value=initial_description)
        self._priority_var = tk.IntVar(value=initial_priority)
        self._recurring_var = tk.BooleanVar(value=initial_is_recurring)
        self._estimate_value: Optional[int] = initial_estimated_minutes
        self._priority_buttons: dict[int, tk.Button] = {}
        self._estimate_buttons: dict[Optional[int], tk.Button] = {}

        body = tk.Frame(self, bg=OBSIDIAN_BG, padx=20, pady=18)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="Task Title",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w")

        title_entry = tk.Entry(
            body,
            textvariable=self._title_var,
            font=(FONT_FAMILY, 11),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
        )
        title_entry.pack(fill="x", ipady=7, pady=(4, 12))
        title_entry.focus_set()
        title_entry.bind("<Return>", lambda _e: self._save())

        tk.Label(
            body,
            text="Notes (optional)",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w")

        desc_entry = tk.Entry(
            body,
            textvariable=self._desc_var,
            font=(FONT_FAMILY, 10),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
        )
        desc_entry.pack(fill="x", ipady=7, pady=(4, 12))
        desc_entry.bind("<Return>", lambda _e: self._save())

        tk.Label(
            body,
            text="Priority",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w")

        prio_row = tk.Frame(body, bg=OBSIDIAN_BG)
        prio_row.pack(fill="x", pady=(4, 12))
        for val, label, _fg, _bg in self.PRIORITY_OPTIONS:
            btn = tk.Button(
                prio_row,
                text=label,
                font=(FONT_FAMILY, 9, "bold"),
                relief="flat",
                cursor="hand2",
                pady=6,
                command=lambda v=val: self._select_priority(v),
            )
            btn.pack(side="left", fill="x", expand=True, padx=(0 if val == 0 else 4, 0))
            self._priority_buttons[val] = btn
        self._refresh_priority_buttons()

        tk.Label(
            body,
            text="Time Estimate",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w")

        est_row = tk.Frame(body, bg=OBSIDIAN_BG)
        est_row.pack(fill="x", pady=(4, 12))
        for idx, (val, label) in enumerate(self.ESTIMATE_OPTIONS):
            btn = tk.Button(
                est_row,
                text=label,
                font=(FONT_FAMILY, 9, "bold"),
                relief="flat",
                cursor="hand2",
                pady=6,
                command=lambda v=val: self._select_estimate(v),
            )
            btn.pack(side="left", fill="x", expand=True, padx=(0 if idx == 0 else 4, 0))
            self._estimate_buttons[val] = btn
        self._refresh_estimate_buttons()

        tk.Checkbutton(
            body,
            text="↻ Daily (auto-resets each morning)",
            variable=self._recurring_var,
            font=(FONT_FAMILY, 10),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
            selectcolor=SLATE_SURFACE,
            activebackground=OBSIDIAN_BG,
            activeforeground=TEXT_PRIMARY,
            cursor="hand2",
        ).pack(anchor="w", pady=(0, 14))

        btns = tk.Frame(body, bg=OBSIDIAN_BG)
        btns.pack(fill="x")

        tk.Button(
            btns,
            text="Save",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=INDIGO_ACCENT,
            activebackground=INDIGO_HOVER,
            relief="flat",
            cursor="hand2",
            padx=18,
            pady=8,
            command=self._save,
        ).pack(side="right")

        tk.Button(
            btns,
            text="Cancel",
            font=(FONT_FAMILY, 10),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE_VARIANT,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=8,
            command=self.destroy,
        ).pack(side="right", padx=(0, 8))

    def _select_priority(self, value: int) -> None:
        self._priority_var.set(value)
        self._refresh_priority_buttons()

    def _refresh_priority_buttons(self) -> None:
        selected = self._priority_var.get()
        for val, _label, fg, bg in self.PRIORITY_OPTIONS:
            btn = self._priority_buttons[val]
            if val == selected:
                btn.configure(fg=fg, bg=bg, highlightbackground=fg, highlightthickness=1)
            else:
                btn.configure(fg=TEXT_SECONDARY, bg=SLATE_SURFACE, highlightthickness=0)

    def _select_estimate(self, value: Optional[int]) -> None:
        self._estimate_value = value
        self._refresh_estimate_buttons()

    def _refresh_estimate_buttons(self) -> None:
        for val, _label in self.ESTIMATE_OPTIONS:
            btn = self._estimate_buttons[val]
            if val == self._estimate_value:
                btn.configure(
                    fg=INDIGO_ACCENT,
                    bg=INDIGO_CONTAINER,
                    highlightbackground=INDIGO_ACCENT,
                    highlightthickness=1,
                )
            else:
                btn.configure(fg=TEXT_SECONDARY, bg=SLATE_SURFACE, highlightthickness=0)

    def _save(self) -> None:
        title = self._title_var.get().strip()
        if not title:
            messagebox.showwarning("Missing Title", "Please enter a task title.", parent=self)
            return
        if self._on_save:
            self._on_save(
                title,
                self._desc_var.get().strip(),
                self._priority_var.get(),
                self._recurring_var.get(),
                self._estimate_value,
            )
        self.destroy()


def _draw_hero_avatar(canvas: tk.Canvas) -> None:
    """Draw a crisp 14x14 pixel-art knight/shield RPG avatar on a 56x56 Canvas."""
    canvas.delete("all")
    palette = {
        ".": SLATE_SURFACE_VARIANT,
        "V": HABITICA_VIOLET,
        "D": "#4A2E85",
        "G": RPG_GOLD,
        "S": "#CBD5E1",
        "M": "#94A3B8",
        "K": "#1E1B4B",
    }
    sprite = [
        "......GG......",
        ".....GGGG.....",
        "....VVVVVV....",
        "...VSSSSSSV...",
        "...SSKKKKSS...",
        "...SSGKKGSS...",
        "...SSSSSSSS...",
        "..VVMMMMMMVV..",
        "..VGGGGGGGGV..",
        "..VVVVVVVVVV..",
        "..VVDGGGGDVV..",
        "...VDGGGGDV...",
        "....VDGGDV....",
        ".....VVVV.....",
    ]
    cell = 4
    for r, row in enumerate(sprite):
        for c, ch in enumerate(row):
            color = palette.get(ch, SLATE_SURFACE_VARIANT)
            if color != SLATE_SURFACE_VARIANT:
                canvas.create_rectangle(
                    c * cell,
                    r * cell,
                    (c + 1) * cell,
                    (r + 1) * cell,
                    fill=color,
                    outline="",
                )


class TaskLockMainWindow(tk.Tk):
    """Main desktop application window for TaskLock."""

    POLL_INTERVAL_MS = 350 if sys.platform == "win32" else 2_000
    MIDNIGHT_CHECK_MS = 15_000
    TASK_REWARDS = {
        0: (15, 5),
        1: (25, 10),
        2: (40, 18),
    }

    def __init__(self, repository: TaskLockRepository) -> None:
        super().__init__()
        self._repo = repository
        self._blocker_engine = BlockerEngine()
        self._monitor_enabled = True
        self._active_overlay: Optional[BlockedOverlayWindow] = None
        self._last_known_date = date.today().isoformat()
        self._active_tab = "all"
        self._tab_buttons: dict[str, tk.Button] = {}
        self._reward_title_var = tk.StringVar()
        self._reward_cost_var = tk.StringVar(value="25")

        # Focus Sprint Timer state
        self._sprint_remaining_sec = 0
        self._sprint_running = False
        self._sprint_paused = False
        self._sprint_after_id: Optional[str] = None

        # Run startup midnight maintenance in case app was closed overnight
        self._repo.perform_midnight_maintenance(self._last_known_date)

        self.title("TaskLock — RPG Focus & Quest Blocker")
        self.geometry("740x940")
        self.minsize(600, 740)
        self.configure(bg=OBSIDIAN_BG)
        apply_window_icon(self)

        self.protocol("WM_DELETE_WINDOW", self._on_close_requested)
        self.bind("<Control-n>", lambda _e: self._open_add_task_dialog())
        self.bind("<Control-N>", lambda _e: self._open_add_task_dialog())
        self.bind("<F5>", lambda _e: self._handle_manual_refresh())

        self._build_ui()
        self._refresh_ui()

        self.after(self.POLL_INTERVAL_MS, self._poll_foreground_app)
        self.after(self.MIDNIGHT_CHECK_MS, self._check_midnight_rollover)

    def _build_ui(self) -> None:
        # Top App Bar
        topbar = tk.Frame(self, bg=OBSIDIAN_BG, padx=22, pady=12)
        topbar.pack(fill="x")

        title_col = tk.Frame(topbar, bg=OBSIDIAN_BG)
        title_col.pack(side="left")
        tk.Label(
            title_col,
            text="TaskLock",
            font=(FONT_FAMILY, 20, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Habitica-Style Quest & Focus Blocker",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=OBSIDIAN_BG,
        ).pack(anchor="w")

        self._blocked_apps_btn = tk.Button(
            topbar,
            text="Blocked Apps (0)",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=INDIGO_CONTAINER,
            activebackground=INDIGO_ACCENT,
            activeforeground=TEXT_PRIMARY,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=8,
            command=self._open_app_selector,
        )
        self._blocked_apps_btn.pack(side="right")

        # Hero RPG Header Card
        hero_card = tk.Frame(
            self,
            bg=SLATE_SURFACE,
            highlightbackground=HABITICA_VIOLET,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        hero_card.pack(fill="x", padx=22, pady=(0, 10))

        self._hero_avatar = tk.Canvas(
            hero_card,
            width=56,
            height=56,
            bg=SLATE_SURFACE_VARIANT,
            highlightbackground=RPG_GOLD,
            highlightthickness=1,
        )
        self._hero_avatar.pack(side="left", padx=(0, 14))
        _draw_hero_avatar(self._hero_avatar)

        hero_stats_col = tk.Frame(hero_card, bg=SLATE_SURFACE)
        hero_stats_col.pack(side="left", fill="x", expand=True)

        hero_top_row = tk.Frame(hero_stats_col, bg=SLATE_SURFACE)
        hero_top_row.pack(fill="x", pady=(0, 6))

        self._hero_title_lbl = tk.Label(
            hero_top_row,
            text="Lv. 1 • Focus Apprentice",
            font=(FONT_FAMILY, 12, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
            anchor="w",
        )
        self._hero_title_lbl.pack(side="left")

        self._hero_gold_badge = tk.Label(
            hero_top_row,
            text="🪙 0 Gold",
            font=(FONT_FAMILY, 9, "bold"),
            fg=RPG_GOLD,
            bg=RPG_GOLD_CONTAINER,
            highlightbackground=RPG_GOLD,
            highlightthickness=1,
            padx=10,
            pady=2,
        )
        self._hero_gold_badge.pack(side="right")

        # HP Bar Row
        hp_row = tk.Frame(hero_stats_col, bg=SLATE_SURFACE)
        hp_row.pack(fill="x", pady=(0, 4))

        self._hp_lbl = tk.Label(
            hp_row,
            text="❤️ HP 50/50",
            font=(FONT_FAMILY, 8, "bold"),
            fg=HP_CRIMSON,
            bg=SLATE_SURFACE,
            width=14,
            anchor="w",
        )
        self._hp_lbl.pack(side="left")

        self._hp_track = tk.Frame(
            hp_row,
            bg=SLATE_SURFACE_VARIANT,
            height=9,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
        )
        self._hp_track.pack(side="left", fill="x", expand=True)
        self._hp_track.pack_propagate(False)
        self._hp_fill = tk.Frame(self._hp_track, bg=HP_CRIMSON)
        self._hp_fill.place(relx=0, rely=0, relheight=1.0, relwidth=1.0)

        # XP Bar Row
        xp_row = tk.Frame(hero_stats_col, bg=SLATE_SURFACE)
        xp_row.pack(fill="x")

        self._xp_lbl = tk.Label(
            xp_row,
            text="⭐ XP 0/100",
            font=(FONT_FAMILY, 8, "bold"),
            fg=XP_AMBER,
            bg=SLATE_SURFACE,
            width=14,
            anchor="w",
        )
        self._xp_lbl.pack(side="left")

        self._xp_track = tk.Frame(
            xp_row,
            bg=SLATE_SURFACE_VARIANT,
            height=9,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
        )
        self._xp_track.pack(side="left", fill="x", expand=True)
        self._xp_track.pack_propagate(False)
        self._xp_fill = tk.Frame(self._xp_track, bg=XP_AMBER)
        self._xp_fill.place(relx=0, rely=0, relheight=1.0, relwidth=0.0)

        # Lock Status Banner
        self._banner_frame = tk.Frame(
            self,
            bg=EMERALD_CONTAINER,
            highlightbackground=EMERALD_UNLOCKED,
            highlightthickness=1,
            padx=18,
            pady=14,
        )
        self._banner_frame.pack(fill="x", padx=22, pady=(0, 10))

        self._banner_title = tk.Label(
            self._banner_frame,
            text="UNLOCKED: All tasks done!",
            font=(FONT_FAMILY, 13, "bold"),
            fg=EMERALD_UNLOCKED,
            bg=EMERALD_CONTAINER,
            anchor="w",
        )
        self._banner_title.pack(fill="x")

        self._banner_sub = tk.Label(
            self._banner_frame,
            text="",
            font=(FONT_FAMILY, 10),
            fg=TEXT_PRIMARY,
            bg=EMERALD_CONTAINER,
            anchor="w",
        )
        self._banner_sub.pack(fill="x", pady=(2, 8))

        # Today's Progress Bar inside Banner
        self._progress_row = tk.Frame(self._banner_frame, bg=EMERALD_CONTAINER)
        self._progress_row.pack(fill="x")

        self._progress_track = tk.Frame(
            self._progress_row,
            bg=SLATE_SURFACE,
            height=8,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
        )
        self._progress_track.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self._progress_track.pack_propagate(False)

        self._progress_fill = tk.Frame(self._progress_track, bg=EMERALD_UNLOCKED)
        self._progress_fill.place(relx=0, rely=0, relheight=1.0, relwidth=0.0)

        self._progress_lbl = tk.Label(
            self._progress_row,
            text="0 / 0 tasks • 0%",
            font=(FONT_FAMILY, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=EMERALD_CONTAINER,
        )
        self._progress_lbl.pack(side="right")

        # Always-visible 30-Day Progress Heatmap & Streaks
        self._monthly_progress_card = MonthlyProgressCard(self)
        self._monthly_progress_card.pack(fill="x", padx=22, pady=(0, 10))

        # Controls Row: Monitor Status + Strict Mode
        controls = tk.Frame(self, bg=OBSIDIAN_BG, padx=22)
        controls.pack(fill="x", pady=(0, 12))

        # Monitor Card
        self._monitor_card = tk.Frame(
            controls,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        self._monitor_card.pack(side="left", fill="both", expand=True, padx=(0, 6))

        tk.Label(
            self._monitor_card,
            text="Window Monitor",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
        ).pack(anchor="w")
        self._monitor_status_lbl = tk.Label(
            self._monitor_card,
            text="Active (Win32)",
            font=(FONT_FAMILY, 9),
            fg=EMERALD_UNLOCKED,
            bg=SLATE_SURFACE,
        )
        self._monitor_status_lbl.pack(anchor="w", pady=(2, 6))

        self._monitor_toggle_btn = tk.Button(
            self._monitor_card,
            text="Pause Monitor",
            font=(FONT_FAMILY, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE_VARIANT,
            relief="flat",
            cursor="hand2",
            pady=4,
            command=self._toggle_monitor,
        )
        self._monitor_toggle_btn.pack(fill="x")

        # Strict Mode Card
        self._strict_card = tk.Frame(
            controls,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        self._strict_card.pack(side="right", fill="both", expand=True, padx=(6, 0))

        tk.Label(
            self._strict_card,
            text="Strict Mode",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
        ).pack(anchor="w")
        self._strict_status_lbl = tk.Label(
            self._strict_card,
            text="Off",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        )
        self._strict_status_lbl.pack(anchor="w", pady=(2, 6))

        self._strict_toggle_btn = tk.Button(
            self._strict_card,
            text="Enable Strict Mode",
            font=(FONT_FAMILY, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE_VARIANT,
            relief="flat",
            cursor="hand2",
            pady=4,
            command=self._toggle_strict_mode,
        )
        self._strict_toggle_btn.pack(fill="x")

        # Focus Sprint Timer Bar
        self._sprint_card = tk.Frame(
            self,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        self._sprint_card.pack(fill="x", padx=22, pady=(0, 10))

        sprint_left = tk.Frame(self._sprint_card, bg=SLATE_SURFACE)
        sprint_left.pack(side="left")

        self._sprint_time_lbl = tk.Label(
            sprint_left,
            text="00:00",
            font=(FONT_FAMILY, 14, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
        )
        self._sprint_time_lbl.pack(side="left", padx=(0, 10))

        self._sprint_status_lbl = tk.Label(
            sprint_left,
            text="Focus Sprint — pick a tiny start",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        )
        self._sprint_status_lbl.pack(side="left")

        sprint_right = tk.Frame(self._sprint_card, bg=SLATE_SURFACE)
        sprint_right.pack(side="right")

        for mins, label in ((5, "5m Tiny Start"), (15, "15m Sprint"), (25, "25m Focus")):
            tk.Button(
                sprint_right,
                text=label,
                font=(FONT_FAMILY, 8, "bold"),
                fg=INDIGO_ACCENT,
                bg=INDIGO_CONTAINER,
                activebackground=INDIGO_ACCENT,
                activeforeground=TEXT_PRIMARY,
                relief="flat",
                cursor="hand2",
                padx=8,
                pady=4,
                command=lambda m=mins: self._start_sprint(m),
            ).pack(side="left", padx=(0, 4))

        self._sprint_pause_btn = tk.Button(
            sprint_right,
            text="Pause",
            font=(FONT_FAMILY, 8, "bold"),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE_VARIANT,
            relief="flat",
            cursor="hand2",
            padx=8,
            pady=4,
            state="disabled",
            command=self._toggle_sprint_pause,
        )
        self._sprint_pause_btn.pack(side="left", padx=(4, 4))

        tk.Button(
            sprint_right,
            text="Reset",
            font=(FONT_FAMILY, 8),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE_VARIANT,
            relief="flat",
            cursor="hand2",
            padx=8,
            pady=4,
            command=self._reset_sprint,
        ).pack(side="left")

        # Habitica Tabs + Add Task Button
        tasks_hdr = tk.Frame(self, bg=OBSIDIAN_BG, padx=22, pady=6)
        tasks_hdr.pack(fill="x")

        tabs_row = tk.Frame(tasks_hdr, bg=OBSIDIAN_BG)
        tabs_row.pack(side="left")

        for tab_key, tab_label in (
            ("all", "All"),
            ("dailies", "Dailies"),
            ("todos", "To-Dos"),
            ("rewards", "Rewards"),
        ):
            btn = tk.Button(
                tabs_row,
                text=tab_label,
                font=(FONT_FAMILY, 9, "bold"),
                relief="flat",
                cursor="hand2",
                padx=12,
                pady=5,
                command=lambda k=tab_key: self._select_tab(k),
            )
            btn.pack(side="left", padx=(0, 6))
            self._tab_buttons[tab_key] = btn

        self._tasks_counter = tk.Label(
            tasks_hdr,
            text="0 / 0 done",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=OBSIDIAN_BG,
        )
        self._tasks_counter.pack(side="left", padx=(8, 0))

        tk.Button(
            tasks_hdr,
            text="+ Add Task",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=HABITICA_VIOLET,
            activebackground=HABITICA_VIOLET_HOVER,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=6,
            command=self._open_add_task_dialog,
        ).pack(side="right")

        # Scrollable Task List
        list_outer = tk.Frame(self, bg=OBSIDIAN_BG)
        list_outer.pack(fill="both", expand=True, padx=22, pady=(4, 18))

        self._canvas = tk.Canvas(list_outer, bg=OBSIDIAN_BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(list_outer, orient="vertical", command=self._canvas.yview)
        self._task_list_frame = tk.Frame(self._canvas, bg=OBSIDIAN_BG)

        self._task_list_frame.bind(
            "<Configure>",
            lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas_window = self._canvas.create_window(
            (0, 0), window=self._task_list_frame, anchor="nw"
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfigure(self._canvas_window, width=e.width),
        )
        self._canvas.configure(yscrollcommand=scrollbar.set)

        self._canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        bind_canvas_mousewheel(self, self._canvas)

        # Subtle status / shortcut bar
        status_bar = tk.Frame(self, bg=SLATE_SURFACE, padx=22, pady=6)
        status_bar.pack(fill="x", side="bottom")
        self._status_lbl = tk.Label(
            status_bar,
            text="Ctrl+N: New Task  •  F5: Refresh",
            font=(FONT_FAMILY, 8),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
            anchor="w",
        )
        self._status_lbl.pack(fill="x")

    def _select_tab(self, tab_key: str) -> None:
        self._active_tab = tab_key
        self._refresh_ui()

    def _refresh_tab_buttons(self) -> None:
        for key, btn in self._tab_buttons.items():
            if key == self._active_tab:
                if key == "rewards":
                    btn.configure(
                        fg=RPG_GOLD,
                        bg=RPG_GOLD_CONTAINER,
                        highlightbackground=RPG_GOLD,
                        highlightthickness=1,
                    )
                else:
                    btn.configure(
                        fg=TEXT_PRIMARY,
                        bg=HABITICA_VIOLET,
                        highlightbackground=HABITICA_VIOLET,
                        highlightthickness=1,
                    )
            else:
                btn.configure(
                    fg=TEXT_SECONDARY,
                    bg=SLATE_SURFACE_VARIANT,
                    highlightthickness=0,
                )

    def _refresh_hero_card(self, hero: HeroStats) -> None:
        self._hero_title_lbl.configure(text=f"Lv. {hero.level} • {hero.hero_title}")
        self._hero_gold_badge.configure(text=f"🪙 {hero.gold} Gold")

        hp_ratio = max(0.0, min(1.0, hero.hp / hero.max_hp)) if hero.max_hp > 0 else 0.0
        self._hp_lbl.configure(text=f"❤️ HP {hero.hp}/{hero.max_hp}")
        self._hp_fill.place(relx=0, rely=0, relheight=1.0, relwidth=hp_ratio)

        xp_ratio = max(0.0, min(1.0, hero.xp / hero.xp_to_next)) if hero.xp_to_next > 0 else 0.0
        self._xp_lbl.configure(text=f"⭐ XP {hero.xp}/{hero.xp_to_next}")
        self._xp_fill.place(relx=0, rely=0, relheight=1.0, relwidth=xp_ratio)

    def _refresh_ui(self) -> None:
        tasks = self._repo.get_today_tasks()
        hero = self._repo.get_hero_stats()
        total_count = len(tasks)
        incomplete_count = sum(1 for t in tasks if not t.is_completed)
        done_count = total_count - incomplete_count
        blocked_count = len(self._repo.get_blocked_process_names())
        strict_on = self._repo.is_strict_mode_enabled()
        monthly_progress = self._repo.get_30_day_progress()

        # Hero RPG Card & Tab Highlights
        self._refresh_hero_card(hero)
        self._refresh_tab_buttons()

        # Topbar & always-visible 30-day progress card
        self._blocked_apps_btn.configure(text=f"Blocked Apps ({blocked_count})")
        self._monthly_progress_card.update_progress(monthly_progress)

        # Lock Status Banner + Today's Progress Bar
        pct = int(round((done_count / total_count) * 100)) if total_count > 0 else 0
        ratio = (done_count / total_count) if total_count > 0 else 0.0

        if incomplete_count > 0:
            word = "quest" if incomplete_count == 1 else "quests"
            bg = CRIMSON_CONTAINER
            fg = CRIMSON_LOCKED
            headline = f"QUEST LOCKED: {incomplete_count} {word} remaining"
            if done_count == 0:
                sub = "Pick just one tiny quest to start — momentum beats perfection."
            else:
                sub = f"Nice momentum! {done_count} down, {incomplete_count} to go."
            fill_color = HABITICA_VIOLET if done_count > 0 else SLATE_OUTLINE
        else:
            bg = EMERALD_CONTAINER
            fg = EMERALD_UNLOCKED
            headline = "UNLOCKED: All quests complete!"
            if total_count > 0:
                sub = "All done! Spend your Gold in the Rewards tab or enjoy your break."
            else:
                sub = "Add a quest to start earning XP, Gold, and app lock protection."
            fill_color = EMERALD_UNLOCKED

        self._banner_frame.configure(bg=bg, highlightbackground=fg)
        self._banner_title.configure(text=headline, fg=fg, bg=bg)
        self._banner_sub.configure(text=sub, bg=bg)
        self._progress_row.configure(bg=bg)
        self._progress_lbl.configure(
            text=f"{done_count} / {total_count} quests • {pct}%",
            bg=bg,
        )
        self._progress_fill.configure(bg=fill_color)
        self._progress_fill.place(relx=0, rely=0, relheight=1.0, relwidth=ratio)

        # Monitor status
        if self._monitor_enabled:
            backend_label = "Active (Win32)" if sys.platform == "win32" else "Active (psutil)"
            self._monitor_status_lbl.configure(text=backend_label, fg=EMERALD_UNLOCKED)
            self._monitor_toggle_btn.configure(text="Pause Monitor")
        else:
            self._monitor_status_lbl.configure(text="Paused", fg=AMBER_WARNING)
            self._monitor_toggle_btn.configure(text="Resume Monitor")

        # Strict Mode status
        if strict_on:
            self._strict_card.configure(highlightbackground=AMBER_WARNING)
            self._strict_status_lbl.configure(
                text="Active — Deletion & unblocking locked", fg=AMBER_WARNING
            )
            self._strict_toggle_btn.configure(
                text="Disable Strict Mode", bg=AMBER_CONTAINER, fg=AMBER_WARNING
            )
        else:
            self._strict_card.configure(highlightbackground=SLATE_OUTLINE)
            self._strict_status_lbl.configure(text="Off", fg=TEXT_SECONDARY)
            self._strict_toggle_btn.configure(
                text="Enable Strict Mode", bg=SLATE_SURFACE_VARIANT, fg=TEXT_PRIMARY
            )

        # Render active tab content
        for child in self._task_list_frame.winfo_children():
            child.destroy()

        if self._active_tab == "rewards":
            rewards = self._repo.get_rewards()
            self._tasks_counter.configure(text=f"{len(rewards)} rewards")
            self._render_rewards_tab(rewards, hero)
            return

        if self._active_tab == "dailies":
            visible_tasks = [t for t in tasks if t.is_recurring]
            empty_title = "No Dailies yet"
            empty_sub = "Mark a task as '↻ Daily' so it resets every morning."
        elif self._active_tab == "todos":
            visible_tasks = [t for t in tasks if not t.is_recurring]
            empty_title = "No To-Dos yet"
            empty_sub = "Click '+ Add Task' to add a one-off quest for today."
        else:
            visible_tasks = tasks
            empty_title = "No quests scheduled for today"
            empty_sub = "Click '+ Add Task' to schedule today's quests and engage app locking."

        vis_done = sum(1 for t in visible_tasks if t.is_completed)
        self._tasks_counter.configure(text=f"{vis_done} / {len(visible_tasks)} done")

        if not visible_tasks:
            empty = tk.Frame(
                self._task_list_frame,
                bg=SLATE_SURFACE,
                highlightbackground=SLATE_OUTLINE,
                highlightthickness=1,
                padx=20,
                pady=28,
            )
            empty.pack(fill="x", pady=8)
            tk.Label(
                empty,
                text=empty_title,
                font=(FONT_FAMILY, 12, "bold"),
                fg=TEXT_PRIMARY,
                bg=SLATE_SURFACE,
            ).pack()
            tk.Label(
                empty,
                text=empty_sub,
                font=(FONT_FAMILY, 10),
                fg=TEXT_SECONDARY,
                bg=SLATE_SURFACE,
            ).pack(pady=(4, 0))
            return

        for task in visible_tasks:
            self._render_task_row(task, strict_on)

    def _render_rewards_tab(self, rewards: list[RewardItem], hero: HeroStats) -> None:
        # + Add Reward quick row
        add_card = tk.Frame(
            self._task_list_frame,
            bg=SLATE_SURFACE,
            highlightbackground=HABITICA_VIOLET,
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        add_card.pack(fill="x", pady=(4, 8))

        tk.Label(
            add_card,
            text="+ Add Reward:",
            font=(FONT_FAMILY, 9, "bold"),
            fg=RPG_GOLD,
            bg=SLATE_SURFACE,
        ).pack(side="left", padx=(0, 8))

        title_entry = tk.Entry(
            add_card,
            textvariable=self._reward_title_var,
            font=(FONT_FAMILY, 10),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE_VARIANT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
        )
        title_entry.pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 8))
        title_entry.bind("<Return>", lambda _e: self._add_reward())

        tk.Label(
            add_card,
            text="🪙",
            font=(FONT_FAMILY, 10),
            fg=RPG_GOLD,
            bg=SLATE_SURFACE,
        ).pack(side="left", padx=(0, 4))

        cost_entry = tk.Entry(
            add_card,
            textvariable=self._reward_cost_var,
            font=(FONT_FAMILY, 10),
            fg=RPG_GOLD,
            bg=SLATE_SURFACE_VARIANT,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            width=5,
            justify="center",
        )
        cost_entry.pack(side="left", ipady=5, padx=(0, 8))
        cost_entry.bind("<Return>", lambda _e: self._add_reward())

        tk.Button(
            add_card,
            text="Add",
            font=(FONT_FAMILY, 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=HABITICA_VIOLET,
            activebackground=HABITICA_VIOLET_HOVER,
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=5,
            command=self._add_reward,
        ).pack(side="left")

        if not rewards:
            empty = tk.Frame(
                self._task_list_frame,
                bg=SLATE_SURFACE,
                highlightbackground=SLATE_OUTLINE,
                highlightthickness=1,
                padx=20,
                pady=24,
            )
            empty.pack(fill="x", pady=4)
            tk.Label(
                empty,
                text="No rewards yet — add a treat above!",
                font=(FONT_FAMILY, 11, "bold"),
                fg=TEXT_PRIMARY,
                bg=SLATE_SURFACE,
            ).pack()
            return

        for reward in rewards:
            can_afford = hero.gold >= reward.cost_gold
            row = tk.Frame(
                self._task_list_frame,
                bg=SLATE_SURFACE,
                highlightbackground=RPG_GOLD if can_afford else SLATE_OUTLINE,
                highlightthickness=1,
                padx=12,
                pady=10,
            )
            row.pack(fill="x", pady=4)

            tk.Label(
                row,
                text="🎁",
                font=(FONT_FAMILY, 13),
                fg=RPG_GOLD,
                bg=SLATE_SURFACE,
            ).pack(side="left", padx=(0, 10))

            tk.Label(
                row,
                text=reward.title,
                font=(FONT_FAMILY, 11, "bold"),
                fg=TEXT_PRIMARY,
                bg=SLATE_SURFACE,
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

            tk.Button(
                row,
                text="Delete",
                font=(FONT_FAMILY, 9),
                fg=CRIMSON_LOCKED,
                bg=SLATE_SURFACE_VARIANT,
                relief="flat",
                cursor="hand2",
                padx=8,
                pady=4,
                command=lambda rid=reward.id: self._delete_reward(rid),
            ).pack(side="right", padx=(6, 0))

            tk.Button(
                row,
                text=f"Buy (🪙 {reward.cost_gold})",
                font=(FONT_FAMILY, 9, "bold"),
                fg=OBSIDIAN_BG if can_afford else TEXT_SECONDARY,
                bg=RPG_GOLD if can_afford else SLATE_SURFACE_VARIANT,
                activebackground=AMBER_WARNING,
                relief="flat",
                cursor="hand2",
                padx=12,
                pady=4,
                command=lambda rid=reward.id: self._buy_reward(rid),
            ).pack(side="right")

    def _render_task_row(self, task: TaskItem, strict_on: bool) -> None:
        row = tk.Frame(
            self._task_list_frame,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        row.pack(fill="x", pady=4)

        accent_color = (
            EMERALD_UNLOCKED
            if task.is_completed
            else (AMBER_WARNING if task.priority == 2 else (INDIGO_ACCENT if task.priority == 1 else SLATE_OUTLINE))
        )
        accent_bar = tk.Frame(row, bg=accent_color, width=4)
        accent_bar.pack(side="left", fill="y", padx=(0, 8))

        check_text = "☑" if task.is_completed else "☐"
        check_fg = EMERALD_UNLOCKED if task.is_completed else TEXT_SECONDARY
        tk.Button(
            row,
            text=check_text,
            font=(FONT_FAMILY, 14),
            fg=check_fg,
            bg=SLATE_SURFACE,
            activebackground=SLATE_SURFACE,
            relief="flat",
            cursor="hand2",
            command=lambda tid=task.id: self._toggle_task(tid),
        ).pack(side="left", padx=(0, 8))

        text_col = tk.Frame(row, bg=SLATE_SURFACE)
        text_col.pack(side="left", fill="x", expand=True)

        title_row = tk.Frame(text_col, bg=SLATE_SURFACE)
        title_row.pack(anchor="w", fill="x")

        title_font = (
            (FONT_FAMILY, 11, "overstrike") if task.is_completed else (FONT_FAMILY, 11, "bold")
        )
        title_fg = TEXT_SECONDARY if task.is_completed else TEXT_PRIMARY
        tk.Label(
            title_row,
            text=task.title,
            font=title_font,
            fg=title_fg,
            bg=SLATE_SURFACE,
            anchor="w",
        ).pack(side="left")

        if task.priority == 2:
            tk.Label(
                title_row,
                text="HIGH",
                font=(FONT_FAMILY, 8, "bold"),
                fg=AMBER_WARNING,
                bg=AMBER_CONTAINER,
                padx=6,
                pady=1,
            ).pack(side="left", padx=(8, 0))
        elif task.priority == 0:
            tk.Label(
                title_row,
                text="LOW",
                font=(FONT_FAMILY, 8, "bold"),
                fg=TEXT_SECONDARY,
                bg=SLATE_SURFACE_VARIANT,
                padx=6,
                pady=1,
            ).pack(side="left", padx=(8, 0))

        if task.is_recurring:
            tk.Label(
                title_row,
                text="↻ Daily",
                font=(FONT_FAMILY, 8, "bold"),
                fg=INDIGO_ACCENT,
                bg=INDIGO_CONTAINER,
                padx=6,
                pady=1,
            ).pack(side="left", padx=(6, 0))

        if getattr(task, "estimated_minutes", None):
            tk.Label(
                title_row,
                text=f"{task.estimated_minutes}m",
                font=(FONT_FAMILY, 8, "bold"),
                fg=TEXT_SECONDARY,
                bg=SLATE_SURFACE_VARIANT,
                padx=6,
                pady=1,
            ).pack(side="left", padx=(6, 0))

        xp_amt, gold_amt = self.TASK_REWARDS.get(task.priority, (25, 10))
        tk.Label(
            title_row,
            text=f"+{xp_amt} XP • +{gold_amt}g",
            font=(FONT_FAMILY, 8, "bold"),
            fg=TEXT_SECONDARY if task.is_completed else RPG_GOLD,
            bg=SLATE_SURFACE_VARIANT if task.is_completed else RPG_GOLD_CONTAINER,
            padx=6,
            pady=1,
        ).pack(side="left", padx=(6, 0))

        if task.description:
            tk.Label(
                text_col,
                text=task.description,
                font=(FONT_FAMILY, 9),
                fg=TEXT_SECONDARY,
                bg=SLATE_SURFACE,
                anchor="w",
            ).pack(anchor="w")

        delete_restricted = strict_on and not task.is_completed
        tk.Button(
            row,
            text="Delete",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY if delete_restricted else CRIMSON_LOCKED,
            bg=SLATE_SURFACE_VARIANT,
            relief="flat",
            cursor="hand2",
            padx=8,
            pady=4,
            command=lambda tid=task.id: self._delete_task(tid),
        ).pack(side="right", padx=(6, 0))

        tk.Button(
            row,
            text="Edit",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE_VARIANT,
            relief="flat",
            cursor="hand2",
            padx=8,
            pady=4,
            command=lambda t=task: self._open_edit_task_dialog(t),
        ).pack(side="right")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _set_status(self, message: str, color: str = TEXT_SECONDARY) -> None:
        self._status_lbl.configure(text=message, fg=color)

    def _handle_manual_refresh(self) -> None:
        self._refresh_ui()
        self._set_status("Refreshed  •  Ctrl+N: New Task  •  F5: Refresh")

    def _on_close_requested(self) -> None:
        incomplete_count = self._repo.get_today_incomplete_count()
        if incomplete_count == 0:
            self.destroy()
            return

        if self._repo.is_strict_mode_enabled():
            self._set_status(
                "Strict Mode active: minimized to taskbar while tasks remain incomplete."
            )
            self.iconify()
            return

        should_exit = messagebox.askyesno(
            "Tasks Incomplete",
            "You still have incomplete tasks. Closing TaskLock will stop app blocking.\n\n"
            "Exit TaskLock anyway? (Choose 'No' to minimize instead.)",
            parent=self,
        )
        if should_exit:
            self.destroy()
        else:
            self._set_status("Minimized to taskbar — focus protection remains active.")
            self.iconify()

    def _open_add_task_dialog(self) -> None:
        TaskEditorDialog(
            self,
            dialog_title="New Task",
            on_save=lambda title, desc, prio, rec, est: self._add_task(
                title, desc, prio, rec, est
            ),
        )

    def _open_edit_task_dialog(self, task: TaskItem) -> None:
        TaskEditorDialog(
            self,
            dialog_title="Edit Task",
            initial_title=task.title,
            initial_description=task.description,
            initial_priority=task.priority,
            initial_is_recurring=task.is_recurring,
            initial_estimated_minutes=getattr(task, "estimated_minutes", None),
            on_save=lambda title, desc, prio, rec, est: self._update_task(
                task.id, title, desc, prio, rec, est
            ),
        )

    def _add_task(
        self,
        title: str,
        description: str,
        priority: int = 1,
        is_recurring: bool = False,
        estimated_minutes: Optional[int] = None,
    ) -> None:
        self._repo.add_task(
            title,
            description,
            is_recurring=is_recurring,
            priority=priority,
            estimated_minutes=estimated_minutes,
        )
        self._refresh_ui()

    def _update_task(
        self,
        task_id: int,
        title: str,
        description: str,
        priority: int = 1,
        is_recurring: bool = False,
        estimated_minutes: Optional[int] = None,
    ) -> None:
        self._repo.update_task(
            task_id,
            title,
            description,
            is_recurring=is_recurring,
            priority=priority,
            estimated_minutes=estimated_minutes,
        )
        self._refresh_ui()

    def _toggle_task(self, task_id: int) -> None:
        res = self._repo.toggle_task_completion(task_id)
        self._refresh_ui()
        if res.completed:
            reward_text = f"+{res.xp_delta} XP, +{res.gold_delta} Gold (+3 HP)"
            if res.leveled_up:
                self._set_status(
                    f"🎉 LEVEL UP! Lv. {res.new_level} — {reward_text}",
                    color=RPG_GOLD,
                )
            else:
                self._set_status(
                    f"⚔️ Quest complete! {reward_text}",
                    color=EMERALD_UNLOCKED,
                )
        else:
            self._set_status(
                f"Quest unchecked ({res.xp_delta} XP, {res.gold_delta} Gold)",
                color=TEXT_SECONDARY,
            )

    def _add_reward(self) -> None:
        title = self._reward_title_var.get().strip()
        if not title:
            self._set_status("Enter a reward title first.", color=AMBER_WARNING)
            return
        try:
            cost = int(self._reward_cost_var.get().strip())
        except ValueError:
            self._set_status("Reward cost must be a whole number of Gold.", color=AMBER_WARNING)
            return
        if cost <= 0:
            self._set_status("Reward cost must be at least 1 Gold.", color=AMBER_WARNING)
            return
        self._repo.add_reward(title, cost)
        self._reward_title_var.set("")
        self._refresh_ui()
        self._set_status(f"Added reward '{title}' (🪙 {cost} Gold).", color=RPG_GOLD)

    def _buy_reward(self, reward_id: int) -> None:
        ok, msg, _stats = self._repo.purchase_reward(reward_id)
        self._refresh_ui()
        self._set_status(
            f"🎁 {msg}" if ok else f"🪙 {msg}",
            color=RPG_GOLD if ok else AMBER_WARNING,
        )

    def _delete_reward(self, reward_id: int) -> None:
        self._repo.delete_reward(reward_id)
        self._refresh_ui()
        self._set_status("Reward removed.", color=TEXT_SECONDARY)

    def _delete_task(self, task_id: int) -> None:
        res = self._repo.delete_task(task_id)
        if not res.allowed:
            messagebox.showwarning("Strict Mode", res.reason, parent=self)
            return
        self._refresh_ui()

    def _toggle_strict_mode(self) -> None:
        currently_on = self._repo.is_strict_mode_enabled()
        res = self._repo.set_strict_mode(not currently_on)
        if not res.allowed:
            messagebox.showwarning("Strict Mode", res.reason, parent=self)
            return
        self._refresh_ui()

    def _toggle_monitor(self) -> None:
        if self._monitor_enabled and self._repo.is_strict_mode_enabled() and self._repo.get_today_incomplete_count() > 0:
            messagebox.showwarning(
                "Strict Mode",
                "Strict Mode is active: the window monitor cannot be paused while tasks remain incomplete.",
                parent=self,
            )
            return
        self._monitor_enabled = not self._monitor_enabled
        self._refresh_ui()

    def _open_app_selector(self) -> None:
        AppSelectorDialog(self, self._repo, on_changed=self._refresh_ui)

    def _open_progress_dialog(self) -> None:
        progress = self._repo.get_30_day_progress()
        MonthlyProgressDialog(self, progress)

    # ------------------------------------------------------------------
    # Focus Sprint Timer
    # ------------------------------------------------------------------
    def _format_sprint_time(self, seconds: int) -> str:
        mins, secs = divmod(max(0, seconds), 60)
        return f"{mins:02d}:{secs:02d}"

    def _cancel_sprint_after(self) -> None:
        if self._sprint_after_id is not None:
            try:
                self.after_cancel(self._sprint_after_id)
            except tk.TclError:
                pass
            self._sprint_after_id = None

    def _start_sprint(self, minutes: int) -> None:
        self._cancel_sprint_after()
        self._sprint_remaining_sec = minutes * 60
        self._sprint_running = True
        self._sprint_paused = False
        self._sprint_time_lbl.configure(
            text=self._format_sprint_time(self._sprint_remaining_sec),
            fg=INDIGO_ACCENT,
        )
        self._sprint_status_lbl.configure(
            text=f"{minutes}m sprint — just one small step",
            fg=TEXT_PRIMARY,
        )
        self._sprint_pause_btn.configure(text="Pause", state="normal", fg=TEXT_PRIMARY)
        self._sprint_card.configure(highlightbackground=INDIGO_ACCENT)
        self._sprint_after_id = self.after(1000, self._tick_sprint)

    def _toggle_sprint_pause(self) -> None:
        if not self._sprint_running:
            return
        if self._sprint_paused:
            self._sprint_paused = False
            self._sprint_pause_btn.configure(text="Pause")
            self._sprint_status_lbl.configure(text="Sprint resumed — you got this!", fg=TEXT_PRIMARY)
            self._sprint_after_id = self.after(1000, self._tick_sprint)
        else:
            self._sprint_paused = True
            self._cancel_sprint_after()
            self._sprint_pause_btn.configure(text="Resume")
            self._sprint_status_lbl.configure(text="Sprint paused", fg=AMBER_WARNING)

    def _reset_sprint(self) -> None:
        self._cancel_sprint_after()
        self._sprint_remaining_sec = 0
        self._sprint_running = False
        self._sprint_paused = False
        self._sprint_time_lbl.configure(text="00:00", fg=TEXT_PRIMARY)
        self._sprint_status_lbl.configure(
            text="Focus Sprint — pick a tiny start",
            fg=TEXT_SECONDARY,
        )
        self._sprint_pause_btn.configure(text="Pause", state="disabled", fg=TEXT_SECONDARY)
        self._sprint_card.configure(highlightbackground=SLATE_OUTLINE)

    def _tick_sprint(self) -> None:
        self._sprint_after_id = None
        if not self._sprint_running or self._sprint_paused:
            return
        self._sprint_remaining_sec = max(0, self._sprint_remaining_sec - 1)
        self._sprint_time_lbl.configure(
            text=self._format_sprint_time(self._sprint_remaining_sec)
        )
        if self._sprint_remaining_sec <= 0:
            self._sprint_running = False
            self._sprint_paused = False
            self._sprint_time_lbl.configure(fg=EMERALD_UNLOCKED)
            self._sprint_status_lbl.configure(
                text="Sprint complete! Nice focus!",
                fg=EMERALD_UNLOCKED,
            )
            self._sprint_pause_btn.configure(text="Pause", state="disabled", fg=TEXT_SECONDARY)
            self._sprint_card.configure(highlightbackground=EMERALD_UNLOCKED)
            self._set_status("Focus sprint complete! Great job showing up.", color=EMERALD_UNLOCKED)
            return
        self._sprint_after_id = self.after(1000, self._tick_sprint)

    # ------------------------------------------------------------------
    # Background Foreground Monitor & Midnight Rollover
    # ------------------------------------------------------------------
    def _poll_foreground_app(self) -> None:
        try:
            if self._monitor_enabled and self._active_overlay is None:
                blocked = self._repo.get_blocked_process_names()
                incomplete_count = self._repo.get_today_incomplete_count()
                if blocked and incomplete_count > 0:
                    info = get_foreground_window_info(blocked)
                    if self._blocker_engine.should_intercept(info, blocked, incomplete_count):
                        assert info is not None
                        minimize_window(info.hwnd)
                        self._show_lock_overlay(info.process_name, info.pid, info.hwnd)
        finally:
            self.after(self.POLL_INTERVAL_MS, self._poll_foreground_app)

    def _show_lock_overlay(self, proc_name: str, pid: int, hwnd: int) -> None:
        self._repo.record_distraction_hit(5)
        self._refresh_ui()
        remaining = self._repo.get_today_incomplete_tasks()
        blocked_map = {a.process_name.lower(): a.display_name for a in self._repo.get_blocked_apps()}
        label = blocked_map.get(proc_name.lower(), proc_name)
        self._set_status(
            f"⚔️ Distraction hit! -5 HP from {label}",
            color=HP_CRIMSON,
        )

        self._active_overlay = BlockedOverlayWindow(
            master=self,
            blocked_app_label=label,
            blocked_pid=pid,
            blocked_hwnd=hwnd,
            remaining_tasks=remaining,
            on_go_to_tasklock=self._bring_main_to_front,
            on_close_app=lambda p, h: self._close_distracting_app(p, h, proc_name),
            on_dismissed=self._clear_overlay_ref,
            hp_penalty=5,
        )

    def _bring_main_to_front(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _close_distracting_app(self, pid: int, hwnd: int, proc_name: str = "") -> None:
        if not terminate_process_family(pid, proc_name):
            minimize_window(hwnd)

    def _clear_overlay_ref(self) -> None:
        self._active_overlay = None

    def _check_midnight_rollover(self) -> None:
        today = date.today().isoformat()
        if today != self._last_known_date:
            self._last_known_date = today
            self._repo.perform_midnight_maintenance(today)
            self._refresh_ui()
        self.after(self.MIDNIGHT_CHECK_MS, self._check_midnight_rollover)
