"""Pure aggregation and formatting helpers: no file access, no GUI.

Dates are ISO strings (YYYY-MM-DD) throughout, so string comparison == date comparison.
Weeks run Monday to Sunday.
"""
import datetime as dt


def week_start(d):
    return d - dt.timedelta(days=d.weekday())


def fmt_h(mins):
    h, m = divmod(int(round(mins)), 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


def plural(n, word):
    return f"{n:g} {word}{'' if n == 1 else 's'}"


def day_totals(sessions):
    d = {}
    for s in sessions:
        d[s["date"]] = d.get(s["date"], 0) + s["minutes"]
    return d


def paper_counts(papers):
    d = {}
    for p in papers:
        d[p["date"]] = d.get(p["date"], 0) + 1
    return d


def period_sums(per_day, today):
    """Totals of an {iso_date: value} map for today / this week / month / year / all time."""
    t = today.isoformat()

    def since(start):
        s = start.isoformat()
        return sum(v for k, v in per_day.items() if s <= k <= t)

    return {"today": per_day.get(t, 0), "week": since(week_start(today)),
            "month": since(today.replace(day=1)), "year": since(today.replace(month=1, day=1)),
            "all": sum(per_day.values())}


def weekly_series(per_day, today, n):
    """Last n weeks (oldest first, current week last): (mondays, totals)."""
    this = week_start(today)
    weeks = [this - dt.timedelta(weeks=i) for i in range(n - 1, -1, -1)]
    vals = [sum(per_day.get((w + dt.timedelta(days=k)).isoformat(), 0) for k in range(7))
            for w in weeks]
    return weeks, vals


def goals_for(hist, monday):
    """(hours, papers) goal for the week starting `monday`, from a goal history
    sorted oldest first. Weeks before the first entry use the first entry."""
    iso, g = monday.isoformat(), hist[0]
    for h in hist:
        if h["from"] <= iso:
            g = h
    return float(g.get("hours_per_week") or 0), int(g.get("papers_per_week") or 0)


def week_status(sessions, papers, goal_hist, today=None):
    """Numbers shown in the login reminder and notifications."""
    today = today or dt.date.today()
    s = period_sums(day_totals(sessions), today)
    p = period_sums(paper_counts(papers), today)
    gh, gp = goals_for(goal_hist, week_start(today))
    return {"today_min": s["today"], "week_min": s["week"], "papers_week": p["week"],
            "goal_h": gh, "goal_p": gp}
