"""Code search for the editor.

Finds codes by meaning, not only by exact name. Each code is described by:
  * its name and the names of its parent codes (matched on character
    fragments, so typos and partial words still match);
  * its description in the codebook;
  * the excerpts and memos already coded with it (its "evidence").
A query is scored against all three. When an excerpt is open, codes used on
similar excerpts are suggested as well.

When a session is given, codes that belong only to other sessions are never
returned, and suggestions and examples come only from excerpts of the same
session. A code belongs to the sessions where it was applied. A code never applied itself follows the codes beneath it, and if none
of those was applied either, its nearest parent.

The index is rebuilt automatically whenever the project's cache changes.
scikit-learn is optional. Without it, a simpler word-matching search is used.
"""
import json
import re
import threading
from pathlib import Path

try:
    import numpy as np
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
    HAVE_SKLEARN = True
except ImportError:  # the fallback below is used instead
    HAVE_SKLEARN = False
    ENGLISH_STOP_WORDS = frozenset("a an and are as at be but by for from has have i in is it its of on or that the this to was we were with you".split())

STOP = set(ENGLISH_STOP_WORDS) | {"like", "know", "yeah", "just", "really", "think", "um", "uh", "okay", "kind", "sort", "thing", "things", "gonna", "mean"}
SUFFIXES = ("ational", "ations", "ation", "ments", "ment", "ings", "ing", "ness", "ities", "ity",
            "ers", "er", "ies", "es", "ed", "ly", "s")


def stem(w):
    for suf in SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def words(text):
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1]


def _cos(matrix, vec):
    return np.asarray((matrix @ vec.T).todense()).ravel()


class CodeIndex:
    def __init__(self, cache_dir):
        self.cache = Path(cache_dir)
        self.stamp = None
        self.lock = threading.Lock()

    def _sources(self):
        files = [self.cache / "codebook.json"] + sorted((self.cache / "files").rglob("*.json"))
        return files, tuple((str(f), int(f.stat().st_mtime_ns)) for f in files)

    def ensure(self):
        with self.lock:
            files, stamp = self._sources()
            if stamp != self.stamp:
                self._build(files)
                self.stamp = stamp

    def _build(self, files):
        tree = json.loads(files[0].read_text(encoding="utf-8"))
        self.codes = []  # dicts: path, name, desc, depth, sessions

        # A code may say which sessions it belongs to ("sessions": ["W2"]); codes
        # beneath it inherit that unless they say otherwise.
        def walk(nodes, prefix, declared):
            for n in nodes:
                p = prefix + [n["code"]]
                own = n.get("sessions")
                mine = {str(x) for x in own} if isinstance(own, list) and own else declared
                self.codes.append({"path": " > ".join(p), "name": n["code"],
                                   "desc": n.get("description", ""), "depth": len(p), "sessions": mine})
                walk(n.get("children", []), p, mine)
        walk(tree, [], set())
        pos = {c["path"]: i for i, c in enumerate(self.codes)}

        self.excerpts = []  # dicts: text, memo, codes (indices)
        for f in files[1:]:
            d = json.loads(f.read_text(encoding="utf-8"))
            for e in d["excerpts"]:
                idx = [pos[c] for c in e["codes"] if c in pos]
                if idx:
                    self.excerpts.append({"text": e["text"], "memo": e.get("memo", ""), "codes": idx,
                                          "where": f"{d['participant']} {d['workshop']}",
                                          "wk": d["workshop"],
                                          "participant": e["speaker"] in d.get("participant_speakers", [d["participant_speaker"]])})
        self.by_code = [[] for _ in self.codes]
        for j, e in enumerate(self.excerpts):
            for i in e["codes"]:
                self.by_code[i].append(j)
        self.count = [len(x) for x in self.by_code]
        # The sessions a code belongs to: where it was applied. A code never
        # applied itself uses its branch (where codes beneath it were applied),
        # then its nearest parent's. Sessions declared in the codebook are always
        # added. A code with neither uses nor a declaration belongs everywhere.
        own = {c["path"]: {self.excerpts[j]["wk"] for j in js} for c, js in zip(self.codes, self.by_code)}
        branch = {path: set() for path in own}
        for path, wks in own.items():
            parts = path.split(" > ")
            for k in range(1, len(parts) + 1):
                branch[" > ".join(parts[:k])] |= wks
        self.used_in = []
        for c in self.codes:
            parts = c["path"].split(" > ")
            wks = own[c["path"]]
            for k in range(len(parts), 0, -1):
                if wks:
                    break
                wks = branch[" > ".join(parts[:k])]
            self.used_in.append(set(wks) | c["sessions"])

        self.vectors = False
        if not HAVE_SKLEARN or not self.codes:
            return
        names = [c["name"] for c in self.codes]
        paths = [c["path"].replace(" > ", " ") for c in self.codes]
        descs = [f'{c["name"]} {c["desc"]}' for c in self.codes]
        # memos are short summaries written by the coder, so they count twice
        evidence = [" ".join(f'{self.excerpts[j]["memo"]} {self.excerpts[j]["memo"]} {self.excerpts[j]["text"]}'
                             for j in self.by_code[i]) for i in range(len(self.codes))]
        ex_docs = [f'{e["memo"]} {e["text"]}' for e in self.excerpts]

        try:
            self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True).fit(names + paths)
            self.N = self.char.transform(names)
            self.P = self.char.transform(paths)
            self.word = TfidfVectorizer(analyzer=words, sublinear_tf=True, min_df=1).fit(evidence + descs + ex_docs)
            self.D = self.word.transform(descs)
            self.E = self.word.transform(evidence)
            self.X = self.word.transform(ex_docs)
        except ValueError:  # e.g. too little text to build a vocabulary yet
            return
        self.vectors = True

    # ------------------------------------------------------------------
    def search(self, query="", context="", exclude=(), limit=12, scope=None, workshop=None):
        """scope: a code path. Only that code and the codes beneath it are returned.
        workshop: a session name. Codes used only in other sessions are left out."""
        self.ensure()
        if not self.codes:
            return []
        if not self.vectors:
            return self._simple(query, context, exclude, limit, scope, workshop)
        # codes this workshop may see: used in it, or not used anywhere yet
        allowed = np.array([not workshop or not u or workshop in u for u in self.used_in])
        same_wk = [not workshop or e["wk"] == workshop for e in self.excerpts]
        q = (query or "").strip()
        n = len(self.codes)
        score = np.zeros(n)
        parts = {}
        ex_sim = None
        if q:
            qc = self.char.transform([q])
            qw = self.word.transform([q])
            s_name, s_path = _cos(self.N, qc), _cos(self.P, qc)
            s_desc = _cos(self.D, qw)
            s_ev = _cos(self.E, qw)
            if s_ev.max() > 0:
                s_ev = s_ev / s_ev.max()
            ql = q.lower()
            toks = re.findall(r"[a-z0-9]+", ql)
            bonus = np.array([
                0.35 if ql in c["name"].lower()
                else 0.2 if toks and all(any(w.startswith(t) for w in re.findall(r"[a-z0-9]+", c["name"].lower())) for t in toks)
                else 0.0
                for c in self.codes])
            score = 0.35 * s_name + 0.15 * s_path + 0.2 * s_desc + 0.3 * s_ev + bonus
            parts = {"name": s_name + bonus, "path": s_path, "desc": s_desc, "ev": s_ev}
            ex_sim = _cos(self.X, qw)

        ctx = np.zeros(n)
        if context and context.strip():
            cw = self.word.transform([context])
            sims = _cos(self.X, cw)
            order = np.argsort(-sims)
            taken = 0
            for j in order:
                if sims[j] <= 0 or taken >= 40:
                    break
                if sims[j] > 0.98 or not same_wk[j]:  # the excerpt itself, or another workshop
                    continue
                for i in self.excerpts[j]["codes"]:
                    ctx[i] += sims[j]
                taken += 1
            if ctx.max() > 0:
                ctx = ctx / ctx.max()
            if ex_sim is None:
                ex_sim = sims
            score = score + (0.2 * ctx * (score > 0.15) if q else ctx)  # context only reorders real matches

        score = np.where(allowed, score, 0.0)
        if scope:
            inside = np.array([c["path"] == scope or c["path"].startswith(scope + " > ") for c in self.codes]) & allowed
            if not (score[inside] > 0.03).any():
                # nothing to rank by: list the branch in codebook order
                score = np.where(inside, 0.05 - np.arange(n) * 1e-5, 0.0)
            score = np.where(inside, np.maximum(score, 0.031), 0.0)
            limit = max(limit, 40)

        excl = set(exclude)
        order = np.argsort(-score)
        out = []
        for i in order:
            if score[i] <= 0.03 or len(out) >= limit:
                break
            c = self.codes[i]
            if c["path"] in excl:
                continue
            why = []
            if parts:
                if parts["name"][i] >= 0.35:
                    why.append("name")
                elif parts["path"][i] >= 0.3:
                    why.append("parent code")
                if parts["desc"][i] >= 0.12:
                    why.append("description")
                if parts["ev"][i] >= 0.35:
                    why.append("similar coded excerpts")
            if ctx[i] >= 0.25:
                why.append("used on excerpts like this one")
            example = None
            mine = [k for k in self.by_code[i] if same_wk[k]]
            if ex_sim is not None and mine:
                # prefer the participant's words over a researcher's question
                j = max(mine, key=lambda k: (ex_sim[k] > 0 and self.excerpts[k]["participant"], ex_sim[k]))
                if ex_sim[j] > 0:
                    e = self.excerpts[j]
                    example = {"text": e["text"][:220] + ("…" if len(e["text"]) > 220 else ""), "where": e["where"]}
            out.append({"path": c["path"], "score": round(float(score[i]), 3), "why": why,
                        "description": c["desc"], "count": int(self.count[i]), "example": example})
        return out

    # ------------------------------------------------------------------
    def _simple(self, query, context, exclude, limit, scope, workshop):
        """Word matching on names, paths, descriptions and coded excerpts.
        Used when scikit-learn is not installed."""
        q = set(words(query or ""))
        ctx = set(words(context or ""))
        ql = (query or "").strip().lower()
        excl = set(exclude)
        scored = []
        for i, c in enumerate(self.codes):
            if c["path"] in excl:
                continue
            if scope and not (c["path"] == scope or c["path"].startswith(scope + " > ")):
                continue
            if workshop and self.used_in[i] and workshop not in self.used_in[i]:
                continue
            ev = set()
            for j in self.by_code[i]:
                ev |= set(words(self.excerpts[j]["memo"] + " " + self.excerpts[j]["text"]))
            name_w = set(words(c["path"].replace(" > ", " ")))
            score, why = 0.0, []
            if ql and ql in c["name"].lower():
                score += 1.0; why.append("name")
            if q:
                if q & name_w:
                    score += 0.6 * len(q & name_w) / len(q); why.append("name" if "name" not in why else "parent code")
                if q & set(words(c["desc"])):
                    score += 0.3 * len(q & set(words(c["desc"]))) / len(q); why.append("description")
                if q & ev:
                    score += 0.3 * len(q & ev) / len(q); why.append("similar coded excerpts")
            elif ctx and ev:
                overlap = len(ctx & ev) / (len(ctx) ** 0.5 * len(ev) ** 0.5)
                if overlap > 0:
                    score += overlap; why.append("used on excerpts like this one")
            elif scope:
                score = 0.05 - i * 1e-5
            if score > 0:
                scored.append((score, i, list(dict.fromkeys(why))))
        scored.sort(key=lambda t: -t[0])
        out = []
        for score, i, why in scored[:max(limit, 40 if scope else limit)]:
            c = self.codes[i]
            out.append({"path": c["path"], "score": round(score, 3), "why": why, "description": c["desc"],
                        "count": self.count[i], "example": None})
        return out
