# PhD Tracker — notes for Claude Code

Windows tray app (Python 3.9+, Tk + pystray + keyboard) with a localhost HTML dashboard.
User data is CSV/JSON in a data folder, usually on an external SSD shared between two PCs.

## Layout
- `phd_tracker.py` — launcher. Keep it at the repo root: `install_startup.bat` and the Startup shortcut (`PhDTracker.lnk`) point at it.
- Data file names (`focus_log.csv`, `papers_log.csv`, `goals.json`) predate the rename; keep them for compatibility with existing data folders.
- `phdtracker/config.py` — per-PC `config.json` next to the launcher: `data_dir` (main folder), `temp_dir` (only while on a temporary folder).
- `phdtracker/stats.py` — pure functions (aggregation, goal lookup, formatting). No I/O.
- `phdtracker/storage.py` — all file reads/writes, CSV import/merge, goals.json.
- `phdtracker/dashboard.py` — builds the HTML; `assets/dashboard.css` and `assets/dashboard.js` are inlined into it.
- `phdtracker/server.py` — localhost JSON API used by the dashboard; also runnable standalone for dashboard work.
- `phdtracker/app.py` — tray, hotkey, Tk popups, folder switching. The **only** module that may import tkinter/pystray/keyboard/PIL.

## Conventions and invariants
- Dates are `YYYY-MM-DD` strings everywhere; string comparison is date comparison. Validate with `storage.valid_date`.
- Weeks are Monday–Sunday (`stats.week_start`).
- Records carry `idx` = raw CSV row number (header = 0, blank lines count). `update_*`/`delete_*` and the dashboard's `data-i` use that index. Don't renumber.
- Every write goes through `storage` and holds `storage.DATA_LOCK` (RLock): the Tk thread and the server's request threads both write.
- Tk is single-threaded: other threads put commands on `App.q`; use `App.run_on_ui(fn)` when a result is needed (see the `/api/folder` route).
- Merge dedupe is a multiset over normalised rows (`storage.merge_rows`), so re-imports are no-ops and genuine same-day repeats survive.
- Goals are a history (`from` = Monday of the week a change took effect); look up with `stats.goals_for`.
- The dashboard must work fully offline: no external scripts, fonts or images.
- The saved `dashboard.html` is view-only; JS actions POST to `/api/...` and show `message` from the JSON reply.

- Under pythonw there is no stderr: uncaught errors go to `phdtracker.log` (see `app._setup_logging`). Don't let exceptions escape request handlers silently.
- One instance per PC (named mutex in `app._already_running`); the server refuses to share a port on Windows.

## Testing
- `pytest` — covers stats, storage/merge, dashboard build and the HTTP API; runs on any OS.
- `python -m phdtracker.server <data_dir>` serves the dashboard without the tray app, for UI work.
- `app.py` needs Windows to run for real; keep logic that can be tested out of it (in storage/stats).
