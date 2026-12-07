from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from tasklock_desktop.db import (
    DailyProgress,
    HeroStats,
    MonthlyProgress,
    RewardItem,
    TaskCompletionResult,
    TaskLockRepository,
)
from tasklock_desktop.win32_monitor import (
    BlockerEngine,
    DesktopAppCandidate,
    ForegroundWindowInfo,
    SingleInstanceGuard,
    discover_desktop_apps,
    get_active_blocked_process_psutil,
)


class TaskLockRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TaskLockRepository(":memory:")

    def tearDown(self) -> None:
        self.repo.close()

    def test_task_crud_and_completion(self) -> None:
        tid = self.repo.add_task("Write unit tests", "Cover db and blocker", today="2026-11-20")
        self.assertEqual(self.repo.get_today_incomplete_count("2026-11-20"), 1)

        self.repo.update_task(tid, "Write full unit tests", "Updated notes")
        tasks = self.repo.get_today_tasks("2026-11-20")
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].title, "Write full unit tests")

        self.repo.toggle_task_completion(tid)
        self.assertEqual(self.repo.get_today_incomplete_count("2026-11-20"), 0)

    def test_strict_mode_blocks_deletion_and_unblocking(self) -> None:
        tid = self.repo.add_task("Finish report", today="2026-11-20")
        self.repo.set_app_blocked("discord.exe", "Discord", True, today="2026-11-20")
        self.assertTrue(self.repo.set_strict_mode(True, today="2026-11-20").allowed)

        # Cannot delete uncompleted task
        del_res = self.repo.delete_task(tid)
        self.assertFalse(del_res.allowed)

        # Cannot unblock app while task incomplete
        unblock_res = self.repo.set_app_blocked("discord.exe", "Discord", False, today="2026-11-20")
        self.assertFalse(unblock_res.allowed)

        # Cannot disable strict mode while task incomplete
        disable_res = self.repo.set_strict_mode(False, today="2026-11-20")
        self.assertFalse(disable_res.allowed)

        # Complete task -> now deletion, unblocking, and disabling strict mode succeed
        self.repo.toggle_task_completion(tid)
        self.assertTrue(self.repo.set_app_blocked("discord.exe", "Discord", False, today="2026-11-20").allowed)
        self.assertTrue(self.repo.delete_task(tid).allowed)
        self.assertTrue(self.repo.set_strict_mode(False, today="2026-11-20").allowed)

    def test_midnight_maintenance_archives_completed_and_old_tasks(self) -> None:
        t1 = self.repo.add_task("Old completed", today="2026-11-19")
        self.repo.toggle_task_completion(t1)
        self.repo.add_task("Old incomplete", today="2026-11-19")
        t3 = self.repo.add_task("Today completed", today="2026-11-20")
        self.repo.toggle_task_completion(t3)
        self.repo.add_task("Today active", today="2026-11-20")

        archived_count = self.repo.perform_midnight_maintenance(today="2026-11-20")
        self.assertEqual(archived_count, 3)

        remaining = self.repo.get_today_tasks("2026-11-20")
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].title, "Today active")

    def test_priority_ordering_and_updates(self) -> None:
        low_id = self.repo.add_task("Low task", today="2026-11-20", priority=0)
        high_id = self.repo.add_task("High task", today="2026-11-20", priority=2)
        normal_id = self.repo.add_task("Normal task", today="2026-11-20", priority=1)
        clamped_id = self.repo.add_task("Clamped high", today="2026-11-20", priority=99)

        tasks = self.repo.get_today_tasks("2026-11-20")
        self.assertEqual(
            [t.title for t in tasks],
            ["High task", "Clamped high", "Normal task", "Low task"],
        )
        self.assertEqual(tasks[1].priority, 2)

        # Completing a high-priority task moves it after incomplete tasks
        self.repo.toggle_task_completion(high_id)
        incomplete = self.repo.get_today_incomplete_tasks("2026-11-20")
        self.assertEqual([t.id for t in incomplete], [clamped_id, normal_id, low_id])

        all_today = self.repo.get_today_tasks("2026-11-20")
        self.assertEqual(all_today[-1].id, high_id)
        self.assertTrue(all_today[-1].is_completed)

        # Updating priority and recurring flag
        self.repo.update_task(low_id, "Promoted task", "Now high", is_recurring=True, priority=2)
        updated = {t.id: t for t in self.repo.get_today_incomplete_tasks("2026-11-20")}[low_id]
        self.assertEqual(updated.priority, 2)
        self.assertTrue(updated.is_recurring)

    def test_recurring_daily_task_rollover_at_midnight(self) -> None:
        rec_completed = self.repo.add_task(
            "Daily standup",
            "Sync with team",
            today="2026-11-19",
            is_recurring=True,
            priority=2,
        )
        self.repo.toggle_task_completion(rec_completed)

        self.repo.add_task(
            "Daily journal",
            "Write 3 bullets",
            today="2026-11-19",
            is_recurring=True,
            priority=0,
        )
        self.repo.add_task(
            "Already exists today",
            "Old copy",
            today="2026-11-19",
            is_recurring=True,
            priority=1,
        )
        self.repo.add_task(
            "Already exists today",
            "Today copy",
            today="2026-11-20",
            is_recurring=True,
            priority=2,
        )

        self.repo.perform_midnight_maintenance(today="2026-11-20")
        today_tasks = self.repo.get_today_tasks("2026-11-20")
        by_title = {t.title: t for t in today_tasks}

        self.assertEqual(len(today_tasks), 3)
        self.assertIn("Daily standup", by_title)
        self.assertFalse(by_title["Daily standup"].is_completed)
        self.assertTrue(by_title["Daily standup"].is_recurring)
        self.assertEqual(by_title["Daily standup"].priority, 2)
        self.assertEqual(by_title["Daily standup"].description, "Sync with team")

        self.assertIn("Daily journal", by_title)
        self.assertFalse(by_title["Daily journal"].is_completed)
        self.assertEqual(by_title["Daily journal"].priority, 0)

        # Existing today task is not duplicated
        self.assertEqual(by_title["Already exists today"].description, "Today copy")

    def test_schema_migration_adds_recurring_and_priority_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "legacy.db"
            conn = sqlite3.connect(db_file)
            conn.execute(
                """
                CREATE TABLE tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    is_completed INTEGER NOT NULL DEFAULT 0,
                    scheduled_date TEXT NOT NULL,
                    is_archived INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    completed_at REAL
                )
                """
            )
            conn.execute(
                """
                INSERT INTO tasks (title, description, is_completed, scheduled_date, is_archived, created_at, completed_at)
                VALUES ('Legacy task', 'Before migration', 0, '2026-11-20', 0, 100.0, NULL)
                """
            )
            conn.commit()
            conn.close()

            migrated_repo = TaskLockRepository(db_file)
            try:
                cols = {
                    row["name"]
                    for row in migrated_repo._conn.execute("PRAGMA table_info(tasks)").fetchall()
                }
                self.assertIn("is_recurring", cols)
                self.assertIn("priority", cols)
                self.assertIn("estimated_minutes", cols)

                tasks = migrated_repo.get_today_tasks("2026-11-20")
                self.assertEqual(len(tasks), 1)
                self.assertEqual(tasks[0].title, "Legacy task")
                self.assertFalse(tasks[0].is_recurring)
                self.assertEqual(tasks[0].priority, 1)
                self.assertIsNone(tasks[0].estimated_minutes)

                migrated_repo.add_task(
                    "New high task",
                    today="2026-11-20",
                    is_recurring=True,
                    priority=2,
                    estimated_minutes=25,
                )
                updated = migrated_repo.get_today_tasks("2026-11-20")
                self.assertEqual([t.title for t in updated], ["New high task", "Legacy task"])
                self.assertEqual(updated[0].estimated_minutes, 25)
            finally:
                migrated_repo.close()

    def test_estimated_minutes_crud_and_recurring_carryover(self) -> None:
        t_none = self.repo.add_task("No estimate", today="2026-11-19")
        t_est = self.repo.add_task(
            "Timed sprint",
            today="2026-11-19",
            is_recurring=True,
            estimated_minutes=15,
        )

        tasks_19 = {t.id: t for t in self.repo.get_today_tasks("2026-11-19")}
        self.assertIsNone(tasks_19[t_none].estimated_minutes)
        self.assertEqual(tasks_19[t_est].estimated_minutes, 15)

        # Updating title/description without estimated_minutes preserves existing value
        self.repo.update_task(t_est, "Timed sprint v2", "Keep 15m")
        tasks_19 = {t.id: t for t in self.repo.get_today_tasks("2026-11-19")}
        self.assertEqual(tasks_19[t_est].estimated_minutes, 15)

        # Updating estimated_minutes to a new value and then clearing it with None
        self.repo.update_task(t_est, "Timed sprint v2", "Now 45m", estimated_minutes=45)
        self.assertEqual(
            {t.id: t for t in self.repo.get_today_tasks("2026-11-19")}[t_est].estimated_minutes,
            45,
        )

        # Carryover preserves estimated_minutes on recurring tasks
        self.repo.perform_midnight_maintenance(today="2026-11-20")
        tasks_20 = self.repo.get_today_tasks("2026-11-20")
        self.assertEqual(len(tasks_20), 1)
        self.assertEqual(tasks_20[0].estimated_minutes, 45)

        # Clearing estimated_minutes with explicit None
        self.repo.update_task(tasks_20[0].id, "Timed sprint v2", "Cleared", estimated_minutes=None)
        self.assertIsNone(self.repo.get_today_tasks("2026-11-20")[0].estimated_minutes)

    def test_30_day_progress_window_archived_and_streaks(self) -> None:
        # Outside 30-day window (2026-11-20 minus 30 days = 2026-10-21) -> should be excluded
        old_id = self.repo.add_task("Too old", today="2026-10-21")
        self.repo.toggle_task_completion(old_id)
        future_id = self.repo.add_task("Future", today="2026-11-21")
        self.repo.toggle_task_completion(future_id)

        # Day at start of 30-day window (2026-10-22) -> should be included
        edge_id = self.repo.add_task("Window start", today="2026-10-22")
        self.repo.toggle_task_completion(edge_id)

        # Gap on 2026-11-17, then active on 2026-11-18 and 2026-11-19
        d18_a = self.repo.add_task("Nov 18 A", today="2026-11-18")
        d18_b = self.repo.add_task("Nov 18 B", today="2026-11-18")
        self.repo.toggle_task_completion(d18_a)
        self.repo.toggle_task_completion(d18_b)

        d19_a = self.repo.add_task("Nov 19 A", today="2026-11-19")
        self.repo.add_task("Nov 19 incomplete", today="2026-11-19")
        self.repo.toggle_task_completion(d19_a)

        # Archive past tasks via midnight maintenance; archived tasks must still count
        self.repo.perform_midnight_maintenance(today="2026-11-20")

        # Morning grace: today (2026-11-20) has 0 completed tasks (1 incomplete) -> streak = 2
        self.repo.add_task("Nov 20 pending", today="2026-11-20")
        morning = self.repo.get_30_day_progress(today="2026-11-20")
        self.assertIsInstance(morning, MonthlyProgress)
        self.assertEqual(len(morning.days), 30)
        self.assertIsInstance(morning.days[0], DailyProgress)
        self.assertEqual(morning.days[0].date_str, "2026-10-22")
        self.assertEqual(morning.days[0].completed_count, 1)
        self.assertEqual(morning.days[-1].date_str, "2026-11-20")
        self.assertEqual(morning.days[-1].completed_count, 0)
        self.assertEqual(morning.days[-1].total_count, 1)
        self.assertEqual(morning.current_streak, 2)
        self.assertEqual(morning.total_completed_30d, 4)
        self.assertEqual(morning.active_days_30d, 3)

        # Complete today's task -> streak advances to 3
        today_task = self.repo.get_today_tasks("2026-11-20")[0]
        self.repo.toggle_task_completion(today_task.id)
        active = self.repo.get_30_day_progress(today="2026-11-20")
        self.assertEqual(active.current_streak, 3)
        self.assertEqual(active.total_completed_30d, 5)
        self.assertEqual(active.active_days_30d, 4)

        # If both today and yesterday have 0 completed (e.g. checking 2026-11-23), streak is 0
        broken = self.repo.get_30_day_progress(today="2026-11-23")
        self.assertEqual(broken.current_streak, 0)

    def test_hero_stats_and_task_completion_rewards(self) -> None:
        initial = self.repo.get_hero_stats()
        self.assertIsInstance(initial, HeroStats)
        self.assertEqual(initial.level, 1)
        self.assertEqual(initial.xp, 0)
        self.assertEqual(initial.xp_to_next, 100)
        self.assertEqual(initial.hp, 50)
        self.assertEqual(initial.max_hp, 50)
        self.assertEqual(initial.gold, 0)
        self.assertEqual(initial.hero_title, "Focus Apprentice")

        # Damage hero first so we can verify +3 HP heal on completion
        self.repo.record_distraction_hit(10)
        self.assertEqual(self.repo.get_hero_stats().hp, 40)

        low_id = self.repo.add_task("Low quest", today="2026-11-20", priority=0)
        norm_id = self.repo.add_task("Normal quest", today="2026-11-20", priority=1)
        high_id = self.repo.add_task("High quest", today="2026-11-20", priority=2)

        res_low = self.repo.toggle_task_completion(low_id)
        self.assertIsInstance(res_low, TaskCompletionResult)
        self.assertTrue(res_low.completed)
        self.assertEqual((res_low.xp_delta, res_low.gold_delta), (15, 5))
        self.assertFalse(res_low.leveled_up)
        self.assertEqual(self.repo.get_hero_stats().hp, 43)

        res_norm = self.repo.toggle_task_completion(norm_id)
        self.assertEqual((res_norm.xp_delta, res_norm.gold_delta), (25, 10))
        self.assertEqual(self.repo.get_hero_stats().hp, 46)

        res_high = self.repo.toggle_task_completion(high_id)
        self.assertEqual((res_high.xp_delta, res_high.gold_delta), (40, 18))

        stats = self.repo.get_hero_stats()
        self.assertEqual(stats.xp, 80)
        self.assertEqual(stats.gold, 33)
        self.assertEqual(stats.hp, 49)

        # Uncompleting subtracts XP & Gold, clamped at 0
        un_res = self.repo.toggle_task_completion(low_id)
        self.assertFalse(un_res.completed)
        self.assertEqual((un_res.xp_delta, un_res.gold_delta), (-15, -5))
        after_un = self.repo.get_hero_stats()
        self.assertEqual(after_un.xp, 65)
        self.assertEqual(after_un.gold, 28)

    def test_hero_level_up_rollover_and_distraction_hit_ko(self) -> None:
        # Damage HP first, then complete 3 high-priority tasks (120 XP -> Lv 2 with 20 XP)
        self.repo.record_distraction_hit(20)
        self.assertEqual(self.repo.get_hero_stats().hp, 30)

        for i in range(3):
            tid = self.repo.add_task(f"Boss quest {i}", today="2026-11-20", priority=2)
            res = self.repo.toggle_task_completion(tid)

        self.assertTrue(res.leveled_up)
        self.assertEqual(res.new_level, 2)
        stats = self.repo.get_hero_stats()
        self.assertEqual(stats.level, 2)
        self.assertEqual(stats.xp, 20)
        self.assertEqual(stats.xp_to_next, 150)
        self.assertEqual(stats.hp, 50)  # HP restored to max_hp on level-up
        self.assertEqual(stats.gold, 54)
        self.assertEqual(stats.hero_title, "Task Squire")

        # Distraction hit reducing HP to <= 0 resets HP to max_hp and deducts 10 Gold
        ko_stats = self.repo.record_distraction_hit(50)
        self.assertEqual(ko_stats.hp, 50)
        self.assertEqual(ko_stats.gold, 44)

    def test_rewards_crud_and_purchase(self) -> None:
        defaults = self.repo.get_rewards()
        self.assertGreaterEqual(len(defaults), 4)
        self.assertIsInstance(defaults[0], RewardItem)

        rid = self.repo.add_reward("Play 30m RPG", 25)
        rewards = {r.id: r for r in self.repo.get_rewards()}
        self.assertIn(rid, rewards)
        self.assertEqual(rewards[rid].title, "Play 30m RPG")
        self.assertEqual(rewards[rid].cost_gold, 25)

        # Insufficient gold
        ok, msg, stats = self.repo.purchase_reward(rid)
        self.assertFalse(ok)
        self.assertIn("25 more Gold", msg)
        self.assertEqual(stats.gold, 0)

        # Earn 36 Gold via two High tasks
        t1 = self.repo.add_task("Quest A", today="2026-11-20", priority=2)
        t2 = self.repo.add_task("Quest B", today="2026-11-20", priority=2)
        self.repo.toggle_task_completion(t1)
        self.repo.toggle_task_completion(t2)

        ok, msg, stats = self.repo.purchase_reward(rid)
        self.assertTrue(ok)
        self.assertIn("Play 30m RPG", msg)
        self.assertEqual(stats.gold, 11)

        # Delete reward and verify missing reward purchase fails cleanly
        self.repo.delete_reward(rid)
        self.assertNotIn(rid, {r.id for r in self.repo.get_rewards()})
        ok_missing, msg_missing, _ = self.repo.purchase_reward(rid)
        self.assertFalse(ok_missing)
        self.assertEqual(msg_missing, "Reward not found.")


class BlockerEngineTests(unittest.TestCase):
    def test_interception_and_debouncing(self) -> None:
        engine = BlockerEngine(own_pid=9999, debounce_seconds=1.5)
        blocked = {"discord.exe", "steam.exe"}

        # Never trigger on own PID
        own_info = ForegroundWindowInfo(hwnd=1, pid=9999, process_name="discord.exe", window_title="TaskLock")
        self.assertFalse(engine.should_intercept(own_info, blocked, incomplete_count=2, now=10.0))

        # Never trigger on system processes
        sys_info = ForegroundWindowInfo(hwnd=2, pid=100, process_name="explorer.exe", window_title="Desktop")
        self.assertFalse(engine.should_intercept(sys_info, blocked, incomplete_count=2, now=10.0))

        # Never trigger when all tasks are completed
        discord_info = ForegroundWindowInfo(hwnd=3, pid=200, process_name="discord.exe", window_title="Discord")
        self.assertFalse(engine.should_intercept(discord_info, blocked, incomplete_count=0, now=10.0))

        # Trigger when blocked & incomplete > 0
        self.assertTrue(engine.should_intercept(discord_info, blocked, incomplete_count=1, now=10.0))

        # Debounce within 1.5s
        self.assertFalse(engine.should_intercept(discord_info, blocked, incomplete_count=1, now=10.5))

        # Trigger again after debounce window expires
        self.assertTrue(engine.should_intercept(discord_info, blocked, incomplete_count=1, now=12.0))

        # Different blocked process triggers immediately without waiting for debounce
        steam_info = ForegroundWindowInfo(hwnd=4, pid=201, process_name="steam.exe", window_title="Steam")
        self.assertTrue(engine.should_intercept(steam_info, blocked, incomplete_count=1, now=12.1))
        self.assertFalse(engine.should_intercept(None, blocked, incomplete_count=1, now=12.2))

    def test_process_alias_interception_for_steam_and_riot(self) -> None:
        engine = BlockerEngine(own_pid=9999, debounce_seconds=1.5)
        blocked = {"steam.exe", "riot client.exe"}

        steam_helper = ForegroundWindowInfo(
            hwnd=5, pid=301, process_name="steamwebhelper.exe", window_title="Steam"
        )
        self.assertTrue(engine.should_intercept(steam_helper, blocked, incomplete_count=1, now=20.0))

        riot_ux = ForegroundWindowInfo(
            hwnd=6, pid=302, process_name="riotclientux.exe", window_title="Riot Client"
        )
        self.assertTrue(engine.should_intercept(riot_ux, blocked, incomplete_count=1, now=20.1))


class Win32MonitorTests(unittest.TestCase):
    def test_single_instance_guard_prevents_duplicate_and_releases(self) -> None:
        mutex_name = f"Local\\TaskLockTestMutex_{os.getpid()}_{time.monotonic_ns()}"
        primary = SingleInstanceGuard(mutex_name=mutex_name)
        secondary = SingleInstanceGuard(mutex_name=mutex_name)
        try:
            self.assertTrue(primary.acquire())
            self.assertTrue(primary.is_primary)

            self.assertFalse(secondary.acquire())
            self.assertFalse(secondary.is_primary)

            primary.release()
            self.assertFalse(primary.is_primary)

            # Once released, another guard can acquire
            with SingleInstanceGuard(mutex_name=mutex_name) as reacquired:
                self.assertTrue(reacquired.is_primary)
        finally:
            secondary.release()
            primary.release()

    def test_discover_desktop_apps_returns_deduplicated_candidates(self) -> None:
        apps = discover_desktop_apps()
        self.assertGreater(len(apps), 0)
        self.assertTrue(all(isinstance(app, DesktopAppCandidate) for app in apps))
        proc_names = [app.process_name for app in apps]
        self.assertEqual(len(proc_names), len(set(proc_names)))
        self.assertTrue(all(app.source in {"Running", "Installed", "Popular"} for app in apps))

        # Running apps must appear before non-running apps
        seen_non_running = False
        for app in apps:
            if app.source == "Running":
                self.assertFalse(seen_non_running)
            else:
                seen_non_running = True

        # Helper executables like steamwebhelper.exe / steamservice.exe collapse into one Steam entry
        steam_entries = [app for app in apps if "steam" in app.process_name or app.display_name == "Steam"]
        self.assertEqual(len(steam_entries), 1)
        self.assertEqual(steam_entries[0].process_name, "steam.exe")
        self.assertEqual(steam_entries[0].display_name, "Steam")

        # Drivers, VPNs, and Windows background tools are excluded
        for app in apps:
            self.assertNotIn("vpn", app.process_name)
            self.assertNotIn("vpn", app.display_name.lower())
            self.assertFalse(app.process_name.startswith("amd"))

    def test_psutil_fallback_ignores_non_matching_and_empty_blocklist(self) -> None:
        self.assertIsNone(get_active_blocked_process_psutil(set()))
        self.assertIsNone(
            get_active_blocked_process_psutil({"definitely_not_a_real_proc_12345.exe"})
        )


if __name__ == "__main__":
    unittest.main()
