"""Localhost HTTP server for the editable dashboard.

The tray app starts it in a background thread. It can also run on its own, on any OS,
which is handy for working on the dashboard without the tray app:

    python -m phdtracker.server path/to/data_folder
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import dashboard, storage

PORTS = range(8377, 8388)
BAD_INPUT = "Not saved. Dates must be YYYY-MM-DD and numbers must be valid."
GONE = "That entry no longer exists. Reload the page and try again."


class DashState:
    """Shared between the tray app (Tk thread) and the request threads."""
    def __init__(self, data_dir, temporary=False, home_dir=None, pick_folder=None):
        self.data_dir = data_dir
        self.temporary = temporary          # logging to a stand-in for home_dir
        self.home_dir = home_dir
        # Callable that shows the folder dialog on the Tk thread and returns
        # {"changed": bool, "message": str}, or None if it timed out. None = unavailable.
        self.pick_folder = pick_folder


class Handler(BaseHTTPRequestHandler):
    state = None

    def do_GET(self):
        if self.path.split("?")[0] not in ("/", "/index.html"):
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()
            return
        st = self.state
        body = dashboard.build(st.data_dir, st.temporary, st.home_dir).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            code, body = self._dispatch(json.loads(self.rfile.read(n) or b"{}"))
        except (ValueError, KeyError, TypeError):          # JSONDecodeError is a ValueError
            code, body = 400, {"message": BAD_INPUT}
        except OSError as e:
            code, body = 500, {"message": f"Couldn't write to the data folder "
                                          f"({e.strerror or e}). Is the drive connected?"}
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _dispatch(self, d):
        st, p = self.state, self.path
        dd = st.data_dir
        done = lambda ok: (200, {}) if ok else (400, {"message": GONE})

        if p == "/api/update":
            return done(storage.update_session(dd, int(d["i"]), d))
        if p == "/api/delete":
            return done(storage.delete_session(dd, int(d["i"])))
        if p == "/api/paper/add":
            storage.append_paper(dd, d.get("date") or "", d.get("title") or "")
            return 200, {}
        if p == "/api/paper/update":
            return done(storage.update_paper(dd, int(d["i"]), d))
        if p == "/api/paper/delete":
            return done(storage.delete_paper(dd, int(d["i"])))
        if p == "/api/goals":
            hours, papers = round(float(d["hours"]), 1), int(float(d["papers"]))
            if not (0 <= hours <= 168 and 0 <= papers <= 100):
                raise ValueError("goal out of range")
            storage.save_goals(dd, hours, papers)
            return 200, {}
        if p == "/api/import":
            results = [storage.import_text(dd, f["text"], f.get("name") or "file")
                       for f in d.get("files", [])]
            if not results:
                return 400, {"message": "No files selected."}
            ok = any(r.kind for r in results)
            return (200 if ok else 400), {"message": "\n".join(r.describe() for r in results),
                                          "added": sum(r.added for r in results)}
        if p == "/api/folder":
            if not st.pick_folder:
                return 501, {"message": "Changing folders is only available from the tray app."}
            r = st.pick_folder()
            if r is None:
                return 503, {"message": "The app was busy or the dialog timed out. "
                                        "Try tray icon → Change data folder…"}
            return 200, r
        return 404, {"message": "Unknown action."}

    def log_message(self, *a):  # silence console logging
        pass


def start(state, ports=PORTS, background=True):
    """Bind the first free port. Returns (server, port), or (None, None) if all are taken."""
    Handler.state = state
    for port in ports:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError:
            continue
        if background:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, port
    return None, None


if __name__ == "__main__":
    import argparse
    import os
    ap = argparse.ArgumentParser(description="Serve the dashboard for a data folder (no tray app).")
    ap.add_argument("data_dir")
    ap.add_argument("--port", type=int, default=PORTS.start)
    a = ap.parse_args()
    srv, port = start(DashState(os.path.abspath(a.data_dir)), ports=[a.port], background=False)
    if not srv:
        raise SystemExit(f"Port {a.port} is in use.")
    print(f"Dashboard: http://127.0.0.1:{port}/   (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
