from __future__ import annotations

import tkinter as tk
from typing import Callable

from tasklock_desktop.db import TaskItem
from tasklock_desktop.theme import (
    CRIMSON_CONTAINER,
    CRIMSON_LOCKED,
    FONT_FAMILY,
    HABITICA_VIOLET,
    HABITICA_VIOLET_CONTAINER,
    HABITICA_VIOLET_HOVER,
    HP_CRIMSON,
    HP_CRIMSON_CONTAINER,
    OBSIDIAN_BG,
    RPG_GOLD,
    RPG_GOLD_CONTAINER,
    SLATE_OUTLINE,
    SLATE_SURFACE,
    SLATE_SURFACE_VARIANT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class BlockedOverlayWindow(tk.Toplevel):
    """
    Full-screen, always-on-top, non-dismissible lock overlay displayed over a
    distracting desktop application when uncompleted tasks remain for today.
    """

    def __init__(
        self,
        master: tk.Misc,
        blocked_app_label: str,
        blocked_pid: int,
        blocked_hwnd: int,
        remaining_tasks: list[TaskItem],
        on_go_to_tasklock: Callable[[], None],
        on_close_app: Callable[[int, int], None],
        on_dismissed: Callable[[], None],
        hp_penalty: int = 5,
    ) -> None:
        super().__init__(master)
        self._blocked_pid = blocked_pid
        self._blocked_hwnd = blocked_hwnd
        self._on_go_to_tasklock = on_go_to_tasklock
        self._on_close_app = on_close_app
        self._on_dismissed = on_dismissed
        self._hp_penalty = hp_penalty

        self.title("TaskLock — Focus Required")
        self.configure(bg=OBSIDIAN_BG)
        self.attributes("-fullscreen", True)
        self.attributes("-topmost", True)
        self.overrideredirect(True)

        # Block Alt+F4 / window close and Escape
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.bind("<Escape>", lambda _e: None)
        self.bind("<Alt-F4>", lambda _e: "break")

        self._build_ui(blocked_app_label, remaining_tasks)
        self.update_idletasks()
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.focus_force()
        self.grab_set()

    def _build_ui(self, blocked_app_label: str, remaining_tasks: list[TaskItem]) -> None:
        container = tk.Frame(self, bg=OBSIDIAN_BG)
        container.place(relx=0.5, rely=0.5, anchor="center", width=560)

        # RPG Lock & HP Penalty badges
        badge_row = tk.Frame(container, bg=OBSIDIAN_BG)
        badge_row.pack(pady=(0, 18))

        badge = tk.Frame(
            badge_row,
            bg=CRIMSON_CONTAINER,
            highlightbackground=CRIMSON_LOCKED,
            highlightthickness=1,
            padx=16,
            pady=10,
        )
        badge.pack(side="left", padx=(0, 10))
        tk.Label(
            badge,
            text="🛡️ QUEST LOCKED",
            font=(FONT_FAMILY, 12, "bold"),
            fg=CRIMSON_LOCKED,
            bg=CRIMSON_CONTAINER,
        ).pack()

        if self._hp_penalty > 0:
            hp_badge = tk.Frame(
                badge_row,
                bg=HP_CRIMSON_CONTAINER,
                highlightbackground=RPG_GOLD,
                highlightthickness=1,
                padx=14,
                pady=10,
            )
            hp_badge.pack(side="left")
            tk.Label(
                hp_badge,
                text=f"⚔️ -{self._hp_penalty} HP Distraction Hit!",
                font=(FONT_FAMILY, 11, "bold"),
                fg=RPG_GOLD,
                bg=HP_CRIMSON_CONTAINER,
            ).pack()

        tk.Label(
            container,
            text="Finish your tasks first.",
            font=(FONT_FAMILY, 24, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack()

        tk.Label(
            container,
            text=f"{blocked_app_label} is sealed until today's quests are completed.",
            font=(FONT_FAMILY, 11),
            fg=TEXT_SECONDARY,
            bg=OBSIDIAN_BG,
            wraplength=500,
            justify="center",
        ).pack(pady=(8, 10))

        tk.Label(
            container,
            text="Defeat just the next quest step to protect your Hero HP:",
            font=(FONT_FAMILY, 10, "italic"),
            fg=RPG_GOLD,
            bg=OBSIDIAN_BG,
            wraplength=500,
            justify="center",
        ).pack(pady=(0, 18))

        # Remaining tasks card
        header_row = tk.Frame(container, bg=OBSIDIAN_BG)
        header_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            header_row,
            text="Active Quests Remaining",
            font=(FONT_FAMILY, 11, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
        ).pack(side="left")
        tk.Label(
            header_row,
            text=f"{len(remaining_tasks)} left",
            font=(FONT_FAMILY, 10, "bold"),
            fg=HP_CRIMSON,
            bg=OBSIDIAN_BG,
        ).pack(side="right")

        list_card = tk.Frame(
            container,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        list_card.pack(fill="x")

        if not remaining_tasks:
            tk.Label(
                list_card,
                text="All tasks completed!",
                font=(FONT_FAMILY, 11),
                fg=TEXT_SECONDARY,
                bg=SLATE_SURFACE,
                pady=8,
            ).pack(anchor="w")
        else:
            reward_map = {0: "+15 XP", 1: "+25 XP", 2: "+40 XP"}
            for idx, task in enumerate(remaining_tasks[:7]):
                is_next_up = idx == 0
                row_bg = HABITICA_VIOLET_CONTAINER if is_next_up else SLATE_SURFACE
                row = tk.Frame(
                    list_card,
                    bg=row_bg,
                    highlightbackground=HABITICA_VIOLET if is_next_up else row_bg,
                    highlightthickness=1 if is_next_up else 0,
                    padx=8 if is_next_up else 0,
                    pady=6 if is_next_up else 5,
                )
                row.pack(fill="x", pady=(0, 4) if is_next_up else 0)
                tk.Label(
                    row,
                    text="⚔️" if is_next_up else "◆",
                    font=(FONT_FAMILY, 11, "bold"),
                    fg=RPG_GOLD if is_next_up else HABITICA_VIOLET,
                    bg=row_bg,
                ).pack(side="left", padx=(0, 10))

                if is_next_up:
                    tk.Label(
                        row,
                        text="NEXT UP",
                        font=(FONT_FAMILY, 8, "bold"),
                        fg=TEXT_PRIMARY,
                        bg=HABITICA_VIOLET,
                        padx=6,
                        pady=1,
                    ).pack(side="left", padx=(0, 8))

                tk.Label(
                    row,
                    text=task.title,
                    font=(FONT_FAMILY, 11, "bold") if is_next_up else (FONT_FAMILY, 11),
                    fg=TEXT_PRIMARY,
                    bg=row_bg,
                    anchor="w",
                ).pack(side="left", fill="x", expand=True)

                xp_tag = reward_map.get(getattr(task, "priority", 1), "+25 XP")
                tk.Label(
                    row,
                    text=xp_tag,
                    font=(FONT_FAMILY, 8, "bold"),
                    fg=RPG_GOLD,
                    bg=RPG_GOLD_CONTAINER,
                    padx=6,
                    pady=1,
                ).pack(side="right", padx=(6, 0))

                if getattr(task, "estimated_minutes", None):
                    tk.Label(
                        row,
                        text=f"{task.estimated_minutes}m",
                        font=(FONT_FAMILY, 8, "bold"),
                        fg=TEXT_SECONDARY,
                        bg=SLATE_SURFACE_VARIANT,
                        padx=6,
                        pady=1,
                    ).pack(side="right", padx=(6, 0))

            if len(remaining_tasks) > 7:
                tk.Label(
                    list_card,
                    text=f"+ {len(remaining_tasks) - 7} more quest(s)...",
                    font=(FONT_FAMILY, 10, "italic"),
                    fg=TEXT_SECONDARY,
                    bg=SLATE_SURFACE,
                    pady=4,
                ).pack(anchor="w")

        # Action buttons
        btn_frame = tk.Frame(container, bg=OBSIDIAN_BG)
        btn_frame.pack(fill="x", pady=(24, 0))

        go_btn = tk.Button(
            btn_frame,
            text="Go to TaskLock",
            font=(FONT_FAMILY, 11, "bold"),
            fg=TEXT_PRIMARY,
            bg=HABITICA_VIOLET,
            activebackground=HABITICA_VIOLET_HOVER,
            activeforeground=TEXT_PRIMARY,
            relief="flat",
            cursor="hand2",
            pady=12,
            command=self._handle_go_to_tasklock,
        )
        go_btn.pack(fill="x", pady=(0, 10))

        close_btn = tk.Button(
            btn_frame,
            text="Close App",
            font=(FONT_FAMILY, 11),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE_VARIANT,
            activebackground=SLATE_OUTLINE,
            activeforeground=TEXT_PRIMARY,
            relief="flat",
            cursor="hand2",
            pady=10,
            command=self._handle_close_app,
        )
        close_btn.pack(fill="x")

    def _handle_go_to_tasklock(self) -> None:
        self._safe_close()
        self._on_go_to_tasklock()

    def _handle_close_app(self) -> None:
        self._safe_close()
        self._on_close_app(self._blocked_pid, self._blocked_hwnd)

    def _safe_close(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self._on_dismissed()
        self.destroy()
