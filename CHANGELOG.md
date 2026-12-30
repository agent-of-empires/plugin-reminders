# Changelog

## [0.3.1](https://github.com/agent-of-empires/plugin-reminders/compare/v0.3.0...v0.3.1) (2026-12-30)


### Bug Fixes

* **hooks:** allow Git merge and autosquash messages ([#15](https://github.com/agent-of-empires/plugin-reminders/issues/15)) ([3584cb4](https://github.com/agent-of-empires/plugin-reminders/commit/3584cb4846e81618f8800074b3d59380882e1362))

## [0.3.0](https://github.com/agent-of-empires/plugin-reminders/compare/v0.2.1...v0.3.0) (2026-12-12)


### Features

* **suggestions:** publish undated reminders from named lists ([#7](https://github.com/agent-of-empires/plugin-reminders/issues/7)) ([00be07d](https://github.com/agent-of-empires/plugin-reminders/commit/00be07d1cab15e844bf73111d8dbe5cad51cc32c))

## [0.2.1](https://github.com/agent-of-empires/plugin-reminders/compare/v0.2.0...v0.2.1) (2026-12-10)


### Bug Fixes

* **suggestions:** keep the two v0.1.1 source switches ([#5](https://github.com/agent-of-empires/plugin-reminders/issues/5)) ([991ec6e](https://github.com/agent-of-empires/plugin-reminders/commit/991ec6ee9b233834ff711ef10f569c802eb2c227))

## [0.2.0](https://github.com/agent-of-empires/plugin-reminders/compare/v0.1.1...v0.2.0) (2026-12-04)


### Features

* **suggestions:** publish one source and read every list by default ([#1](https://github.com/agent-of-empires/plugin-reminders/issues/1)) ([2bd859e](https://github.com/agent-of-empires/plugin-reminders/commit/2bd859efb051c46c661d52605f4e6d6633a2920f))
* **suggestions:** one source instead of two. `reminders_due` and
  `reminders_upcoming` are replaced by a single `reminders` criterion covering
  overdue, due-today and upcoming items, with the date band carried by each
  item's `status` variable. A fresh install therefore shows the next 14 days of
  open work, not just today, and narrowing to today is a window setting rather
  than a second toggle. Profile preferences that mention the old criteria no
  longer apply.
* **suggestions:** reminder lists are inferred. `suggestion_lists` now defaults
  to empty, meaning every list remindctl reports, instead of this plugin's
  author's lists. The setup check reports how many open reminders it is reading
  and from which lists. Set names to narrow it.

### Bug Fixes

* **build:** build the worker launcher on Linux too ([f064cdb](https://github.com/agent-of-empires/plugin-reminders/commit/f064cdb616b1e5d9ac2eb5692c07cafea4183071))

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
