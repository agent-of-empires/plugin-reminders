# Changelog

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
