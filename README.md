# plugin-reminders (`agent-of-empires.reminders`)

An [Agent of Empires](https://agent-of-empires.com/docs/plugin-api/) plugin that
publishes your open iOS/macOS Reminders as **suggested sessions**, so the
reminders you would otherwise triage in a dashboard show up where you start
work.

It reads Reminders through [`remindctl`](https://github.com/steipete/remindctl)
and never touches the Reminders database itself.

## Source

One source, `reminders` (**Open reminders**), lists every open reminder that is
overdue, due today, or due within `suggestion_window_days`. That is one stream of
open work with one switch in Settings › Suggestions › Sources; the plugin asks
`suggestions.sources` before every refresh and publishes nothing while it is off.

Urgency is carried per item, not by a second source: each row's `status`
variable is `overdue`, `today` or `upcoming`, and its reason says the same. To
see today only, set the window to 1 day.

### Which lists

Every list by default. `remindctl show all --json` already reports each
reminder's `listName`, so the plugin infers the set of lists from that rather
than shipping names of its own; `suggestion_lists` is an optional filter for when
you want to narrow it (say, everything except a shared household list). Each row
names its list in `reason`, `source_ref` and the `{list}` variable.

What still cannot be inferred is a *source* per list. The host validates every
item's `criterion` against the `[[suggestions.sources]]` entries in the manifest,
and the worker has no way to add one at runtime, so a list-shaped source would
have to be written at release time — which is the same thing as naming your lists
for you.

Items are ranked by urgency (overdue, then today, then upcoming), then due date,
then title, and capped by `suggestion_max_items`. Undated reminders are not
published: they are most of a Reminders database and none of them say what to do
next.

Each item's draft prompt quotes the reminder, asks for the part of the work that
can be done in a session, and says what stays the user's call. `{list}`,
`{title}`, `{due}` and `{status}` are available as prompt-template variables.

## Settings

| Key | Default | Meaning |
|---|---|---|
| `suggestion_lists` | *(empty)* | Lists to read, comma separated, exactly as Reminders shows them. Empty reads every list. |
| `suggestion_project` | *(empty)* | Registered Project that Start opens a reminder's session in, by name or path. **Required for Start** — see below. |
| `suggestion_window_days` | `14` | How far ahead to include reminders (max 60); overdue and today are always included. |
| `suggestion_max_items` | `25` | Most reminders published at once. |

Settings live under Settings › Suggestions (a plugin source settings section) and
in the plugin's own settings page; both write the same place.

### Start needs a Project

A reminder is not a repository, so there is no repo to link and the host's Start
route answers `no_project` for an item with no Project. `suggestion_project`
is what stands in for one: every reminder session starts in that Project.
Until it is set, the setup checks show a warning, items are still listed and
dismissable, and Start is the only thing that cannot run. "Start with changes"
is unaffected.

## Install

```sh
aoe plugin install gh:agent-of-empires/plugin-reminders --yes
```

The id uses the reserved `agent-of-empires.*` namespace, which the host lets
through only for a release whose tree hash is pinned in Agent of Empires'
`plugins/featured.toml`. A source checkout therefore installs with
`aoe plugin install --dev .` while it is being worked on.

Then turn the provider on — providers are off until switched on: Settings ›
Suggestions › Sources, or

```sh
curl -sS -X PATCH -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"provider_enabled":{"agent-of-empires.reminders":true}}' "$AOE_URL/api/suggestions/prefs"
```

The first publish happens at worker start; after that the worker refreshes on its
own schedule (the host's `refresh_minutes` hint, 15 minutes until told
otherwise) and on every `suggestions.refresh`.

## Setup checks

Published on start and on `suggestions.checks.run`:

- `remindctl` is installed (and where).
- Start project is set and resolves to exactly one registered Project.
- Which lists are being read, and how many open reminders they hold; a
  configured list that does not exist is flagged here.

Failures publish `suggestions.error` instead, which keeps the last items the
host accepted.

## Notes

- **`source_url` is iCloud's Reminders web app.** Reminders has no per-item URL
  and the host requires an http(s) one, so "Open in provider" opens
  <https://www.icloud.com/reminders/>; the row's own reference names the list.
- **Completing a reminder is done in Reminders.** Completing it there removes the
  suggestion on the next refresh, because the snapshot only carries open items.
- The plugin asks for `runtime.worker`, `process.spawn` (to run `remindctl`) and
  `session.read` (for `projects.list`, to resolve the Start project). It takes no
  session authority: the host owns starting.

## Development

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 -m aoe_reminders_plugin.main   # speak JSON-RPC on stdio
```

`scripts/write_worker_launcher.py` is the `[[runtime.build]]` step; it writes
`.aoe-build/bin/aoe-reminders-worker`, a launcher that pins the interpreter that
ran the build. Worker diagnostics go to stderr, which the host captures
(`aoe plugin logs agent-of-empires.reminders`).
