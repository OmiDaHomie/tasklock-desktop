from __future__ import annotations

import tkinter as tk
from datetime import date

from tasklock_desktop.db import DailyProgress, MonthlyProgress
from tasklock_desktop.theme import (
    EMERALD_CONTAINER,
    EMERALD_UNLOCKED,
    FONT_FAMILY,
    HABITICA_VIOLET,
    HABITICA_VIOLET_CONTAINER,
    INDIGO_ACCENT,
    INDIGO_CONTAINER,
    OBSIDIAN_BG,
    RPG_GOLD,
    RPG_GOLD_CONTAINER,
    SLATE_OUTLINE,
    SLATE_SURFACE,
    SLATE_SURFACE_VARIANT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    apply_window_icon,
)


HEAT_COLORS = (
    SLATE_SURFACE_VARIANT,  # 0 tasks
    "#4A2E85",              # 1 task
    HABITICA_VIOLET,        # 2 tasks
    RPG_GOLD,               # 3+ tasks
)


def _color_for_count(count: int) -> str:
    if count <= 0:
        return HEAT_COLORS[0]
    if count == 1:
        return HEAT_COLORS[1]
    if count == 2:
        return HEAT_COLORS[2]
    return HEAT_COLORS[3]


class MonthlyProgressCard(tk.Frame):
    """
    Compact, always-visible 30-day momentum & heatmap card embedded in the main window.
    """

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(
            master,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        self._progress: MonthlyProgress | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        # Top row: title + compact stat pills
        top_row = tk.Frame(self, bg=SLATE_SURFACE)
        top_row.pack(fill="x", pady=(0, 8))

        tk.Label(
            top_row,
            text="30-Day Momentum",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
        ).pack(side="left")

        pills = tk.Frame(top_row, bg=SLATE_SURFACE)
        pills.pack(side="right")

        self._streak_pill = tk.Label(
            pills,
            text="🔥 0d streak",
            font=(FONT_FAMILY, 8, "bold"),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE_VARIANT,
            padx=8,
            pady=2,
        )
        self._streak_pill.pack(side="left", padx=(0, 6))

        self._active_pill = tk.Label(
            pills,
            text="0/30 active",
            font=(FONT_FAMILY, 8, "bold"),
            fg=INDIGO_ACCENT,
            bg=INDIGO_CONTAINER,
            padx=8,
            pady=2,
        )
        self._active_pill.pack(side="left", padx=(0, 6))

        self._crushed_pill = tk.Label(
            pills,
            text="0 crushed",
            font=(FONT_FAMILY, 8, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE_VARIANT,
            padx=8,
            pady=2,
        )
        self._crushed_pill.pack(side="left")

        # 2x15 tile grid container
        self._grid_frame = tk.Frame(self, bg=SLATE_SURFACE)
        self._grid_frame.pack(anchor="w", pady=(0, 6))

        # Bottom row: hover status + legend
        bottom_row = tk.Frame(self, bg=SLATE_SURFACE)
        bottom_row.pack(fill="x")

        self._hover_lbl = tk.Label(
            bottom_row,
            text="Hover a day to see completed tasks",
            font=(FONT_FAMILY, 8),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
            anchor="w",
        )
        self._hover_lbl.pack(side="left", fill="x", expand=True)

        legend = tk.Frame(bottom_row, bg=SLATE_SURFACE)
        legend.pack(side="right")
        tk.Label(
            legend,
            text="Less",
            font=(FONT_FAMILY, 8),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        ).pack(side="left", padx=(0, 3))
        for color in HEAT_COLORS:
            sw = tk.Frame(
                legend,
                bg=color,
                width=10,
                height=10,
                highlightbackground=SLATE_OUTLINE,
                highlightthickness=1,
            )
            sw.pack(side="left", padx=1)
            sw.pack_propagate(False)
        tk.Label(
            legend,
            text="More",
            font=(FONT_FAMILY, 8),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        ).pack(side="left", padx=(3, 0))

    def update_progress(self, progress: MonthlyProgress) -> None:
        self._progress = progress

        streak = progress.current_streak
        if streak > 0:
            self._streak_pill.configure(
                text=f"🔥 {streak}d streak",
                fg=RPG_GOLD,
                bg=RPG_GOLD_CONTAINER,
            )
        else:
            self._streak_pill.configure(
                text="0d streak",
                fg=TEXT_SECONDARY,
                bg=SLATE_SURFACE_VARIANT,
            )

        self._active_pill.configure(text=f"{progress.active_days_30d}/30 active")
        self._crushed_pill.configure(text=f"{progress.total_completed_30d} crushed")

        for child in self._grid_frame.winfo_children():
            child.destroy()

        days = progress.days[-30:]
        cols = 15
        for idx, day in enumerate(days):
            r = idx // cols
            c = idx % cols
            tile_color = _color_for_count(day.completed_count)
            is_today = idx == len(days) - 1
            border_color = (
                (TEXT_PRIMARY if day.completed_count >= 3 else RPG_GOLD)
                if is_today
                else SLATE_OUTLINE
            )
            num_fg = OBSIDIAN_BG if day.completed_count >= 3 else TEXT_PRIMARY

            tile = tk.Frame(
                self._grid_frame,
                bg=tile_color,
                width=22,
                height=20,
                highlightbackground=border_color,
                highlightthickness=2 if is_today else 1,
                cursor="hand2",
            )
            tile.grid(row=r, column=c, padx=2, pady=2)
            tile.grid_propagate(False)

            if day.completed_count > 0:
                lbl = tk.Label(
                    tile,
                    text=str(day.completed_count),
                    font=(FONT_FAMILY, 7, "bold"),
                    fg=num_fg,
                    bg=tile_color,
                )
                lbl.place(relx=0.5, rely=0.5, anchor="center")
                lbl.bind("<Enter>", lambda _e, d=day: self._show_day_info(d))
                lbl.bind("<Leave>", lambda _e: self._reset_day_info())

            tile.bind("<Enter>", lambda _e, d=day: self._show_day_info(d))
            tile.bind("<Leave>", lambda _e: self._reset_day_info())

    def _show_day_info(self, day: DailyProgress) -> None:
        try:
            pretty_date = date.fromisoformat(day.date_str).strftime("%b %d")
        except ValueError:
            pretty_date = day.date_str
        count = day.completed_count
        word = "task" if count == 1 else "tasks"
        if day.total_count > 0:
            text = f"{pretty_date}: {count} of {day.total_count} {word} completed"
        else:
            text = f"{pretty_date}: {count} {word} completed"
        self._hover_lbl.configure(text=text, fg=TEXT_PRIMARY)

    def _reset_day_info(self) -> None:
        self._hover_lbl.configure(
            text="Hover a day to see completed tasks",
            fg=TEXT_SECONDARY,
        )


class MonthlyProgressDialog(tk.Toplevel):
    """30-day GitHub-style completion heatmap and streak summary dialog."""

    HEAT_COLORS = HEAT_COLORS

    def __init__(self, master: tk.Misc, progress: MonthlyProgress) -> None:
        super().__init__(master)
        self._progress = progress

        self.title("TaskLock — 30-Day Progress")
        self.geometry("560x470")
        self.resizable(False, False)
        self.configure(bg=OBSIDIAN_BG)
        apply_window_icon(self)
        self.transient(master)
        self.grab_set()
        self.bind("<Escape>", lambda _e: self.destroy())

        self._build_ui()

    @classmethod
    def _color_for_count(cls, count: int) -> str:
        if count <= 0:
            return cls.HEAT_COLORS[0]
        if count == 1:
            return cls.HEAT_COLORS[1]
        if count == 2:
            return cls.HEAT_COLORS[2]
        return cls.HEAT_COLORS[3]

    def _build_ui(self) -> None:
        body = tk.Frame(self, bg=OBSIDIAN_BG, padx=22, pady=18)
        body.pack(fill="both", expand=True)

        # Header
        tk.Label(
            body,
            text="30-Day Progress",
            font=(FONT_FAMILY, 16, "bold"),
            fg=TEXT_PRIMARY,
            bg=OBSIDIAN_BG,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            body,
            text="Every small step counts — consistency beats perfection.",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=OBSIDIAN_BG,
            anchor="w",
        ).pack(fill="x", pady=(2, 16))

        # 3 Summary Cards
        cards_row = tk.Frame(body, bg=OBSIDIAN_BG)
        cards_row.pack(fill="x", pady=(0, 16))

        streak_days = self._progress.current_streak
        streak_val = f"🔥 {streak_days}d" if streak_days > 0 else "0d"
        self._build_summary_card(
            cards_row,
            title="Current Streak",
            value=streak_val,
            accent=EMERALD_UNLOCKED if streak_days > 0 else TEXT_PRIMARY,
            bg=EMERALD_CONTAINER if streak_days > 0 else SLATE_SURFACE,
            border=EMERALD_UNLOCKED if streak_days > 0 else SLATE_OUTLINE,
            padx=(0, 6),
        )
        self._build_summary_card(
            cards_row,
            title="Active Days (30d)",
            value=f"{self._progress.active_days_30d} / 30",
            accent=INDIGO_ACCENT,
            bg=SLATE_SURFACE,
            border=SLATE_OUTLINE,
            padx=(3, 3),
        )
        self._build_summary_card(
            cards_row,
            title="Tasks Crushed (30d)",
            value=str(self._progress.total_completed_30d),
            accent=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
            border=SLATE_OUTLINE,
            padx=(6, 0),
        )

        # Heatmap Card
        heatmap_card = tk.Frame(
            body,
            bg=SLATE_SURFACE,
            highlightbackground=SLATE_OUTLINE,
            highlightthickness=1,
            padx=18,
            pady=14,
        )
        heatmap_card.pack(fill="both", expand=True)

        hm_hdr = tk.Frame(heatmap_card, bg=SLATE_SURFACE)
        hm_hdr.pack(fill="x", pady=(0, 10))
        tk.Label(
            hm_hdr,
            text="Last 30 Days",
            font=(FONT_FAMILY, 11, "bold"),
            fg=TEXT_PRIMARY,
            bg=SLATE_SURFACE,
        ).pack(side="left")

        # Legend
        legend = tk.Frame(hm_hdr, bg=SLATE_SURFACE)
        legend.pack(side="right")
        tk.Label(
            legend,
            text="Less",
            font=(FONT_FAMILY, 8),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        ).pack(side="left", padx=(0, 4))
        for color in self.HEAT_COLORS:
            swatch = tk.Frame(
                legend,
                bg=color,
                width=12,
                height=12,
                highlightbackground=SLATE_OUTLINE,
                highlightthickness=1,
            )
            swatch.pack(side="left", padx=2)
            swatch.pack_propagate(False)
        tk.Label(
            legend,
            text="More",
            font=(FONT_FAMILY, 8),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
        ).pack(side="left", padx=(4, 0))

        # 30-day grid (3 rows x 10 columns, oldest -> newest)
        grid_frame = tk.Frame(heatmap_card, bg=SLATE_SURFACE)
        grid_frame.pack(pady=(6, 10))

        days = self._progress.days[-30:]
        cols = 10
        for idx, day in enumerate(days):
            r = idx // cols
            c = idx % cols
            tile_color = self._color_for_count(day.completed_count)
            is_today = idx == len(days) - 1
            border_color = INDIGO_ACCENT if is_today else SLATE_OUTLINE

            tile = tk.Frame(
                grid_frame,
                bg=tile_color,
                width=36,
                height=36,
                highlightbackground=border_color,
                highlightthickness=2 if is_today else 1,
                cursor="hand2",
            )
            tile.grid(row=r, column=c, padx=4, pady=4)
            tile.grid_propagate(False)

            if day.completed_count > 0:
                lbl = tk.Label(
                    tile,
                    text=str(day.completed_count),
                    font=(FONT_FAMILY, 9, "bold"),
                    fg=TEXT_PRIMARY,
                    bg=tile_color,
                )
                lbl.place(relx=0.5, rely=0.5, anchor="center")
                lbl.bind("<Enter>", lambda _e, d=day: self._show_day_info(d))
                lbl.bind("<Leave>", lambda _e: self._reset_day_info())

            tile.bind("<Enter>", lambda _e, d=day: self._show_day_info(d))
            tile.bind("<Leave>", lambda _e: self._reset_day_info())

        self._hover_lbl = tk.Label(
            heatmap_card,
            text="Hover over any tile to see that day's completed tasks.",
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=SLATE_SURFACE,
            anchor="w",
        )
        self._hover_lbl.pack(fill="x", pady=(4, 0))

        # Footer Close Button
        footer = tk.Frame(body, bg=OBSIDIAN_BG)
        footer.pack(fill="x", pady=(14, 0))
        tk.Button(
            footer,
            text="Close",
            font=(FONT_FAMILY, 10, "bold"),
            fg=TEXT_PRIMARY,
            bg=INDIGO_ACCENT,
            activebackground=INDIGO_CONTAINER,
            relief="flat",
            cursor="hand2",
            padx=20,
            pady=7,
            command=self.destroy,
        ).pack(side="right")

    def _build_summary_card(
        self,
        parent: tk.Frame,
        title: str,
        value: str,
        accent: str,
        bg: str,
        border: str,
        padx: tuple[int, int],
    ) -> None:
        card = tk.Frame(
            parent,
            bg=bg,
            highlightbackground=border,
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        card.pack(side="left", fill="both", expand=True, padx=padx)
        tk.Label(
            card,
            text=title,
            font=(FONT_FAMILY, 9),
            fg=TEXT_SECONDARY,
            bg=bg,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            card,
            text=value,
            font=(FONT_FAMILY, 16, "bold"),
            fg=accent,
            bg=bg,
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

    def _show_day_info(self, day: DailyProgress) -> None:
        try:
            pretty_date = date.fromisoformat(day.date_str).strftime("%b %d, %Y")
        except ValueError:
            pretty_date = day.date_str

        count = day.completed_count
        word = "task" if count == 1 else "tasks"
        if day.total_count > 0:
            text = f"{pretty_date} — {count} of {day.total_count} {word} completed"
        else:
            text = f"{pretty_date} — {count} {word} completed"
        self._hover_lbl.configure(text=text, fg=TEXT_PRIMARY)

    def _reset_day_info(self) -> None:
        self._hover_lbl.configure(
            text="Hover over any tile to see that day's completed tasks.",
            fg=TEXT_SECONDARY,
        )
