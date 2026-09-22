"""Builds the dashboard HTML from the data folder's contents.

Styling and behaviour live in assets/dashboard.css and assets/dashboard.js and are
inlined into the page, so the saved dashboard.html snapshot is fully self-contained.
"""
import datetime as dt
import math
import os
from html import escape as esc

from . import storage
from .stats import (day_totals, fmt_h, goals_for, paper_counts, period_sums, plural,
                    week_start, weekly_series)

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
SNAPSHOT = "dashboard.html"


def _asset(name):
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- charts
def weekly_chart(weeks, vals, goals, fmt_axis, fmt_tip, step, aria):
    """Bar per week with a dashed goal mark; bars turn green when the goal was met."""
    W, H, padL, pad = 680, 190, 40, 28
    n = len(vals)
    vmax = math.ceil(max([step] + vals + goals) * 1.1 / step) * step
    bw = (W - padL - pad) / n
    ph = H - pad * 2
    parts = []
    for frac in (0.5, 1.0):
        y = H - pad - frac * ph
        parts.append(f'<line x1="{padL}" x2="{W-pad}" y1="{y:.1f}" y2="{y:.1f}" class="gl"/>'
                     f'<text x="{padL-6}" y="{y+4:.1f}" class="ax" text-anchor="end">'
                     f'{fmt_axis(vmax*frac)}</text>')
    for i, (w, v, g) in enumerate(zip(weeks, vals, goals)):
        x, bh = padL + i * bw, v / vmax * ph
        fill = "var(--green)" if g > 0 and v >= g else "var(--amber)" if v else "#24405f"
        tip = f"Week of {w:%d %b}: {fmt_tip(v)}" + (f" (goal {fmt_tip(g)})" if g > 0 else "")
        parts.append(f'<rect x="{x+3:.1f}" y="{H-pad-bh:.1f}" width="{bw-6:.1f}" '
                     f'height="{max(bh,1):.1f}" rx="2" fill="{fill}"><title>{tip}</title></rect>')
        if g > 0:
            gy = H - pad - g / vmax * ph
            parts.append(f'<line x1="{x+1:.1f}" x2="{x+bw-1:.1f}" y1="{gy:.1f}" y2="{gy:.1f}" '
                         f'class="goalmark"/>')
        if i % 2 == (n - 1) % 2:                       # label every other week, incl. this one
            lbl = "This wk" if i == n - 1 else f"{w:%d %b}"
            parts.append(f'<text x="{x+bw/2:.1f}" y="{H-8}" class="ax" text-anchor="middle">{lbl}</text>')
    legend = ('<div class="legend"><span><i style="background:var(--green)"></i>Goal met</span>'
              '<span><i style="background:var(--amber)"></i>Below goal</span>'
              '<span><i class="dash"></i>Weekly goal</span></div>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{aria}">'
            + "".join(parts) + "</svg>" + legend)


def daily_chart(totals, today):
    """Hours per day for the last 30 days."""
    days = [today - dt.timedelta(days=i) for i in range(29, -1, -1)]
    vals = [totals.get(d.isoformat(), 0) for d in days]
    W, H, pad, padL = 680, 190, 28, 40
    vmax = math.ceil(max([60] + vals) * 1.05 / 120) * 120      # even hours → whole-hour gridlines
    bw = (W - padL - pad) / 30
    parts = []
    for frac in (0.5, 1.0):
        y = H - pad - frac * (H - pad * 2)
        parts.append(f'<line x1="{padL}" x2="{W-pad}" y1="{y:.1f}" y2="{y:.1f}" class="gl"/>'
                     f'<text x="{padL-6}" y="{y+4:.1f}" class="ax" text-anchor="end">{vmax*frac/60:g}h</text>')
    for i, (d, v) in enumerate(zip(days, vals)):
        bh = (v / vmax) * (H - pad * 2)
        x = padL + i * bw
        parts.append(f'<rect x="{x+2:.1f}" y="{H-pad-bh:.1f}" width="{bw-4:.1f}" '
                     f'height="{max(bh,1):.1f}" rx="2" fill="{"var(--amber)" if v else "#24405f"}">'
                     f'<title>{d:%d %b}: {fmt_h(v)}</title></rect>')
        if d.weekday() == 0:
            parts.append(f'<text x="{x+2:.1f}" y="{H-8}" class="ax">{d:%d %b}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Deep-work hours per day, last 30 days">'
            + "".join(parts) + "</svg>")


def goal_block(name, done, goal, fmt_val, fmt_left, history, today):
    """Current-week progress bar + met/to-go chip + dots for the previous weeks."""
    if goal <= 0:
        frac, met = 0, False
        chip = '<span class="chip">No goal set</span>'
        num = f"<b>{fmt_val(done)}</b>"
    else:
        frac, met = min(1, done / goal), done >= goal
        num = f"<b>{fmt_val(done)}</b> / {fmt_val(goal)}"
        if met:
            chip = '<span class="chip met">\u2713 Goal met</span>'
        else:
            days = 7 - today.weekday()
            chip = (f'<span class="chip">{fmt_left(goal - done)} to go · '
                    f'{plural(days, "day")} left</span>')
    dots, hits, counted = [], 0, 0
    for w, v, g in history:
        if g > 0:
            counted += 1
            ok = v >= g
            hits += ok
            cls, tip = ("met" if ok else "miss"), f"{fmt_val(v)} / {fmt_val(g)}"
        else:
            cls, tip = "", f"{fmt_val(v)}, no goal"
        dots.append(f'<span class="dot {cls}" title="Week of {w:%d %b}: {tip}"></span>')
    txt = f"Met {hits} of the last {plural(counted, 'week')}" if counted else "No past weeks yet"
    return (f'<div class="goal"><div class="gtop"><span class="gname">{name}</span>'
            f'<span class="gnum">{num}</span>{chip}</div>'
            f'<div class="gbar{" met" if met else ""}"><i style="width:{frac*100:.0f}%"></i></div>'
            f'<div class="ghist">{"".join(dots)}<span class="txt">{txt}</span></div></div>')


# ---------------------------------------------------------------- page
def build(data_dir, temporary=False, home_dir=None, write_snapshot=True):
    """Return the dashboard HTML; also save it as dashboard.html in the data folder."""
    missing = not os.path.isdir(data_dir)
    sessions = storage.read_sessions(data_dir)
    papers = storage.read_papers(data_dir)
    ghist = storage.load_goals(data_dir)
    today = dt.date.today()
    this_monday = week_start(today)
    totals = day_totals(sessions)
    pcount = paper_counts(papers)
    fs = period_sums(totals, today)
    ps = period_sums(pcount, today)
    goal_h, goal_p = goals_for(ghist, this_monday)

    # --- weekly series (12 weeks, current last) + the goal that applied each week
    weeks, wk_min = weekly_series(totals, today, 12)
    _, wk_pap = weekly_series(pcount, today, 12)
    wk_goals = [goals_for(ghist, w) for w in weeks]
    wk_goal_min = [g[0] * 60 for g in wk_goals]
    wk_goal_pap = [g[1] for g in wk_goals]

    past = slice(-9, -1)                                   # the 8 weeks before this one
    goals_html = (
        goal_block("Deep work", fs["week"], goal_h * 60, fmt_h, fmt_h,
                   list(zip(weeks[past], wk_min[past], wk_goal_min[past])), today)
        + goal_block("Papers", ps["week"], goal_p, lambda n: f"{n:g}",
                     lambda n: plural(n, "paper"),
                     list(zip(weeks[past], wk_pap[past], wk_goal_pap[past])), today))

    hours_chart = weekly_chart(weeks, [m / 60 for m in wk_min], [g / 60 for g in wk_goal_min],
                               lambda h: f"{h:g}h", lambda h: fmt_h(h * 60), 5,
                               "Deep-work hours per week, last 12 weeks")
    papers_chart = weekly_chart(weeks, wk_pap, wk_goal_pap, lambda n: f"{n:g}",
                                lambda n: plural(n, "paper"), 2,
                                "Papers read per week, last 12 weeks")

    # --- tag breakdown, last 30 days
    cutoff = (today - dt.timedelta(days=30)).isoformat()
    tmin = {}
    for s in sessions:
        if s["date"] >= cutoff:
            tmin[s["tag"]] = tmin.get(s["tag"], 0) + s["minutes"]
    top = sorted(((t, v) for t, v in tmin.items() if v > 0), key=lambda x: -x[1])[:6]
    tmax = top[0][1] if top else 1          # > 0 guaranteed: zero-minute tags are filtered out
    tag_rows = "".join(
        f'<div class="trow"><span class="tname">{esc(t)}</span>'
        f'<span class="tbar"><i style="width:{v/tmax*100:.0f}%"></i></span>'
        f'<span class="tval">{fmt_h(v)}</span></div>' for t, v in top) or \
        '<p class="empty">No tagged sessions in the last 30 days yet.</p>'

    # --- tables (sorted by date, so merged-in older entries land in the right place)
    actions = ('<td class="act"><a onclick="edit(this)">edit</a>'
               '<a onclick="del_(this)">delete</a></td>')
    recent_sessions = sorted(sessions, key=lambda s: (s["date"], s["start"], s["idx"]), reverse=True)
    recent = "".join(
        f'<tr data-k="s" data-i="{s["idx"]}"><td>{s["date"]}</td><td>{esc(s["start"])}</td>'
        f'<td>{esc(s["end"])}</td><td>{s["minutes"]:g}</td><td>{esc(s["tag"])}</td>{actions}</tr>'
        for s in recent_sessions[:25]) or \
        '<tr><td colspan="6" class="empty">No sessions logged yet — press Ctrl+Space to start one.</td></tr>'
    paper_rows = "".join(
        f'<tr data-k="p" data-i="{p["idx"]}"><td>{p["date"]}</td>'
        f'<td class="t">{esc(p["title"])}</td>{actions}</tr>'
        for p in sorted(papers, key=lambda p: (p["date"], p["idx"]), reverse=True)[:50]) or \
        '<tr><td colspan="3" class="empty">No papers logged yet — add one above, or use tray → Log a paper.</td></tr>'
    shown = lambda cap, n: f"latest {cap} of {n}" if n > cap else f"all {n}"

    # --- banners
    banner = ""
    if missing:
        banner = (f'<p class="warn">Data folder not found: <code>{esc(data_dir)}</code>. '
                  'Reconnect the drive, or use <b>Change folder</b> at the bottom of this page.</p>')
    elif temporary:
        banner = ('<p class="warn">You\u2019re logging to a temporary folder because your data folder '
                  f'<code>{esc(home_dir or "")}</code> wasn\u2019t available. When it\u2019s connected again, '
                  'the tray app will offer to switch back and merge these entries into it.</p>')

    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PhD Tracker</title><style>{_asset("dashboard.css")}</style></head><body><main>
<p class="eyebrow">PhD Tracker</p>
<h1>{fmt_h(fs["today"])} of deep work today</h1>
<p class="sub">Generated {dt.datetime.now():%A %d %B %Y, %H:%M} · Ctrl+Space starts and stops the timer</p>
{banner}
<section>
 <div class="ghead"><h2>Weekly goals · week of {this_monday:%d %b}</h2>
  <a class="lnk" onclick="toggleGoals()" tabindex="0">edit goals</a></div>
 <form id="gform" class="row" onsubmit="saveGoals(event)" hidden>
  <label>Deep-work hours per week<input class="f" name="hours" type="number" min="0" max="168" step="0.5" value="{goal_h:g}"></label>
  <label>Papers per week<input class="f" name="papers" type="number" min="0" max="100" step="1" value="{goal_p}"></label>
  <button class="p" type="submit">Save goals</button>
 </form>
 {goals_html}
</section>

<nav class="tabs" role="tablist">
 <button role="tab" data-tab="focus" onclick="tab('focus')">Deep work</button>
 <button role="tab" data-tab="papers" onclick="tab('papers')">Papers</button>
</nav>

<div class="tab" id="tab-focus">
<div class="stats">
 <div class="stat"><b>{fmt_h(fs["today"])}</b><span>Today</span></div>
 <div class="stat"><b>{fmt_h(fs["week"])}</b><span>This week</span></div>
 <div class="stat"><b>{fmt_h(fs["month"])}</b><span>This month</span></div>
 <div class="stat"><b>{fmt_h(fs["all"])}</b><span>All time</span></div>
</div>
<section><h2>Hours per week · last 12 weeks</h2>{hours_chart}</section>
<section><h2>Hours per day · last 30 days</h2>{daily_chart(totals, today)}</section>
<section><h2>Where the time went · last 30 days</h2>{tag_rows}</section>
<section><h2>Recent sessions · {shown(25, len(sessions))} · editable</h2><table>
<tr class="hd"><td>Date</td><td>Start</td><td>End</td><td>Min</td><td>Tag</td><td></td></tr>
{recent}</table></section>
</div>

<div class="tab" id="tab-papers" hidden>
<div class="stats">
 <div class="stat"><b>{ps["week"]}</b><span>This week</span></div>
 <div class="stat"><b>{ps["month"]}</b><span>This month</span></div>
 <div class="stat"><b>{ps["year"]}</b><span>This year</span></div>
 <div class="stat"><b>{ps["all"]}</b><span>All time</span></div>
</div>
<section><h2>Log a paper</h2>
 <form class="row" onsubmit="addPaper(event)">
  <label>Date<input class="f" name="pdate" type="date" value="{today.isoformat()}" required></label>
  <label class="grow">Title (optional)<input class="f" name="ptitle" type="text" placeholder="e.g. Attention Is All You Need"></label>
  <button class="p" type="submit">Add paper</button>
 </form>
</section>
<section><h2>Papers per week · last 12 weeks</h2>{papers_chart}</section>
<section><h2>Papers read · {shown(50, len(papers))} · editable</h2><table>
<tr class="hd"><td>Date</td><td>Title</td><td></td></tr>
{paper_rows}</table></section>
</div>

<footer>
 <span>{"Temporary folder" if temporary else "Data folder"}: <code>{esc(data_dir)}</code></span>
 <span class="btns">
  <button class="s" type="button" onclick="changeFolder(this)">Change folder…</button>
  <button class="s" type="button" onclick="document.getElementById('imp').click()"
   title="Merge sessions or papers from any CSV file. Entries already in your log are skipped.">Import CSV…</button>
  <input id="imp" type="file" accept=".csv,text/csv" multiple hidden onchange="importCsv(this)">
 </span>
</footer>
<script>{_asset("dashboard.js")}</script></main></body></html>"""
    if write_snapshot and not missing:
        try:
            with open(os.path.join(data_dir, SNAPSHOT), "w", encoding="utf-8") as f:
                f.write(html)
        except OSError:
            pass                                    # read-only / just unplugged: page still renders
    return html
