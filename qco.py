#!/usr/bin/env python3
"""Start QCo.

    python qco.py                      open the start screen
    python qco.py path/to/project      open a project folder
    python qco.py path/to/shared.qco   receive a shared file (a .qco or a zip of a project):
                                       a new project is unpacked into QCo's data folder; if you
                                       already have it, the file's contents are added to your copy
                                       (QCo asks first only where the two disagree)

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


def free_port(start):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise SystemExit("No free port found. Use --port to choose one.")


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
                res = app.receive(target.read_bytes())
                if res["action"] == "imported":
                    print(f"New project, unpacked into {res['root']}")
                    for note in res["notes"]:
                        print("  note:", note)
                elif res["action"] == "applied":
                    d = res["done"]
                    print(f"Added to your copy at {res['root']}: {d['added']} sessions added, "
                          f"{d['transcripts']} transcripts, {d['codes_added']} new codes.")
                else:
                    print(f"You already have this project at {app.project.root}, and the file differs from it.")
                    print("QCo will show the differences so you can choose what to apply.")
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
