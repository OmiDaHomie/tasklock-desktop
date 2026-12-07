from __future__ import annotations

import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional


_UNSET: Any = object()


@dataclass(frozen=True)
class TaskItem:
    id: int
    title: str
    description: str
    is_completed: bool
    scheduled_date: str
    is_archived: bool
    created_at: float
    completed_at: Optional[float]
    is_recurring: bool = False
    priority: int = 1  # 0=Low, 1=Normal, 2=High
    estimated_minutes: Optional[int] = None


@dataclass(frozen=True)
class DailyProgress:
    date_str: str
    completed_count: int
    total_count: int


@dataclass(frozen=True)
class MonthlyProgress:
    days: list[DailyProgress]
    current_streak: int
    total_completed_30d: int
    active_days_30d: int


@dataclass(frozen=True)
class BlockedAppItem:
    process_name: str
    display_name: str
    added_at: float


@dataclass(frozen=True)
class StrictActionResult:
    allowed: bool
    reason: str = ""


@dataclass(frozen=True)
class HeroStats:
    level: int
    xp: int
    xp_to_next: int
    hp: int
    max_hp: int
    gold: int
    hero_title: str


@dataclass(frozen=True)
class RewardItem:
    id: int
    title: str
    cost_gold: int
    created_at: float


@dataclass(frozen=True)
class TaskCompletionResult:
    completed: bool
    xp_delta: int
    gold_delta: int
    leveled_up: bool
    new_level: int


_PRIORITY_REWARDS: dict[int, tuple[int, int]] = {
    0: (15, 5),   # Low: +15 XP, +5 Gold
    1: (25, 10),  # Normal: +25 XP, +10 Gold
    2: (40, 18),  # High: +40 XP, +18 Gold
}

_DEFAULT_REWARDS: tuple[tuple[str, int], ...] = (
    ("☕ Coffee / Tea Break", 15),
    ("🎵 Favorite Song / Break", 20),
    ("🍿 Snack Break", 25),
    ("🎮 15m Guilt-Free Break", 40),
)

_HERO_TITLES: dict[int, str] = {
    1: "Focus Apprentice",
    2: "Task Squire",
    3: "Habit Ranger",
    4: "Quest Knight",
}


class TaskLockRepository:
    """SQLite-backed repository for daily tasks, blocked apps, and Strict Mode."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    is_completed INTEGER NOT NULL DEFAULT 0,
                    scheduled_date TEXT NOT NULL,
                    is_archived INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    completed_at REAL,
                    is_recurring INTEGER NOT NULL DEFAULT 0,
                    priority INTEGER NOT NULL DEFAULT 1,
                    estimated_minutes INTEGER
                )
                """
            )
            existing_cols = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(tasks)").fetchall()
            }
            if "is_recurring" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE tasks ADD COLUMN is_recurring INTEGER NOT NULL DEFAULT 0"
                )
            if "priority" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE tasks ADD COLUMN priority INTEGER NOT NULL DEFAULT 1"
                )
            if "estimated_minutes" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE tasks ADD COLUMN estimated_minutes INTEGER"
                )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS blocked_apps (
                    process_name TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    added_at REAL NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rewards (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    cost_gold INTEGER NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            seeded_row = self._conn.execute(
                "SELECT value FROM settings WHERE key = 'rewards_seeded'"
            ).fetchone()
            rewards_count_row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM rewards"
            ).fetchone()
            rewards_empty = (rewards_count_row["cnt"] if rewards_count_row else 0) == 0
            if seeded_row is None and rewards_empty:
                now = time.time()
                for title, cost_gold in _DEFAULT_REWARDS:
                    self._conn.execute(
                        """
                        INSERT INTO rewards (title, cost_gold, created_at)
                        VALUES (?, ?, ?)
                        """,
                        (title, cost_gold, now),
                    )
                self._conn.execute(
                    """
                    INSERT INTO settings (key, value) VALUES ('rewards_seeded', '1')
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """
                )

    @staticmethod
    def today_str(today: Optional[date] = None) -> str:
        return (today or date.today()).isoformat()

    # ------------------------------------------------------------------
    # Settings / Strict Mode
    # ------------------------------------------------------------------
    def is_strict_mode_enabled(self) -> bool:
        row = self._conn.execute(
            "SELECT value FROM settings WHERE key = 'strict_mode_enabled'"
        ).fetchone()
        return row is not None and row["value"] == "1"

    def set_strict_mode(
        self, enabled: bool, today: Optional[str] = None
    ) -> StrictActionResult:
        if not enabled and self.get_today_incomplete_count(today) > 0:
            return StrictActionResult(
                allowed=False,
                reason="Strict Mode cannot be turned off while tasks remain incomplete.",
            )
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO settings (key, value) VALUES ('strict_mode_enabled', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                ("1" if enabled else "0",),
            )
        return StrictActionResult(allowed=True)

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
    def get_today_tasks(self, today: Optional[str] = None) -> list[TaskItem]:
        target_date = today or self.today_str()
        rows = self._conn.execute(
            """
            SELECT * FROM tasks
            WHERE scheduled_date = ? AND is_archived = 0
            ORDER BY is_completed ASC, priority DESC, created_at ASC
            """,
            (target_date,),
        ).fetchall()
        return [self._row_to_task(r) for r in rows]

    def get_today_incomplete_tasks(self, today: Optional[str] = None) -> list[TaskItem]:
        target_date = today or self.today_str()
        rows = self._conn.execute(
            """
            SELECT * FROM tasks
            WHERE scheduled_date = ? AND is_archived = 0 AND is_completed = 0
            ORDER BY is_completed ASC, priority DESC, created_at ASC
            """,
            (target_date,),
        ).fetchall()
        return [self._row_to_task(r) for r in rows]

    def get_today_incomplete_count(self, today: Optional[str] = None) -> int:
        target_date = today or self.today_str()
        row = self._conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM tasks
            WHERE scheduled_date = ? AND is_archived = 0 AND is_completed = 0
            """,
            (target_date,),
        ).fetchone()
        return int(row["cnt"]) if row else 0

    def add_task(
        self,
        title: str,
        description: str = "",
        today: Optional[str] = None,
        is_recurring: bool = False,
        priority: int = 1,
        estimated_minutes: Optional[int] = None,
    ) -> int:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty.")
        target_date = today or self.today_str()
        now = time.time()
        clamped_priority = max(0, min(2, int(priority)))
        est_mins = int(estimated_minutes) if estimated_minutes is not None else None
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO tasks (
                    title, description, is_completed, scheduled_date,
                    is_archived, created_at, completed_at, is_recurring, priority,
                    estimated_minutes
                )
                VALUES (?, ?, 0, ?, 0, ?, NULL, ?, ?, ?)
                """,
                (
                    clean_title,
                    description.strip(),
                    target_date,
                    now,
                    1 if is_recurring else 0,
                    clamped_priority,
                    est_mins,
                ),
            )
            return int(cur.lastrowid)

    def update_task(
        self,
        task_id: int,
        title: str,
        description: str = "",
        is_recurring: Optional[bool] = None,
        priority: Optional[int] = None,
        estimated_minutes: Optional[int] = _UNSET,
    ) -> None:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty.")
        fields = ["title = ?", "description = ?"]
        params: list[object] = [clean_title, description.strip()]
        if is_recurring is not None:
            fields.append("is_recurring = ?")
            params.append(1 if is_recurring else 0)
        if priority is not None:
            fields.append("priority = ?")
            params.append(max(0, min(2, int(priority))))
        if estimated_minutes is not _UNSET:
            fields.append("estimated_minutes = ?")
            params.append(
                int(estimated_minutes) if estimated_minutes is not None else None
            )
        params.append(task_id)
        with self._conn:
            self._conn.execute(
                f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?",
                params,
            )

    def toggle_task_completion(self, task_id: int) -> TaskCompletionResult:
        row = self._conn.execute(
            "SELECT is_completed, priority FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        stats = self.get_hero_stats()
        if not row:
            return TaskCompletionResult(
                completed=False,
                xp_delta=0,
                gold_delta=0,
                leveled_up=False,
                new_level=stats.level,
            )

        new_completed = 0 if row["is_completed"] else 1
        completed_at = time.time() if new_completed else None
        priority = int(row["priority"]) if row["priority"] is not None else 1
        xp_reward, gold_reward = _PRIORITY_REWARDS.get(priority, (25, 10))

        level = stats.level
        xp = stats.xp
        hp = stats.hp
        max_hp = stats.max_hp
        gold = stats.gold
        leveled_up = False

        if new_completed:
            xp += xp_reward
            gold += gold_reward
            hp = min(max_hp, hp + 3)
            while xp >= self._xp_to_next(level):
                xp -= self._xp_to_next(level)
                level += 1
                hp = max_hp
                leveled_up = True
            xp_delta = xp_reward
            gold_delta = gold_reward
        else:
            new_xp = max(0, xp - xp_reward)
            new_gold = max(0, gold - gold_reward)
            xp_delta = new_xp - xp
            gold_delta = new_gold - gold
            xp = new_xp
            gold = new_gold

        with self._conn:
            self._conn.execute(
                "UPDATE tasks SET is_completed = ?, completed_at = ? WHERE id = ?",
                (new_completed, completed_at, task_id),
            )
            self._write_hero_stats(level=level, xp=xp, hp=hp, max_hp=max_hp, gold=gold)

        return TaskCompletionResult(
            completed=bool(new_completed),
            xp_delta=xp_delta,
            gold_delta=gold_delta,
            leveled_up=leveled_up,
            new_level=level,
        )

    def delete_task(self, task_id: int) -> StrictActionResult:
        row = self._conn.execute(
            "SELECT is_completed FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if not row:
            return StrictActionResult(allowed=True)
        if self.is_strict_mode_enabled() and not bool(row["is_completed"]):
            return StrictActionResult(
                allowed=False,
                reason="Strict Mode is active: complete this task before deleting it.",
            )
        with self._conn:
            self._conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return StrictActionResult(allowed=True)

    def perform_midnight_maintenance(self, today: Optional[str] = None) -> int:
        """Archives completed/stale tasks and carries over previous-day recurring tasks."""
        target_date = today or self.today_str()
        now = time.time()
        with self._conn:
            recurring_rows = self._conn.execute(
                """
                SELECT title, description, priority, estimated_minutes
                FROM tasks
                WHERE is_archived = 0 AND is_recurring = 1 AND scheduled_date < ?
                ORDER BY scheduled_date DESC, created_at ASC
                """,
                (target_date,),
            ).fetchall()

            cur1 = self._conn.execute(
                """
                UPDATE tasks SET is_archived = 1
                WHERE is_archived = 0 AND is_completed = 1 AND scheduled_date <= ?
                """,
                (target_date,),
            )
            cur2 = self._conn.execute(
                """
                UPDATE tasks SET is_archived = 1
                WHERE is_archived = 0 AND scheduled_date < ?
                """,
                (target_date,),
            )

            existing_today_rows = self._conn.execute(
                "SELECT title FROM tasks WHERE scheduled_date = ?",
                (target_date,),
            ).fetchall()
            existing_titles = {str(r["title"]) for r in existing_today_rows}

            for r in recurring_rows:
                title = str(r["title"])
                if title in existing_titles:
                    continue
                self._conn.execute(
                    """
                    INSERT INTO tasks (
                        title, description, is_completed, scheduled_date,
                        is_archived, created_at, completed_at, is_recurring, priority,
                        estimated_minutes
                    )
                    VALUES (?, ?, 0, ?, 0, ?, NULL, 1, ?, ?)
                    """,
                    (
                        title,
                        str(r["description"]),
                        target_date,
                        now,
                        int(r["priority"]),
                        int(r["estimated_minutes"])
                        if r["estimated_minutes"] is not None
                        else None,
                    ),
                )
                existing_titles.add(title)

            self._conn.execute(
                """
                INSERT INTO settings (key, value) VALUES ('last_reset_date', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (target_date,),
            )
        return cur1.rowcount + cur2.rowcount

    def get_last_reset_date(self) -> Optional[str]:
        row = self._conn.execute(
            "SELECT value FROM settings WHERE key = 'last_reset_date'"
        ).fetchone()
        return row["value"] if row else None

    def get_30_day_progress(self, today: Optional[str] = None) -> MonthlyProgress:
        """Return 30-day completion history [today - 29d, today], including archived tasks."""
        target_date_str = today or self.today_str()
        end_date = date.fromisoformat(target_date_str)
        start_date = end_date - timedelta(days=29)
        start_date_str = start_date.isoformat()

        rows = self._conn.execute(
            """
            SELECT
                scheduled_date,
                SUM(CASE WHEN is_completed = 1 THEN 1 ELSE 0 END) AS completed_count,
                COUNT(*) AS total_count
            FROM tasks
            WHERE scheduled_date >= ? AND scheduled_date <= ?
            GROUP BY scheduled_date
            """,
            (start_date_str, target_date_str),
        ).fetchall()

        counts_by_date: dict[str, tuple[int, int]] = {
            str(r["scheduled_date"]): (
                int(r["completed_count"] or 0),
                int(r["total_count"] or 0),
            )
            for r in rows
        }

        days: list[DailyProgress] = []
        for offset in range(30):
            day_str = (start_date + timedelta(days=offset)).isoformat()
            completed_count, total_count = counts_by_date.get(day_str, (0, 0))
            days.append(
                DailyProgress(
                    date_str=day_str,
                    completed_count=completed_count,
                    total_count=total_count,
                )
            )

        idx = len(days) - 1
        if idx >= 0 and days[idx].completed_count == 0:
            idx -= 1
        current_streak = 0
        while idx >= 0 and days[idx].completed_count > 0:
            current_streak += 1
            idx -= 1

        total_completed_30d = sum(d.completed_count for d in days)
        active_days_30d = sum(1 for d in days if d.completed_count > 0)

        return MonthlyProgress(
            days=days,
            current_streak=current_streak,
            total_completed_30d=total_completed_30d,
            active_days_30d=active_days_30d,
        )

    # ------------------------------------------------------------------
    # Hero RPG Progression & Rewards
    # ------------------------------------------------------------------
    @staticmethod
    def _xp_to_next(level: int) -> int:
        return 100 + (max(1, level) - 1) * 50

    @staticmethod
    def _hero_title_for_level(level: int) -> str:
        if level >= 5:
            return "Focus Champion"
        return _HERO_TITLES.get(max(1, level), "Focus Apprentice")

    def _get_int_setting(self, key: str, default: int) -> int:
        row = self._conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return default
        try:
            return int(row["value"])
        except (TypeError, ValueError):
            return default

    def _write_hero_stats(
        self, *, level: int, xp: int, hp: int, max_hp: int, gold: int
    ) -> None:
        pairs = (
            ("hero_level", str(level)),
            ("hero_xp", str(xp)),
            ("hero_hp", str(hp)),
            ("hero_max_hp", str(max_hp)),
            ("hero_gold", str(gold)),
        )
        for key, value in pairs:
            self._conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def get_hero_stats(self) -> HeroStats:
        level = max(1, self._get_int_setting("hero_level", 1))
        max_hp = max(1, self._get_int_setting("hero_max_hp", 50))
        hp = max(0, min(max_hp, self._get_int_setting("hero_hp", max_hp)))
        xp = max(0, self._get_int_setting("hero_xp", 0))
        gold = max(0, self._get_int_setting("hero_gold", 0))
        return HeroStats(
            level=level,
            xp=xp,
            xp_to_next=self._xp_to_next(level),
            hp=hp,
            max_hp=max_hp,
            gold=gold,
            hero_title=self._hero_title_for_level(level),
        )

    def record_distraction_hit(self, damage: int = 5) -> HeroStats:
        stats = self.get_hero_stats()
        dmg = max(0, int(damage))
        hp = stats.hp - dmg
        gold = stats.gold
        if hp <= 0:
            hp = stats.max_hp
            gold = max(0, gold - 10)
        with self._conn:
            self._write_hero_stats(
                level=stats.level,
                xp=stats.xp,
                hp=hp,
                max_hp=stats.max_hp,
                gold=gold,
            )
        return HeroStats(
            level=stats.level,
            xp=stats.xp,
            xp_to_next=stats.xp_to_next,
            hp=hp,
            max_hp=stats.max_hp,
            gold=gold,
            hero_title=stats.hero_title,
        )

    def get_rewards(self) -> list[RewardItem]:
        rows = self._conn.execute(
            "SELECT id, title, cost_gold, created_at FROM rewards ORDER BY cost_gold ASC, created_at ASC"
        ).fetchall()
        return [
            RewardItem(
                id=int(r["id"]),
                title=str(r["title"]),
                cost_gold=int(r["cost_gold"]),
                created_at=float(r["created_at"]),
            )
            for r in rows
        ]

    def add_reward(self, title: str, cost_gold: int) -> int:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Reward title cannot be empty.")
        cost = max(1, int(cost_gold))
        now = time.time()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO rewards (title, cost_gold, created_at) VALUES (?, ?, ?)",
                (clean_title, cost, now),
            )
            return int(cur.lastrowid)

    def delete_reward(self, reward_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM rewards WHERE id = ?", (reward_id,))

    def purchase_reward(self, reward_id: int) -> tuple[bool, str, HeroStats]:
        row = self._conn.execute(
            "SELECT id, title, cost_gold FROM rewards WHERE id = ?", (reward_id,)
        ).fetchone()
        stats = self.get_hero_stats()
        if not row:
            return False, "Reward not found.", stats

        title = str(row["title"])
        cost_gold = int(row["cost_gold"])
        if stats.gold < cost_gold:
            needed = cost_gold - stats.gold
            return False, f"Need {needed} more Gold!", stats

        new_gold = stats.gold - cost_gold
        with self._conn:
            self._write_hero_stats(
                level=stats.level,
                xp=stats.xp,
                hp=stats.hp,
                max_hp=stats.max_hp,
                gold=new_gold,
            )
        updated_stats = HeroStats(
            level=stats.level,
            xp=stats.xp,
            xp_to_next=stats.xp_to_next,
            hp=stats.hp,
            max_hp=stats.max_hp,
            gold=new_gold,
            hero_title=stats.hero_title,
        )
        return True, f"Enjoy: {title}!", updated_stats

    # ------------------------------------------------------------------
    # Blocked Apps
    # ------------------------------------------------------------------
    def get_blocked_apps(self) -> list[BlockedAppItem]:
        rows = self._conn.execute(
            "SELECT * FROM blocked_apps ORDER BY display_name COLLATE NOCASE ASC"
        ).fetchall()
        return [
            BlockedAppItem(
                process_name=r["process_name"],
                display_name=r["display_name"],
                added_at=float(r["added_at"]),
            )
            for r in rows
        ]

    def get_blocked_process_names(self) -> set[str]:
        rows = self._conn.execute("SELECT process_name FROM blocked_apps").fetchall()
        return {r["process_name"].lower() for r in rows}

    def set_app_blocked(
        self,
        process_name: str,
        display_name: str,
        should_block: bool,
        today: Optional[str] = None,
    ) -> StrictActionResult:
        normalized_proc = self.normalize_process_name(process_name)
        if not normalized_proc:
            return StrictActionResult(allowed=False, reason="Invalid process name.")

        if (
            not should_block
            and self.is_strict_mode_enabled()
            and self.get_today_incomplete_count(today) > 0
        ):
            return StrictActionResult(
                allowed=False,
                reason="Strict Mode is active: finish today's tasks before unblocking apps.",
            )

        with self._conn:
            if should_block:
                self._conn.execute(
                    """
                    INSERT INTO blocked_apps (process_name, display_name, added_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(process_name) DO UPDATE SET display_name = excluded.display_name
                    """,
                    (normalized_proc, display_name.strip() or normalized_proc, time.time()),
                )
            else:
                self._conn.execute(
                    "DELETE FROM blocked_apps WHERE process_name = ?",
                    (normalized_proc,),
                )
        return StrictActionResult(allowed=True)

    @staticmethod
    def normalize_process_name(name: str) -> str:
        clean = name.strip().lower()
        if not clean:
            return ""
        if sys.platform == "win32" and not clean.endswith(".exe"):
            clean = f"{clean}.exe"
        return clean

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> TaskItem:
        return TaskItem(
            id=int(row["id"]),
            title=str(row["title"]),
            description=str(row["description"]),
            is_completed=bool(row["is_completed"]),
            scheduled_date=str(row["scheduled_date"]),
            is_archived=bool(row["is_archived"]),
            created_at=float(row["created_at"]),
            completed_at=float(row["completed_at"]) if row["completed_at"] is not None else None,
            is_recurring=bool(row["is_recurring"]),
            priority=int(row["priority"]),
            estimated_minutes=(
                int(row["estimated_minutes"])
                if row["estimated_minutes"] is not None
                else None
            ),
        )
