// QCo views that work across all files: Transcripts, Across participants, Codebook, Code excerpts.
// Uses helpers from viewer.js ($, el, leaf, state, colorFor, api, toast, findNode, ...).

const mstate = { w: "", participantOnly: true, hideUnused: true, order: "tree", q: "", collapsed: new Set(), sel: null };
const cbstate = { sel: null, q: "", collapsed: new Set(), mergeTarget: null, action: null };
const pnum = (p) => parseInt(String(p).replace(/\D/g, ""), 10) || 0;
const ancestors = (path) => { const parts = path.split(" > "); return parts.map((_, i) => parts.slice(0, i + 1).join(" > ")); };
const prettyPath = (path) => path.split(" > ").join(" › ");

// ---------- data from every file ----------
async function loadAll() {
  if (state.all && !state.allStale) return state.all;
  const index = await getJSON("data/index.json");
  const files = await Promise.all(index.map((f) => getJSON(f.file).then((d) => ({ ...d, file: f.file }))));
  state.all = files;
  state.allStale = false;
  return files;
}

// every excerpt in every file, flattened, with its file, participant and speaker role
function allExcerpts(files, { w = "", participantOnly = false } = {}) {
  const out = [];
  for (const d of files) {
    if (w && d.workshop !== w) continue;
    for (const e of d.excerpts) {
      const isP = isPart(d, e.speaker);
      if (participantOnly && !isP) continue;
      out.push({ ...e, participant: d.participant, workshop: d.workshop, file: d.file, isParticipant: isP,
        role: d.speaker_roles[e.speaker] || e.speaker });
    }
  }
  return out;
}

function participantsOf(files) {
  return [...new Set(files.map((d) => d.participant))].sort((a, b) => pnum(a) - pnum(b) || a.localeCompare(b));
}

// map: code path -> participant -> excerpts (a code counts the excerpts of its child codes too, once each)
function tally(excerpts) {
  const m = new Map();
  for (const e of excerpts) {
    const nodes = new Set(e.codes.flatMap(ancestors));
    for (const p of nodes) {
      if (!m.has(p)) m.set(p, new Map());
      const row = m.get(p);
      if (!row.has(e.participant)) row.set(e.participant, []);
      row.get(e.participant).push(e);
    }
  }
  return m;
}

function treeRows(collapsed) {
  const rows = [];
  const walk = (nodes, prefix, depth, hidden) => {
    for (const n of nodes) {
      const path = prefix ? `${prefix} > ${n.code}` : n.code;
      const kids = n.children || [];
      rows.push({ path, depth, hasKids: kids.length > 0, hidden });
      walk(kids, path, depth + 1, hidden || collapsed.has(path));
    }
  };
  walk(state.codebook, "", 0, false);
  return rows;
}

// ---------- Across participants ----------
async function showMatrix() {
  $("matrix").replaceChildren();
  $("matrixWrap").classList.add("loading");
  const files = await loadAll();
  $("matrixWrap").classList.remove("loading");
  drawMatrix(files);
  drawMatrixDetail(files);
}

function drawMatrix(files) {
  const people = participantsOf(files);
  const exs = allExcerpts(files, { w: mstate.w, participantOnly: mstate.participantOnly });
  const t = tally(exs);
  const total = (p) => new Set([...(t.get(p) || new Map()).values()].flat().map((e) => e.file + e.id)).size;
  const breadth = (p) => (t.get(p) || new Map()).size;
  const q = mstate.q.toLowerCase();

  let rows = treeRows(mstate.collapsed);
  if (mstate.hideUnused) rows = rows.filter((r) => total(r.path) > 0);
  if (q) {
    const hit = new Set(rows.filter((r) => r.path.toLowerCase().includes(q)).flatMap((r) => ancestors(r.path)));
    rows = rows.filter((r) => hit.has(r.path));
  }
  const flat = mstate.order !== "tree";
  if (flat) {
    rows = rows.map((r) => ({ ...r, hidden: false, depth: 0 }));
    const key = mstate.order === "people" ? (r) => [breadth(r.path), total(r.path)] : (r) => [total(r.path), breadth(r.path)];
    rows.sort((a, b) => { const x = key(a), y = key(b); return y[0] - x[0] || y[1] - x[1]; });
  } else if (!q) rows = rows.filter((r) => !r.hidden);

  let max = 1;
  for (const r of rows) if (!r.hasKids || flat) for (const p of people) max = Math.max(max, (t.get(r.path)?.get(p) || []).length);

  const table = $("matrix");
  table.replaceChildren();
  const head = el("tr");
  head.appendChild(el("th", "codeCol", `Code (${rows.length})`));
  for (const p of people) head.appendChild(el("th", "num", p));
  head.appendChild(el("th", "num sum", "Total"));
  const ph = el("th", "num sum", "People");
  ph.title = "Number of participants with at least one excerpt";
  head.appendChild(ph);
  const thead = el("thead");
  thead.appendChild(head);
  table.appendChild(thead);

  const tbody = el("tbody");
  for (const r of rows) {
    const tr = el("tr", r.depth === 0 && !flat ? "top" : "");
    if (mstate.sel && mstate.sel.path === r.path) tr.classList.add("selRow");
    const th = el("th", "codeCol");
    const lab = el("div", "mLabel");
    lab.style.paddingLeft = `${r.depth * 14}px`;
    const tw = el("span", "twisty", !flat && r.hasKids ? (mstate.collapsed.has(r.path) ? "▸" : "▾") : "");
    tw.onclick = (e) => {
      e.stopPropagation();
      mstate.collapsed.has(r.path) ? mstate.collapsed.delete(r.path) : mstate.collapsed.add(r.path);
      drawMatrix(files);
    };
    lab.appendChild(tw);
    const sw = el("span", "swatch");
    sw.style.background = colorFor(r.path).bg;
    lab.appendChild(sw);
    const name = el("span", "mName");
    name.appendChild(el("span", null, leaf(r.path)));
    if (flat && r.path.includes(" > ")) name.appendChild(el("span", "mPath", prettyPath(r.path.split(" > ").slice(0, -1).join(" > "))));
    lab.appendChild(name);
    th.appendChild(lab);
    th.title = prettyPath(r.path);
    th.onclick = () => { mstate.sel = { path: r.path, pid: null }; drawMatrix(files); drawMatrixDetail(files); };
    tr.appendChild(th);
    for (const p of people) {
      const n = (t.get(r.path)?.get(p) || []).length;
      const td = el("td", "num cell", n ? String(n) : "");
      if (n) {
        td.style.background = `color-mix(in srgb, var(--accent) ${Math.round(8 + 55 * Math.sqrt(Math.min(n, max) / max))}%, transparent)`;
        td.title = `${leaf(r.path)} · ${p}: ${n} excerpt${n === 1 ? "" : "s"}`;
        td.onclick = () => { mstate.sel = { path: r.path, pid: p }; drawMatrix(files); drawMatrixDetail(files); };
      }
      if (mstate.sel && mstate.sel.path === r.path && mstate.sel.pid === p) td.classList.add("selCell");
      tr.appendChild(td);
    }
    tr.appendChild(el("td", "num sum", String(total(r.path) || "")));
    tr.appendChild(el("td", "num sum", String(breadth(r.path) || "")));
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  state.matrixRows = { rows, people, t, total, breadth };
}

function filterNote() {
  const parts = [mstate.w ? `${mstate.w} only` : "all sessions", mstate.participantOnly ? "participant turns only" : "all turns"];
  return parts.join(", ");
}

function selectedExcerpts(files) {
  if (!mstate.sel) return [];
  const exs = allExcerpts(files, { w: mstate.w, participantOnly: mstate.participantOnly });
  const p = mstate.sel.path;
  return exs.filter((e) => (!mstate.sel.pid || e.participant === mstate.sel.pid)
    && e.codes.some((c) => c === p || c.startsWith(p + " > ")))
    .sort((a, b) => pnum(a.participant) - pnum(b.participant) || a.workshop.localeCompare(b.workshop) || a.line - b.line);
}

function drawMatrixDetail(files) {
  const box = $("mDetail");
  box.replaceChildren();
  if (!mstate.sel) {
    box.appendChild(el("p", "hint", "Click a code to see its excerpts from every participant. Click a number to see one participant's excerpts."));
    return;
  }
  const list = selectedExcerpts(files);
  const people = new Set(list.map((e) => e.participant));
  box.appendChild(el("h2", null, leaf(mstate.sel.path) + (mstate.sel.pid ? ` · ${mstate.sel.pid}` : "")));
  box.appendChild(el("div", "mPath", prettyPath(mstate.sel.path)));
  box.appendChild(el("p", "tip", `${list.length} excerpt${list.length === 1 ? "" : "s"} from ${people.size} participant${people.size === 1 ? "" : "s"} (${filterNote()}). Excerpts with a more specific code under this one are included.`));
  const actions = el("div", "actions");
  const md = el("button", null, "Export Markdown");
  md.onclick = () => exportExcerpts(list, "md");
  const csv = el("button", null, "Export CSV");
  csv.onclick = () => exportExcerpts(list, "csv");
  if (!list.length) { md.disabled = csv.disabled = true; }
  actions.append(md, csv);
  if (mstate.sel.pid) {
    const all = el("button", "link", "Show all participants");
    all.onclick = () => { mstate.sel = { path: mstate.sel.path, pid: null }; drawMatrix(files); drawMatrixDetail(files); };
    actions.appendChild(all);
  }
  box.appendChild(actions);

  let last = null;
  for (const e of list) {
    const key = `${e.participant} · ${e.workshop}`;
    if (key !== last) { box.appendChild(el("h3", null, key)); last = key; }
    const card = el("div", "card");
    const meta = el("div", "meta");
    meta.appendChild(el("span", null, `line ${e.line} · ${e.time.split(" - ")[0]}${e.isParticipant ? "" : " · " + e.role}`));
    const open = el("button", "link", "Open in Coding");
    open.onclick = () => openExcerpt(e.file, e.id);
    meta.appendChild(open);
    card.appendChild(meta);
    card.appendChild(el("div", "quote", e.text));
    const cs = chips(e.codes);
    [...cs.children].forEach((chip, k) => {
      chip.title = `Show ${prettyPath(e.codes[k])} across participants`;
      chip.onclick = () => { mstate.sel = { path: e.codes[k], pid: null }; drawMatrix(files); drawMatrixDetail(files); };
    });
    card.appendChild(cs);
    if (e.memo) card.appendChild(el("div", "memo", e.memo));
    { const at = attribution(e); if (at) card.appendChild(at); }
    box.appendChild(card);
  }
}

async function openExcerpt(file, id) {
  if (state.file !== file && !confirmDiscard()) return;
  switchTab("coding");
  $("fileSelect").value = file;
  history.replaceState(null, "", "#" + file);
  if (state.file !== file) await load(file, id);
  else select(id);
  state.scrollToSelected = true;
  if (state.mode !== "transcript") setMode("transcript"); else render();
}

// ---------- export ----------
function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = el("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const slug = (s) => s.replace(/[^A-Za-z0-9]+/g, "_").replace(/^_|_$/g, "");
const csvCell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;

// meta: the code, participant and filter description; defaults to the Across participants tab
function exportExcerpts(list, fmt, meta = { path: mstate.sel.path, pid: mstate.sel.pid, note: filterNote() }) {
  const sel = meta;
  const base = `QCo_${slug(leaf(sel.path))}${sel.pid ? "_" + sel.pid : ""}`;
  if (fmt === "csv") {
    const rows = [["participant", "workshop", "line", "time", "speaker", "excerpt", "codes", "memo"]];
    for (const e of list) rows.push([e.participant, e.workshop, e.line, e.time.split(" - ")[0], e.role, e.text, e.codes.join("; "), e.memo]);
    download(base + ".csv", rows.map((r) => r.map(csvCell).join(",")).join("\r\n") + "\r\n", "text/csv");
  } else {
    const people = new Set(list.map((e) => e.participant));
    const out = [`# ${leaf(sel.path)}${sel.pid ? ` (${sel.pid})` : ""}`, "",
      `Code: ${prettyPath(sel.path)}`, "",
      `${list.length} excerpt${list.length === 1 ? "" : "s"} from ${people.size} participant${people.size === 1 ? "" : "s"} (${meta.note}). Exported from QCo on ${new Date().toISOString().slice(0, 10)}.`, ""];
    let last = null;
    for (const e of list) {
      if (e.participant !== last) { out.push(`## ${e.participant}`, ""); last = e.participant; }
      out.push(`**${e.workshop}, line ${e.line}** (${e.time.split(" - ")[0]}${e.isParticipant ? "" : ", " + e.role})`, "");
      out.push(...e.text.split("\n").map((l) => "> " + l), "");
      out.push(`Codes: ${e.codes.map(leaf).join("; ")}`);
      if (e.memo) out.push(`Memo: ${e.memo}`);
      out.push("");
    }
    download(base + ".md", out.join("\n"), "text/markdown");
  }
  toast(`Exported ${list.length} excerpts.`, "ok");
}

function exportTable() {
  const m = state.matrixRows;
  if (!m) return;
  const rows = [["code", "path", ...m.people, "total", "participants"]];
  for (const r of m.rows) rows.push([leaf(r.path), r.path, ...m.people.map((p) => (m.t.get(r.path)?.get(p) || []).length), m.total(r.path), m.breadth(r.path)]);
  const name = `QCo_codes_by_participant_${mstate.w || "all_sessions"}${mstate.participantOnly ? "" : "_all_turns"}.csv`;
  download(name, rows.map((r) => r.map(csvCell).join(",")).join("\r\n") + "\r\n", "text/csv");
  toast("Exported the table.", "ok");
}

// ---------- Codebook ----------
function openInCodebook(path) {
  cbstate.sel = path;
  cbstate.mergeTarget = null;
  cbstate.action = null;
  for (const a of ancestors(path).slice(0, -1)) cbstate.collapsed.delete(a);
  switchTab("codebook");
}

async function showCodebook() {
  const files = await loadAll();
  drawCbTree(files);
  drawCbDetail(files);
}

function cbCounts(files) {
  const exs = allExcerpts(files);
  const direct = new Map(), rolled = new Map(), people = new Map();
  for (const e of exs) {
    for (const c of e.codes) direct.set(c, (direct.get(c) || 0) + 1);
    for (const p of new Set(e.codes.flatMap(ancestors))) {
      rolled.set(p, (rolled.get(p) || 0) + 1);
      if (!people.has(p)) people.set(p, new Set());
      people.get(p).add(e.participant);
    }
  }
  return { direct, rolled, people };
}

function drawCbTree(files) {
  const { rolled } = cbCounts(files);
  const box = $("cbTree");
  const scroll = box.scrollTop;
  box.replaceChildren();
  const q = cbstate.q.toLowerCase();
  let rows = treeRows(cbstate.collapsed);
  if (q) {
    const hit = new Set(rows.filter((r) => r.path.toLowerCase().includes(q)).flatMap((r) => ancestors(r.path)));
    rows = rows.filter((r) => hit.has(r.path));
  } else rows = rows.filter((r) => !r.hidden);
  for (const r of rows) {
    const row = el("div", "cbRow" + (cbstate.sel === r.path ? " selected" : "") + (rolled.get(r.path) ? "" : " unused"));
    row.style.paddingLeft = `${6 + r.depth * 14}px`;
    const tw = el("span", "twisty", r.hasKids ? (cbstate.collapsed.has(r.path) ? "▸" : "▾") : "");
    tw.onclick = (e) => {
      e.stopPropagation();
      cbstate.collapsed.has(r.path) ? cbstate.collapsed.delete(r.path) : cbstate.collapsed.add(r.path);
      drawCbTree(files);
    };
    row.appendChild(tw);
    const sw = el("span", "swatch");
    sw.style.background = colorFor(r.path).bg;
    row.appendChild(sw);
    row.appendChild(el("span", "label", leaf(r.path)));
    const n = findNode(r.path);
    if (n && n.added) row.appendChild(el("span", "badge-new", "new"));
    row.appendChild(el("span", "count", String(rolled.get(r.path) || "")));
    row.onclick = () => {
      if (cbstate.sel !== r.path) cbstate.action = null;
      cbstate.sel = r.path; cbstate.mergeTarget = null; drawCbTree(files); drawCbDetail(files);
    };
    row.ondblclick = () => { if (rolled.get(r.path)) openCodeExcerpts(r.path); };
    row.title = "Click to select. Double-click to view its excerpts.";
    box.appendChild(row);
  }
  box.scrollTop = scroll;
}

function field(label, input) {
  const l = el("label", "field");
  l.appendChild(el("span", null, label));
  l.appendChild(input);
  return l;
}

// The detail pane is a short summary of the code, a button that opens its
// excerpts in the Code excerpts tab, and one edit form at a time.
const CB_ACTIONS = [["describe", "Edit description"], ["rename", "Rename"], ["merge", "Merge"],
  ["child", "＋ Child code"], ["delete", "Delete"]];

function drawCbDetail(files) {
  const box = $("cbDetail");
  box.replaceChildren();
  const path = cbstate.sel;
  const node = path && findNode(path);
  if (!node) {
    box.appendChild(el("p", "hint", "Select a code to see its excerpts, or to edit it."));
    if (state.editable) box.appendChild(addChildSection(null, files));
    return;
  }
  const { direct, rolled, people } = cbCounts(files);
  const kids = node.children || [];
  const total = rolled.get(path) || 0;
  const who = (people.get(path) || new Set()).size;

  box.appendChild(el("h2", null, node.code));
  box.appendChild(el("div", "mPath", prettyPath(path)));
  box.appendChild(el("p", node.description ? "cbDesc" : "cbDesc none", node.description || "No description yet."));

  const facts = el("div", "cbFacts");
  const fact = (n, label) => { const f = el("div", "fact"); f.append(el("b", null, String(n)), el("span", null, label)); return f; };
  facts.append(fact(total, total === 1 ? "excerpt" : "excerpts"), fact(who, who === 1 ? "participant" : "participants"));
  if (kids.length) facts.append(fact(direct.get(path) || 0, "coded directly"));
  box.appendChild(facts);

  const view = el("button", "primary cbView", total ? `View ${total} excerpt${total === 1 ? "" : "s"} →` : "No excerpts yet");
  view.disabled = !total;
  view.onclick = () => openCodeExcerpts(path);
  box.appendChild(view);

  const hist = [];
  if (node.added) hist.push(`First seen in ${node.added}.`);
  if (node.created_by) hist.push(`<attr>Added by ${node.created_by}.`);
  if (node.edited_by) hist.push(`<attr>Last changed by ${node.edited_by}.`);
  if (node.previous_names) hist.push(`Previously named: ${node.previous_names.join(", ")}.`);
  if (node.merged_from) hist.push(`Merged into this code: ${node.merged_from.map(prettyPath).join("; ")}.`);
  const plain = hist.filter((h) => !h.startsWith("<attr>"));
  const byWhom = hist.filter((h) => h.startsWith("<attr>")).map((h) => h.slice(6));
  if (plain.length) box.appendChild(el("p", "tip", plain.join(" ")));
  if (byWhom.length) box.appendChild(el("p", "tip attr", byWhom.join(" ")));
  if (!state.editable) return;

  // one row of actions; only the chosen form is shown
  const bar = el("div", "cbActions");
  for (const [key, label] of CB_ACTIONS) {
    const b = el("button", (cbstate.action === key ? "active" : "") + (key === "delete" ? " danger" : ""), label);
    b.onclick = () => { cbstate.action = cbstate.action === key ? null : key; cbstate.mergeTarget = null; drawCbDetail(files); };
    bar.appendChild(b);
  }
  box.appendChild(bar);

  const act = cbstate.action;
  if (act === "describe") {
    const sec = el("section");
    const desc = el("textarea");
    desc.rows = 4;
    desc.value = node.description || "";
    const save = el("button", "primary", "Save description");
    save.onclick = () => codeOp({ op: "describe", path, description: desc.value }, "Description saved.");
    sec.append(desc, save);
    box.appendChild(sec);
    desc.focus();
  } else if (act === "rename") {
    const sec = el("section");
    const nm = el("input");
    nm.type = "text";
    nm.value = node.code;
    const rn = el("button", "primary", "Rename");
    rn.onclick = () => {
      const name = nm.value.trim();
      if (!name || name === node.code) { nm.focus(); return; }
      codeOp({ op: "rename", path, name }, `Renamed to “${name}”.`);
    };
    nm.onkeydown = (e) => { if (e.key === "Enter") rn.click(); };
    sec.append(nm, rn, el("p", "tip", "Every excerpt with this code keeps it under the new name. The old name is recorded in the codebook."));
    box.appendChild(sec);
    nm.focus();
    nm.select();
  } else if (act === "merge") {
    box.appendChild(mergeSection(path, node, direct, rolled));
  } else if (act === "child") {
    box.appendChild(addChildSection(path, files));
  } else if (act === "delete") {
    const sec = el("section");
    const used = total;
    const del = el("button", "danger", "Delete this code");
    del.disabled = used > 0 || kids.length > 0;
    sec.appendChild(el("p", "tip", kids.length ? "This code has child codes. Delete or move them first."
      : used ? `This code is used on ${used} excerpts. Remove it from them, or merge it into another code instead.`
        : "No excerpt uses this code, so it can be deleted. You can undo this."));
    del.onclick = () => {
      if (!confirm(`Delete the code “${node.code}”? You can undo this.`)) return;
      codeOp({ op: "delete", path }, "Code deleted.").then(() => { cbstate.sel = path.split(" > ").slice(0, -1).join(" > ") || null; cbstate.action = null; });
    };
    sec.appendChild(del);
    box.appendChild(sec);
  }
}

function mergeSection(path, node, direct, rolled) {
  const sec = el("section");
  sec.appendChild(el("p", "tip", "Use this when two codes mean the same thing. Every excerpt with this code gets the target code instead, and this code is removed. Its child codes move under the target."));
  const input = el("input");
  input.type = "search";
  input.placeholder = "Search for the target code…";
  const list = el("div", "pickList inline");
  const chosen = el("div", "mergeChoice");
  let seq = 0;
  const run = async () => {
    const my = ++seq;
    const r = await fetch("api/codesearch", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q: input.value, exclude: [path], limit: 8 }) });
    const j = await r.json();
    if (my !== seq) return;
    list.replaceChildren();
    for (const x of (j.results || []).filter((x) => !x.path.startsWith(path + " > "))) {
      const it = el("div", "pickItem");
      const sw = el("span", "swatch");
      sw.style.background = colorFor(x.path).bg;
      it.appendChild(sw);
      const t = el("div");
      t.appendChild(el("b", null, leaf(x.path)));
      t.appendChild(el("span", "path", prettyPath(x.path.split(" > ").slice(0, -1).join(" > "))));
      it.appendChild(t);
      it.onclick = () => { cbstate.mergeTarget = x.path; list.hidden = true; input.value = ""; drawChoice(); };
      list.appendChild(it);
    }
    list.hidden = !input.value.trim() || !list.children.length;
  };
  input.oninput = run;
  const drawChoice = () => {
    chosen.replaceChildren();
    const target = cbstate.mergeTarget;
    if (!target) return;
    const kids = (node.children || []).length;
    chosen.appendChild(el("p", null, `Merge “${node.code}” into “${leaf(target)}” (${prettyPath(target)}).`));
    chosen.appendChild(el("p", "tip", `${rolled.get(path) || 0} excerpts will change.` + (kids ? ` ${kids} child code${kids === 1 ? "" : "s"} will move under “${leaf(target)}”.` : "") + " You can undo this."));
    const go = el("button", "primary", "Merge");
    go.onclick = () => codeOp({ op: "merge", path, into: target }, `Merged into “${leaf(target)}”.`).then((ok) => { if (ok) cbstate.sel = target; });
    const cancel = el("button", null, "Cancel");
    cancel.onclick = () => { cbstate.mergeTarget = null; drawChoice(); };
    chosen.append(go, cancel);
  };
  sec.append(input, list, chosen);
  list.hidden = true;
  drawChoice();
  return sec;
}

function addChildSection(path, files) {
  const sec = el("section");
  if (!path) sec.appendChild(el("h3", null, "Add a top-level category"));
  const name = el("input");
  name.type = "text";
  const desc = el("textarea");
  desc.rows = 2;
  const added = el("input");
  added.type = "text";
  added.value = state.data ? `${state.data.participant} ${state.data.workshop}` : "";
  added.placeholder = "e.g. P3 Interview 2";
  sec.append(field("Name", name), field("Description (optional)", desc), field("First seen in", added));
  const go = el("button", "primary", "Add code");
  go.onclick = () => {
    if (!name.value.trim()) { name.focus(); return; }
    const full = path ? `${path} > ${name.value.trim()}` : name.value.trim();
    codeOp({ op: "add", parent: path, name: name.value, description: desc.value, added: added.value }, `Added “${name.value.trim()}”.`)
      .then((ok) => { if (ok) { cbstate.sel = full; cbstate.action = null; showCodebook(); } });
  };
  sec.appendChild(go);
  return sec;
}

// run a codebook change, then refresh every view
async function codeOp(body, msg) {
  try {
    const res = await api("api/code", body);
    // keep an unsaved excerpt in Coding pointing at the right codes
    const d = state.draft;
    if (d && res.mapping) {
      const keys = Object.keys(res.mapping).sort((a, b) => b.length - a.length);
      const move = (c) => { for (const k of keys) if (c === k || c.startsWith(k + " > ")) return res.mapping[k] + c.slice(k.length); return c; };
      d.codes = [...new Set(d.codes.map(move))];
      if (d.orig) d.orig.codes = [...new Set(d.orig.codes.map(move))];
    }
    if (body.op === "rename" && res.mapping && res.mapping[cbstate.sel]) cbstate.sel = res.mapping[cbstate.sel];
    cbstate.mergeTarget = null;
    state.allStale = true;
    state.codebook = await getJSON("codebook.json");
    await loadIndex();
    if (state.file) {
      if (isChanged(state.draft)) { renderTree(); render(); renderDetail(); }
      else await load(state.file, state.selected);
    }
    await showCodebook();
    toast(msg + (res.moved ? ` ${res.moved} excerpts updated.` : ""), "ok");
    return true;
  } catch (e) {
    toast(e.message, "error");
    return false;
  }
}

// ---------- Code excerpts ----------
// Every excerpt of one code. Starts with all participants; a strip of
// participant buttons narrows it to one person.
const xstate = { path: null, pid: "", w: "", children: true, participantOnly: false, q: "" };

function openCodeExcerpts(path) {
  if (xstate.path !== path) { xstate.pid = ""; xstate.q = ""; $("xSearch").value = ""; }
  xstate.path = path;
  switchTab("excerpts");
}

function codeExcerptList(files, pid = xstate.pid) {
  const p = xstate.path;
  const has = (c) => c === p || (xstate.children && c.startsWith(p + " > "));
  const q = xstate.q.toLowerCase();
  return allExcerpts(files, { w: xstate.w, participantOnly: xstate.participantOnly })
    .filter((e) => e.codes.some(has))
    .filter((e) => !pid || e.participant === pid)
    .filter((e) => !q || (e.text + " " + e.memo + " " + e.codes.join(" ")).toLowerCase().includes(q))
    .sort((a, b) => pnum(a.participant) - pnum(b.participant) || a.participant.localeCompare(b.participant)
      || a.workshop.localeCompare(b.workshop) || a.line - b.line || a.start - b.start);
}

function xNote() {
  const n = [xstate.w ? `${xstate.w} only` : "all sessions",
    xstate.participantOnly ? "participant turns only" : "all turns"];
  if (!xstate.children) n.push("this code only, not the codes beneath it");
  if (xstate.q) n.push(`search "${xstate.q}"`);
  return n.join(", ");
}

async function showCodeExcerpts() {
  const box = $("xBody");
  const files = await loadAll();
  box.replaceChildren();
  const path = xstate.path;
  const node = path && findNode(path);
  for (const id of ["xExportMd", "xExportCsv"]) $(id).disabled = !node;
  if (!node) {
    xstate.path = null;
    const p = el("div", "empty");
    p.appendChild(el("p", null, "No code chosen. In the Codebook tab, select a code and click “View excerpts”."));
    const go = el("button", "primary", "Go to the Codebook");
    go.onclick = () => switchTab("codebook");
    p.appendChild(go);
    box.appendChild(p);
    return;
  }
  const head = el("div", "xHead");
  const sw = el("span", "swatch");
  sw.style.background = colorFor(path).bg;
  const h = el("h2");
  h.append(sw, document.createTextNode(node.code));
  head.append(h, el("div", "mPath", prettyPath(path)));
  if (node.description) head.appendChild(el("p", "cbDesc", node.description));
  box.appendChild(head);

  // participant strip: All, then one button per participant with excerpts
  const everyone = codeExcerptList(files, "");
  const per = new Map();
  for (const e of everyone) per.set(e.participant, (per.get(e.participant) || 0) + 1);
  if (xstate.pid && !per.has(xstate.pid)) xstate.pid = "";
  const strip = el("div", "xPeople");
  const pick = (pid, label) => {
    const b = el("button", xstate.pid === pid ? "active" : null, label);
    b.onclick = () => { xstate.pid = pid; showCodeExcerpts(); };
    strip.appendChild(b);
  };
  pick("", `All participants (${everyone.length})`);
  for (const [pid, n] of [...per].sort((a, b) => pnum(a[0]) - pnum(b[0]) || a[0].localeCompare(b[0]))) pick(pid, `${pid} (${n})`);
  box.appendChild(strip);

  const list = xstate.pid ? everyone.filter((e) => e.participant === xstate.pid) : everyone;
  xstate.list = list;
  const people = new Set(list.map((e) => e.participant)).size;
  box.appendChild(el("p", "tip", `${list.length} excerpt${list.length === 1 ? "" : "s"} from ${people} participant${people === 1 ? "" : "s"} (${xNote()}). Click an excerpt to open it in its transcript.`));
  if (!list.length) { box.appendChild(el("p", "empty", "No excerpts match.")); return; }

  let group = null;
  for (const ex of list) {
    const key = `${ex.participant} · ${ex.workshop}`;
    if (key !== group) {
      group = key;
      const n = list.filter((e) => e.participant === ex.participant && e.workshop === ex.workshop).length;
      box.appendChild(el("h3", "groupHead", `${key} · ${n} excerpt${n === 1 ? "" : "s"}`));
    }
    const card = el("div", "card" + (ex.isParticipant ? "" : " researcherCard"));
    const meta = el("div", "meta");
    meta.appendChild(el("span", null, `line ${ex.line} · ${ex.role} · ${ex.time.split(" - ")[0]}`));
    meta.appendChild(el("span", "link", "Open in transcript →"));
    card.appendChild(meta);
    card.appendChild(el("div", "quote", ex.text));
    const cs = chips(ex.codes);
    [...cs.children].forEach((chip, i) => {
      chip.title = `${ex.codes[i].split(" > ").join(" → ")}\nClick to see this code's excerpts`;
      chip.onclick = (e) => { e.stopPropagation(); openCodeExcerpts(ex.codes[i]); };
    });
    card.appendChild(cs);
    if (ex.memo) card.appendChild(el("div", "memo", ex.memo));
    { const at = attribution(ex); if (at) card.appendChild(at); }
    card.onclick = () => openExcerpt(ex.file, ex.id);
    box.appendChild(card);
  }
}

function xExport(fmt) {
  if (!xstate.path || !xstate.list) return;
  exportExcerpts(xstate.list, fmt, { path: xstate.path, pid: xstate.pid || null, note: xNote() });
}

// ---------- Transcripts ----------
const tstate = { q: "", show: "all" };

async function showTranscripts() {
  let rows = state.transcripts && state.transcripts.length ? state.transcripts : null;
  if (!rows && state.editable) { try { rows = (await getJSON("api/transcripts")).files; } catch {} }
  if (!rows) {  // view-only page: only coded files are known
    rows = state.index.map((f) => ({ participant: f.participant, workshop: f.workshop, file: f.file, excerpts: f.excerpts,
      txt: `transcripts/${f.participant}/${f.workshop}.txt` }));
  }
  const coded = rows.filter((r) => r.file).length;
  $("tSummary").textContent = rows.length ? `${rows.length} transcripts: ${coded} coded, ${rows.length - coded} not coded yet.`
    : "No transcripts yet. Click “Add transcript”, or copy files into the project's transcripts folder and click “Reload”.";
  const q = tstate.q.toLowerCase();
  rows = rows.filter((r) => (!q || r.participant.toLowerCase().includes(q))
    && (tstate.show === "all" || (tstate.show === "coded") === !!r.file));

  const table = $("tTable");
  table.replaceChildren();
  const head = el("tr");
  const cols = [["Participant", ""], ["Session", ""], ["Status", ""], ["Excerpts", "num"],
    ["Participant words", "num"], ["Turns", "num"], ["File", ""], ["", ""]];
  for (const [label, cls, tip] of cols) { const th = el("th", cls, label); if (tip) th.title = tip; head.appendChild(th); }
  const thead = el("thead");
  thead.appendChild(head);
  table.appendChild(thead);
  const tbody = el("tbody");
  for (const r of rows) {
    const tr = el("tr", r.file ? "" : "todo");
    tr.appendChild(el("td", "pid", r.participant));
    tr.appendChild(el("td", null, r.workshop));
    const st = el("td");
    st.appendChild(el("span", "status " + (r.error ? "bad" : r.file ? "done" : "open"), r.error ? "Cannot read" : r.file ? "Coded" : "Not coded yet"));
    if (r.error) st.title = r.error;
    tr.appendChild(st);
    tr.appendChild(el("td", "num", r.file ? String(r.excerpts) : ""));
    tr.appendChild(el("td", "num", r.participant_words != null ? r.participant_words.toLocaleString() : ""));
    tr.appendChild(el("td", "num", r.turns != null ? String(r.turns) : ""));
    tr.appendChild(el("td", "path", r.txt));
    const go = el("td");
    const b = el("button", r.file ? "" : "primary", r.file ? "Open" : "Start coding");
    b.onclick = (e) => { e.stopPropagation(); openTranscript(r); };
    b.disabled = !!r.error;
    go.appendChild(b);
    tr.appendChild(go);
    tr.onclick = () => { if (r.error) toast(r.error, "error"); else openTranscript(r); };
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  if (!rows.length) table.appendChild(el("caption", "empty", "No transcript matches."));
}

async function openTranscript(r) {
  const target = r.file || `transcript:${r.participant}/${r.workshop}`;
  if (target !== state.file && !confirmDiscard()) return;
  switchTab("coding");
  if (target !== state.file) await load(target);
  if (!r.file) toast("This transcript has no coding yet. Select text in a turn and choose “New excerpt” to start.");
}

// ---------- wiring ----------
// session filter buttons: "All sessions" plus one per session name in the project
function fillSessionButtons() {
  for (const [id, st, show] of [["mWorkshop", mstate, () => showMatrix()], ["xWorkshop", xstate, () => showCodeExcerpts()]]) {
    const box = $(id);
    box.replaceChildren();
    if (st.w && !state.sessionIds.includes(st.w)) st.w = "";
    const ids = state.sessionIds.length > 1 ? ["", ...state.sessionIds] : [""];
    for (const w of ids) {
      const b = el("button", st.w === w ? "active" : null, w || "All sessions");
      b.onclick = () => { st.w = w; fillSessionButtons(); if (state.tab === (id === "mWorkshop" ? "matrix" : "excerpts")) show(); };
      box.appendChild(b);
    }
  }
}

function setupViews() {
  $("mParticipantOnly").onchange = (e) => { mstate.participantOnly = e.target.checked; showMatrix(); };
  $("mHideUnused").onchange = (e) => { mstate.hideUnused = e.target.checked; showMatrix(); };
  $("mOrder").onchange = (e) => { mstate.order = e.target.value; showMatrix(); };
  $("mSearch").oninput = (e) => { mstate.q = e.target.value.trim(); showMatrix(); };
  $("mExportTable").onclick = exportTable;
  $("tSearch").oninput = (e) => { tstate.q = e.target.value.trim(); showTranscripts(); };
  document.querySelectorAll("#tShow button").forEach((b) => (b.onclick = () => {
    tstate.show = b.dataset.show;
    document.querySelectorAll("#tShow button").forEach((x) => x.classList.toggle("active", x === b));
    showTranscripts();
  }));
  $("cbSearch").oninput = (e) => { cbstate.q = e.target.value.trim(); showCodebook(); };
  $("xBack").onclick = () => { if (xstate.path) openInCodebook(xstate.path); else switchTab("codebook"); };
  $("xChildren").onchange = (e) => { xstate.children = e.target.checked; showCodeExcerpts(); };
  $("xParticipantOnly").onchange = (e) => { xstate.participantOnly = e.target.checked; showCodeExcerpts(); };
  let xt = null;
  $("xSearch").oninput = (e) => { clearTimeout(xt); xt = setTimeout(() => { xstate.q = e.target.value.trim(); showCodeExcerpts(); }, 150); };
  $("xExportMd").onclick = () => xExport("md");
  $("xExportCsv").onclick = () => xExport("csv");
  $("cbNewTop").onclick = () => { cbstate.sel = null; showCodebook(); };
  $("tAdd").onclick = () => $("addTranscript").showModal();
  $("tRefresh").onclick = async () => { await api("api/rebuild", {}); await refreshAll(); toast("Transcripts reloaded from the project folder.", "ok"); };
  setupAddTranscript();
}

// re-read everything after files changed outside QCo
async function refreshAll() {
  state.allStale = true;
  state.transcripts = [];
  state.codebook = await getJSON("data/codebook.json");
  await loadIndex();
  if ($("fileSelect").options.length) await load(state.file || $("fileSelect").value, state.selected);
  if (state.tab === "transcripts") showTranscripts();
}

function setupAddTranscript() {
  const dlg = $("addTranscript");
  $("atCancel").onclick = () => dlg.close();
  $("atAdd").onclick = async () => {
    const f = $("atFile").files[0], p = $("atParticipant").value.trim(), w = $("atSession").value.trim();
    if (!f || !p || !w) { toast("Choose a file and fill in the participant and session.", "error"); return; }
    try {
      const r = await fetch(`api/transcript/add?p=${encodeURIComponent(p)}&w=${encodeURIComponent(w)}`, { method: "POST", body: await f.arrayBuffer() });
      const j = await r.json();
      if (!r.ok || !j.ok) throw new Error(j.error || `Server error ${r.status}`);
      state.undo = j.undo || []; renderUndo();
      dlg.close();
      $("atFile").value = ""; $("atSession").value = "";
      await refreshAll();
      toast(`Added ${p} / ${w} with ${j.turns} turns.`, "ok");
    } catch (e) { toast(e.message, "error"); }
  };
  $("atFile").onchange = () => {
    const f = $("atFile").files[0];
    if (f && !$("atSession").value) $("atSession").value = f.name.replace(/\.txt$/i, "").replace(/[^A-Za-z0-9_.-]+/g, "-");
  };
}

init();
