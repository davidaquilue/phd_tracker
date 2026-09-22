# PhD Tracker

Deep-work timer, paper log and weekly goals for Windows. Lives in the system tray; data is plain CSV in a folder on your SSD, so both PCs share the same logs, goals and dashboard.

## Setup (repeat on each PC)
1. Clone the repo anywhere (or keep it on the SSD).
2. `pip install -r requirements.txt`
3. Run once: `pythonw phd_tracker.py` → it asks for the data folder. **Pick a folder on your SSD** (e.g. `E:\PhDTrackerData`). The choice is saved per-PC in `config.json` (not committed), so different drive letters on each PC are fine. An existing `config.json` from the single-file version keeps working; move it next to `phd_tracker.py`.
4. Double-click `install_startup.bat` → the app launches at every login with a small reminder showing today's hours and this week's progress toward your goals.

### Upgrading from Focus Tracker
Quit the old app (tray → Quit), copy your old `config.json` next to `phd_tracker.py`, then run `install_startup.bat` from the new folder. It removes the old `FocusTracker.lnk` startup shortcut and creates `PhDTracker.lnk`. Your data files keep their names (`focus_log.csv`, `papers_log.csv`, `goals.json`), so nothing in the data folder needs to change.

To stop the app launching at login, run `uninstall_startup.bat`.

## Daily use
- **Ctrl+Space** starts a session; **Ctrl+Space again** stops it and asks for a tag.
- **Tray → Log a paper…** records a paper read today (title optional). The login reminder has the same button.
- **Tray → Open dashboard** opens the dashboard in your browser (offline, served on localhost).

## Dashboard
- **Weekly goals** (always visible): hours and papers this week against your goals, a "Goal met" / "X to go" indicator, and a square per previous week (green = met). **Edit goals** changes them.
- **Deep work tab**: hours today / this week / this month / all time, hours per week with the goal line, hours per day, tag breakdown, editable recent sessions.
- **Papers tab**: papers this week / month / year / all time, a form to log a paper on any date, papers per week with the goal line, editable list.
- **Bottom bar**: the current data folder, **Change folder…** and **Import CSV…**.

Weeks run Monday to Sunday. Editing only works from the tray app's dashboard; `dashboard.html` in the data folder is a read-only snapshot.

## Working without the SSD
- **Forgot the SSD?** At startup the app says the data folder is missing. Plug it in and click Retry, or click Cancel and pick a temporary folder (e.g. your Desktop). Sessions and papers go there.
- **SSD back?** The app checks every 30 seconds (and at the next startup). When it finds the SSD it offers to switch back and merge the temporary folder's entries into it.
- **Drive unplugged mid-save?** You get Retry, or pick a temporary folder, so nothing is lost silently.

You can also do it by hand:
- **Change data folder…** (tray or dashboard) switches folders at runtime. If the folder you switch to already has logs, the app offers to merge in what's in the previous folder.
- **Import entries from CSV…** (tray or dashboard) merges any CSV file, whatever its name. The file type is detected from its header: `date,…,minutes,…` is a session log, `date,title` is a paper log. Column order doesn't matter. Entries already in the log are skipped, so importing the same file twice is safe. Unreadable rows are skipped and reported.

## Data files (in the data folder)
- `focus_log.csv` — `date,start,end,minutes,tag`. Dates are `YYYY-MM-DD`. To bring in an old AutoHotkey log, reshape it to these columns and use Import CSV.
- `papers_log.csv` — `date,title`.
- `goals.json` — goal history; each change applies from the week it was made, so raising a goal doesn't turn past weeks into misses. Defaults: 20 h and 3 papers per week.

## Development
```
pip install pytest
pytest                                        # tests run on any OS (no GUI needed)
python -m phdtracker.server path\to\data    # dashboard only, no tray/hotkey
```
See `CLAUDE.md` for the architecture.

## Troubleshooting
- **Dashboard shows an error page, or nothing happens:** errors are written to `phdtracker.log` next to `phd_tracker.py`, and dashboard errors also appear in the browser.
- **To see errors live**, quit from the tray and start it from a terminal with `python phd_tracker.py` (not `pythonw`).
- **"Already running":** only one copy can run at a time. Look for the tray icon (click ^ in the taskbar), or end `pythonw.exe` in Task Manager.

## Notes
- The `keyboard` library may need the same privilege level as the apps you type in; if the hotkey doesn't fire in some windows, run it as administrator.
- Quit via tray → Quit. A running session is saved automatically.
- If Ctrl+Space clashes with something (e.g. IME switching), change `HOTKEY` in `phdtracker/app.py`.
