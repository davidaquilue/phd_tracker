"""Windows tray app: global hotkey, tray menu and Tk popups.

This is the only module that imports GUI libraries. All Tk work happens on the main
thread: the hotkey, tray menu and HTTP server only put commands on self.q, which
_poll() drains every 200 ms.

Data folder model (see config.py):
    data_dir  the main folder (normally on the SSD)
    temp_dir  a stand-in used while data_dir is unavailable. When data_dir comes back
              (at startup or while running), the app offers to switch back and merge.
"""
import datetime as dt
import logging
import os
import queue
import sys
import threading
import webbrowser
from contextlib import contextmanager

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import keyboard                      # global hotkey
    import pystray                       # tray icon
    from PIL import Image, ImageDraw     # tray icon drawing
except ImportError:
    tk.Tk().withdraw()
    messagebox.showerror("PhD Tracker",
        "Missing packages. Run:\n\npip install -r requirements.txt")
    sys.exit(1)

from . import config, dashboard, server, storage
from .stats import fmt_h, plural, week_status

HOTKEY = "ctrl+space"
MIN_SESSION_MINUTES = 1      # shorter sessions (e.g. an accidental double-press) aren't logged
HOME_CHECK_SECONDS = 30      # how often to look for the main folder while on a temp folder

# Popup palette (matches assets/dashboard.css)
C = {"bg": "#142640", "edge": "#24405f", "txt": "#c9d7ea", "dim": "#7e93ad",
     "amber": "#f2b441", "green": "#6fcf97", "ink": "#0e1b2e", "hov": "#1b3050"}


def _same_dir(a, b):
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class App:
    def __init__(self):
        self.q = queue.Queue()
        self.start_time = None
        self._home_declined = False
        self._last_home_check = dt.datetime.now()
        self.root = tk.Tk()
        self.root.withdraw()
        self.cfg = config.load()

        folder, temporary = self._startup_folder()
        pending_temp = None if temporary else self.cfg.get("temp_dir")   # read before _switch_to clears it
        self.state = server.DashState(folder, pick_folder=lambda: self.run_on_ui(self.change_folder))
        self._switch_to(folder, temporary)

        keyboard.add_hotkey(HOTKEY, lambda: self.q.put("toggle"))
        self.icon = pystray.Icon("PhDTracker", self._img(False), self._idle_title(),
            menu=pystray.Menu(
                pystray.MenuItem("Start / stop  (Ctrl+Space)", lambda: self.q.put("toggle"), default=True),
                pystray.MenuItem("Log a paper…", lambda: self.q.put("paper")),
                pystray.MenuItem("Open dashboard", lambda: self.q.put("dash")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Import entries from CSV…", lambda: self.q.put("import")),
                pystray.MenuItem("Change data folder…", lambda: self.q.put("chdir")),
                pystray.MenuItem("Open data folder", lambda: self.q.put("folder")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda: self.q.put("quit"))))
        self.icon.run_detached()
        self.srv, self.port = server.start(self.state)
        if pending_temp:
            self.root.after(600, lambda: self._merge_leftover_temp(pending_temp))
        self.root.after(300, self._greet)
        self.root.after(200, self._poll)
        self.root.mainloop()

    @property
    def data_dir(self):
        return self.state.data_dir

    # ------------------------------------------------------------ data folder
    def _startup_folder(self):
        """Pick the folder to use at launch. Returns (folder, is_temporary)."""
        home = self.cfg.get("data_dir", "")
        if home and os.path.isdir(home):
            return home, False
        while home and not os.path.isdir(home):
            retry = self._ask("retrycancel",
                f"Your data folder isn't available:\n{home}\n\n"
                "Is the SSD connected? Plug it in and click Retry.\n\n"
                "Or click Cancel to log to a temporary folder for now. When the SSD is back, "
                "PhD Tracker will offer to merge those entries into it.")
            if not retry:
                break
        if home and os.path.isdir(home):
            return home, False
        if home:
            temp = self._ask_dir("Choose a temporary folder for today's logs",
                                 initial=self.cfg.get("temp_dir"))
            if not temp:
                sys.exit(0)
            return temp, True
        self._ask("info", "Choose the folder on your SSD where your logs will live.\n"
                          "(Pick the same folder from both PCs.)")
        d = self._ask_dir("Select data folder (on your SSD)")
        if not d:
            sys.exit(0)
        return d, False

    def _switch_to(self, folder, temporary=False):
        """Point the app (and the dashboard server) at `folder` and remember it."""
        self.state.data_dir = folder
        self.state.temporary = temporary
        if temporary:
            self.cfg["temp_dir"] = folder
        else:
            self.cfg["data_dir"] = folder
            self.cfg.pop("temp_dir", None)
        self.state.home_dir = self.cfg.get("data_dir")
        config.save(self.cfg)
        self._home_declined = False
        if hasattr(self, "icon") and not self.start_time:
            self.icon.title = self._idle_title()

    def _offer_merge(self, src, dst, lead):
        """If src has entries dst lacks, ask to merge them. Returns a summary or ''."""
        if not os.path.isdir(src) or _same_dir(src, dst):
            return ""
        pending = [r for r in storage.import_folder(dst, src, dry_run=True) if r.added]
        if not pending:
            return ""
        items = "\n".join(f"   • {plural(r.added, storage.KINDS[r.kind]['noun'])}" for r in pending)
        if not self._ask("yesno", f"{lead}\n\nThis folder has entries that aren't in your data folder yet:\n"
                                  f"{src}\n\n{items}\n\nMerge them into\n{dst} ?\n\n"
                                  "Entries already there are skipped; the other folder is left untouched."):
            return ""
        done = storage.import_folder(dst, src)
        return "Merged " + " and ".join(plural(r.added, storage.KINDS[r.kind]["noun"])
                                        for r in done if r.added) + "."

    def change_folder(self):
        """Tray / dashboard 'Change data folder…'. Runs on the Tk thread."""
        old = self.data_dir
        new = self._ask_dir("Select the data folder", initial=old)
        if not new or _same_dir(new, old):
            return {"changed": False, "message": ""}
        existing = storage.has_logs(new)
        self._switch_to(new)
        msg = f"Now logging to {new}."
        if existing:                     # switching *into* an established log: offer to bring entries along
            merged = self._offer_merge(old, new, "Data folder changed.")
            msg += f" {merged}" if merged else ""
        self.icon.notify(msg, "PhD Tracker")
        return {"changed": True, "message": msg}

    def _merge_leftover_temp(self, temp):
        """At startup, the main folder is back but last time we used a temporary one."""
        self.cfg.pop("temp_dir", None)
        config.save(self.cfg)
        merged = self._offer_merge(temp, self.data_dir, "Your data folder is available again.")
        if merged:
            self.icon.notify(merged, "PhD Tracker")

    def _check_home(self):
        """While on a temporary folder, notice when the main folder reappears."""
        home = self.cfg.get("data_dir")
        if not (home and os.path.isdir(home)):
            return
        temp = self.data_dir
        if not self._ask("yesno", f"Your data folder is available again:\n{home}\n\nSwitch back to it now?"):
            self._home_declined = True           # don't ask again this run
            return
        self._switch_to(home)
        merged = self._offer_merge(temp, home, "Switched back to your data folder.")
        self.icon.notify(f"Logging to {home} again. {merged}".strip(), "PhD Tracker")

    def _save(self, what, fn):
        """Run fn(data_dir). If the folder is unreachable (drive unplugged), let the user
        retry or pick a temporary folder, so an entry is never silently lost."""
        while True:
            try:
                fn(self.data_dir)
                return True
            except OSError:
                if self._ask("retrycancel", f"Couldn't save {what} to\n{self.data_dir}\n\n"
                                            "Is the drive connected? Reconnect it and click Retry, "
                                            "or Cancel to choose a temporary folder."):
                    continue
                temp = self._ask_dir("Choose a temporary folder")
                if not temp:
                    self.icon.notify(f"{what[0].upper() + what[1:]} was not saved.", "PhD Tracker")
                    return False
                self._switch_to(temp, temporary=not _same_dir(temp, self.cfg.get("data_dir")))

    def import_csv(self):
        with self._dialog_host() as h:
            paths = filedialog.askopenfilenames(
                parent=h, title="Import entries from CSV files",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not paths:
            return
        try:
            results = [storage.import_file(self.data_dir, p) for p in paths]
        except OSError as e:
            self._ask("info", f"Couldn't write to {self.data_dir}:\n{e}")
            return
        self._ask("info", "Import finished.\n\n" + "\n".join(r.describe() for r in results))

    # ------------------------------------------------------------ threading glue
    def run_on_ui(self, fn, timeout=300):
        """Call fn on the Tk thread from another thread; returns its result or None on timeout."""
        box, ev = {}, threading.Event()
        self.q.put(("call", fn, box, ev))
        return box.get("result") if ev.wait(timeout) else None

    def _poll(self):
        try:
            now = dt.datetime.now()
            if hasattr(self, "_last_tick") and (now - self._last_tick).total_seconds() > 120:
                self._greet()  # large gap between ticks = machine slept → show reminder
            self._last_tick = now
            if (self.state.temporary and not self._home_declined
                    and (now - self._last_home_check).total_seconds() > HOME_CHECK_SECONDS):
                self._last_home_check = now
                self._check_home()
            while True:
                try:
                    cmd = self.q.get_nowait()
                except queue.Empty:
                    break
                self._run(cmd)
            if self.start_time:  # live tooltip
                m = int((dt.datetime.now() - self.start_time).total_seconds() // 60)
                self.icon.title = f"Focusing — {m} min (Ctrl+Space to stop)"
        finally:
            self.root.after(200, self._poll)   # keep polling even if a command failed

    def _run(self, cmd):
        if isinstance(cmd, tuple):                      # ("call", fn, box, event) from run_on_ui
            _, fn, box, ev = cmd
            try:
                box["result"] = fn()
            except Exception as e:                      # report to the caller, keep the app alive
                box["result"] = {"changed": False, "message": f"Error: {e}"}
            finally:
                ev.set()
        elif cmd == "toggle": self.toggle()
        elif cmd == "paper": self._ask_paper()
        elif cmd == "import": self.import_csv()
        elif cmd == "chdir": self.change_folder()
        elif cmd == "dash":
            if self.port:
                webbrowser.open(f"http://127.0.0.1:{self.port}/")
            else:
                dashboard.build(self.data_dir, self.state.temporary, self.state.home_dir)
                webbrowser.open("file://" + os.path.join(self.data_dir, dashboard.SNAPSHOT))
        elif cmd == "folder":
            if os.path.isdir(self.data_dir):
                os.startfile(self.data_dir)
        elif cmd == "quit": self.quit()

    # ------------------------------------------------------------ sessions & papers
    def _status(self):
        d = self.data_dir
        return week_status(storage.read_sessions(d), storage.read_papers(d), storage.load_goals(d))

    def _idle_title(self):
        return "PhD Tracker — idle" + (" (temporary folder)" if self.state.temporary else "")

    def toggle(self):
        if self.start_time is None:
            self.start_time = dt.datetime.now()
            self.icon.icon = self._img(True)
            self.icon.notify("Session started — Ctrl+Space to stop.", "PhD Tracker")
            return
        end = dt.datetime.now()
        mins = round((end - self.start_time).total_seconds() / 60, 1)
        start = self.start_time
        self.start_time = None
        self.icon.icon = self._img(False)
        self.icon.title = self._idle_title()
        if mins < MIN_SESSION_MINUTES:
            self.icon.notify("Session under a minute, so it wasn't logged.", "PhD Tracker")
            return
        tag = self._ask_tag(mins)
        if not self._save("this session", lambda d: storage.append_session(
                d, start.date().isoformat(), start.strftime("%H:%M"), end.strftime("%H:%M"), mins, tag)):
            return
        st = self._status()
        week = fmt_h(st["week_min"]) + (f" of {st['goal_h']:g}h" if st["goal_h"] else "")
        self.icon.notify(f"Logged {fmt_h(mins)} → {tag}\n{week} this week", "PhD Tracker")

    # ------------------------------------------------------------ popups
    @contextmanager
    def _dialog_host(self):
        """Invisible topmost parent so native dialogs don't open behind other windows."""
        h = tk.Toplevel(self.root)
        h.overrideredirect(True)
        h.attributes("-alpha", 0.0)
        h.attributes("-topmost", True)
        h.geometry(f"1x1+{self.root.winfo_screenwidth() // 2}+{self.root.winfo_screenheight() // 3}")
        h.lift(); h.focus_force()
        try:
            yield h
        finally:
            h.destroy()

    def _ask(self, kind, text):
        fn = {"yesno": messagebox.askyesno, "retrycancel": messagebox.askretrycancel,
              "info": messagebox.showinfo}[kind]
        with self._dialog_host() as h:
            return fn("PhD Tracker", text, parent=h)

    def _ask_dir(self, title, initial=None):
        with self._dialog_host() as h:
            d = filedialog.askdirectory(parent=h, title=title, mustexist=True,
                                        initialdir=initial if initial and os.path.isdir(initial) else None)
        return os.path.normpath(d) if d else ""

    @staticmethod
    def _img(running):
        im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse((4, 4, 60, 60), fill=(242, 180, 65, 255) if running else (36, 64, 95, 255))
        if running:
            d.rectangle((22, 20, 30, 44), fill=(14, 27, 46, 255))
            d.rectangle((34, 20, 42, 44), fill=(14, 27, 46, 255))
        else:
            d.polygon([(24, 18), (24, 46), (46, 32)], fill=(201, 215, 234, 255))
        return im

    def _card(self, eyebrow, headline):
        """Borderless dark card: amber top bar, eyebrow label, headline. Draggable."""
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)               # no OS title bar → clean card
        win.attributes("-topmost", True)
        win.configure(bg=C["edge"])              # 1px outer border colour
        body = tk.Frame(win, bg=C["bg"])
        body.pack(padx=1, pady=1, fill="both", expand=True)
        tk.Frame(body, bg=C["amber"], height=3).pack(fill="x")
        tk.Label(body, text=eyebrow.upper(), bg=C["bg"], fg=C["amber"],
                 font=("Consolas", 8, "bold")).pack(anchor="w", padx=22, pady=(14, 0))
        tk.Label(body, text=headline, bg=C["bg"], fg="#ffffff",
                 font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=22, pady=(2, 0))
        body.bind("<Button-1>", lambda e: setattr(win, "_off",
                  (e.x_root - win.winfo_x(), e.y_root - win.winfo_y())))
        body.bind("<B1-Motion>", lambda e: win.geometry(
                  f"+{e.x_root - win._off[0]}+{e.y_root - win._off[1]}"))
        return win, body

    def _btn(self, parent, text, cmd, primary=False):
        bg = C["amber"] if primary else C["bg"]
        b = tk.Label(parent, text=text, bg=bg, fg=C["ink"] if primary else C["txt"],
                     padx=16, pady=6, cursor="hand2",
                     font=("Segoe UI", 10, "bold" if primary else "normal"),
                     highlightthickness=0 if primary else 1,
                     highlightbackground=C["edge"])
        hov = "#f7c766" if primary else C["hov"]
        b.bind("<Enter>", lambda e: b.configure(bg=hov))
        b.bind("<Leave>", lambda e: b.configure(bg=bg))
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def _center(self, win):
        win.update_idletasks()
        win.geometry(f"+{(win.winfo_screenwidth() - win.winfo_width()) // 2}"
                     f"+{(win.winfo_screenheight() - win.winfo_height()) // 2 - 60}")

    def _goal_bar(self, parent, label, value, done, goal):
        """Label + value line with a thin progress bar underneath (green once met)."""
        met = goal > 0 and done >= goal
        f = tk.Frame(parent, bg=C["bg"]); f.pack(fill="x", padx=22, pady=(10, 0))
        top = tk.Frame(f, bg=C["bg"]); top.pack(fill="x")
        tk.Label(top, text=label, bg=C["bg"], fg=C["dim"],
                 font=("Segoe UI", 9)).pack(side="left")
        tk.Label(top, text=("\u2713 " if met else "") + value, bg=C["bg"],
                 fg=C["green"] if met else C["txt"],
                 font=("Consolas", 10, "bold")).pack(side="right")
        track = tk.Frame(f, bg=C["hov"], height=6); track.pack(fill="x", pady=(4, 0))
        frac = min(1, done / goal) if goal > 0 else 0
        if frac > 0:
            tk.Frame(track, bg=C["green"] if met else C["amber"]).place(
                relx=0, rely=0, relheight=1, relwidth=frac)

    def _ask_tag(self, mins):
        tags = storage.known_tags(storage.read_sessions(self.data_dir))
        win, body = self._card("Session saved", f"{fmt_h(mins)} of deep work")
        tk.Label(body, text="Tag it — type a new tag or pick an existing one",
                 bg=C["bg"], fg=C["dim"], font=("Segoe UI", 9)
                 ).pack(anchor="w", padx=22, pady=(10, 4))
        st = ttk.Style(win); st.theme_use("clam")
        st.configure("D.TCombobox", fieldbackground=C["ink"], background=C["bg"],
                     foreground=C["txt"], arrowcolor=C["txt"], bordercolor=C["edge"],
                     lightcolor=C["edge"], darkcolor=C["edge"], insertcolor=C["txt"])
        win.option_add("*TCombobox*Listbox*Background", C["ink"])
        win.option_add("*TCombobox*Listbox*Foreground", C["txt"])
        win.option_add("*TCombobox*Listbox*selectBackground", C["amber"])
        win.option_add("*TCombobox*Listbox*selectForeground", C["ink"])
        var = tk.StringVar()
        box = ttk.Combobox(body, textvariable=var, values=tags, width=34,
                           style="D.TCombobox", font=("Segoe UI", 10))
        box.pack(padx=22, fill="x", ipady=3)
        result = {"tag": "untagged"}

        def save(_=None):
            result["tag"] = var.get().strip() or "untagged"
            win.destroy()
        f = tk.Frame(body, bg=C["bg"]); f.pack(anchor="e", padx=22, pady=(14, 18))
        self._btn(f, "Save", save, primary=True).pack(side="left", padx=(0, 8))
        self._btn(f, "No tag", win.destroy).pack(side="left")
        box.bind("<Return>", save)
        win.bind("<Escape>", lambda e: win.destroy())
        self._center(win)
        win.grab_set(); box.focus_force()
        self.root.wait_window(win)
        return result["tag"]

    def _ask_paper(self):
        if getattr(self, "_paper_win", None) and self._paper_win.winfo_exists():
            self._paper_win.lift(); return
        st = self._status()
        goal = f" of {st['goal_p']}" if st["goal_p"] else ""
        win, body = self._card("Log a paper", "What did you read?")
        self._paper_win = win
        tk.Label(body, text=f"{st['papers_week']}{goal} this week so far · title is optional",
                 bg=C["bg"], fg=C["dim"], font=("Segoe UI", 9)
                 ).pack(anchor="w", padx=22, pady=(10, 4))
        var = tk.StringVar()
        ent = tk.Entry(body, textvariable=var, width=40, bg=C["ink"], fg=C["txt"],
                       insertbackground=C["txt"], relief="flat", font=("Segoe UI", 10),
                       highlightthickness=1, highlightbackground=C["edge"],
                       highlightcolor=C["amber"])
        ent.pack(padx=22, fill="x", ipady=5)

        def save(_=None):
            title = var.get().strip()
            win.destroy()
            if not self._save("this paper", lambda d: storage.append_paper(
                    d, dt.date.today().isoformat(), title)):
                return
            s = self._status()
            msg = f"{s['papers_week']}" + (f" of {s['goal_p']}" if s["goal_p"] else "") + \
                  " papers this week"
            if s["goal_p"] and s["papers_week"] >= s["goal_p"]:
                msg += " — goal met ✓"
            self.icon.notify(f"Logged: {title or 'paper'}\n{msg}", "PhD Tracker")
        f = tk.Frame(body, bg=C["bg"]); f.pack(anchor="e", padx=22, pady=(14, 18))
        self._btn(f, "Log paper", save, primary=True).pack(side="left", padx=(0, 8))
        self._btn(f, "Cancel", win.destroy).pack(side="left")
        ent.bind("<Return>", save)
        win.bind("<Escape>", lambda e: win.destroy())
        self._center(win)
        win.grab_set(); ent.focus_force()

    def _greet(self):
        if getattr(self, "_greet_win", None) and self._greet_win.winfo_exists():
            return  # a reminder popup is already open
        st = self._status()
        win, body = self._card("PhD Tracker", "Ctrl+Space starts a session")
        self._greet_win = win
        if self.state.temporary:
            tk.Label(body, text=f"Logging to a temporary folder:\n{self.data_dir}",
                     bg=C["bg"], fg=C["amber"], font=("Segoe UI", 9), justify="left"
                     ).pack(anchor="w", padx=22, pady=(6, 0))
        row = tk.Frame(body, bg=C["bg"]); row.pack(anchor="w", padx=22, pady=(8, 0))
        tk.Label(row, text=fmt_h(st["today_min"]), bg=C["bg"], fg=C["amber"],
                 font=("Consolas", 26, "bold")).pack(side="left")
        tk.Label(row, text="  of deep work today", bg=C["bg"], fg=C["dim"],
                 font=("Segoe UI", 10)).pack(side="left", pady=(10, 0))
        gh, gp = st["goal_h"], st["goal_p"]
        self._goal_bar(body, "Deep work this week",
                       fmt_h(st["week_min"]) + (f" / {gh:g}h" if gh else ""),
                       st["week_min"], gh * 60)
        self._goal_bar(body, "Papers this week",
                       f"{st['papers_week']}" + (f" / {gp}" if gp else ""),
                       st["papers_week"], gp)
        f = tk.Frame(body, bg=C["bg"]); f.pack(anchor="e", padx=22, pady=(16, 18))
        self._btn(f, "Open dashboard",
                  lambda: (self.q.put("dash"), win.destroy()), primary=True
                  ).pack(side="left", padx=(0, 8))
        self._btn(f, "Log a paper",
                  lambda: (win.destroy(), self.q.put("paper"))).pack(side="left", padx=(0, 8))
        self._btn(f, "Dismiss", win.destroy).pack(side="left")
        win.update_idletasks()   # toast position: bottom-right, above the taskbar
        win.geometry(f"+{win.winfo_screenwidth() - win.winfo_width() - 24}"
                     f"+{win.winfo_screenheight() - win.winfo_height() - 90}")
        win.after(20000, lambda: win.winfo_exists() and win.destroy())

    def quit(self):
        if self.start_time:
            self.toggle()  # save any running session before exit
        self.icon.stop()
        self.root.destroy()


log = logging.getLogger("phdtracker")


def _setup_logging():
    """pythonw has no console: send every uncaught error to phdtracker.log instead."""
    h = logging.FileHandler(config.LOG_PATH, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)
    sys.excepthook = lambda *e: log.error("Uncaught error", exc_info=e)
    threading.excepthook = lambda a: log.error("Error in thread %s", a.thread.name,
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    tk.Tk.report_callback_exception = lambda self, *e: log.error("Error in UI callback", exc_info=e)


def _already_running():
    """Windows named mutex: True if another PhD Tracker is already running."""
    if os.name != "nt":
        return False
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    main._mutex = k32.CreateMutexW(None, False, "PhDTracker.SingleInstance")   # held until exit
    return ctypes.get_last_error() == 183                                    # ERROR_ALREADY_EXISTS


def main():
    _setup_logging()
    if _already_running():
        tk.Tk().withdraw()
        messagebox.showinfo("PhD Tracker", "PhD Tracker is already running. Look for its icon "
                                           "in the system tray (you may need to click ^).")
        return
    log.info("Starting")
    App()
