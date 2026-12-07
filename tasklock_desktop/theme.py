"""Habitica-inspired dark fantasy color palette and fonts for TaskLock Desktop."""

# Core Habitica Dark Fantasy Surfaces (existing exported names preserved for compatibility)
OBSIDIAN_BG = "#160F24"
SLATE_SURFACE = "#211738"
SLATE_SURFACE_VARIANT = "#2C1F4A"
SLATE_OUTLINE = "#44326E"

# Semantic Status Colors
EMERALD_UNLOCKED = "#10B981"
EMERALD_CONTAINER = "#0E352A"

CRIMSON_LOCKED = "#EF4444"
CRIMSON_CONTAINER = "#3B1524"

AMBER_WARNING = "#F59E0B"
AMBER_CONTAINER = "#382610"

# Habitica Violet Accents
INDIGO_ACCENT = "#7C4DFF"
INDIGO_HOVER = "#6534D1"
INDIGO_CONTAINER = "#321E61"

# Habitica RPG Semantic Aliases & Gold
HABITICA_VIOLET = "#7C4DFF"
HABITICA_VIOLET_HOVER = "#6534D1"
HABITICA_VIOLET_CONTAINER = "#321E61"

RPG_GOLD = "#FBBF24"
RPG_GOLD_CONTAINER = "#3A2B0C"

HP_CRIMSON = "#EF4444"
HP_CRIMSON_CONTAINER = "#3B1524"

XP_AMBER = "#F59E0B"
XP_AMBER_CONTAINER = "#382610"

# Typography
TEXT_PRIMARY = "#F5F3FF"
TEXT_SECONDARY = "#B4A6D6"

FONT_FAMILY = "Segoe UI"


def apply_window_icon(window) -> None:
    """Apply assets/tasklock.ico to a Tk/Toplevel window if the icon file exists."""
    from pathlib import Path
    import tkinter as tk

    icon_path = Path(__file__).resolve().parent.parent / "assets" / "tasklock.ico"
    if icon_path.is_file():
        try:
            window.iconbitmap(str(icon_path))
        except tk.TclError:
            pass


def bind_canvas_mousewheel(window, canvas) -> None:
    """Bind mouse-wheel scrolling on a window/dialog to scroll a target Canvas."""

    def _on_mousewheel(event) -> None:
        if not canvas.winfo_exists():
            return
        if canvas.yview() == (0.0, 1.0):
            return
        delta = -1 * int(event.delta / 120) if abs(event.delta) >= 120 else (-1 if event.delta > 0 else 1)
        canvas.yview_scroll(delta, "units")

    window.bind("<MouseWheel>", _on_mousewheel)
