"""Changes to a project: excerpts, codes and transcripts.

Every change writes whole files, keeps a copy of each overwritten file in
.qco/history, rebuilds the cache, and can be undone. Each excerpt and code
records who created it and who last edited it.
"""
import json
import secrets
import sys
import threading

from . import transcripts
from .anchors import locate_phrases, phrases, trim
from .backup import current_path, rename_map
from .project import CODEBOOK_FILE, Project, ProjectError, check_id, dump, now, read_json, tree_paths, write_atomic


class EditError(Exception):
    pass


class Editor:
    def __init__(self, project: Project, user="", journal=None):
        self.project = project
        self.user = user
        self.journal = journal  # personal backup (qco.backup.Journal), or None
        self.undo_stack = []  # [(old {rel: text or None}, description, journal batch)]
        self.lock = threading.Lock()

    # ---------- writing ----------
    def commit(self, changes, desc, records=None):
        """changes: [(relative path, new text or None to delete)]. records: what to
        add to the person's backup journal once the change is saved."""
        p = self.project
        old = {}
        for rel, _ in changes:
            f = p.root / rel
            old[rel] = f.read_text(encoding="utf-8") if f.exists() else None
        try:
            for rel, text in changes:
                p.history_copy(rel)
                if text is None:
                    (p.root / rel).unlink(missing_ok=True)
                else:
                    write_atomic(p.root / rel, text)
            p.build()
        except Exception as e:
            self._restore(old)
            p.build()
            raise EditError(f"Nothing was saved: {e}")
        self.undo_stack.append((old, desc, self._journal(records)))

    def _journal(self, records):
        if not (self.journal and records):
            return None
        try:
            return self.journal.write(records)
        except OSError as e:  # the change is saved; say loudly that the backup is not
            print(f"WARNING: could not write your backup ({self.journal.path}): {e}", file=sys.stderr)
            return None

    def _restore(self, old):
        for rel, text in old.items():
            f = self.project.root / rel
            if text is None:
                f.unlink(missing_ok=True)
            else:
                write_atomic(f, text)

    def undo(self):
        if not self.undo_stack:
            raise EditError("Nothing to undo")
        old, desc, batch = self.undo_stack.pop()
        for rel in old:
            self.project.history_copy(rel)
        self._restore(old)
        self.project.build()
        if batch:
            self._journal([{"kind": "undo", "undo": batch}])
        return {"message": f"Undid: {desc}"}

    def last_change(self):
        return [d for _, d, _ in self.undo_stack][-1:]

    # ---------- excerpts ----------
    def _offsets(self, entry, turns):
        return locate_phrases(turns[entry["line"]]["text"], entry["start"], entry.get("end"))

    def _start_or_none(self, entry, turns):
        """Start offset, or None for an excerpt that no longer matches its transcript."""
        try:
            return self._offsets(entry, turns)[0]
        except (KeyError, ValueError):
            return None

    def _locate(self, entries, uid, expect, turns):
        """Position of the excerpt with this id, checked against where the page thinks it is."""
        idx = next((i for i, e in enumerate(entries or []) if e.get("id") == uid), None)
        if idx is None:
            raise EditError("Excerpt not found. The coding changed on disk; reload the page.")
        a, b = self._offsets(entries[idx], turns)
        if expect and (entries[idx]["line"] != expect["line"] or a != expect["start"] or b != expect["end"]):
            raise EditError("The coding changed on disk since this page loaded. Reload the page.")
        return idx

    def _warnings(self, entries, i, turns, pid, sid, paths):
        p = self.project
        e = entries[i]
        a, b = self._offsets(e, turns)
        out = []
        for j, o in enumerate(entries):
            if j != i and o["line"] == e["line"] and self._start_or_none(o, turns) is not None:
                oa, ob = self._offsets(o, turns)
                if oa < b and a < ob:
                    out.append(f"Overlaps another excerpt on line {e['line']}.")
                    break
        s = p.settings
        if s["warn_non_participant_codes"] and turns[e["line"]]["speaker"] not in p.participant_speakers(pid, sid):
            allowed = [x.strip() for x in s["non_participant_allowed_codes"] if x.strip()]
            for c in e["codes"]:
                if not any(c == x or c.endswith(" > " + x) or c.startswith(x + " > ") for x in allowed):
                    out.append(f"A {s['other_role'].lower()} turn carries the code {c.split(' > ')[-1]}.")
                    break
        if not e["codes"]:
            out.append("This excerpt has no codes.")
        return out

    def excerpt(self, req):
        p = self.project
        pid, sid, op = req["participant"], req["workshop"], req["op"]
        check_id(pid, "Participant"); check_id(sid, "Session")
        turns = p.turns(pid, sid)
        paths = p.code_paths()
        doc = p.coding(pid)
        entries = doc["sessions"].get(sid)
        rel = f"coding/{pid}.json"

        if op == "delete":
            gone = entries.pop(self._locate(entries, req["id"], req.get("expect"), turns))
            if not entries:
                doc["sessions"].pop(sid)
            text = dump(doc) if doc["sessions"] else None
            self.commit([(rel, text)], f"Delete excerpt on {pid} {sid} line {gone['line']}",
                        [{"kind": "excerpt_deleted", "pid": pid, "sid": sid, "id": gone["id"]}])
            return {"select": None, "warnings": []}

        line = int(req["line"])
        if line not in turns:
            raise EditError(f"Line {line} is not a speaker turn")
        text = turns[line]["text"]
        try:
            a, b = trim(text, req["start"], req["end"])
            start, end = phrases(text, a, b)
        except ValueError as e:
            raise EditError(str(e))
        codes = list(req.get("codes", []))
        for c in codes:
            if c not in paths:
                raise EditError(f"Unknown code: {c}")
        if len(set(codes)) != len(codes):
            raise EditError("A code is listed twice")
        memo = (req.get("memo") or "").strip()
        stamp = now()

        if op == "create":
            entries = doc["sessions"].setdefault(sid, [])
            taken = {e["id"] for es in doc["sessions"].values() for e in es}
            uid = "e" + secrets.token_hex(4)
            while uid in taken:
                uid = "e" + secrets.token_hex(4)
            entry = {"id": uid, "line": line, "start": start, "end": end, "codes": codes, "memo": memo,
                     "created_by": self.user, "created_at": stamp}
            desc = f"New excerpt on {pid} {sid} line {line}"
        elif op == "update":
            old = entries.pop(self._locate(entries, req["id"], req.get("expect"), turns))
            if old["line"] != line:
                raise EditError("An excerpt cannot move to a different turn. Create a new one instead.")
            entry = dict(old, start=start, end=end, codes=codes, memo=memo)
            if (old["start"], old.get("end"), old["codes"], old.get("memo", "")) != (start, end, codes, memo):
                entry["edited_by"], entry["edited_at"] = self.user, stamp
            desc = f"Edit excerpt on {pid} {sid} line {line}"
        else:
            raise EditError(f"Unknown operation {op}")

        key = (line, a)
        i = 0
        while i < len(entries) and (entries[i]["line"], self._start_or_none(entries[i], turns) or 0) <= key:
            i += 1
        entries.insert(i, entry)
        warn = self._warnings(entries, i, turns, pid, sid, paths)
        doc.setdefault("format", "qco-coding")
        doc.setdefault("version", 1)
        doc["participant"] = pid
        self.commit([(rel, dump(doc))], desc, [{"kind": "excerpt", "pid": pid, "sid": sid, "excerpt": entry}])
        return {"select": entry["id"], "warnings": warn}

    # ---------- codebook ----------
    def _find(self, tree, full):
        nodes, node, parent = tree, None, None
        for name in full.split(" > "):
            match = [n for n in nodes if n["code"] == name]
            if not match:
                raise EditError(f"Code not found: {full}")
            parent, node = nodes, match[0]
            nodes = node.get("children", [])
        return node, parent

    @staticmethod
    def _check_name(name, siblings, skip=None):
        name = (name or "").strip()
        if not name or ">" in name:
            raise EditError("A code name cannot be empty or contain '>'")
        if any(n["code"] == name and n is not skip for n in siblings):
            raise EditError(f"'{name}' already exists at this level")
        return name

    def _all_coding(self):
        return [(pid, self.project.coding(pid)) for pid in self.project.coded_participants()]

    def _usage(self, full):
        return sum(1 for _, doc in self._all_coding() for es in doc["sessions"].values()
                   for e in es if any(c == full or c.startswith(full + " > ") for c in e["codes"]))

    def code(self, req):
        p = self.project
        cb = p.codebook()
        tree = cb["codes"]
        op = req["op"]
        mapping = {}
        log = None
        records = []
        stamp = now()

        if op == "describe":
            node, _ = self._find(tree, req["path"])
            d = (req.get("description") or "").strip()
            if d:
                node["description"] = d
            else:
                node.pop("description", None)
            desc = f"Describe code {req['path']}"
            records.append({"kind": "code", "path": req["path"], "description": d})
        elif op == "add":
            parent = req.get("parent")
            siblings = self._find(tree, parent)[0].setdefault("children", []) if parent else tree
            name = self._check_name(req.get("name"), siblings)
            node = {"code": name}
            if (req.get("description") or "").strip():
                node["description"] = req["description"].strip()
            if (req.get("added") or "").strip():
                node["added"] = req["added"].strip()
            node["created_by"], node["created_at"] = self.user, stamp
            siblings.append(node)
            siblings.sort(key=lambda n: n["code"].lower())
            full = f"{parent} > {name}" if parent else name
            desc, log = f"Add code {name}", f"Added **{full}**."
            records.append({"kind": "code", "path": full, "description": node.get("description", "")})
        elif op == "delete":
            full = req["path"]
            node, siblings = self._find(tree, full)
            if node.get("children"):
                raise EditError("This code has child codes. Delete those first.")
            used = self._usage(full)
            if used:
                raise EditError(f"This code is applied to {used} excerpts. Remove it from them, or merge it into another code.")
            siblings.remove(node)
            desc, log = f"Delete code {full}", f"Deleted **{full}**."
            records.append({"kind": "code_deleted", "path": full})
        elif op == "rename":
            full = req["path"]
            node, siblings = self._find(tree, full)
            name = self._check_name(req.get("name"), siblings, skip=node)
            if name == node["code"]:
                raise EditError("The new name is the same as the old one")
            node.setdefault("previous_names", []).append(node["code"])
            node["code"] = name
            node["edited_by"], node["edited_at"] = self.user, stamp
            siblings.sort(key=lambda n: n["code"].lower())
            new_full = " > ".join(full.split(" > ")[:-1] + [name])
            mapping[full] = new_full
            desc, log = f"Rename {full.split(' > ')[-1]} to {name}", f"Renamed **{full}** to **{new_full}**."
            records.append({"kind": "code_renamed", "from": full, "to": new_full})
        elif op == "merge":
            src, dst = req["path"], req["into"]
            if src == dst:
                raise EditError("A code cannot be merged into itself")
            if dst.startswith(src + " > "):
                raise EditError("A code cannot be merged into one of its own child codes")
            node, siblings = self._find(tree, src)
            target, _ = self._find(tree, dst)
            kids = node.get("children", [])
            target_kids = target.setdefault("children", [])
            for k in kids:
                self._check_name(k["code"], target_kids)
            for k in kids:
                target_kids.append(k)
                mapping[f"{src} > {k['code']}"] = f"{dst} > {k['code']}"
            target_kids.sort(key=lambda n: n["code"].lower())
            if not target_kids:
                target.pop("children")
            target.setdefault("merged_from", []).append(src)
            target["edited_by"], target["edited_at"] = self.user, stamp
            siblings.remove(node)
            mapping[src] = dst
            desc = f"Merge {src.split(' > ')[-1]} into {dst.split(' > ')[-1]}"
            records.append({"kind": "code_merged", "path": src, "into": dst})
        else:
            raise EditError(f"Unknown operation {op}")

        keys = sorted(mapping, key=len, reverse=True)

        def move(c):
            for k in keys:
                if c == k or c.startswith(k + " > "):
                    return mapping[k] + c[len(k):]
            return c

        changes, moved = [], 0
        if mapping:
            for pid, doc in self._all_coding():
                touched = False
                for es in doc["sessions"].values():
                    for e in es:
                        new = list(dict.fromkeys(move(c) for c in e["codes"]))
                        if new != e["codes"]:
                            e["codes"] = new
                            moved += 1
                            touched = True
                if touched:
                    changes.append((f"coding/{pid}.json", dump(doc)))
        if op == "merge":
            log = (f"Merged **{src}** into **{dst}**. {moved} excerpts changed"
                   + (f", and {len(kids)} child codes moved under the target" if kids else "") + ".")
        if log:
            cb["log"].append({"date": stamp[:10], "by": self.user, "text": log})
        self.commit([(CODEBOOK_FILE, dump(cb))] + changes, desc, records)
        return {"warnings": [], "mapping": mapping, "moved": moved}

    # ---------- transcripts ----------
    def add_transcript(self, pid, sid, text):
        p = self.project
        check_id(pid, "Participant"); check_id(sid, "Session")
        path = p.transcript_path(pid, sid)
        if path.exists():
            raise EditError(f"{pid}/{sid} already exists. Remove the file first to replace it.")
        try:
            turns = transcripts.parse(text, f"{pid}/{sid}")
        except transcripts.TranscriptError as e:
            raise EditError(str(e))
        rel = path.relative_to(p.root).as_posix()
        self.commit([(rel, text)], f"Add transcript {pid}/{sid}",
                    [{"kind": "transcript", "pid": pid, "sid": sid, "text": text}])
        return {"turns": len(turns)}

    # ---------- personal backup ----------
    def restore_backup(self, keys):
        """Put this person's backed-up version of the chosen items back into the
        project, in one change that can be undone. Codes their excerpts need are
        added if missing. Returns what was restored and what could not be."""
        if not self.journal:
            raise EditError("No backup is set up. Set your name first.")
        p = self.project
        latest = self.journal.latest()
        cb = p.codebook()
        renames = rename_map(cb["codes"])
        docs, files, done, failed = {}, {}, [], []

        def ensure_code(path, description=None):
            nodes, made = cb["codes"], False
            for name in path.split(" > "):
                hit = next((n for n in nodes if n["code"] == name), None)
                if not hit:
                    hit = {"code": name, "created_by": self.user, "created_at": now()}
                    nodes.append(hit)
                    nodes.sort(key=lambda n: n["code"].lower())
                    made = True
                nodes = hit.setdefault("children", [])
            if not hit["children"]:
                hit.pop("children")
            if description is not None:
                if description:
                    hit["description"] = description
                else:
                    hit.pop("description", None)
            return made

        for key in keys:
            r = latest.get(key)
            if not r:
                failed.append(f"{key}: not in your backup")
                continue
            try:
                if r["kind"] == "code":
                    ensure_code(current_path(r["path"], renames), r.get("description", ""))
                elif r["kind"] == "transcript":
                    files[f"transcripts/{r['pid']}/{r['sid']}.txt"] = r["text"]
                elif r["kind"] == "excerpt":
                    pid, sid = r["pid"], r["sid"]
                    mine = dict(r["excerpt"], codes=[current_path(c, renames) for c in r["excerpt"].get("codes", [])])
                    turns = p.turns(pid, sid)
                    if mine["line"] not in turns:
                        raise ValueError(f"line {mine['line']} is no longer a speaker turn")
                    locate_phrases(turns[mine["line"]]["text"], mine["start"], mine.get("end"))
                    for c in mine["codes"]:
                        ensure_code(c)
                    doc = docs.setdefault(pid, p.coding(pid))
                    es = [e for e in doc["sessions"].get(sid, []) if e.get("id") != mine["id"]] + [mine]
                    es.sort(key=lambda e: (e["line"], self._start_or_none(e, turns) or 0))
                    doc["sessions"][sid] = es
                    doc.setdefault("format", "qco-coding")
                    doc.setdefault("version", 1)
                    doc["participant"] = pid
                done.append(key)
            except (ProjectError, ValueError, KeyError) as e:
                failed.append(f"{key}: {e}")
        if not done:
            raise EditError("Nothing could be restored. " + " ".join(failed[:3]))
        cb["log"].append({"date": now()[:10], "by": self.user, "text": f"Restored {len(done)} items from a personal backup."})
        changes = [(CODEBOOK_FILE, dump(cb))] + [(f"coding/{pid}.json", dump(doc)) for pid, doc in docs.items()]
        changes += list(files.items())
        self.commit(changes, f"Restore {len(done)} items from your backup")
        return {"restored": len(done), "failed": failed}


def list_transcripts(project):
    index_path = project.cache / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
    coded = {(i["participant"], i["workshop"]): i for i in index}
    out = []
    for pid, sid in project.sessions():
        row = {"participant": pid, "workshop": sid, "file": None, "txt": f"transcripts/{pid}/{sid}.txt",
               "turns": 0, "participant_turns": 0, "participant_words": 0, "excerpts": 0, "error": None}
        try:
            turns = project.turns(pid, sid)
        except ProjectError as e:
            row["error"] = str(e)
            out.append(row)
            continue
        parts = project.participant_speakers(pid, sid)
        pturns = [t for t in turns.values() if t["speaker"] in parts]
        hit = coded.get((pid, sid))
        row.update(turns=len(turns), participant_turns=len(pturns),
                   participant_words=sum(len(t["text"].split()) for t in pturns),
                   file=hit["file"] if hit else None, excerpts=hit["excerpts"] if hit else 0)
        out.append(row)
    return out
