"""Tier 1 worker entrypoint: publish open reminders as suggested sessions.

Speaks ndjson JSON-RPC 2.0 over stdio, both directions. The worker answers the
host's notifications (`suggestions.refresh`, `suggestions.checks.run`,
`plugin.settings.changed`) and starts its own calls: `suggestions.sources` to
learn which criteria are switched on, `config.get` for its settings,
`suggestions.set` / `suggestions.error` / `suggestions.checks.set` to report.

Concurrency: one reader thread drains stdin into a queue and nothing else reads
it; the main loop owns correlation, dispatch and the periodic refresh. A slow
remindctl call therefore never drops a host message -- it waits in the queue.
The host shuts the worker down by closing stdin.

Run via the generated `.aoe-build/bin/aoe-reminders-worker`, or during
development with `PYTHONPATH=src python3 -m aoe_reminders_plugin.main`.
"""

from __future__ import annotations

import sys
import json
import queue
import shutil
import logging
import itertools
import threading
import time
from typing import Any

from aoe_reminders_plugin import reminders
from aoe_reminders_plugin.rpc import error_response
from aoe_reminders_plugin.rpc import result_response

CONFIG_GET = "config.get"
PROJECTS_LIST = "projects.list"
SUGGESTIONS_SET = "suggestions.set"
SUGGESTIONS_ERROR = "suggestions.error"
SUGGESTIONS_SOURCES = "suggestions.sources"
SUGGESTIONS_CHECKS_SET = "suggestions.checks.set"
SUGGESTIONS_REFRESH = "suggestions.refresh"
SUGGESTIONS_CHECKS_RUN = "suggestions.checks.run"
SETTINGS_CHANGED = "plugin.settings.changed"

LISTS_SETTING = "suggestion_lists"
UNDATED_SETTING = "suggestion_undated_lists"
PROJECT_SETTING = "suggestion_project"
WINDOW_SETTING = "suggestion_window_days"
MAX_SETTING = "suggestion_max_items"
DEFAULT_LISTS = "AOE, Personal, Work"
DEFAULT_UNDATED_LISTS = ""
DEFAULT_WINDOW_DAYS = 7
DEFAULT_MAX_ITEMS = 25

# A wedged host must never freeze the worker: an unanswered host RPC times out
# and the call site falls back to its default.
HOST_RPC_TIMEOUT = 10.0
# The host's refresh interval hint until the first `suggestions.refresh` arrives.
DEFAULT_REFRESH_MINUTES = 15
# How long one loop turn waits for inbound before re-checking its own timers.
LOOP_SLICE_SECS = 1.0

log = logging.getLogger(__name__)

# End-of-stdin sentinel placed on the queue by the reader thread.
_EOF = object()
# Host-bound request ids live in their own high range, so they never collide with
# the ids the host assigns to its requests.
_outbound_ids = itertools.count(1_000_000)
_stdout_lock = threading.Lock()


def _send(message: dict[str, Any]) -> None:
    """Write one JSON-RPC message line to stdout, serialized across threads."""
    with _stdout_lock:
        sys.stdout.write(json.dumps(message) + "\n")
        sys.stdout.flush()


def _refresh_minutes(params: dict[str, Any]) -> int | None:
    value = params.get("refresh_minutes")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


class Runtime:
    """The worker's main loop: stdin reader, host-RPC correlation, refresh timer."""

    def __init__(self, send: Any = _send, stdin: Any = None) -> None:
        self.send = send
        self.stdin = stdin if stdin is not None else sys.stdin
        self.inbox: queue.Queue[Any] = queue.Queue()
        self.stopped = False
        self._waiting: dict[int, queue.Queue[dict[str, Any]]] = {}
        self._refresh_due = False
        self._checks_due = False
        self._refresh_minutes = DEFAULT_REFRESH_MINUTES
        self._next_refresh = 0.0

    # --- inbound plumbing -------------------------------------------------

    def _reader(self) -> None:
        try:
            for line in self.stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    log.warning("ignoring unparseable line from the host: %r", line[:200])
                    continue
                if not isinstance(message, dict):
                    continue
                reply_to = message.get("id")
                # A reply to our own request has an id we are waiting on and no method.
                if "method" not in message and isinstance(reply_to, int) and reply_to in self._waiting:
                    self._waiting[reply_to].put(message)
                    continue
                self.inbox.put(message)
        except (OSError, ValueError) as exc:
            log.warning("stdin read ended: %s", exc)
        finally:
            self.inbox.put(_EOF)

    def call_host(self, method: str, params: dict[str, Any], timeout: float = HOST_RPC_TIMEOUT) -> Any:
        """Send one request and wait for its result; None on error or timeout."""
        msg_id = next(_outbound_ids)
        slot: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
        self._waiting[msg_id] = slot
        try:
            self.send({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params})
            message = slot.get(timeout=timeout)
        except queue.Empty:
            log.warning("the host did not answer %s within %.1fs", method, timeout)
            return None
        finally:
            self._waiting.pop(msg_id, None)
        error = message.get("error")
        if isinstance(error, dict):
            log.warning("host error for %s: %s", method, error.get("message"))
            return None
        return message.get("result")

    def _drain(self, timeout: float) -> list[Any]:
        try:
            first = self.inbox.get(timeout=timeout)
        except queue.Empty:
            return []
        batch = [first]
        while True:
            try:
                batch.append(self.inbox.get_nowait())
            except queue.Empty:
                return batch

    def handle_inbound(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if not isinstance(method, str):
            return  # a reply we are not waiting on any more
        msg_id = message.get("id")
        params = message.get("params")
        params = params if isinstance(params, dict) else {}
        if method == SUGGESTIONS_REFRESH:
            self._refresh_due = True
            hint = _refresh_minutes(params)
            if hint is not None:
                self._refresh_minutes = hint
            return
        if method == SUGGESTIONS_CHECKS_RUN:
            self._checks_due = True
            return
        if method == SETTINGS_CHANGED:
            # The lists, the window or the cap changed: both reports are stale.
            self._refresh_due = True
            self._checks_due = True
            return
        if isinstance(msg_id, int):
            self.send(error_response(msg_id, LookupError(method)))

    # --- settings ---------------------------------------------------------

    def _setting(self, key: str, default: Any) -> Any:
        result = self.call_host(CONFIG_GET, {"key": key})
        if isinstance(result, dict) and result.get("value") is not None:
            return result["value"]
        return default

    def _resolve_project(self) -> tuple[str | None, str]:
        """The registered Project path a reminder's session starts in, and why.

        Reminders have no repository, so the host's Start route has no repo to
        link; the item's `project` hint is what stands in for it. The setting is a
        project name or path, resolved here so the host gets an exact path.
        """
        wanted = self._setting(PROJECT_SETTING, "")
        wanted = wanted.strip() if isinstance(wanted, str) else ""
        if not wanted:
            return None, "No Start project is set, so Start cannot open a session."
        result = self.call_host(PROJECTS_LIST, {})
        projects = result.get("projects") if isinstance(result, dict) else None
        if not isinstance(projects, list):
            return None, "The host did not list its registered projects; check this again."
        matches = [
            entry
            for entry in projects
            if isinstance(entry, dict)
            and isinstance(entry.get("path"), str)
            and (
                entry["path"] == wanted
                or str(entry.get("name") or "").lower() == wanted.lower()
            )
        ]
        if len(matches) == 1:
            return matches[0]["path"], f"Sessions start in {matches[0].get('name') or matches[0]['path']}."
        if not matches:
            return None, f"No registered project is named {wanted!r}; set Start project to one that is."
        return None, f"{wanted!r} matches more than one project; set Start project to its path."

    def _settings(self) -> tuple[list[str], list[str], int, int]:
        lists = reminders.parse_lists(self._setting(LISTS_SETTING, DEFAULT_LISTS))
        undated = reminders.parse_lists(self._setting(UNDATED_SETTING, DEFAULT_UNDATED_LISTS))
        window = self._setting(WINDOW_SETTING, DEFAULT_WINDOW_DAYS)
        cap = self._setting(MAX_SETTING, DEFAULT_MAX_ITEMS)
        window = window if isinstance(window, int) and not isinstance(window, bool) and window >= 1 else DEFAULT_WINDOW_DAYS
        cap = cap if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 1 else DEFAULT_MAX_ITEMS
        return lists, undated, window, cap

    # --- publishing -------------------------------------------------------

    def _enabled_criteria(self) -> set[str] | None:
        result = self.call_host(SUGGESTIONS_SOURCES, {})
        if not isinstance(result, dict) or not isinstance(result.get("sources"), list):
            return None
        enabled: set[str] = set()
        for source in result["sources"]:
            if isinstance(source, dict) and source.get("enabled") and isinstance(source.get("criterion"), str):
                enabled.add(source["criterion"])
        return enabled

    def _send_suggestions(self, method: str, params: dict[str, Any]) -> None:
        self.send({"jsonrpc": "2.0", "id": next(_outbound_ids), "method": method, "params": params})

    def _error(self, message: str) -> None:
        """Report a failure; the host keeps the last items it accepted."""
        self._send_suggestions(SUGGESTIONS_ERROR, {"message": reminders.clamp(message, reminders.ERROR_BYTES)})

    def _set_items(self, items: list[dict[str, Any]]) -> None:
        result = self.call_host(SUGGESTIONS_SET, {"items": items})
        if not isinstance(result, dict) or result.get("ok") is not True:
            # The host validates the whole snapshot and keeps the previous one, so
            # say so rather than letting the page look merely stale.
            log.warning("the host did not accept the suggestions snapshot: %r", result)
            self._error("Agent of Empires rejected the reminder snapshot; see the worker log.")

    def refresh(self) -> None:
        """Publish a complete snapshot of the enabled criteria."""
        if self.stopped:
            return
        enabled = self._enabled_criteria()
        if enabled is None:
            self._error("The host did not report which suggestion sources are enabled.")
            return
        if not (enabled & set(reminders.CRITERIA)):
            # Nothing to discover: publishing an empty set clears a snapshot left
            # from when a source was on.
            self._set_items([])
            return
        lists, undated, window, cap = self._settings()
        if not lists and not undated:
            self._error("No reminder lists are configured: set Reminder lists in this plugin's settings.")
            return
        try:
            raw = reminders.load_reminders()
        except reminders.RemindctlError as exc:
            self._error(str(exc))
            return
        project, _detail = self._resolve_project()
        self._set_items(
            reminders.build_items(
                raw,
                lists=lists,
                window_days=window,
                max_items=cap,
                enabled=enabled,
                project=project,
                undated_lists=undated,
            ),
        )

    # --- setup checks -----------------------------------------------------

    def _checks(self) -> list[dict[str, Any]]:
        lists, undated, _window, _cap = self._settings()
        report: list[dict[str, Any]] = []
        if shutil.which(reminders.REMINDCTL) is None:
            report.append(
                reminders.check(
                    "remindctl",
                    "remindctl is installed",
                    "fail",
                    "remindctl is not on PATH, so Reminders cannot be read.",
                    "brew install steipete/tap/remindctl",
                ),
            )
            return report
        report.append(reminders.check("remindctl", "remindctl is installed", "ok", shutil.which(reminders.REMINDCTL) or ""))
        if not lists and not undated:
            report.append(
                reminders.check(
                    "lists",
                    "Reminder lists are configured",
                    "fail",
                    "No list names are set in this plugin's settings.",
                    "Set Reminder lists to the lists you want suggestions from, comma separated.",
                ),
            )
            return report
        try:
            raw = reminders.load_reminders()
        except reminders.RemindctlError as exc:
            report.append(
                reminders.check(
                    "access",
                    "Reminders are readable",
                    "fail",
                    str(exc),
                    "Grant remindctl access in System Settings › Privacy & Security › Reminders.",
                ),
            )
            return report
        project_path, project_detail = self._resolve_project()
        report.append(
            reminders.check(
                "project",
                "Start project is set",
                "ok" if project_path else "warn",
                project_detail,
                "" if project_path else "Set Start project to a registered Project; a reminder has no repo of its own.",
            ),
        )
        available = reminders.list_names(raw)
        wanted = list(dict.fromkeys([*lists, *undated]))
        missing = [name for name in wanted if name not in available]
        open_count = len(reminders.open_reminders(raw, wanted))
        report.append(
            reminders.check(
                "lists",
                "Reminder lists are configured",
                "warn" if missing else "ok",
                (
                    f"Not found in Reminders: {', '.join(missing)}. Lists seen: {', '.join(available) or 'none'}."
                    if missing
                    else f"{open_count} open reminder{'s' if open_count != 1 else ''} across {', '.join(wanted)}."
                ),
            ),
        )
        return report

    def publish_checks(self) -> None:
        if self.stopped:
            return
        try:
            report = self._checks()
        except Exception as exc:  # noqa: BLE001 - a broken check run must still tell the user
            log.warning("setup checks failed", exc_info=True)
            report = [
                reminders.check(
                    "checks_error",
                    "Setup checks could not run",
                    "fail",
                    str(exc) or type(exc).__name__,
                    "See the worker log.",
                ),
            ]
        result = self.call_host(SUGGESTIONS_CHECKS_SET, {"checks": report})
        if not isinstance(result, dict) or result.get("ok") is not True:
            log.warning("the host did not accept the setup checks: %r", result)

    # --- loop -------------------------------------------------------------

    def _arm(self) -> None:
        self._next_refresh = time.monotonic() + max(60, self._refresh_minutes * 60)

    def run(self) -> None:
        threading.Thread(target=self._reader, name="stdin-reader", daemon=True).start()
        self._checks_due = True
        self._refresh_due = True
        self._arm()
        while not self.stopped:
            for message in self._drain(LOOP_SLICE_SECS):
                if message is _EOF:
                    self.stopped = True
                    break
                if isinstance(message, dict):
                    self.handle_inbound(message)
            if self.stopped:
                break
            if self._checks_due:
                self._checks_due = False
                self.publish_checks()
            if self._refresh_due:
                self._refresh_due = False
                self.refresh()
                self._arm()
            elif time.monotonic() >= self._next_refresh:
                self.refresh()
                self._arm()


def main() -> int:
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    runtime = Runtime()
    try:
        runtime.run()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
