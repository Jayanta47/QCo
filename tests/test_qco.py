"""Tests for QCo. Run from the QCo folder:  python -m unittest discover tests"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP_HOME = tempfile.mkdtemp(prefix="qco-home-")
os.environ["QCO_HOME"] = TMP_HOME  # never touch the real ~/.qco
os.environ["QCO_DATA"] = tempfile.mkdtemp(prefix="qco-data-")  # nor QCo's real data folder

from qco.editing import EditError, Editor  # noqa: E402
from qco.project import Project, ProjectError  # noqa: E402
from qco.share import export_bytes, import_bytes  # noqa: E402

SAMPLE = ROOT / "tests" / "sample-project"  # made-up test data


def copy_sample(tmp):
    dst = Path(tmp) / "proj"
    shutil.copytree(SAMPLE, dst, ignore=shutil.ignore_patterns(".qco"))
    return Project(dst)


def tree_desc(project, path):
    from qco.project import tree_paths
    return tree_paths(project.codebook()["codes"])[path].get("description")


def files_of(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob("*")
            if p.is_file() and ".qco" not in p.relative_to(root).parts}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qco-test-")
        self.p = copy_sample(self.tmp)
        self.p.build()
        self.ed = Editor(self.p, "Ana")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def built(self, pid, sid):
        return json.loads((self.p.cache / "files" / pid / f"{sid}.json").read_text())


class TestProject(Base):
    def test_sample_builds_cleanly(self):
        self.assertEqual(self.p.build(), [])
        index = json.loads((self.p.cache / "index.json").read_text())
        self.assertEqual([(r["participant"], r["workshop"]) for r in index],
                         [("G1", "Interview1"), ("G1", "Interview2"), ("G2", "Interview1")])
        self.assertEqual(sum(r["excerpts"] for r in index), 10)

    def test_create_records_who_and_update_records_editor(self):
        t = self.p.turns("G2", "Interview1")[2]["text"]
        r = self.ed.excerpt({"op": "create", "participant": "G2", "workshop": "Interview1", "line": 2,
                             "start": 0, "end": t.index("first beds.") + 11, "codes": ["Community"], "memo": "x"})
        ex = [e for e in self.built("G2", "Interview1")["excerpts"] if e["id"] == r["select"]][0]
        self.assertEqual(ex["created_by"], "Ana")
        self.assertEqual(ex["edited_by"], "")
        Editor(self.p, "Ben").excerpt({"op": "update", "participant": "G2", "workshop": "Interview1", "id": ex["id"],
                                       "expect": {"line": 2, "start": ex["start"], "end": ex["end"]}, "line": 2,
                                       "start": ex["start"], "end": ex["end"], "codes": ["Community"], "memo": "changed"})
        ex2 = [e for e in self.built("G2", "Interview1")["excerpts"] if e["id"] == r["select"]][0]
        self.assertEqual((ex2["created_by"], ex2["edited_by"], ex2["memo"]), ("Ana", "Ben", "changed"))

    def test_undo_restores_files_exactly(self):
        before = files_of(self.p.root)
        self.ed.code({"op": "rename", "path": "Food waste", "name": "Surplus food"})
        self.assertNotEqual(before, files_of(self.p.root))
        self.ed.undo()
        self.assertEqual(before, files_of(self.p.root))

    def test_rename_and_merge_update_every_excerpt(self):
        self.ed.code({"op": "rename", "path": "Technology > Tool wish", "name": "Wished-for tool"})
        codes = {c for pid in ("G1", "G2") for es in self.p.coding(pid)["sessions"].values() for e in es for c in e["codes"]}
        self.assertIn("Technology > Wished-for tool", codes)
        self.assertNotIn("Technology > Tool wish", codes)
        res = self.ed.code({"op": "merge", "path": "Technology > Human judgment", "into": "Community"})
        self.assertEqual(res["moved"], 1)
        self.assertEqual(self.p.build(), [])
        log = self.p.codebook()["log"]
        self.assertTrue(log[-1]["text"].startswith("Merged") and log[-1]["by"] == "Ana")

    def test_edit_after_a_broken_excerpt_targets_the_right_one(self):
        # break the first excerpt of G1/Interview1; editing a later one must still hit the right entry
        doc = self.p.coding("G1")
        doc["sessions"]["Interview1"][0]["start"] = "words that are not in the transcript"
        (self.p.root / "coding" / "G1.json").write_text(json.dumps(doc))
        self.assertEqual(len(self.p.build()), 1)
        ex = self.built("G1", "Interview1")["excerpts"][0]
        self.ed.excerpt({"op": "update", "participant": "G1", "workshop": "Interview1", "id": ex["id"],
                         "expect": {"line": ex["line"], "start": ex["start"], "end": ex["end"]}, "line": ex["line"],
                         "start": ex["start"], "end": ex["end"], "codes": ex["codes"], "memo": "right one"})
        stored = {e["id"]: e for e in self.p.coding("G1")["sessions"]["Interview1"]}
        self.assertEqual(stored[ex["id"]]["memo"], "right one")

    def test_delete_refuses_used_code(self):
        with self.assertRaises(EditError):
            self.ed.code({"op": "delete", "path": "Food waste"})

    def test_bad_transcript_and_names_are_refused(self):
        with self.assertRaises(EditError):
            self.ed.add_transcript("G3", "S1", "no speaker lines here")
        with self.assertRaises(ProjectError):
            self.ed.add_transcript("../evil", "S1", "Speaker 1 [0]: hi")
        self.ed.add_transcript("G3", "S1", "Speaker 0 [00:00]: Hello?\nSpeaker 1 [00:01]: Hi there.\n")
        self.assertIn(("G3", "S1"), self.p.sessions())

    def test_edited_transcript_is_reported_not_fatal(self):
        f = self.p.transcript_path("G1", "Interview1")
        f.write_text(f.read_text().replace("The hardest part is the shared schedule.", "Scheduling is hard."))
        problems = self.p.build()
        self.assertEqual(len(problems), 1)
        self.assertIn("start phrase not found", problems[0])

    def test_snapshot_restore(self):
        sid = self.p.take_snapshot("before", "Ana")
        before = files_of(self.p.root)
        self.ed.code({"op": "rename", "path": "Community", "name": "Belonging"})
        self.p.restore_snapshot(sid, "Ana")
        self.assertEqual(before, files_of(self.p.root))
        self.assertEqual(len(self.p.snapshots()), 2)  # the restore took one of the current state first


    def test_clear_one_session_then_restore_only_that_part(self):
        g1_before = self.p.coding("G1")
        g2_before = self.p.coding("G2")
        n = len(g1_before["sessions"]["Interview1"])
        res = self.p.clear_coding("G1", "Interview1", "Ana")
        self.assertEqual(res["removed"], n)
        self.assertNotIn("Interview1", self.p.coding("G1")["sessions"])
        self.assertEqual(self.p.coding("G1")["sessions"]["Interview2"], g1_before["sessions"]["Interview2"])
        # meanwhile someone edits another participant; restoring G1 must not undo that
        self.ed.code({"op": "describe", "path": "Community", "description": "new text"})
        self.p.clear_coding("G2", None, "Ana")
        self.p.restore_part(res["snapshot"], "G1", "Interview1", "Ana")
        self.assertEqual(self.p.coding("G1"), g1_before)
        self.assertEqual(self.p.coding("G2")["sessions"], {})
        self.assertEqual(self.p.build(), [])
        self.p.restore_part(res["snapshot"], "G2", None, "Ana")
        self.assertEqual(self.p.coding("G2"), g2_before)

    def test_partial_restore_refuses_missing_codes(self):
        snap = self.p.take_snapshot("x", "Ana")
        self.p.clear_coding("G2", None, "Ana")
        used = {c for es in self.p.coding("G1")["sessions"].values() for e in es for c in e["codes"]}
        gone = next(c for es in json.loads(
            (self.p.root / ".qco/snapshots" / snap / "coding/G2.json").read_text())["sessions"].values()
            for e in es for c in e["codes"] if c not in used)
        Editor(self.p, "Ana").code({"op": "delete", "path": gone})
        before = files_of(self.p.root)
        with self.assertRaises(ProjectError):
            self.p.restore_part(snap, "G2", None, "Ana")
        self.assertEqual(before, files_of(self.p.root))

    def test_clear_refuses_empty(self):
        with self.assertRaises(ProjectError):
            self.p.clear_coding("G9", None, "Ana")


class TestSharing(Base):
    def test_round_trip_is_identical(self):
        data = export_bytes(self.p, "Ana")
        dest = Path(self.tmp) / "received"
        q, notes = import_bytes(data, dest)
        self.assertEqual(notes, [])
        self.assertEqual(files_of(self.p.root), files_of(q.root))
        a = (self.p.cache / "files" / "G1" / "Interview1.json").read_text()
        b = (q.cache / "files" / "G1" / "Interview1.json").read_text()
        self.assertEqual(a, b)

    def test_share_contains_only_project_files(self):
        names = zipfile.ZipFile(io.BytesIO(export_bytes(self.p))).namelist()
        self.assertFalse([n for n in names if n.startswith(".qco")])
        self.assertIn("qco-share.json", names)

    def test_unsafe_paths_are_rejected(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("qco-share.json", "{}")
            z.writestr("qco-project.json", "{}")
            z.writestr("../outside.txt", "x")
        with self.assertRaises(ProjectError):
            import_bytes(buf.getvalue(), Path(self.tmp) / "x")
        self.assertFalse((Path(self.tmp) / "outside.txt").exists())

    def test_changed_file_is_noted(self):
        data = export_bytes(self.p)
        src = zipfile.ZipFile(io.BytesIO(data))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n in src.namelist():
                body = src.read(n)
                if n == "transcripts/G2/Interview1.txt":
                    body += b"Speaker 1 [00:03:00.00 - 00:03:05.00]: An added line.\n"
                z.writestr(n, body)
        _, notes = import_bytes(buf.getvalue(), Path(self.tmp) / "y")
        self.assertTrue(any("differs" in n for n in notes))

    def test_refuses_non_empty_destination(self):
        dest = Path(self.tmp) / "busy"
        dest.mkdir()
        (dest / "something.txt").write_text("x")
        with self.assertRaises(ProjectError):
            import_bytes(export_bytes(self.p), dest)


class TestPartialSharing(Base):
    """Ana (self.p) sends parts of the project to Ben, who already has a copy."""

    def setUp(self):
        super().setUp()
        self.ben, _ = import_bytes(export_bytes(self.p, "Ana"), Path(self.tmp) / "ben")
        self.ben_ed = Editor(self.ben, "Ben")

    def session(self, project, pid, sid):
        return project.coding(pid)["sessions"].get(sid, [])

    def edit_memo(self, ed, project, pid, sid, i, memo):
        ex = json.loads((project.cache / "files" / pid / f"{sid}.json").read_text())["excerpts"][i]
        ed.excerpt({"op": "update", "participant": pid, "workshop": sid, "id": ex["id"],
                    "expect": {"line": ex["line"], "start": ex["start"], "end": ex["end"]}, "line": ex["line"],
                    "start": ex["start"], "end": ex["end"], "codes": ex["codes"], "memo": memo})
        return ex["id"]

    def test_copies_share_an_id(self):
        self.assertTrue(self.p.meta["id"])
        self.assertEqual(self.p.meta["id"], self.ben.meta["id"])

    def test_export_only_what_was_chosen(self):
        data = export_bytes(self.p, "Ana", coding=["G1/Interview2"], transcripts=["G2/Interview1"])
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(sorted(n for n in z.namelist() if "/" in n),
                         ["coding/G1.json", "transcripts/G2/Interview1.txt"])
        self.assertEqual(list(json.loads(z.read("coding/G1.json"))["sessions"]), ["Interview2"])
        m = json.loads(z.read("qco-share.json"))
        self.assertTrue(m["partial"])
        self.assertEqual(m["coding"], ["G1/Interview2"])
        self.assertIn("G1/Interview2", m["transcript_hashes"])

    def test_preview_and_each_choice(self):
        # Ana adds a code and uses it; Ben edits a different excerpt of the same session later
        self.ed.code({"op": "add", "parent": "", "name": "Weather", "description": "Rain, heat, frost."})
        self.ed.excerpt({"op": "create", "participant": "G1", "workshop": "Interview1", "line": 2,
                         "start": 0, "end": 20, "codes": ["Weather"], "memo": "Ana's new one"})
        ben_id = self.edit_memo(self.ben_ed, self.ben, "G1", "Interview1", 1, "Ben's edit")
        data = export_bytes(self.p, "Ana", coding=["G1/Interview1"], transcripts=[])
        from qco.share import apply_update, plan_update
        plan = plan_update(self.ben, data)
        self.assertTrue(plan["same_project"])
        self.assertEqual(plan["codebook"]["added"], ["Weather"])
        item = next(i for i in plan["items"] if i["key"] == "c:G1/Interview1")
        self.assertEqual(item["status"], "different")
        self.assertEqual(item["default"], "merge")  # replacing would lose Ben's edit
        self.assertEqual(item["diff"]["only_theirs"], 1)
        self.assertEqual(item["diff"]["mine_newer"], 1)

        snap_count = len(self.ben.snapshots())
        apply_update(self.ben, data, {"c:G1/Interview1": "merge"}, "Ben")
        self.assertEqual(self.ben.build(), [])
        merged = {e["id"]: e for e in self.session(self.ben, "G1", "Interview1")}
        self.assertEqual(merged[ben_id]["memo"], "Ben's edit")
        self.assertIn("Ana's new one", [e["memo"] for e in merged.values()])
        self.assertIn("Weather", self.ben.code_paths())
        self.assertEqual(len(self.ben.snapshots()), snap_count + 1)

        apply_update(self.ben, data, {"c:G1/Interview1": "replace"}, "Ben")
        self.assertEqual(self.session(self.ben, "G1", "Interview1"), self.session(self.p, "G1", "Interview1"))

        self.edit_memo(self.ben_ed, self.ben, "G1", "Interview1", 0, "Ben again")
        before = self.session(self.ben, "G1", "Interview1")
        apply_update(self.ben, data, {"c:G1/Interview1": "keep"}, "Ben")
        self.assertEqual(self.session(self.ben, "G1", "Interview1"), before)
        with self.assertRaises(ProjectError):
            apply_update(self.ben, data, {"c:G1/Interview1": "nonsense"}, "Ben")

    def test_codebook_always_travels_and_descriptions_are_a_choice(self):
        self.ed.code({"op": "describe", "path": "Community", "description": "Ana's wording"})
        data = export_bytes(self.p, "Ana", coding=[], transcripts=[])
        self.assertIn("codebook.json", zipfile.ZipFile(io.BytesIO(data)).namelist())
        from qco.share import apply_update, plan_update
        self.assertEqual(plan_update(self.ben, data)["codebook"]["descriptions_differ"], ["Community"])
        apply_update(self.ben, data, {}, "Ben")
        self.assertNotEqual(tree_desc(self.ben, "Community"), "Ana's wording")
        apply_update(self.ben, data, {"descriptions": "theirs"}, "Ben")
        self.assertEqual(tree_desc(self.ben, "Community"), "Ana's wording")

    def test_new_session_and_transcript_are_added(self):
        self.ben.clear_coding("G2", None, "Ben")
        (self.ben.transcript_path("G2", "Interview1")).unlink()
        self.ben.build()
        from qco.share import apply_update, plan_update
        data = export_bytes(self.p, "Ana", coding=["G2/Interview1"], transcripts=["G2/Interview1"])
        plan = plan_update(self.ben, data)
        by_key = {i["key"]: i for i in plan["items"]}
        self.assertEqual(by_key["t:G2/Interview1"]["status"], "new")
        self.assertEqual(by_key["c:G2/Interview1"]["status"], "new")
        apply_update(self.ben, data, {}, "Ben")  # defaults: add both
        self.assertEqual(self.ben.build(), [])
        self.assertEqual(self.session(self.ben, "G2", "Interview1"), self.session(self.p, "G2", "Interview1"))

    def test_different_transcript_is_flagged(self):
        f = self.ben.transcript_path("G1", "Interview2")
        f.write_text(f.read_text() + "Speaker 1 [00:09:00.00 - 00:09:01.00]: One more line.\n")
        self.edit_memo(self.ed, self.p, "G1", "Interview2", 0, "changed by Ana")
        from qco.share import plan_update
        plan = plan_update(self.ben, export_bytes(self.p, "Ana", coding=["G1/Interview2"], transcripts=[]))
        item = next(i for i in plan["items"] if i["key"] == "c:G1/Interview2")
        self.assertIn("transcript differs", item["warning"])

    def test_plain_zip_of_a_folder_is_accepted(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for rel, body in files_of(self.p.root).items():
                z.writestr("my copy/" + rel, body)
            z.writestr("__MACOSX/my copy/._codebook.json", "junk")
            z.writestr("my copy/.qco/cache/index.json", "[]")
        q, notes = import_bytes(buf.getvalue(), Path(self.tmp) / "plain")
        self.assertEqual(files_of(self.p.root), files_of(q.root))
        from qco.share import plan_update
        plan = plan_update(self.ben, buf.getvalue())
        self.assertTrue(plan["plain_zip"])
        self.assertTrue(all(i["status"] == "same" for i in plan["items"]))


class TestReceive(Base):
    """Dropping a shared file: new projects go to the data folder; later files add to that copy."""

    def test_new_then_added_then_review(self):
        from qco.server import DATA, App
        from qco.share import export_bytes
        app = App()
        # 1. first file: only G1, so the project is new here
        res = app.receive(export_bytes(self.p, "Ana", coding=["G1/Interview1", "G1/Interview2"],
                                       transcripts=["G1/Interview1", "G1/Interview2"]))
        self.assertEqual(res["action"], "imported")
        root = Path(res["root"])
        self.assertEqual(root.parent, DATA)
        self.assertEqual(Project(root).sessions(), [("G1", "Interview1"), ("G1", "Interview2")])
        # 2. second file: adds G2 to the same copy, without asking
        res = app.receive(export_bytes(self.p, "Ana", coding=["G2/Interview1"], transcripts=["G2/Interview1"]))
        self.assertEqual(res["action"], "applied")
        self.assertEqual(Path(res["root"]), root)
        self.assertIn(("G2", "Interview1"), Project(root).sessions())
        from qco.server import data_projects
        self.assertEqual(len([d for d in data_projects() if d["id"] == self.p.meta["id"]]), 1)  # no second copy
        # 3. a file that disagrees with the copy waits for review instead
        Editor(Project(root), "Ben").code({"op": "describe", "path": "Community", "description": "Ben's words"})
        res = app.receive(export_bytes(self.p, "Ana"))
        self.assertEqual(res["action"], "review")
        self.assertTrue(app.pending)

    def test_new_project_without_folder_goes_to_data(self):
        from qco.server import DATA, App, serve
        app = App()
        srv = serve(app, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/project/new",
                                         json.dumps({"name": "My study"}).encode(), {"Content-Type": "application/json", "X-QCo": "1"})
            s = json.loads(urllib.request.urlopen(req).read())
            self.assertEqual(Path(s["project"]["root"]), DATA / "My study")
            self.assertIn("My study", [p["name"] for p in s["projects"]])
        finally:
            srv.shutdown()
            srv.server_close()


class TestBackup(Base):
    """A collaborator's own work is kept outside the project and can always be recovered."""

    def setUp(self):
        super().setUp()
        from qco.backup import Journal
        self.home = Path(self.tmp) / "ben-home"
        self.ben = Editor(self.p, "Ben", Journal(self.home, self.p.project_id, "Ben"))

    def items(self):
        from qco.backup import check
        return {i["key"]: i for i in check(self.p, self.ben.journal)}

    def ben_excerpt(self, memo="Ben's insight"):
        r = self.ben.excerpt({"op": "create", "participant": "G2", "workshop": "Interview1", "line": 2,
                              "start": 0, "end": 25, "codes": ["Community"], "memo": memo})
        return r["select"]

    def test_lost_and_changed_work_is_found_and_restored(self):
        before = self.p.take_snapshot("before Ben", "Ana")
        uid = self.ben_excerpt()
        self.ben.code({"op": "add", "parent": "", "name": "Ben's code", "description": "Ben wrote this."})
        self.assertEqual(self.items(), {})
        # someone restores an old snapshot: Ben's excerpt and code are gone from the project
        self.p.restore_snapshot(before, "Ana")
        self.p.build()
        found = self.items()
        self.assertEqual(found[f"x:G2/Interview1/{uid}"]["status"], "missing")
        self.assertEqual(found["c:Ben's code"]["status"], "missing")
        # restore everything, then check it is back exactly
        res = self.ben.restore_backup(list(found))
        self.assertEqual(res["restored"], 2)
        self.assertEqual(self.items(), {})
        self.assertIn("Ben's code", self.p.code_paths())
        # the restore itself can be undone
        self.ben.undo()
        self.assertEqual(len(self.items()), 2)

    def test_replace_from_a_shared_file_is_caught(self):
        from qco.share import apply_update
        sent = export_bytes(self.p, "Ana")  # Ana's copy, from before Ben's work
        uid = self.ben_excerpt()
        apply_update(self.p, sent, {"c:G2/Interview1": "replace"}, "Ben")
        self.p.build()
        self.assertEqual(self.items()[f"x:G2/Interview1/{uid}"]["status"], "missing")
        self.ben.restore_backup([f"x:G2/Interview1/{uid}"])
        self.assertEqual(self.items(), {})

    def test_changed_by_someone_else_and_dismiss(self):
        uid = self.ben_excerpt()
        ex = [e for e in self.p.coding("G2")["sessions"]["Interview1"] if e["id"] == uid][0]
        Editor(self.p, "Ana").excerpt({"op": "update", "participant": "G2", "workshop": "Interview1", "id": uid,
                                       "expect": None, "line": 2, "start": 0, "end": 25, "codes": ex["codes"],
                                       "memo": "Ana rewrote this"})
        item = self.items()[f"x:G2/Interview1/{uid}"]
        self.assertEqual((item["status"], item["by"], item["mine"]["memo"]), ("changed", "Ana", "Ben's insight"))
        self.ben.journal.write([{"kind": "dismiss", "dismiss": self.ben.journal.latest()[item["key"]]["rid"]}])
        self.assertEqual(self.items(), {})
        # a later edit by Ben is protected again
        self.ben.excerpt({"op": "update", "participant": "G2", "workshop": "Interview1", "id": uid, "expect": None,
                          "line": 2, "start": 0, "end": 25, "codes": ex["codes"], "memo": "Ben again"})
        self.assertEqual(self.items(), {})
        Editor(self.p, "Ana").excerpt({"op": "delete", "participant": "G2", "workshop": "Interview1", "id": uid, "expect": None})
        self.assertEqual(self.items()[f"x:G2/Interview1/{uid}"]["status"], "missing")

    def test_own_deletions_undos_and_others_renames_are_not_losses(self):
        uid = self.ben_excerpt()
        self.ben.excerpt({"op": "delete", "participant": "G2", "workshop": "Interview1", "id": uid, "expect": None})
        self.ben_excerpt("made then undone")
        self.ben.undo()
        uid2 = self.ben_excerpt("kept")
        Editor(self.p, "Ana").code({"op": "rename", "path": "Community", "name": "Belonging"})
        self.assertEqual(self.items(), {})
        self.assertEqual([e["codes"] for e in self.p.coding("G2")["sessions"]["Interview1"] if e["id"] == uid2],
                         [["Belonging"]])

    def test_survives_deleting_the_project_folder(self):
        uid = self.ben_excerpt()
        data = export_bytes(self.p)
        pid = self.p.project_id
        sent = export_bytes(Project(SAMPLE_COPY(self.tmp, pid)))  # the project as it was before Ben's work
        shutil.rmtree(self.p.root)
        q, _ = import_bytes(sent, Path(self.tmp) / "again")
        from qco.backup import check
        found = {i["key"]: i for i in check(q, self.ben.journal)}
        self.assertEqual(found[f"x:G2/Interview1/{uid}"]["status"], "missing")
        Editor(q, "Ben", self.ben.journal).restore_backup(list(found))
        self.assertIn(uid, [e["id"] for e in q.coding("G2")["sessions"]["Interview1"]])
        self.assertTrue(data)


def SAMPLE_COPY(tmp, project_id):
    dst = Path(tmp) / "pristine"
    shutil.copytree(SAMPLE, dst, ignore=shutil.ignore_patterns(".qco"))
    meta = json.loads((dst / "qco-project.json").read_text())
    meta["id"] = project_id
    (dst / "qco-project.json").write_text(json.dumps(meta))
    return dst


class TestSecurity(Base):
    """Other websites open in the browser must not be able to use QCo."""

    def test_foreign_requests_are_refused(self):
        import urllib.error
        from qco.server import App, serve
        app = App()
        app.open(self.p.root)
        srv = serve(app, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        planted = Path(self.tmp) / "planted"

        def status(path, body=None, headers=None):
            req = urllib.request.Request(base + path, body, headers or {})
            try:
                return urllib.request.urlopen(req).status
            except urllib.error.HTTPError as e:
                return e.code
        try:
            body = json.dumps({"path": str(planted), "name": "x"}).encode()
            # a hidden form on another site: plain text, no QCo header
            self.assertEqual(status("/api/project/new", body, {"Content-Type": "text/plain"}), 403)
            # a script on another site that adds the header anyway (the browser would have asked first)
            self.assertEqual(status("/api/project/new", body, {"X-QCo": "1", "Origin": "https://evil.example"}), 403)
            self.assertFalse(planted.exists())
            # DNS rebinding: the request reaches 127.0.0.1 but names another host
            self.assertEqual(status("/data/index.json", headers={"Host": "evil.example"}), 403)
            # QCo's own page still works
            self.assertEqual(status("/data/index.json"), 200)
            self.assertEqual(status("/api/rebuild", b"{}", {"X-QCo": "1", "Origin": base}), 200)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_declared_sessions_keep_unused_codes_out(self):
        from qco.search import CodeIndex
        cb = self.p.codebook()
        cb["codes"].append({"code": "Probe reactions", "sessions": ["Interview2"],
                            "children": [{"code": "Useful probe"}]})
        (self.p.root / "codebook.json").write_text(json.dumps(cb))
        self.p.build()
        ix = CodeIndex(self.p.cache)
        in1 = [r["path"] for r in ix.search("useful probe", "", [], 20, None, "Interview1")]
        in2 = [r["path"] for r in ix.search("useful probe", "", [], 20, None, "Interview2")]
        self.assertNotIn("Probe reactions > Useful probe", in1)
        self.assertIn("Probe reactions > Useful probe", in2)


class TestServer(Base):
    def test_http_flow(self):
        from qco.server import App, serve
        app = App()
        srv = serve(app, 0)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"

        def post(path, body):
            req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json", "X-QCo": "1"})
            return json.loads(urllib.request.urlopen(req).read())

        try:
            self.assertIsNone(json.loads(urllib.request.urlopen(base + "/api/status").read())["project"])
            post("/api/prefs", {"name": "Ana"})
            s = post("/api/project/open", {"path": str(self.p.root)})
            self.assertEqual(s["project"]["name"], "Community garden (sample)")
            index = json.loads(urllib.request.urlopen(base + "/data/index.json").read())
            self.assertEqual(len(index), 3)
            page = urllib.request.urlopen(base + "/").read().decode()
            self.assertIn("project.js?v=", page)
            res = post("/api/codesearch", {"q": "schedule"})
            self.assertTrue(res["results"] and res["results"][0]["path"].startswith("Coordination"))
            data = urllib.request.urlopen(base + "/api/share").read()
            self.assertIn("qco-share.json", zipfile.ZipFile(io.BytesIO(data)).namelist())
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(base + "/data/../../qco-project.json")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
