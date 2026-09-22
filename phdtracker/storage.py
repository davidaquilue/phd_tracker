"""Reading and writing the files in the data folder, and merging in other CSV logs.

No GUI imports here: this module must stay importable on any OS (the tests use it).

Row indices: every record carries "idx", its raw row number in the CSV file
(0 = header, blank lines count). update_*/delete_* take that same index.
"""
import csv
import io
import json
import os
import threading
from collections import Counter
from dataclasses import dataclass
import datetime as dt

from .stats import plural, week_start

SESSIONS_FILE = "focus_log.csv"
PAPERS_FILE = "papers_log.csv"
GOALS_FILE = "goals.json"
SESSION_HEADER = ["date", "start", "end", "minutes", "tag"]
PAPER_HEADER = ["date", "title"]
DEFAULT_GOALS = {"hours_per_week": 20, "papers_per_week": 3}

# Re-entrant because merge holds it while appending. Guards every write, from the
# Tk thread and from the dashboard's request threads alike.
DATA_LOCK = threading.RLock()


def sessions_path(data_dir):
    return os.path.join(data_dir, SESSIONS_FILE)


def papers_path(data_dir):
    return os.path.join(data_dir, PAPERS_FILE)


def goals_path(data_dir):
    return os.path.join(data_dir, GOALS_FILE)


# ---------------------------------------------------------------- parse / serialise
def valid_date(s):
    """Normalise to YYYY-MM-DD, raising ValueError on anything that isn't a date."""
    return dt.datetime.strptime((s or "").strip(), "%Y-%m-%d").date().isoformat()


def parse_session(r):
    """Mapping (e.g. a CSV row as dict) -> normalised session. Raises KeyError/ValueError."""
    minutes = round(float(r["minutes"]), 1)
    if not minutes >= 0:                                  # also rejects NaN
        raise ValueError("minutes")
    return {"date": valid_date(r["date"]),
            "start": (r.get("start") or "").strip(),
            "end": (r.get("end") or "").strip(),
            "minutes": minutes,
            "tag": (r.get("tag") or "").strip() or "untagged"}


def parse_paper(r):
    return {"date": valid_date(r["date"]), "title": (r.get("title") or "").strip()}


def session_row(s):
    mins = f"{s['minutes']:.1f}".rstrip("0").rstrip(".")
    return [s["date"], s["start"], s["end"], mins, s["tag"]]


def paper_row(p):
    return [p["date"], p["title"]]


KINDS = {
    "sessions": {"file": SESSIONS_FILE, "header": SESSION_HEADER,
                 "parse": parse_session, "row": session_row, "noun": "session"},
    "papers":   {"file": PAPERS_FILE, "header": PAPER_HEADER,
                 "parse": parse_paper, "row": paper_row, "noun": "paper"},
}


def detect_kind(header):
    """Which log a CSV holds, judged by its header row. Column order doesn't matter."""
    cols = {c.strip().lower() for c in header}
    if {"date", "minutes"} <= cols:
        return "sessions"
    if {"date", "title"} <= cols:
        return "papers"
    return None


# ---------------------------------------------------------------- low-level CSV
def _read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252"):         # cp1252: CSVs saved by Excel on Windows
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def _rows_from_text(text):
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def _read_rows(path):
    return _rows_from_text(_read_text(path)) if os.path.exists(path) else []


def _records(rows):
    """Yield (raw_row_index, dict) for each non-blank data row."""
    if not rows:
        return
    head = [h.strip().lower() for h in rows[0]]
    for j, r in enumerate(rows[1:], start=1):
        if any(c.strip() for c in r):
            yield j, dict(zip(head, r))


def _parse_all(rows, parse):
    good, bad = [], 0
    for j, r in _records(rows):
        try:
            good.append({"idx": j, **parse(r)})
        except (KeyError, ValueError, TypeError):
            bad += 1
    return good, bad


def _append_rows(path, header, rows):
    with DATA_LOCK:
        new = not os.path.exists(path) or os.path.getsize(path) == 0
        needs_newline = False
        if not new:                                  # hand-edited files may lack a final newline
            with open(path, "rb") as f:
                f.seek(-1, os.SEEK_END)
                needs_newline = f.read(1) not in b"\r\n"
        with open(path, "a", newline="", encoding="utf-8") as f:
            if needs_newline:
                f.write("\r\n")
            w = csv.writer(f)
            if new:
                w.writerow(header)
            w.writerows(rows)


def rewrite_row(path, j, new_row):
    """Replace (or, if new_row is None, delete) raw row j. Returns False if j is out of range."""
    with DATA_LOCK:
        rows = _read_rows(path)
        if not (1 <= j < len(rows)):
            return False
        if new_row is None:
            rows.pop(j)
        else:
            rows[j] = new_row
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
    return True


# ---------------------------------------------------------------- sessions & papers
def read_sessions(data_dir):
    return _parse_all(_read_rows(sessions_path(data_dir)), parse_session)[0]


def read_papers(data_dir):
    return _parse_all(_read_rows(papers_path(data_dir)), parse_paper)[0]


def append_session(data_dir, date, start, end, minutes, tag):
    s = parse_session({"date": date, "start": start, "end": end, "minutes": minutes, "tag": tag})
    _append_rows(sessions_path(data_dir), SESSION_HEADER, [session_row(s)])


def append_paper(data_dir, date, title):
    _append_rows(papers_path(data_dir), PAPER_HEADER, [paper_row(parse_paper(
        {"date": date, "title": title}))])


def update_session(data_dir, j, fields):
    return rewrite_row(sessions_path(data_dir), j, session_row(parse_session(fields)))


def delete_session(data_dir, j):
    return rewrite_row(sessions_path(data_dir), j, None)


def update_paper(data_dir, j, fields):
    return rewrite_row(papers_path(data_dir), j, paper_row(parse_paper(fields)))


def delete_paper(data_dir, j):
    return rewrite_row(papers_path(data_dir), j, None)


def known_tags(sessions):
    return sorted({s["tag"] for s in sessions if s["tag"] != "untagged"})


def has_logs(folder):
    return any(os.path.isfile(os.path.join(folder, k["file"])) for k in KINDS.values())


# ---------------------------------------------------------------- import / merge
@dataclass
class ImportResult:
    source: str
    kind: str = None          # "sessions" | "papers" | None (not recognised)
    added: int = 0
    duplicates: int = 0
    invalid: int = 0

    def describe(self):
        if self.kind is None:
            return (f"{self.source}: not a PhD Tracker log "
                    "(needs date + minutes columns, or date + title columns)")
        parts = [plural(self.added, "new " + KINDS[self.kind]["noun"])]
        if self.duplicates:
            parts.append(f"{self.duplicates} already present")
        if self.invalid:
            parts.append(f"{plural(self.invalid, 'unreadable row')} skipped")
        return f"{self.source}: " + ", ".join(parts)


def merge_rows(data_dir, rows, source="", dry_run=False):
    """Append the entries in `rows` (a parsed CSV incl. header) that the matching log
    in data_dir doesn't already have.

    Duplicates are matched as a multiset on the normalised row: if the target has one
    untitled paper on a date and the source has two, one is added. So re-importing the
    same file is always a no-op, and genuine repeats inside a file survive.
    """
    res = ImportResult(source, detect_kind(rows[0]) if rows else None)
    if res.kind is None:
        return res
    k = KINDS[res.kind]
    entries, res.invalid = _parse_all(rows, k["parse"])
    path = os.path.join(data_dir, k["file"])
    with DATA_LOCK:
        existing, _ = _parse_all(_read_rows(path), k["parse"])
        have = Counter(tuple(k["row"](e)) for e in existing)
        new = []
        for e in entries:
            key = tuple(k["row"](e))
            if have[key]:
                have[key] -= 1
                res.duplicates += 1
            else:
                new.append(list(key))
        res.added = len(new)
        if new and not dry_run:
            _append_rows(path, k["header"], new)
    return res


def import_text(data_dir, text, source="upload", dry_run=False):
    return merge_rows(data_dir, _rows_from_text(text), source, dry_run)


def import_file(data_dir, path, dry_run=False):
    return merge_rows(data_dir, _read_rows(path), os.path.basename(path), dry_run)


def import_folder(data_dir, folder, dry_run=False):
    """Merge the standard log files found in another data folder."""
    out = []
    for k in KINDS.values():
        p = os.path.join(folder, k["file"])
        if os.path.isfile(p):
            out.append(import_file(data_dir, p, dry_run))
    return out


# ---------------------------------------------------------------- goals
# goals.json keeps a history of goal changes, so raising a goal later doesn't
# retroactively turn past weeks into misses:
#   {"history": [{"from": "2026-09-21", "hours_per_week": 20, "papers_per_week": 3}, ...]}
def load_goals(data_dir):
    try:
        with open(goals_path(data_dir), encoding="utf-8") as f:
            hist = [h for h in json.load(f).get("history", []) if "from" in h]
        if hist:
            return sorted(hist, key=lambda h: h["from"])
    except (OSError, ValueError, AttributeError):
        pass
    return [{"from": "0001-01-01", **DEFAULT_GOALS}]


def save_goals(data_dir, hours, papers, today=None):
    wk = week_start(today or dt.date.today()).isoformat()
    hist = [h for h in load_goals(data_dir) if h["from"] < wk and h["from"] != "0001-01-01"]
    hist.append({"from": wk, "hours_per_week": hours, "papers_per_week": papers})
    with DATA_LOCK:
        with open(goals_path(data_dir), "w", encoding="utf-8") as f:
            json.dump({"history": hist}, f, indent=2)
