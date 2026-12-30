# plugin-reminders (`agent-of-empires.reminders`)

An [Agent of Empires](https://agent-of-empires.com/docs/plugin-api/) plugin that
publishes your open iOS/macOS Reminders as **suggested sessions**, so the
reminders you would otherwise triage in a dashboard show up where you start
work.

It reads Reminders through [`remindctl`](https://github.com/steipete/remindctl)
and never touches the Reminders database itself.

## Sources

| Source | criterion | On by default | What it lists |
|---|---|---|---|
| Reminders due | `reminders_due` | yes | Open reminders that are overdue or due today. |
| Upcoming reminders | `reminders_upcoming` | no | Open reminders due within `suggestion_window_days`. |
| Undated reminders | `reminders_undated` | no | Open reminders with no due date, from the lists in `suggestion_undated_lists`. |

Items are ranked by urgency (overdue, then today, then upcoming, then undated),
then due date, then title, and capped by `suggestion_max_items`. An undated
reminder is published only when its list is in `suggestion_undated_lists`: on any
other list it is skipped, because undated items are most of a Reminders database
and none of them say what to do next.

Each item's draft prompt quotes the reminder, asks for the part of the work that
can be done in a session, and says what stays the user's call. `{list}`,
`{title}`, `{due}` and `{status}` are available as prompt-template variables;
for an undated item `{due}` is empty and `{status}` is `undated`.

## Settings

| Key | Default | Meaning |
|---|---|---|
| `suggestion_lists` | `AOE, Personal, Work` | List names to read, comma separated, exactly as Reminders shows them. |
| `suggestion_undated_lists` | *(empty)* | Lists whose reminders show even when they have no due date, comma separated. These lists are read even when `suggestion_lists` does not name them. |
| `suggestion_project` | *(empty)* | Registered Project that Start opens a reminder's session in, by name or path. **Required for Start** — see below. |
| `suggestion_window_days` | `7` | How far ahead the Upcoming source reaches. |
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
- The configured lists exist, and how many open reminders they hold.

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

## Release

Release Please opens a PR with the next version and changelog. If GitHub
requests approval to run the bot's checks, select **Approve workflows to run**
on the latest commit. Review the release PR and merge after CI passes.

Before using this workflow, enable a tag ruleset that covers stable release
tags and blocks updates and deletions without bypass, while allowing Release
Please to create tags. The publisher cannot lock a tag during publication.

A retry leaves invalid or unexpected draft assets untouched. Ask a maintainer
to inspect the draft if publication stops for this reason or if workflow files
changed on `main` after the tagged commit. A retry of an older version does not
replace a newer stable release as Latest. If a newer run supersedes a pending
publisher, retry the unpublished draft from `main`.

The merge tags the release commit and creates a draft. GitHub Actions checks
that exact commit and uploads the source archive and SHA-256 before making
it public. Retry an unpublished draft with
`gh workflow run release.yml --ref main -f tag=vX.Y.Z`. Do not move release tags
or use this workflow to change an already published release.

If Release Please fails before creating a draft, fix the failure and rerun
**Release Please** from `main` (`gh workflow run release-please.yml --ref main`).
Use `release.yml` only after a draft exists. If a tag exists but the draft
cannot be recovered, leave the tag unchanged and ask a maintainer to recover
the draft for that exact commit.
