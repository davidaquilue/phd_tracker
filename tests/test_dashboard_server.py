import json
import os
import urllib.error
import urllib.request

from phdtracker import dashboard, server, storage


def test_build_escapes_and_writes_snapshot(tmp_path):
    d = str(tmp_path)
    storage.append_paper(d, "2026-09-21", '<b>"x"</b>')
    html = dashboard.build(d)
    assert "&lt;b&gt;" in html and "<b>\"x\"</b>" not in html
    assert os.path.exists(os.path.join(d, dashboard.SNAPSHOT))


def test_build_missing_folder_shows_banner(tmp_path):
    html = dashboard.build(str(tmp_path / "unplugged"))
    assert "Data folder not found" in html


def _post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_server_endpoints(tmp_path):
    d = str(tmp_path)
    srv, port = server.start(server.DashState(d), ports=range(8390, 8400))
    try:
        assert _post(port, "/api/paper/add", {"date": "2026-09-21", "title": "A"})[0] == 200
        assert _post(port, "/api/paper/add", {"date": "21/09/2026"})[0] == 400
        code, body = _post(port, "/api/import", {"files": [
            {"name": "desk.csv", "text": "date,title\n2026-09-21,A\n2026-09-22,B\n"},
            {"name": "junk.csv", "text": "a,b\n1,2\n"}]})
        assert code == 200 and body["added"] == 1
        assert "1 new paper, 1 already present" in body["message"] and "junk.csv" in body["message"]
        assert _post(port, "/api/goals", {"hours": "nan", "papers": 3})[0] == 400
        assert _post(port, "/api/goals", {"hours": "12.5", "papers": "2"})[0] == 200
        assert storage.load_goals(d)[-1]["hours_per_week"] == 12.5
        assert _post(port, "/api/folder", {})[0] == 501        # no tray app attached
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
            assert r.status == 200
    finally:
        srv.shutdown()


def test_dashboard_error_is_shown_not_dropped(tmp_path, monkeypatch=None):
    d = str(tmp_path)
    real = dashboard.build
    def boom(*a, **k):
        raise RuntimeError("simulated failure")
    dashboard.build = boom
    srv, port = server.start(server.DashState(d), ports=range(8400, 8410))
    try:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/")
            assert False, "expected a 500"
        except urllib.error.HTTPError as e:
            page = e.read().decode()
            assert e.code == 500 and "simulated failure" in page and "phdtracker.log" in page
    finally:
        dashboard.build = real
        srv.shutdown()


def test_build_with_only_zero_minute_sessions(tmp_path):
    # regression: accidental start/stop logged 0.0 minutes → ZeroDivisionError in tag bars
    import datetime as dt
    d = str(tmp_path)
    storage.append_session(d, dt.date.today().isoformat(), "09:00", "09:00", 0, "oops")
    html = dashboard.build(d)
    assert "No tagged sessions in the last 30 days yet." in html
