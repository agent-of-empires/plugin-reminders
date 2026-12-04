# Changelog

## 0.1.2

- **One source instead of two.** `reminders_due` and `reminders_upcoming` are
  replaced by a single `reminders` criterion covering overdue, due-today and
  upcoming items, with the date band carried by each item's `status` variable.
  A fresh install therefore shows the next 14 days of open work, not just today,
  and narrowing to today is a window setting rather than a second toggle.
  Profile preferences that mention the old criteria no longer apply.
- **Reminder lists are inferred.** `suggestion_lists` now defaults to empty,
  meaning every list remindctl reports, instead of this plugin's author's lists.
  The setup check reports how many open reminders it is reading and from which
  lists. Set names to narrow it.

## 0.1.1

- Build the worker launcher on Linux as well as macOS, so the plugin starts
  there and reports that `remindctl` is missing instead of failing to spawn a
  worker that was never built.

## 0.1.0

- Suggested sessions from iOS/macOS Reminders, read through `remindctl`.
- Two sources: **Reminders due** (overdue and due today, on by default) and
  **Upcoming reminders** (the next few days, off by default).
- Settings for the lists to read, the upcoming window, the Start project, and a
  cap on how many suggestions publish at once.
- Setup checks for `remindctl`, the configured lists, and the Start project.
