"""The local web server behind the QCo page.

It serves the page from web/, the project's generated files from
<project>/.qco/cache under /data/, and a small JSON API under /api/. It only
listens on 127.0.0.1, so nothing is reachable from other computers.
"""
import http.server
import json
import os
import platform
import re
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from . import __version__
from .editing import EditError, Editor, list_transcripts
from .project import Project, ProjectError, check_id
from .search import HAVE_SKLEARN, CodeIndex
from .share import Package, apply_update, export_bytes, export_name, import_bytes, plan_update

WEB = Path(__file__).resolve().parent.parent / "web"
HOME = Path(os.environ.get("QCO_HOME") or Path.home() / ".qco")
MAX_UPLOAD = 1024**3


# ---------- per-user preferences (not part of any project) ----------

def load_prefs():
    try:
        p = json.loads((HOME / "config.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        p = {}
    p.setdefault("name", "")
    p.setdefault("show_attribution", True)
    p.setdefault("recent", [])
    return p


def save_prefs(p):
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "config.json").write_text(json.dumps(p, indent=1), encoding="utf-8")


class App:
    def __init__(self):
        self.prefs = load_prefs()
        self.project = None
        self.editor = None
        self.index = None
        self.pending = None  # a received file waiting for the person to review and apply it
        self.lock = threading.Lock()

    def open(self, path):
        project = Project(path)
        project.build()
        self.project = project
        self.editor = Editor(project, self.prefs["name"])
        self.index = CodeIndex(project.cache)
        self.pending = None
        rec = [str(project.root)] + [r for r in self.prefs["recent"] if r != str(project.root)]
        self.prefs["recent"] = rec[:10]
        save_prefs(self.prefs)

    def close(self):
        self.project = self.editor = self.index = self.pending = None

    def find_copy(self, project_id):
        """The open project or a recent one with this ID, or None."""
        if not project_id:
            return None
        if self.project and self.project.meta.get("id") == project_id:
            return str(self.project.root)
        for r in self.prefs["recent"]:
            try:
                if json.loads((Path(r) / "qco-project.json").read_text(encoding="utf-8")).get("id") == project_id:
                    return r
            except Exception:
                continue
        return None

    def status(self):
        p = self.project
        recent = [{"path": r, "name": _project_name(r)} for r in self.prefs["recent"]]
        out = {"editable": True, "version": __version__, "smart_search": HAVE_SKLEARN,
               "user": {"name": self.prefs["name"], "show_attribution": self.prefs["show_attribution"]},
               "recent": [r for r in recent if r["name"]], "project": None, "undo": [], "problems": []}
        if p:
            out["project"] = {"name": p.name, "root": str(p.root), "settings": p.settings}
            out["undo"] = self.editor.last_change()
            out["problems"] = p.problems
            out["pending_share"] = bool(self.pending)
        return out


def _project_name(path):
    try:
        return json.loads((Path(path) / "qco-project.json").read_text(encoding="utf-8")).get("name") or Path(path).name
    except Exception:
        return None


# ---------- native file dialogs ----------

def pick(kind, title=""):
    """Ask the operating system for a folder. Returns a path, or None if the
    person cancelled or no dialog is available (the page then asks for a typed path)."""
    title = title or ("Choose a folder" if kind == "folder" else "Choose a file")
    try:
        if platform.system() == "Darwin":
            what = "folder" if kind == "folder" else "file"
            script = f'POSIX path of (choose {what} with prompt "{title}")'
            r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
            return r.stdout.strip() or None
        code = ("import tkinter as t, tkinter.filedialog as f; r=t.Tk(); r.withdraw(); r.attributes('-topmost', True); "
                f"print(f.askdirectory(title={title!r}) if {kind == 'folder'} else f.askopenfilename(title={title!r}))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
        return r.stdout.strip() or None
    except Exception:
        return None


# ---------- HTTP ----------

def make_handler(app):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "QCo"

        def log_message(self, fmt, *args):
            pass

        def send_bytes(self, code, body, ctype, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, code, obj):
            self.send_bytes(code, json.dumps(obj).encode(), "application/json")

        def send_file(self, path):
            types = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                     ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml",
                     ".png": "image/png", ".txt": "text/plain; charset=utf-8"}
            try:
                body = path.read_bytes()
            except (FileNotFoundError, IsADirectoryError):
                return self.send_json(404, {"error": "Not found"})
            self.send_bytes(200, body, types.get(path.suffix, "application/octet-stream"))

        def send_index(self):
            html = (WEB / "index.html").read_text(encoding="utf-8")

            def stamp(m):
                f = WEB / m.group(2)
                return f'{m.group(1)}="{m.group(2)}?v={int(f.stat().st_mtime)}"' if f.is_file() else m.group(0)
            html = re.sub(r'(src|href)="([\w./-]+\.(?:js|css))"', stamp, html)
            self.send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8")

        # ----- GET -----
        def do_GET(self):
            url = urlparse(self.path)
            path, q = url.path, parse_qs(url.query)
            if path in ("/", "/index.html"):
                return self.send_index()
            if path == "/api/status":
                return self.send_json(200, app.status())
            if path.startswith("/data/"):
                if not app.project:
                    return self.send_json(404, {"error": "No project is open"})
                rel = Path(path[len("/data/"):])
                if ".." in rel.parts:
                    return self.send_json(400, {"error": "Bad path"})
                return self.send_file(app.project.cache / rel)
            if path == "/api/transcripts":
                if not app.project:
                    return self.send_json(404, {"error": "No project is open"})
                return self.send_json(200, {"files": list_transcripts(app.project)})
            if path == "/api/transcript":
                try:
                    pid, sid = q.get("p", [""])[0], q.get("w", [""])[0]
                    data = app.project.session_data(check_id(pid, "Participant"), check_id(sid, "Session"))
                    data["uncoded"] = True
                    return self.send_json(200, data)
                except (ProjectError, AttributeError) as e:
                    return self.send_json(404, {"error": str(e)})
            if path == "/api/share":
                if not app.project:
                    return self.send_json(404, {"error": "No project is open"})
                body = export_bytes(app.project, app.prefs["name"])
                name = export_name(app.project)
                return self.send_bytes(200, body, "application/zip", {
                    "Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"})
            if path == "/api/snapshots":
                if not app.project:
                    return self.send_json(404, {"error": "No project is open"})
                return self.send_json(200, {"snapshots": app.project.snapshots()})
            rel = Path(path.lstrip("/"))
            if ".." in rel.parts:
                return self.send_json(400, {"error": "Bad path"})
            return self.send_file(WEB / rel)

        # ----- POST -----
        def do_POST(self):
            url = urlparse(self.path)
            path, q = url.path, parse_qs(url.query)
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_UPLOAD:
                return self.send_json(413, {"error": "The file is too large"})
            raw = self.rfile.read(length) if length else b""
            try:
                if path == "/api/import":
                    return self.send_json(200, self.do_import(raw, q.get("parent", [""])[0], q.get("name", [""])[0]))
                if path == "/api/peek":
                    s = Package(raw).summary()
                    return self.send_json(200, {"ok": True, **s, "match": app.find_copy(s["project_id"]),
                                                "open": str(app.project.root) if app.project else None})
                if path == "/api/update/preview":
                    target = q.get("path", [""])[0]
                    with app.lock:
                        waiting = raw if raw.startswith(b"PK") else app.pending  # PK: a zip; otherwise use the waiting file
                        if not waiting:
                            raise ProjectError("There is no received file to apply")
                        if target and (not app.project or Path(target).resolve() != app.project.root):
                            app.open(target)
                        self.need_project()
                        app.pending = waiting
                        return self.send_json(200, {"ok": True, **plan_update(app.project, app.pending)})
                if path == "/api/transcript/add":
                    self.need_project()
                    with app.lock:
                        res = app.editor.add_transcript(q.get("p", [""])[0].strip(), q.get("w", [""])[0].strip(),
                                                        raw.decode("utf-8-sig"))
                    return self.ok(res)
                req = json.loads(raw or b"{}")
                return self.route(path, req)
            except (EditError, ProjectError, ValueError) as e:
                return self.send_json(400, {"error": str(e)})
            except UnicodeDecodeError:
                return self.send_json(400, {"error": "The file is not UTF-8 text."})
            except Exception as e:  # report and keep serving
                return self.send_json(500, {"error": f"{type(e).__name__}: {e}"})

        def need_project(self):
            if not app.project:
                raise ProjectError("No project is open")

        def ok(self, res):
            res = dict(res or {})
            res["ok"] = True
            res["undo"] = app.editor.last_change() if app.editor else []
            res["problems"] = app.project.problems if app.project else []
            return self.send_json(200, res)

        def do_import(self, raw, parent, name):
            if not parent.strip():
                raise ProjectError("Choose a folder to unpack the project into")
            parent = Path(parent).expanduser()
            if not parent.is_dir():
                raise ProjectError(f"{parent} is not a folder")
            name = re.sub(r"[^A-Za-z0-9 _.-]+", "-", name).strip(" .-") or "project"
            dest, n = parent / name, 1
            while dest.exists() and any(dest.iterdir()):
                n += 1
                dest = parent / f"{name}-{n}"
            with app.lock:
                project, notes = import_bytes(raw, dest)
                app.open(project.root)
            return {"ok": True, "notes": notes, "root": str(project.root)}

        def route(self, path, req):
            if path == "/api/pick":
                return self.send_json(200, {"ok": True, "path": pick(req.get("kind", "folder"), req.get("title", ""))})
            if path == "/api/prefs":
                with app.lock:
                    if "name" in req:
                        app.prefs["name"] = str(req["name"]).strip()[:80]
                        if app.editor:
                            app.editor.user = app.prefs["name"]
                    if "show_attribution" in req:
                        app.prefs["show_attribution"] = bool(req["show_attribution"])
                    save_prefs(app.prefs)
                return self.send_json(200, {"ok": True, **app.status()})
            if path == "/api/project/open":
                with app.lock:
                    app.open(req["path"])
                return self.send_json(200, {"ok": True, **app.status()})
            if path == "/api/project/new":
                with app.lock:
                    project = Project.create(req["path"], req.get("name", ""))
                    app.open(project.root)
                return self.send_json(200, {"ok": True, **app.status()})
            if path == "/api/project/close":
                with app.lock:
                    app.close()
                return self.send_json(200, {"ok": True})
            if path == "/api/recent/forget":
                with app.lock:
                    app.prefs["recent"] = [r for r in app.prefs["recent"] if r != req.get("path")]
                    save_prefs(app.prefs)
                return self.send_json(200, {"ok": True, **app.status()})
            self.need_project()
            if path == "/api/codesearch":
                ws = req.get("workshop") if app.project.settings["suggest_within_session"] else None
                return self.send_json(200, {"ok": True, "results": app.index.search(
                    req.get("q", ""), req.get("context", ""), req.get("exclude", []),
                    int(req.get("limit", 12)), req.get("scope") or None, ws)})
            with app.lock:
                if path == "/api/excerpt":
                    return self.ok(app.editor.excerpt(req))
                if path == "/api/code":
                    return self.ok(app.editor.code(req))
                if path == "/api/undo":
                    return self.ok(app.editor.undo())
                if path == "/api/settings":
                    app.project.update_settings(req)
                    app.project.build()
                    return self.ok({"settings": app.project.settings, "name": app.project.name})
                if path == "/api/rebuild":
                    app.project.build()
                    return self.ok({})
                if path == "/api/update/apply":
                    if not app.pending:
                        raise ProjectError("There is no received file to apply")
                    res = apply_update(app.project, app.pending, req.get("choices", {}), app.prefs["name"])
                    app.pending = None
                    app.editor.undo_stack.clear()
                    app.project.build()
                    return self.ok(res)
                if path == "/api/update/cancel":
                    app.pending = None
                    return self.ok({})
                if path == "/api/share":
                    body = export_bytes(app.project, app.prefs["name"], req.get("coding"), req.get("transcripts"))
                    name = export_name(app.project, partial=req.get("coding") is not None or req.get("transcripts") is not None)
                    return self.send_bytes(200, body, "application/zip", {
                        "Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"})
                if path == "/api/snapshot":
                    op = req.get("op")
                    if op == "take":
                        return self.ok({"id": app.project.take_snapshot(req.get("label", ""), app.prefs["name"])})
                    if op == "restore":
                        if req.get("participant"):
                            res = app.project.restore_part(req["id"], req["participant"], req.get("session") or None,
                                                           app.prefs["name"])
                        else:
                            app.project.restore_snapshot(req["id"], app.prefs["name"])
                            res = {}
                        app.editor.undo_stack.clear()
                        app.project.build()
                        return self.ok(res)
                    if op == "clear":
                        res = app.project.clear_coding(req["participant"], req.get("session") or None, app.prefs["name"])
                        app.editor.undo_stack.clear()
                        app.project.build()
                        return self.ok(res)
                    raise ProjectError("Unknown snapshot operation")
            return self.send_json(404, {"error": "Unknown endpoint"})

    return Handler


def serve(app, port=0, host="127.0.0.1"):
    srv = http.server.ThreadingHTTPServer((host, port), make_handler(app))
    return srv
