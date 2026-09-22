import datetime as dt

from phdtracker import stats

TODAY = dt.date(2026, 9, 23)   # a Wednesday


def test_week_starts_monday():
    assert stats.week_start(TODAY) == dt.date(2026, 9, 21)


def test_period_sums():
    per_day = {"2026-09-23": 60, "2026-09-21": 30, "2026-09-20": 10,
               "2026-08-31": 5, "2025-12-31": 1, "2026-09-24": 999}   # last one is in the future
    s = stats.period_sums(per_day, TODAY)
    assert (s["today"], s["week"], s["month"], s["year"]) == (60, 90, 100, 105)
    assert s["all"] == sum(per_day.values())


def test_weekly_series_current_week_last():
    weeks, vals = stats.weekly_series({"2026-09-21": 2, "2026-09-14": 1}, TODAY, 3)
    assert weeks[-1] == dt.date(2026, 9, 21) and vals == [0, 1, 2]


def test_goals_for_uses_history():
    hist = [{"from": "2026-09-07", "hours_per_week": 10, "papers_per_week": 1},
            {"from": "2026-09-21", "hours_per_week": 20, "papers_per_week": 3}]
    assert stats.goals_for(hist, dt.date(2026, 8, 31)) == (10.0, 1)   # before first → first
    assert stats.goals_for(hist, dt.date(2026, 9, 14)) == (10.0, 1)
    assert stats.goals_for(hist, dt.date(2026, 9, 21)) == (20.0, 3)


def test_formatting():
    assert stats.fmt_h(45) == "45m" and stats.fmt_h(125) == "2h 05m"
    assert stats.plural(1, "paper") == "1 paper" and stats.plural(2, "paper") == "2 papers"
