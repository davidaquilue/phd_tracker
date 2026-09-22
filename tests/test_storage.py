import datetime as dt
import os

from phdtracker import storage


def write(path, text, encoding="utf-8"):
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write(text)


def test_append_and_read_roundtrip(tmp_path):
    d = str(tmp_path)
    storage.append_session(d, "2026-09-21", "09:00", "10:00", 60, "  thesis ")
    storage.append_paper(d, "2026-09-21", "")
    s = storage.read_sessions(d)
    assert s == [{"idx": 1, "date": "2026-09-21", "start": "09:00", "end": "10:00",
                  "minutes": 60.0, "tag": "thesis"}]
    assert storage.read_papers(d)[0]["title"] == ""


def test_merge_skips_duplicates_and_is_idempotent(tmp_path):
    ssd, desk = tmp_path / "ssd", tmp_path / "desk"
    ssd.mkdir(); desk.mkdir()
    storage.append_session(str(ssd), "2026-09-20", "09:00", "10:00", 60, "a")
    storage.append_session(str(desk), "2026-09-20", "09:00", "10:00", 60.0, "a")   # same entry
    storage.append_session(str(desk), "2026-09-21", "14:00", "15:30", 90, "b")     # new
    r = storage.import_folder(str(ssd), str(desk))
    assert [(x.kind, x.added, x.duplicates) for x in r] == [("sessions", 1, 1)]
    again = storage.import_folder(str(ssd), str(desk))
    assert again[0].added == 0 and again[0].duplicates == 2
    assert len(storage.read_sessions(str(ssd))) == 2


def test_merge_counts_repeats_as_multiset(tmp_path):
    d = str(tmp_path)
    storage.append_paper(d, "2026-09-21", "")
    text = "date,title\n2026-09-21,\n2026-09-21,\n"          # two untitled papers that day
    r = storage.import_text(d, text, "x.csv")
    assert (r.added, r.duplicates) == (1, 1)
    assert len(storage.read_papers(d)) == 2


def test_dry_run_writes_nothing(tmp_path):
    d = str(tmp_path)
    r = storage.import_text(d, "date,title\n2026-09-21,A\n", dry_run=True)
    assert r.added == 1 and not os.path.exists(storage.papers_path(d))


def test_detects_kind_by_header_any_order_and_case(tmp_path):
    d = str(tmp_path)
    r = storage.import_text(d, "Tag,Minutes,Date\nx,30,2026-09-01\n")
    assert r.kind == "sessions" and r.added == 1
    assert storage.read_sessions(d)[0]["start"] == ""
    bad = storage.import_text(d, "name,value\na,1\n", "notes.csv")
    assert bad.kind is None and "not a PhD Tracker log" in bad.describe()


def test_invalid_rows_are_counted_not_imported(tmp_path):
    d = str(tmp_path)
    r = storage.import_text(d, "date,minutes\n2026-09-01,30\n01/09/2026,30\n2026-09-02,abc\n")
    assert (r.added, r.invalid) == (1, 2)
    assert "2 unreadable rows skipped" in r.describe()


def test_reads_excel_bom_and_cp1252(tmp_path):
    d = str(tmp_path)
    write(storage.papers_path(d), "\ufeffdate,title\r\n2026-09-01,Résumé\r\n", "utf-8")
    assert storage.read_papers(d)[0]["title"] == "Résumé"
    src = tmp_path / "ansi.csv"
    write(src, "date,title\r\n2026-09-02,Café\r\n", "cp1252")
    assert storage.import_file(d, str(src)).added == 1
    assert storage.read_papers(d)[-1]["title"] == "Café"


def test_append_after_file_without_trailing_newline(tmp_path):
    d = str(tmp_path)
    write(storage.papers_path(d), "date,title\n2026-09-01,A")
    storage.append_paper(d, "2026-09-02", "B")
    assert [p["title"] for p in storage.read_papers(d)] == ["A", "B"]


def test_rewrite_uses_raw_row_index_with_blank_lines(tmp_path):
    d = str(tmp_path)
    write(storage.papers_path(d), "date,title\n2026-09-01,A\n\n2026-09-02,B\n")
    b = [p for p in storage.read_papers(d) if p["title"] == "B"][0]
    assert b["idx"] == 3
    assert storage.update_paper(d, b["idx"], {"date": "2026-09-03", "title": "B2"})
    assert storage.read_papers(d)[-1] == {"idx": 3, "date": "2026-09-03", "title": "B2"}
    assert storage.delete_paper(d, 1)
    assert [p["title"] for p in storage.read_papers(d)] == ["B2"]
    assert not storage.delete_paper(d, 99)


def test_goal_history_keeps_past_weeks(tmp_path):
    d = str(tmp_path)
    assert storage.load_goals(d)[0]["hours_per_week"] == storage.DEFAULT_GOALS["hours_per_week"]
    storage.save_goals(d, 15, 2, today=dt.date(2026, 9, 2))
    storage.save_goals(d, 20, 3, today=dt.date(2026, 9, 23))
    storage.save_goals(d, 22, 4, today=dt.date(2026, 9, 24))   # same week: replaces
    hist = storage.load_goals(d)
    assert [(h["from"], h["hours_per_week"]) for h in hist] == [("2026-08-31", 15), ("2026-09-21", 22)]
