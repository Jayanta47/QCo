"""A QCo project: a folder of plain files.

    my-project/
      qco-project.json          name and settings
      codebook.json             the code tree and its change log
      transcripts/<participant>/<session>.txt
      coding/<participant>.json the excerpts, per session
      .qco/                     generated files only (cache, history, snapshots)

Everything outside .qco/ is the project. Everything inside .qco/ can be
deleted at any time; QCo rebuilds it.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from . import transcripts

PROJECT_FILE = "qco-project.json"
CODEBOOK_FILE = "codebook.json"
FORMAT_VERSION = 1
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,59}$")
SOURCE_DIRS = ("transcripts", "coding")


class ProjectError(Exception):
    pass


# ---------- small helpers ----------

def now():
    return dt.datetime.now().astimezone().isoformat(timespec="minutes")


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def dump(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False) + "\n"


def read_json(path, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProjectError(f"{what} is missing: {path}")
    except json.JSONDecodeError as e:
        raise ProjectError(f"{what} is not valid JSON ({Path(path).name}, line {e.lineno}): {e.msg}")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_id(value, what):
    if not ID_RE.match(value or ""):
        raise ProjectError(f"{what} '{value}' may only use letters, digits, '_', '.' and '-', and must start with a letter or digit")
    return value


def num_key(s):
    """Sort P2 before P10, keeping other names alphabetical."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def tree_paths(tree):
    out = {}

    def walk(nodes, prefix):
        for n in nodes:
            p = prefix + [n["code"]]
            out[" > ".join(p)] = n
            walk(n.get("children", []), p)
    walk(tree, [])
    return out


DEFAULT_SETTINGS = {
    "participant_speakers": ["Speaker 1"],
    "other_role": "Researcher",
    "speaker_overrides": {},        # {"<participant>/<session>": ["Speaker 1", "Speaker 2"]}
    "warn_non_participant_codes": False,
    "non_participant_allowed_codes": [],  # code names or path endings allowed on non-participant turns
    "suggest_within_session": False,
}


# ---------- the project ----------

class Project:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        if not (self.root / PROJECT_FILE).is_file():
            raise ProjectError(f"{self.root} is not a QCo project (no {PROJECT_FILE}).")
        self.meta = read_json(self.root / PROJECT_FILE, "The project file")
        if self.meta.get("format") != "qco-project":
            raise ProjectError(f"{PROJECT_FILE} is not a QCo project file.")
        if int(self.meta.get("version", 0)) > FORMAT_VERSION:
            raise ProjectError("This project was made with a newer version of QCo. Update QCo to open it.")
        self.meta.setdefault("settings", {})
        self._turn_cache = {}
        self.problems = []

    # ----- creating -----
    @classmethod
    def create(cls, root, name):
        root = Path(root).expanduser().resolve()
        if (root / PROJECT_FILE).exists():
            raise ProjectError(f"{root} already contains a QCo project. Open it instead.")
        if root.exists() and any(p for p in root.iterdir() if p.name not in ("transcripts", ".DS_Store")):
            raise ProjectError(f"{root} is not empty. Choose an empty folder, or a folder that only contains a transcripts folder.")
        name = (name or "").strip() or root.name
        for d in SOURCE_DIRS:
            (root / d).mkdir(parents=True, exist_ok=True)
        write_atomic(root / PROJECT_FILE, dump({
            "format": "qco-project", "version": FORMAT_VERSION, "name": name, "id": uuid.uuid4().hex,
            "created": now(), "settings": dict(DEFAULT_SETTINGS)}))
        write_atomic(root / CODEBOOK_FILE, dump({"format": "qco-codebook", "version": FORMAT_VERSION, "codes": [], "log": []}))
        return cls(root)

    # ----- paths -----
    @property
    def name(self):
        return self.meta.get("name") or self.root.name

    @property
    def project_id(self):
        """A random ID that lets QCo recognize copies of the same project.
        Projects made before IDs existed get one the first time it is needed."""
        if not self.meta.get("id"):
            self.meta["id"] = uuid.uuid4().hex
            self.save_meta()
        return self.meta["id"]

    @property
    def settings(self):
        s = dict(DEFAULT_SETTINGS)
        s.update(self.meta.get("settings", {}))
        return s

    @property
    def cache(self):
        return self.root / ".qco" / "cache"

    def coding_path(self, pid):
        return self.root / "coding" / f"{check_id(pid, 'Participant')}.json"

    def transcript_path(self, pid, sid):
        return self.root / "transcripts" / check_id(pid, "Participant") / f"{check_id(sid, 'Session')}.txt"

    def source_files(self):
        """Every file that belongs to the project (relative POSIX paths)."""
        out = [PROJECT_FILE, CODEBOOK_FILE]
        for d in SOURCE_DIRS:
            base = self.root / d
            if base.is_dir():
                out += sorted(p.relative_to(self.root).as_posix() for p in base.rglob("*")
                              if p.is_file() and not p.name.startswith(".") and not p.name.endswith(".tmp"))
        return out

    # ----- settings -----
    def save_meta(self):
        write_atomic(self.root / PROJECT_FILE, dump(self.meta))

    def update_settings(self, changes):
        allowed = set(DEFAULT_SETTINGS) | {"name"}
        for k, v in changes.items():
            if k not in allowed:
                raise ProjectError(f"Unknown setting: {k}")
            if k == "name":
                v = str(v).strip()
                if not v:
                    raise ProjectError("The project name cannot be empty")
                self.meta["name"] = v
            else:
                self.meta["settings"][k] = v
        self.save_meta()

    # ----- transcripts -----
    def sessions(self):
        """[(participant, session)] for every transcript file, sorted."""
        base = self.root / "transcripts"
        out = []
        if base.is_dir():
            for d in base.iterdir():
                if d.is_dir() and ID_RE.match(d.name):
                    for f in d.glob("*.txt"):
                        if ID_RE.match(f.stem):
                            out.append((d.name, f.stem))
        return sorted(out, key=lambda t: (num_key(t[0]), num_key(t[1])))

    def turns(self, pid, sid):
        path = self.transcript_path(pid, sid)
        if not path.is_file():
            raise ProjectError(f"No transcript {pid}/{sid}")
        stamp = path.stat().st_mtime_ns
        hit = self._turn_cache.get((pid, sid))
        if hit and hit[0] == stamp:
            return hit[1]
        try:
            t = transcripts.load(path)
        except transcripts.TranscriptError as e:
            raise ProjectError(str(e))
        self._turn_cache[(pid, sid)] = (stamp, t)
        return t

    def participant_speakers(self, pid, sid):
        s = self.settings
        return list(s["speaker_overrides"].get(f"{pid}/{sid}") or s["participant_speakers"])

    def speaker_roles(self, pid, sid, speakers):
        parts = self.participant_speakers(pid, sid)
        who = f"Participant ({pid})"
        return {sp: (who if sp in parts else self.settings["other_role"]) for sp in sorted(speakers)}

    # ----- codebook -----
    def codebook(self):
        doc = read_json(self.root / CODEBOOK_FILE, "The codebook")
        doc.setdefault("codes", [])
        doc.setdefault("log", [])
        return doc

    def code_paths(self):
        return tree_paths(self.codebook()["codes"])

    # ----- coding -----
    def coding(self, pid):
        path = self.coding_path(pid)
        if not path.exists():
            return {"format": "qco-coding", "version": FORMAT_VERSION, "participant": pid, "sessions": {}}
        doc = read_json(path, f"The coding file for {pid}")
        doc.setdefault("sessions", {})
        return doc

    def coded_participants(self):
        base = self.root / "coding"
        return sorted((p.stem for p in base.glob("*.json") if ID_RE.match(p.stem)), key=num_key) if base.is_dir() else []

    # ----- building the cache the page reads -----
    def build(self):
        """Rebuild .qco/cache from the project files. Problems (an excerpt whose
        phrases are no longer in the transcript, an unknown code) are collected
        in self.problems rather than stopping the build."""
        from .anchors import locate_phrases
        paths = self.code_paths()
        out = self.cache
        files_dir = out / "files"
        if files_dir.exists():
            shutil.rmtree(files_dir)
        files_dir.mkdir(parents=True, exist_ok=True)
        problems, index = [], []
        have = set(self.sessions())
        for pid in self.coded_participants():
            try:
                doc = self.coding(pid)
            except ProjectError as e:
                problems.append(str(e)); continue
            for sid, entries in doc["sessions"].items():
                if (pid, sid) not in have:
                    if entries:
                        problems.append(f"{pid}/{sid}: {len(entries)} excerpts, but there is no transcript transcripts/{pid}/{sid}.txt")
                    continue
                try:
                    turns = self.turns(pid, sid)
                except ProjectError as e:
                    problems.append(str(e)); continue
                built = []
                for i, e in enumerate(entries):
                    where = f"{pid}/{sid} line {e.get('line')}"
                    t = turns.get(e.get("line"))
                    if t is None:
                        problems.append(f"{where}: no speaker turn starts on that line"); continue
                    try:
                        a, b = locate_phrases(t["text"], e["start"], e.get("end"))
                    except ValueError as err:
                        problems.append(f"{where}: {err}"); continue
                    unknown = [c for c in e.get("codes", []) if c not in paths]
                    if unknown:
                        problems.append(f"{where}: unknown code {unknown[0]!r}")
                    built.append({
                        "id": e.get("id") or f"x{i}", "line": t["line"], "speaker": t["speaker"], "time": t["time"],
                        "start": a, "end": b, "text": t["text"][a:b],
                        "codes": [c for c in e.get("codes", []) if c in paths], "memo": e.get("memo", ""),
                        "created_by": e.get("created_by", ""), "created_at": e.get("created_at", ""),
                        "edited_by": e.get("edited_by", ""), "edited_at": e.get("edited_at", ""),
                    })
                if not built and not entries:
                    continue
                data = self.session_data(pid, sid, turns)
                data["excerpts"] = built
                rel = f"files/{pid}/{sid}.json"
                write_atomic(out / rel, json.dumps(data, ensure_ascii=False))
                index.append({"participant": pid, "workshop": sid, "file": "data/" + rel, "excerpts": len(built)})
        index.sort(key=lambda r: (num_key(r["participant"]), num_key(r["workshop"])))
        write_atomic(out / "index.json", json.dumps(index))
        write_atomic(out / "codebook.json", json.dumps(self.codebook()["codes"], ensure_ascii=False))
        self.problems = problems
        return problems

    def session_data(self, pid, sid, turns=None):
        turns = turns or self.turns(pid, sid)
        speakers = {t["speaker"] for t in turns.values()}
        parts = self.participant_speakers(pid, sid)
        return {"participant": pid, "workshop": sid,
                "participant_speaker": parts[0] if parts else "", "participant_speakers": parts,
                "speaker_roles": self.speaker_roles(pid, sid, speakers),
                "turns": list(turns.values()), "excerpts": []}

    # ----- history and snapshots -----
    def history_copy(self, rel):
        """Keep a timestamped copy of a project file before it is overwritten."""
        src = self.root / rel
        if not src.is_file():
            return
        stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 10**6:06d}"
        dst = self.root / ".qco" / "history" / f"{rel.replace('/', '__')}.{stamp}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    def snapshots(self):
        base = self.root / ".qco" / "snapshots"
        out = []
        if base.is_dir():
            for d in sorted(base.iterdir(), reverse=True):
                info = d / "snapshot.json"
                if info.is_file():
                    try:
                        meta = json.loads(info.read_text(encoding="utf-8"))
                    except json.JSONDecodeError:
                        continue
                    meta["id"] = d.name
                    out.append(meta)
        return out

    def take_snapshot(self, label="", by=""):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = self.root / ".qco" / "snapshots"
        d = base / stamp
        n = 1
        while d.exists():
            n += 1
            d = base / f"{stamp}-{n}"
        for rel in self.source_files():
            if rel.startswith("transcripts/"):
                continue  # transcripts are not edited by QCo
            dst = d / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.root / rel, dst)
        excerpts = sum(len(v) for pid in self.coded_participants() for v in self.coding(pid)["sessions"].values())
        write_atomic(d / "snapshot.json", dump({"label": label.strip(), "created": now(), "by": by, "excerpts": excerpts}))
        return d.name

    def restore_snapshot(self, sid, by=""):
        d = self.root / ".qco" / "snapshots" / sid
        if not (d / "snapshot.json").is_file() or "/" in sid or ".." in sid:
            raise ProjectError("No such snapshot")
        self.take_snapshot(f"Before restoring {sid}", by)
        # coding files not in the snapshot did not exist then
        for p in (self.root / "coding").glob("*.json"):
            if not (d / "coding" / p.name).exists():
                self.history_copy(f"coding/{p.name}")
                p.unlink()
        for src in d.rglob("*"):
            if src.is_file() and src.name != "snapshot.json":
                rel = src.relative_to(d).as_posix()
                self.history_copy(rel)
                write_atomic(self.root / rel, src.read_text(encoding="utf-8"))
        self.meta = read_json(self.root / PROJECT_FILE, "The project file")

    def _write_coding(self, pid, doc):
        rel = f"coding/{check_id(pid, 'Participant')}.json"
        self.history_copy(rel)
        write_atomic(self.root / rel, dump(doc))

    def clear_coding(self, pid, session=None, by=""):
        """Remove the excerpts of one participant, or of one of their sessions.
        A snapshot is taken first, so the coding can be brought back."""
        doc = self.coding(pid)
        names = [session] if session else list(doc["sessions"])
        count = sum(len(doc["sessions"].get(s, [])) for s in names)
        what = f"{pid} {session}" if session else pid
        if not count:
            raise ProjectError(f"{what} has no coding to clear.")
        snap = self.take_snapshot(f"Before clearing {what}", by)
        for s in names:
            doc["sessions"].pop(s, None)
        self._write_coding(pid, doc)
        return {"snapshot": snap, "removed": count}

    def restore_part(self, sid, pid, session=None, by=""):
        """Bring back one participant's coding, or one session of it, from a
        snapshot. Everything else stays as it is now."""
        d = self.root / ".qco" / "snapshots" / sid
        if "/" in sid or ".." in sid or not (d / "snapshot.json").is_file():
            raise ProjectError("No such snapshot")
        what = f"{pid} {session}" if session else pid
        src = d / "coding" / f"{check_id(pid, 'Participant')}.json"
        old = read_json(src, f"The snapshot's coding for {pid}")["sessions"] if src.is_file() else {}
        names = [session] if session else sorted(set(old) | set(self.coding(pid)["sessions"]))
        if not any(old.get(s) for s in names):
            raise ProjectError(f"The snapshot has no coding for {what}.")
        missing = sorted({c for s in names for e in old.get(s, []) for c in e.get("codes", [])} - set(self.code_paths()))
        if missing:
            raise ProjectError("Nothing was restored. These codes are no longer in the codebook. Add them back first, "
                               "or restore the whole snapshot: " + "; ".join(missing))
        self.take_snapshot(f"Before restoring {what} from {sid}", by)
        doc = self.coding(pid)
        for s in names:
            if old.get(s):
                doc["sessions"][s] = old[s]
            else:
                doc["sessions"].pop(s, None)
        self._write_coding(pid, doc)
        return {"restored": sum(len(old.get(s, [])) for s in names)}
