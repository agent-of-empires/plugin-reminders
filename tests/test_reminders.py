"""Unit tests for the mapping from remindctl rows to suggestion items."""

from __future__ import annotations

import json
import unittest
from datetime import date
from datetime import datetime
from datetime import timezone
from unittest import mock

from aoe_reminders_plugin import reminders

TODAY = date(2026, 11, 30)


def reminder(
    *,
    title: str = "Review the Q4 plan",
    due: str | None = None,
    all_day: bool = True,
    list_name: str = "AOE",
    completed: bool = False,
    reminder_id: str = "11111111-2222-3333-4444-555555555555",
    priority: str = "none",
) -> dict[str, object]:
    row: dict[str, object] = {
        "id": reminder_id,
        "title": title,
        "listName": list_name,
        "isCompleted": completed,
        "priority": priority,
        "dueDateIsAllDay": all_day,
    }
    if due is not None:
        row["dueDate"] = due
    return row


def build(rows, *, lists=("AOE",), window_days=7, max_items=25, enabled=None, project=None, undated=()):
    return reminders.build_items(
        rows,
        lists=list(lists),
        window_days=window_days,
        max_items=max_items,
        enabled=set(reminders.CRITERIA) if enabled is None else set(enabled),
        project=project,
        today=TODAY,
        undated_lists=list(undated),
    )


class ParseListsTest(unittest.TestCase):
    def test_splits_trims_and_dedupes_in_order(self) -> None:
        self.assertEqual(reminders.parse_lists(" AOE , Personal,Work,AOE "), ["AOE", "Personal", "Work"])

    def test_non_string_is_empty(self) -> None:
        self.assertEqual(reminders.parse_lists(None), [])
        self.assertEqual(reminders.parse_lists(7), [])


class DueDateTest(unittest.TestCase):
    def test_all_day_keeps_its_own_date_and_is_not_timezone_shifted(self) -> None:
        # 05:00Z is midnight US Eastern: converting it west would land on the 29th.
        self.assertEqual(reminders.due_local_date(reminder(due="2026-12-04T05:00:00Z")), date(2026, 12, 4))

    def test_timed_uses_the_local_day(self) -> None:
        due = datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc)
        self.assertEqual(
            reminders.due_local_date(reminder(due=due.isoformat(), all_day=False)),
            due.astimezone().date(),
        )

    def test_undated_and_garbage(self) -> None:
        self.assertIsNone(reminders.due_local_date(reminder()))
        self.assertIsNone(reminders.due_local_date(reminder(due="not-a-date")))


class BuildItemsTest(unittest.TestCase):
    def test_overdue_and_today_are_due_upcoming_is_next_week(self) -> None:
        items = build(
            [
                reminder(title="Overdue", due="2026-11-25T05:00:00Z"),
                reminder(title="Today", due="2026-11-30T05:00:00Z", reminder_id="b"),
                reminder(title="Friday", due="2026-12-04T05:00:00Z", reminder_id="c"),
            ],
        )
        by_title = {item["title"]: item for item in items}
        self.assertEqual(by_title["Overdue"]["criterion"], "reminders_due")
        self.assertEqual(by_title["Today"]["criterion"], "reminders_due")
        self.assertEqual(by_title["Friday"]["criterion"], "reminders_upcoming")
        self.assertEqual(by_title["Overdue"]["variables"]["status"], "overdue")
        self.assertEqual(by_title["Today"]["variables"]["status"], "today")
        self.assertEqual(by_title["Friday"]["variables"]["status"], "upcoming")
        self.assertTrue(by_title["Overdue"]["reason"].startswith("Overdue since"))
        self.assertTrue(by_title["Today"]["reason"].startswith("Due today"))
        # Most urgent first.
        self.assertEqual([item["title"] for item in items], ["Overdue", "Today", "Friday"])

    def test_undated_and_completed_and_other_lists_are_skipped(self) -> None:
        items = build(
            [
                reminder(title="Someday"),
                reminder(title="Done", due="2026-11-25T05:00:00Z", completed=True),
                reminder(title="Elsewhere", due="2026-11-25T05:00:00Z", list_name="Personal"),
            ],
        )
        self.assertEqual(items, [])

    def test_undated_shows_only_on_a_named_list(self) -> None:
        rows = [reminder(title="Someday", list_name="AOE")]
        self.assertEqual(build(rows), [])
        (item,) = build(rows, undated=("AOE",))
        self.assertEqual(item["criterion"], "reminders_undated")
        self.assertEqual(item["variables"]["status"], "undated")
        self.assertEqual(item["variables"]["due"], "")
        self.assertTrue(item["reason"].startswith("No due date"))
        self.assertIn("has no due date", item["draft"]["prompt"])
        self.assertIn("due: none (undated)", item["preview"])

    def test_undated_list_is_read_without_being_in_the_dated_lists(self) -> None:
        rows = [reminder(title="Someday", list_name="Ideas")]
        (item,) = build(rows, lists=("AOE",), undated=("Ideas",))
        self.assertEqual(item["title"], "Someday")

    def test_undated_criterion_can_be_turned_off(self) -> None:
        rows = [reminder(title="Someday")]
        self.assertEqual(build(rows, undated=("AOE",), enabled={"reminders_due"}), [])

    def test_undated_items_rank_after_dated_ones(self) -> None:
        rows = [
            reminder(title="Someday"),
            reminder(title="Due", due="2026-11-25T05:00:00Z", reminder_id="b"),
        ]
        self.assertEqual([item["title"] for item in build(rows, undated=("AOE",))], ["Due", "Someday"])

    def test_window_bounds_upcoming(self) -> None:
        self.assertEqual(build([reminder(due="2026-12-20T05:00:00Z")], window_days=7), [])
        self.assertEqual(len(build([reminder(due="2026-12-20T05:00:00Z")], window_days=30)), 1)

    def test_disabled_criterion_drops_its_items(self) -> None:
        rows = [
            reminder(title="Due", due="2026-11-25T05:00:00Z"),
            reminder(title="Later", due="2026-12-04T05:00:00Z", reminder_id="b"),
        ]
        items = build(rows, enabled={"reminders_due"})
        self.assertEqual([item["title"] for item in items], ["Due"])

    def test_cap_keeps_the_most_urgent(self) -> None:
        rows = [
            reminder(title=f"r{index}", due=f"2026-11-{day:02d}T05:00:00Z", reminder_id=str(index))
            for index, day in enumerate((24, 26, 25))
        ]
        rows.append(reminder(title="today", due="2026-11-30T05:00:00Z", reminder_id="today"))
        items = build(rows, max_items=2)
        self.assertEqual([item["title"] for item in items], ["r0", "r2"])

    def test_item_shape_matches_the_declared_variables(self) -> None:
        items = build([reminder(due="2026-11-25T05:00:00Z", priority="high")])
        (item,) = items
        self.assertEqual(set(item["variables"]), set(reminders.VARIABLES))
        self.assertEqual(item["id"], "reminder:11111111-2222-3333-4444-555555555555")
        self.assertTrue(item["source_url"].startswith("https://"))
        self.assertEqual(item["source_ref"], "Reminders · AOE")
        self.assertIn("priority: high", item["preview"])
        self.assertIn("Review the Q4 plan", item["draft"]["prompt"])
        self.assertEqual(item["draft"]["title"], "Review the Q4 plan")

    def test_project_hint_is_attached_only_when_configured(self) -> None:
        rows = [reminder(due="2026-11-25T05:00:00Z")]
        self.assertNotIn("project", build(rows)[0])
        self.assertEqual(build(rows, project="/Users/me/code/scratch")[0]["project"], "/Users/me/code/scratch")

    def test_reminder_without_title_or_id_is_skipped(self) -> None:
        self.assertEqual(build([reminder(title="", due="2026-11-25T05:00:00Z")]), [])
        self.assertEqual(build([reminder(due="2026-11-25T05:00:00Z", reminder_id="")]), [])

    def test_long_titles_are_clamped_to_the_host_limit(self) -> None:
        items = build([reminder(title="x" * 2000, due="2026-11-25T05:00:00Z")])
        self.assertLessEqual(len(items[0]["title"].encode()), reminders.TITLE_BYTES)


class LoadRemindersTest(unittest.TestCase):
    def test_missing_binary_raises_missing(self) -> None:
        with mock.patch("aoe_reminders_plugin.reminders.shutil.which", return_value=None):
            with self.assertRaises(reminders.RemindctlMissing):
                reminders.load_reminders()

    def test_failure_message_carries_the_cli_tail(self) -> None:
        failure = mock.Mock(returncode=1, stdout="", stderr="Reminders access not granted\n")
        with mock.patch("aoe_reminders_plugin.reminders.shutil.which", return_value="/bin/remindctl"):
            with mock.patch("aoe_reminders_plugin.reminders.subprocess.run", return_value=failure):
                with self.assertRaises(reminders.RemindctlError) as caught:
                    reminders.load_reminders()
        self.assertIn("Reminders access not granted", str(caught.exception))

    def test_parses_json_and_drops_non_objects(self) -> None:
        ok = mock.Mock(returncode=0, stdout=json.dumps([reminder(), "nope", 3]), stderr="")
        with mock.patch("aoe_reminders_plugin.reminders.shutil.which", return_value="/bin/remindctl"):
            with mock.patch("aoe_reminders_plugin.reminders.subprocess.run", return_value=ok):
                rows = reminders.load_reminders()
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()
