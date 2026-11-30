"""Personal backups: a journal of everything one person adds or changes.

Each person has one journal per project, kept outside the project in QCo's
settings folder (~/.qco/backups/<project id>/<name>.jsonl). Lines are only
ever added, never changed or removed, so nothing that happens to the project
can damage it: not an applied shared file, not a restored snapshot, not
deleting the project folder.

The journal records the full content of every excerpt, code and transcript
the person saves, and their own deletions and undos. check() compares the
latest version of each of these with the project and reports anything that is
missing or was changed by someone or something else. restore() puts the
person's version back. dismiss() stops reporting an item whose change was
intended.
"""
import json
import os
import re
import secrets
from pathlib import Path

from .project import now, tree_paths


def _slug(name):
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", name or "").strip("-.") or "unnamed"


class Journal:
    def __init__(self, home, project_id, user):
        self.user = user or ""
        self.path = Path(home) / "backups" / project_id / f"{_slug(user)}.jsonl"

    # ----- writing -----
    def write(self, records):
        """Append records as one batch; returns the batch id (used to record undos)."""
        if not records:
            return None
        batch = secrets.token_hex(6)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps({**r, "batch": batch, "rid": secrets.token_hex(6), "at": now(), "by": self.user},
                                   ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return batch

    # ----- reading -----
    def entries(self):
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a line cut short by a crash; the rest is still good
        return out

    def latest(self):
        """{key: latest record} for everything this person still has, after
        their own deletions, undos and dismissals."""
        rows = self.entries()
        undone = {r["undo"] for r in rows if r.get("kind") == "undo"}
        dismissed = {r["dismiss"] for r in rows if r.get("kind") == "dismiss"}
        state = {}
        for r in rows:
            if r.get("batch") in undone:
                continue
            k = r.get("kind")
            if k == "excerpt":
                state[f"x:{r['pid']}/{r['sid']}/{r['excerpt']['id']}"] = r
            elif k == "excerpt_deleted":
                state.pop(f"x:{r['pid']}/{r['sid']}/{r['id']}", None)
            elif k == "code":
                state[f"c:{r['path']}"] = r
            elif k == "code_renamed":
                old = state.pop(f"c:{r['from']}", None)
                if old:
                    state[f"c:{r['to']}"] = {**old, "path": r["to"]}
            elif k in ("code_deleted", "code_merged"):
                state.pop(f"c:{r['path']}", None)
            elif k == "transcript":
                state[f"t:{r['pid']}/{r['sid']}"] = r
        return {key: r for key, r in state.items() if r["rid"] not in dismissed}

    def my_excerpt_ids(self):
        return {key.rsplit("/", 1)[1] for key in self.latest() if key.startswith("x:")}


# ---------- comparing with the project ----------

def rename_map(codes):
    """Old code paths -> current ones, from the codebook's previous_names and merged_from."""
    out = {}

    def walk(nodes, prefix):
        for n in nodes:
            path = prefix + [n["code"]]
            full = " > ".join(path)
            for old in n.get("previous_names", []):
                out[" > ".join(prefix + [old])] = full
            for src in n.get("merged_from", []):
                out[src] = full
            walk(n.get("children", []), path)
    walk(codes, [])
    return out


def current_path(path, renames, limit=20):
    """Follow renames, including renames of parent codes."""
    for _ in range(limit):
        hit = next((old for old in sorted(renames, key=len, reverse=True)
                    if path == old or path.startswith(old + " > ")), None)
        if not hit:
            return path
        path = renames[hit] + path[len(hit):]
    return path


def _shape(e, renames=None):
    codes = [current_path(c, renames) for c in e.get("codes", [])] if renames else list(e.get("codes", []))
    return (e.get("line"), e.get("start"), e.get("end"), sorted(codes), (e.get("memo") or "").strip())


def check(project, journal):
    """Items of this person's work that are missing from the project or differ from their version."""
    cb = project.codebook()
    renames = rename_map(cb["codes"])
    nodes = tree_paths(cb["codes"])
    coding = {}
    items = []
    for key, r in journal.latest().items():
        k = r["kind"]
        if k == "excerpt":
            pid, sid, mine = r["pid"], r["sid"], r["excerpt"]
            if pid not in coding:
                try:
                    coding[pid] = project.coding(pid)
                except Exception:
                    coding[pid] = {"sessions": {}}
            now_e = next((e for e in coding[pid]["sessions"].get(sid, []) if e.get("id") == mine["id"]), None)
            base = {"key": key, "kind": "excerpt", "participant": pid, "session": sid, "line": mine.get("line"),
                    "mine": {"start": mine.get("start"), "end": mine.get("end"), "memo": mine.get("memo", ""),
                             "codes": [current_path(c, renames) for c in mine.get("codes", [])]},
                    "saved_at": r.get("at", "")}
            if now_e is None:
                items.append({**base, "status": "missing"})
            elif _shape(now_e, renames) != _shape(mine, renames):
                items.append({**base, "status": "changed", "by": now_e.get("edited_by") or now_e.get("created_by") or "",
                              "now": {"start": now_e.get("start"), "end": now_e.get("end"),
                                      "memo": now_e.get("memo", ""), "codes": now_e.get("codes", [])}})
        elif k == "code":
            path = current_path(r["path"], renames)
            mine_d = (r.get("description") or "").strip()
            base = {"key": key, "kind": "code", "path": path, "mine": {"description": mine_d}, "saved_at": r.get("at", "")}
            if path not in nodes:
                items.append({**base, "status": "missing"})
            elif (nodes[path].get("description") or "").strip() != mine_d:
                items.append({**base, "status": "changed", "by": nodes[path].get("edited_by", ""),
                              "now": {"description": nodes[path].get("description", "")}})
        elif k == "transcript":
            f = project.transcript_path(r["pid"], r["sid"])
            base = {"key": key, "kind": "transcript", "participant": r["pid"], "session": r["sid"],
                    "saved_at": r.get("at", "")}
            if not f.is_file():
                items.append({**base, "status": "missing"})
            elif f.read_text(encoding="utf-8") != r["text"]:
                items.append({**base, "status": "changed"})
    return items


def summary(project, journal):
    items = check(project, journal)
    return {"missing": sum(i["status"] == "missing" for i in items),
            "changed": sum(i["status"] == "changed" for i in items),
            "kept": len(journal.latest())}
