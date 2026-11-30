#!/usr/bin/env python3
"""Start QCo.

    python qco.py                      open the start screen
    python qco.py path/to/project      open a project folder
    python qco.py path/to/shared.qco   receive a shared file (a .qco or a zip of a project):
                                       if you already have this project, open it and show what
                                       the file would change; otherwise unpack it next to the file

Options:
    --port N        use this port (default: the first free port from 8765)
    --no-browser    do not open a browser window
"""
import argparse
import socket
import sys
import threading
import webbrowser
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit("QCo needs Python 3.9 or newer.")

from qco import __version__
from qco.project import ProjectError
from qco.server import App, serve
from qco.share import Package, import_bytes


def free_port(start):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise SystemExit("No free port found. Use --port to choose one.")


def unpack_next_to(qco_file):
    qco_file = Path(qco_file).expanduser().resolve()
    base = qco_file.with_suffix("")
    dest, n = base, 1
    while dest.exists() and any(dest.iterdir()):
        n += 1
        dest = base.with_name(f"{base.name}-{n}")
    project, notes = import_bytes(qco_file.read_bytes(), dest)
    print(f"Unpacked to {project.root}")
    for note in notes:
        print("  note:", note)
    return project.root


def main():
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser(description="QCo, a local editor for qualitative coding.")
    ap.add_argument("path", nargs="?", help="a project folder or a .qco file")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    app = App()
    if args.path:
        try:
            target = Path(args.path).expanduser()
            if target.suffix.lower() in (".qco", ".zip") and target.is_file():
                data = target.read_bytes()
                copy = app.find_copy(Package(data).summary()["project_id"])
                if copy:
                    app.open(copy)
                    app.pending = data
                    print(f"You already have this project at {copy}.")
                    print("QCo will show what the file changes before applying it.")
                else:
                    app.open(unpack_next_to(target))
            else:
                app.open(target)
        except ProjectError as e:
            sys.exit(f"Could not open {args.path}: {e}")
        if app.project.problems:
            print(f"{len(app.project.problems)} problem(s) found while building; they are listed in QCo.")

    port = args.port or free_port(8765)
    srv = serve(app, port)
    url = f"http://localhost:{port}/"
    print(f"QCo {__version__} is running at {url}")
    print("Keep this window open while you work. Press Ctrl+C to stop QCo.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nQCo stopped.")


if __name__ == "__main__":
    main()
