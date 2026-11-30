"""Shareable project files (.qco).

A .qco file is a zip of some or all of the project's own files:
qco-project.json, codebook.json, transcripts/ and coding/. Nothing from .qco/
is included, because the receiving side rebuilds it. The sender chooses which
sessions' coding and which transcripts go in; the codebook and the project
file always do.

A manifest (qco-share.json) records who exported the file, when, the
project's ID, what was chosen, and a SHA-256 checksum of every file. For each
session whose coding is included it also records a checksum of the sender's
transcript, so the receiver can tell whether their transcript is the same.

A plain zip of a project folder (made by hand, without a manifest) is also
accepted. Its files are used as they are, without checksums.

Receiving a file either unpacks it as a new project (import_bytes) or applies
it to an existing copy of the project (plan_update, then apply_update). When
applying, the receiver chooses per session whether to replace their coding
with the sender's, merge the two, or keep their own.
"""
import copy
import datetime as dt
import hashlib
import io
import json
import zipfile
from pathlib import Path, PurePosixPath

from . import transcripts as tx
from .project import (CODEBOOK_FILE, PROJECT_FILE, Project, ProjectError, check_id, dump, now, sha256,
                      tree_paths, write_atomic)

MANIFEST = "qco-share.json"
MAX_FILES = 20000
MAX_BYTES = 2 * 1024**3  # refuse archives that unpack to more than 2 GB
IGNORED = ("__MACOSX", ".qco", ".DS_Store", ".git")


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _key(pid, sid):
    return f"{pid}/{sid}"


def _pair(key):
    pid, _, sid = str(key).partition("/")
    return check_id(pid, "Participant"), check_id(sid, "Session")


# ---------- sending ----------

def shareable(project: Project):
    """Every (participant, session) that has a transcript or coding."""
    pairs = set(project.sessions())
    for pid in project.coded_participants():
        pairs |= {(pid, s) for s, es in project.coding(pid)["sessions"].items() if es}
    return pairs


def export_bytes(project: Project, by="", coding=None, transcripts=None):
    """Make a .qco file. coding and transcripts are lists of "participant/session";
    None means all of them. The codebook and project file are always included."""
    pairs = shareable(project)
    want_c = pairs if coding is None else {_pair(k) for k in coding}
    want_t = pairs if transcripts is None else {_pair(k) for k in transcripts}
    pid_ = project.project_id  # make sure the project has an ID before it is copied
    members = {PROJECT_FILE: (project.root / PROJECT_FILE).read_bytes(),
               CODEBOOK_FILE: (project.root / CODEBOOK_FILE).read_bytes()}
    for pid, sid in sorted(want_t):
        f = project.transcript_path(pid, sid)
        if f.is_file():
            members[f"transcripts/{pid}/{sid}.txt"] = f.read_bytes()
    sent_coding, hashes = [], {}
    for pid in sorted({p for p, _ in want_c}):
        path = project.coding_path(pid)
        if not path.is_file():
            continue
        doc = project.coding(pid)
        chosen = {s: es for s, es in doc["sessions"].items() if (pid, s) in want_c and es}
        if not chosen:
            continue
        if chosen == doc["sessions"]:
            members[f"coding/{pid}.json"] = path.read_bytes()  # whole file: keep it byte for byte
        else:
            members[f"coding/{pid}.json"] = dump({**doc, "sessions": chosen}).encode("utf-8")
        for sid in chosen:
            sent_coding.append(_key(pid, sid))
            t = project.transcript_path(pid, sid)
            if t.is_file():
                hashes[_key(pid, sid)] = sha256(t)
    sent_t = sorted(_key(*Package.tpair(r)) for r in members if r.startswith("transcripts/"))
    manifest = {"format": "qco-share", "version": 2, "project": project.name, "project_id": pid_,
                "exported_at": now(), "exported_by": by,
                "partial": not (want_c >= pairs and want_t >= pairs),
                "coding": sorted(sent_coding), "transcripts": sent_t, "transcript_hashes": hashes,
                "files": {rel: _hash(b) for rel, b in members.items()}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps(manifest, indent=1, ensure_ascii=False))
        for rel in sorted(members):
            z.writestr(rel, members[rel])
    return buf.getvalue()


def export_name(project: Project, partial=False):
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in project.name).strip("-") or "project"
    return f"{safe}-{dt.date.today().isoformat()}{'-part' if partial else ''}.qco"


# ---------- reading a received file ----------

def _wanted(rel):
    p = PurePosixPath(rel)
    if rel in (MANIFEST, PROJECT_FILE, CODEBOOK_FILE):
        return True
    if p.parts[0] == "transcripts":
        return len(p.parts) == 3 and p.suffix == ".txt"
    if p.parts[0] == "coding":
        return len(p.parts) == 2 and p.suffix == ".json"
    return False


class Package:
    """The files of a received .qco or plain zip, read into memory and checked."""

    def __init__(self, data):
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ProjectError("This is not a QCo shared project file (it is not a zip file).")
        with z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_BYTES:
                raise ProjectError("This file is too large to be a QCo project.")
            for i in infos:
                p = PurePosixPath(i.filename)
                if p.is_absolute() or ".." in p.parts or "\\" in i.filename or ":" in i.filename:
                    raise ProjectError(f"This file contains an unexpected path ({i.filename}), so it was not opened.")
            # a hand-made zip often has the project inside a folder: find qco-project.json
            tops = sorted((i.filename for i in infos if PurePosixPath(i.filename).name == PROJECT_FILE
                           and not set(PurePosixPath(i.filename).parts) & set(IGNORED)), key=len)
            if not tops:
                raise ProjectError("This file has no qco-project.json, so it is not a QCo project.")
            prefix = tops[0][: -len(PROJECT_FILE)]
            self.files, self.skipped = {}, []
            for i in infos:
                if not i.filename.startswith(prefix):
                    self.skipped.append(i.filename)
                    continue
                rel = i.filename[len(prefix):]
                if set(PurePosixPath(rel).parts) & set(IGNORED):
                    continue
                if not _wanted(rel):
                    self.skipped.append(rel)
                    continue
                self.files[rel] = z.read(i)
        if MANIFEST in self.files:
            try:
                self.manifest = json.loads(self.files.pop(MANIFEST))
            except json.JSONDecodeError:
                raise ProjectError("The file's qco-share.json is damaged.")
            self.plain = False
        else:
            self.manifest, self.plain = {}, True
        try:
            self.meta = json.loads(self.files[PROJECT_FILE])
        except json.JSONDecodeError:
            raise ProjectError("The file's qco-project.json is damaged.")
        if self.plain:
            self.manifest = {"project": self.meta.get("name", ""), "project_id": self.meta.get("id", ""),
                             "coding": [_key(pid, s) for pid, d in self.coding().items() for s in d["sessions"]],
                             "transcripts": [_key(*self.tpair(r)) for r in self.files if r.startswith("transcripts/")],
                             "transcript_hashes": {}, "files": {}}

    @staticmethod
    def tpair(rel):
        p = PurePosixPath(rel)
        return p.parts[1], p.stem

    def coding(self):
        out = {}
        for rel, b in self.files.items():
            if rel.startswith("coding/"):
                try:
                    doc = json.loads(b)
                except json.JSONDecodeError:
                    raise ProjectError(f"The file's {rel} is damaged.")
                doc.setdefault("sessions", {})
                out[PurePosixPath(rel).stem] = doc
        return out

    def checksum_notes(self):
        notes = []
        for rel, digest in self.manifest.get("files", {}).items():
            if rel not in self.files:
                notes.append(f"{rel} is listed in the file but missing.")
            elif _hash(self.files[rel]) != digest:
                notes.append(f"{rel} differs from the version that was exported.")
        return notes

    def summary(self):
        m = self.manifest
        return {"project": m.get("project", ""), "project_id": m.get("project_id", ""),
                "exported_by": m.get("exported_by", ""), "exported_at": m.get("exported_at", ""),
                "plain_zip": self.plain, "partial": bool(m.get("partial")),
                "coding": m.get("coding", []), "transcripts": m.get("transcripts", [])}


def read_manifest(data):
    return Package(data).summary()


# ---------- receiving as a new project ----------

def import_bytes(data, dest):
    """Unpack a .qco (or a plain zip of a project) into dest, which must not
    exist or be empty. Returns (project, notes); notes lists checksum
    differences, skipped files and build problems."""
    dest = Path(dest).expanduser().resolve()
    if dest.exists() and any(dest.iterdir()):
        raise ProjectError(f"{dest} is not empty. Choose a new or empty folder.")
    pkg = Package(data)
    for rel in pkg.files:
        if rel.startswith(("transcripts/", "coding/")):
            for part in PurePosixPath(rel).with_suffix("").parts[1:]:
                check_id(part, "Name")
    dest.mkdir(parents=True, exist_ok=True)
    for rel, body in pkg.files.items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    for d in ("transcripts", "coding"):
        (dest / d).mkdir(exist_ok=True)
    if not (dest / CODEBOOK_FILE).exists():
        write_atomic(dest / CODEBOOK_FILE, dump({"format": "qco-codebook", "version": 1, "codes": [], "log": []}))
    notes = pkg.checksum_notes() + [f"Ignored {s}, which is not a project file." for s in pkg.skipped[:5]]
    project = Project(dest)
    notes += project.build()
    (dest / ".qco").mkdir(exist_ok=True)
    (dest / ".qco" / "imported-from.json").write_text(json.dumps(
        {"exported_by": pkg.manifest.get("exported_by", ""), "exported_at": pkg.manifest.get("exported_at", ""),
         "imported_at": now()}, indent=1), encoding="utf-8")
    return project, notes


# ---------- receiving into an existing copy ----------

def _ekey(e):
    return e.get("id") or f"{e.get('line')}|{e.get('start')}|{e.get('end')}"


def _stamp(e):
    s = e.get("edited_at") or e.get("created_at") or ""
    try:
        return dt.datetime.fromisoformat(s).timestamp()
    except ValueError:
        return 0.0


def compare_sessions(mine, theirs):
    """Count how two versions of one session's excerpts differ."""
    a = {_ekey(e): e for e in mine}
    b = {_ekey(e): e for e in theirs}
    both = [k for k in a if k in b and a[k] != b[k]]
    return {"only_theirs": sum(k not in a for k in b), "only_mine": sum(k not in b for k in a),
            "changed": len(both), "mine_newer": sum(_stamp(a[k]) >= _stamp(b[k]) for k in both),
            "theirs_newer": sum(_stamp(a[k]) < _stamp(b[k]) for k in both)}


def merge_sessions(mine, theirs):
    """Excerpts on only one side are kept. When both sides changed the same
    excerpt, the more recently edited version wins (times are kept to the
    minute; on a tie the receiver's own version is kept). Deletions are not carried
    over, because an excerpt that one side lacks may be new on the other."""
    out = {_ekey(e): e for e in mine}
    for e in theirs:
        k = _ekey(e)
        if k not in out or _stamp(e) > _stamp(out[k]):
            out[k] = e
    return list(out.values())


def _sorted(project, pid, sid, excerpts):
    try:
        turns = project.turns(pid, sid)
    except ProjectError:
        turns = []

    def where(e):
        line = e.get("line") if isinstance(e.get("line"), int) else 0
        text = turns[line]["text"] if 0 <= line < len(turns) else ""
        pos = text.find(e.get("start") or "")
        return (line, pos if pos >= 0 else 0)
    return sorted(excerpts, key=where)


def merge_codebooks(mine, theirs, take_descriptions=False):
    """Add the codes that only the other side has. Nothing is removed or
    renamed. If take_descriptions, codes on both sides get the other side's
    description. Returns (added paths, paths whose description differs)."""
    added, differ = [], []

    def walk(local, incoming, prefix):
        by_name = {n["code"]: n for n in local}
        for n in incoming:
            path = prefix + [n["code"]]
            if n["code"] not in by_name:
                local.append(copy.deepcopy(n))
                added.extend(" > ".join(prefix + [p]) for p in tree_paths([n]))
                continue
            m = by_name[n["code"]]
            if (n.get("description") or "") != (m.get("description") or ""):
                differ.append(" > ".join(path))
                if take_descriptions:
                    if n.get("description"):
                        m["description"] = n["description"]
                    else:
                        m.pop("description", None)
            if n.get("children"):
                walk(m.setdefault("children", []), n["children"], path)
    walk(mine, theirs, [])
    return added, differ


def plan_update(project: Project, data):
    """Describe what applying a received file to this project would change.
    Every item that needs a decision lists its options and a suggested default."""
    pkg = Package(data)
    s = pkg.summary()
    same = bool(s["project_id"]) and s["project_id"] == project.meta.get("id")
    hashes = pkg.manifest.get("transcript_hashes", {})
    items = []

    incoming_t = {}
    for rel, body in pkg.files.items():
        if not rel.startswith("transcripts/"):
            continue
        pid, sid = Package.tpair(rel)
        try:
            check_id(pid, "Participant"), check_id(sid, "Session")
            tx.parse(body.decode("utf-8-sig"), rel)
        except (ProjectError, tx.TranscriptError, UnicodeDecodeError) as e:
            items.append({"key": "t:" + _key(pid, sid), "kind": "transcript", "participant": pid, "session": sid,
                          "status": "unreadable", "detail": f"This transcript cannot be used: {e}", "options": []})
            continue
        incoming_t[(pid, sid)] = body
        local = project.transcript_path(pid, sid)
        if not local.is_file():
            items.append({"key": "t:" + _key(pid, sid), "kind": "transcript", "participant": pid, "session": sid,
                          "status": "new", "detail": "You do not have this transcript yet.",
                          "options": ["add", "skip"], "default": "add"})
        elif local.read_bytes() == body:
            items.append({"key": "t:" + _key(pid, sid), "kind": "transcript", "participant": pid, "session": sid,
                          "status": "same", "detail": "Your copy is identical.", "options": []})
        else:
            n = len(project.coding(pid)["sessions"].get(sid, []))
            items.append({"key": "t:" + _key(pid, sid), "kind": "transcript", "participant": pid, "session": sid,
                          "status": "different",
                          "detail": "Your copy of this transcript is different."
                          + (f" Replacing it may break some of your {n} excerpts in this session." if n else ""),
                          "options": ["keep", "replace"], "default": "keep"})

    for pid, doc in sorted(pkg.coding().items()):
        try:
            check_id(pid, "Participant")
        except ProjectError as e:
            items.append({"key": "c:" + pid, "kind": "coding", "participant": pid, "session": "", "status": "unreadable",
                          "detail": str(e), "options": []})
            continue
        mine_doc = project.coding(pid)
        for sid, theirs in sorted(doc["sessions"].items()):
            if not theirs:
                continue
            key = _key(pid, sid)
            mine = mine_doc["sessions"].get(sid, [])
            item = {"key": "c:" + key, "kind": "coding", "participant": pid, "session": sid, "theirs": len(theirs),
                    "mine": len(mine)}
            if not mine:
                item.update(status="new", detail=f"You have no coding here. Theirs has {len(theirs)} excerpts.",
                            options=["add", "skip"], default="add")
            elif mine == theirs:
                item.update(status="same", detail="Your coding is identical.", options=[])
            else:
                d = compare_sessions(mine, theirs)
                parts = []
                if d["only_theirs"]:
                    parts.append(f"{d['only_theirs']} excerpts are only in theirs")
                if d["only_mine"]:
                    parts.append(f"{d['only_mine']} are only in yours")
                if d["changed"]:
                    parts.append(f"{d['changed']} differ ({d['mine_newer']} of these were edited more recently by you)")
                lose = d["only_mine"] + d["mine_newer"]
                item.update(status="different", diff=d, detail="; ".join(parts) + ".",
                            options=["replace", "merge", "keep"], default="merge" if lose else "replace",
                            lose_on_replace=lose)
            # will the excerpts find their place in the transcript this project will have?
            expected = hashes.get(key)
            t_local = project.transcript_path(pid, sid)
            if not t_local.is_file() and (pid, sid) not in incoming_t:
                item["warning"] = "You do not have this transcript, and the file does not include it."
            elif expected and t_local.is_file() and sha256(t_local) != expected:
                item["warning"] = ("Your transcript differs from the sender's, so some excerpts may not find their place."
                                   + (" The file includes their transcript (see above)." if (pid, sid) in incoming_t else ""))
            items.append(item)

    try:
        theirs_cb = json.loads(pkg.files.get(CODEBOOK_FILE, b'{"codes": []}'))
    except json.JSONDecodeError:
        raise ProjectError("The file's codebook.json is damaged.")
    mine_cb = copy.deepcopy(project.codebook())
    added, differ = merge_codebooks(mine_cb["codes"], theirs_cb.get("codes", []))
    mine_settings = project.settings
    theirs_settings = {**mine_settings, **pkg.meta.get("settings", {})}
    return {**s, "same_project": same, "this_project": project.name, "items": items,
            "codebook": {"added": added, "descriptions_differ": differ},
            "settings_differ": theirs_settings != mine_settings,
            "notes": pkg.checksum_notes() + [f"Ignored {x}, which is not a project file." for x in pkg.skipped[:5]]}


def apply_update(project: Project, data, choices, by=""):
    """Apply a received file using the receiver's choices, a dict from item key
    to option (plus "settings" and "descriptions": "keep" or "theirs"). Items left out get their
    default. A snapshot is taken first. Returns a summary of what changed."""
    plan = plan_update(project, data)
    pkg = Package(data)
    decided = {}
    for it in plan["items"]:
        if not it["options"]:
            continue
        c = choices.get(it["key"], it["default"])
        if c not in it["options"]:
            raise ProjectError(f"'{c}' is not a choice for {it['participant']} {it['session']}")
        decided[it["key"]] = c
    who = plan["exported_by"] or "a collaborator"
    snap = project.take_snapshot(f"Before applying the file from {who}", by)
    done = {"snapshot": snap, "transcripts": 0, "replaced": 0, "merged": 0, "added": 0, "kept": 0,
            "codes_added": len(plan["codebook"]["added"])}

    # codebook first: the coding may use codes that only the sender has
    cb = project.codebook()
    theirs_cb = json.loads(pkg.files.get(CODEBOOK_FILE, b'{"codes": []}'))
    added, differ = merge_codebooks(cb["codes"], theirs_cb.get("codes", []), choices.get("descriptions") == "theirs")
    seen = {(x.get("date"), x.get("by"), x.get("text")) for x in cb.get("log", [])}
    cb.setdefault("log", []).extend(x for x in theirs_cb.get("log", []) if (x.get("date"), x.get("by"), x.get("text")) not in seen)
    took = differ if choices.get("descriptions") == "theirs" else []
    cb["log"].append({"date": now(), "by": by, "text": f"Applied a shared file from {who}"
                      + (f"; added {len(added)} codes" if added else "")
                      + (f"; took their description for {len(took)} codes" if took else "")})
    project.history_copy(CODEBOOK_FILE)
    write_atomic(project.root / CODEBOOK_FILE, dump(cb))

    for rel, body in pkg.files.items():
        if not rel.startswith("transcripts/"):
            continue
        pid, sid = Package.tpair(rel)
        if decided.get("t:" + _key(pid, sid)) in ("add", "replace"):
            target = project.transcript_path(pid, sid)
            target.parent.mkdir(parents=True, exist_ok=True)
            project.history_copy(f"transcripts/{pid}/{sid}.txt")
            write_atomic(target, body.decode("utf-8-sig"))
            done["transcripts"] += 1

    for pid, doc in pkg.coding().items():
        if not any(k.startswith(f"c:{pid}/") for k in decided):
            continue
        mine_doc, changed = project.coding(pid), False
        for sid, theirs in doc["sessions"].items():
            c = decided.get("c:" + _key(pid, sid))
            if c in ("add", "replace"):
                mine_doc["sessions"][sid] = _sorted(project, pid, sid, theirs)
                done["added" if c == "add" else "replaced"] += 1
                changed = True
            elif c == "merge":
                mine_doc["sessions"][sid] = _sorted(project, pid, sid, merge_sessions(mine_doc["sessions"].get(sid, []), theirs))
                done["merged"] += 1
                changed = True
            elif c in ("keep", "skip"):
                done["kept"] += 1
        if changed:
            project._write_coding(pid, mine_doc)

    if choices.get("settings") == "theirs" and plan["settings_differ"]:
        project.update_settings({k: v for k, v in pkg.meta.get("settings", {}).items() if k in project.settings})
    if not project.meta.get("id") and pkg.manifest.get("project_id"):
        project.meta["id"] = pkg.manifest["project_id"]
        project.save_meta()
    return done
