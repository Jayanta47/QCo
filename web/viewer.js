// QCo: the Coding tab, the code finder, shortcuts and shared helpers.
// Reads data/index.json, data/files/<participant>/<session>.json and
// data/codebook.json, which the server builds from the open project.

// Every request that changes something carries this header. The server refuses
// changes without it, so other websites open in the browser cannot make them.
{
  const plainFetch = window.fetch.bind(window);
  window.fetch = (url, opts = {}) => {
    if ((opts.method || "GET").toUpperCase() !== "GET") opts = { ...opts, headers: { ...(opts.headers || {}), "X-QCo": "1" } };
    return plainFetch(url, opts);
  };
}
const state = {
  index: [], codebook: [], data: null, file: null,
  mode: "transcript", filter: null, query: "", selected: null, hideUnused: false,
  editable: false, draft: null, sel: null, undo: [], tab: "coding",
  all: null, allStale: true,
};
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};
const leaf = (path) => path.split(" > ").pop();
const getJSON = async (url) => (await fetch(url, { cache: "no-store" })).json();
// a speaker counts as the participant if the project says so for this transcript
const isPart = (d, speaker) => (d.participant_speakers || [d.participant_speaker]).includes(speaker);
const settings = () => (state.status && state.status.project && state.status.project.settings) || {};
// "Added by Ana · 29 Nov 2026, edited by Ben · 30 Nov 2026"; hidden with the Names button
function attribution(x) {
  const fmt = (t) => { const d = new Date(t); return isNaN(d) ? "" : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }); };
  const parts = [];
  if (x.created_by) parts.push(`Added by ${x.created_by}${x.created_at ? " · " + fmt(x.created_at) : ""}`);
  if (x.edited_by) parts.push(`edited by ${x.edited_by}${x.edited_at ? " · " + fmt(x.edited_at) : ""}`);
  return parts.length ? el("div", "attr", parts.join(", ")) : null;
}

// Hierarchy colours: every level of the codebook has its own distinct colour,
// the same in every category (level 1 = top category, level 2 = its children, ...).
const LEVEL_COLORS = ["#0f766e", "#7c3aed", "#c2410c", "#1d4ed8", "#be185d", "#4d7c0f"];
function colorFor(path) {
  const depth = path.split(" > ").length;
  const c = LEVEL_COLORS[Math.min(depth, LEVEL_COLORS.length) - 1];
  return { bg: c, fg: "#fff", bar: c };
}

function allPaths() {
  const out = [];
  const walk = (nodes, prefix) => {
    for (const n of nodes) {
      const p = prefix ? `${prefix} > ${n.code}` : n.code;
      out.push({ path: p, description: n.description || "" });
      walk(n.children || [], p);
    }
  };
  walk(state.codebook, "");
  return out;
}

// One pill per level, from the top category down to the applied code.
function pathPills(path) {
  const box = el("div", "pathPills");
  const parts = path.split(" > ");
  parts.forEach((name, i) => {
    if (i) box.appendChild(el("span", "arrow", "→"));
    const sub = parts.slice(0, i + 1).join(" > ");
    const c = colorFor(sub);
    const pill = el("button", "pill" + (i === parts.length - 1 ? " leaf" : ""), name);
    pill.style.background = c.bg;
    pill.style.color = c.fg;
    pill.title = `Filter by ${sub}`;
    pill.onclick = () => setFilter(sub);
    box.appendChild(pill);
  });
  return box;
}

// ---- messages ----
let toastTimer = null;
function toast(msg, kind = "info") {
  const t = $("toast");
  t.textContent = msg;
  t.className = `show ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), kind === "error" ? 8000 : 4000);
}

async function api(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  let j;
  try { j = await r.json(); } catch { j = { error: `Server error ${r.status}` }; }
  if (!r.ok || !j.ok) throw new Error(j.error || `Server error ${r.status}`);
  state.undo = j.undo || [];
  renderUndo();
  if (j.backup && typeof showBackupBadge === "function") showBackupBadge(j.backup);
  return j;
}

// ---- loading ----
let setupDone = false;
async function init() {
  const s = await getJSON("api/status");
  applyStatus(s);
  if (!setupDone) { setupOnce(); setupDone = true; }
  if (!s.project) { showStart(); return; }
  hideStart();
  Object.assign(state, { file: null, data: null, draft: null, selected: null, filter: null, all: null, allStale: true });
  $("content").replaceChildren();
  state.codebook = await getJSON("data/codebook.json");
  await loadIndex();
  const sel = $("fileSelect");
  const fromHash = decodeURIComponent(location.hash.slice(1));
  if (hasOption(fromHash)) sel.value = fromHash;
  if (sel.options.length) await load(sel.value);
  else {
    renderTree(); renderDetail();
    $("content").appendChild(el("p", "empty", "This project has no transcripts yet. Open the Transcripts tab to add them."));
  }
  const tab = fromHash.split("/")[0];
  if (tab === "excerpts") xstate.path = fromHash.slice("excerpts/".length) || null;
  if (["transcripts", "matrix", "codebook", "excerpts"].includes(tab)) switchTab(tab);
  else switchTab(sel.options.length ? "coding" : "transcripts");
  // a file received from the command line is waiting for review
  if (s.pending_share && !$("receiveDlg").open) {
    try { showReceive(await api("api/update/preview", {})); } catch (e) { toast(e.message, "error"); }
  }
}

// event handlers that do not depend on which project is open
function setupOnce() {
  const sel = $("fileSelect");
  sel.onchange = () => {
    if (!confirmDiscard()) { sel.value = state.file; return; }
    history.replaceState(null, "", "#" + sel.value);
    load(sel.value);
  };
  document.querySelectorAll("#tabs button").forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));
  $("modeTranscript").onclick = () => setMode("transcript");
  $("modeExcerpts").onclick = () => setMode("excerpts");
  $("search").oninput = (e) => { state.query = e.target.value.trim().toLowerCase(); render(); };
  $("clearFilter").onclick = () => setFilter(null);
  $("hideUnused").onchange = (e) => { state.hideUnused = e.target.checked; renderTree(); };
  $("undoBtn").onclick = undo;
  setupSelection();
  setupViews();
  setupResizer();
  setupFontSize();
  setupFinder();
  setupShortcuts();
  setupProjectUI();
  window.addEventListener("beforeunload", (e) => { if (isChanged(state.draft)) e.preventDefault(); });
}

// ---- tabs ----
function switchTab(tab) {
  state.tab = tab;
  for (const t of TABS) {
    $(`view-${t}`).hidden = t !== tab;
    document.querySelector(`#tabs button[data-tab="${t}"]`).classList.toggle("active", t === tab);
  }
  const hash = tab === "coding" ? state.file || ""
    : tab === "excerpts" && xstate.path ? "excerpts/" + encodeURIComponent(xstate.path) : tab;
  history.replaceState(null, "", "#" + hash);
  $("selBar").hidden = true;
  if (tab === "transcripts") showTranscripts();
  if (tab === "matrix") showMatrix();
  if (tab === "codebook") showCodebook();
  if (tab === "excerpts") showCodeExcerpts();
}

// The file menu lists coded transcripts, then (with the editor running) every
// transcript that has no coding yet. Uncoded ones use the value "transcript:<participant>/<session>".
async function loadIndex() {
  state.index = await getJSON("data/index.json");
  state.transcripts = [];
  if (state.editable) {
    try { state.transcripts = (await getJSON("api/transcripts")).files; } catch {}
  }
  const sel = $("fileSelect");
  const keep = state.file || sel.value;
  sel.replaceChildren();
  const coded = el("optgroup");
  coded.label = "Coded";
  for (const f of state.index) {
    const o = el("option", null, `${f.participant} · ${f.workshop} (${f.excerpts} excerpts)`);
    o.value = f.file;
    coded.appendChild(o);
  }
  sel.appendChild(coded);
  const todo = state.transcripts.filter((t) => !t.file);
  if (todo.length) {
    const g = el("optgroup");
    g.label = "Not coded yet";
    for (const t of todo) {
      const o = el("option", null, `${t.participant} · ${t.workshop} (not coded)`);
      o.value = `transcript:${t.participant}/${t.workshop}`;
      g.appendChild(o);
    }
    sel.appendChild(g);
  }
  if (keep && hasOption(keep)) sel.value = keep;
  const sessions = [...new Set(state.transcripts.map((t) => t.workshop).concat(state.index.map((f) => f.workshop)))];
  state.sessionIds = sessions.sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  if (typeof fillSessionButtons === "function") fillSessionButtons();
}
const hasOption = (v) => [...$("fileSelect").options].some((o) => o.value === v);

// a coded file can disappear (undoing a transcript's first excerpt), and an
// uncoded one becomes coded after its first save: find the right entry either way
function resolveFile(file) {
  if (!file || hasOption(file)) return file;
  let m = file.match(/^data\/files\/([^/]+)\/([^/]+)\.json$/);
  if (m && hasOption(`transcript:${m[1]}/${m[2]}`)) return `transcript:${m[1]}/${m[2]}`;
  m = file.match(/^transcript:([^/]+)\/([^/]+)$/);
  if (m && hasOption(`data/files/${m[1]}/${m[2]}.json`)) return `data/files/${m[1]}/${m[2]}.json`;
  return $("fileSelect").options[0] ? $("fileSelect").options[0].value : null;
}

async function load(file, selectId = null) {
  file = resolveFile(file);
  state.file = file;
  $("fileSelect").value = file;
  if (state.tab === "coding" || !state.tab) history.replaceState(null, "", "#" + file);
  if (file.startsWith("transcript:")) {
    const [p, w] = file.slice(11).split("/");
    state.data = await getJSON(`api/transcript?p=${encodeURIComponent(p)}&w=${encodeURIComponent(w)}`);
  } else state.data = await getJSON(file);
  state.selected = selectId && state.data.excerpts.some((e) => e.id === selectId) ? selectId : null;
  state.draft = null;
  if (state.selected) startDraft(state.data.excerpts.find((e) => e.id === state.selected));
  renderDetail();
  render();
  renderTree();
}

// reload everything after the server changed files on disk
async function refresh(selectId) {
  state.allStale = true;
  state.codebook = await getJSON("data/codebook.json");
  await loadIndex();
  if (state.file || $("fileSelect").options.length) await load(state.file, selectId);
}

function setMode(m) {
  state.mode = m;
  $("modeTranscript").classList.toggle("active", m === "transcript");
  $("modeExcerpts").classList.toggle("active", m === "excerpts");
  render();
}

function setFilter(path) {
  state.filter = path;
  $("clearFilter").hidden = !path;
  renderTree();
  render();
}

// an excerpt matches the code filter if any of its codes is the filter code or a descendant
function codeMatches(ex) {
  if (!state.filter) return true;
  return ex.codes.some((c) => c === state.filter || c.startsWith(state.filter + " > "));
}
function textMatches(ex) {
  if (!state.query) return true;
  const names = document.body.classList.contains("hideAttr") ? "" : ` ${ex.created_by || ""} ${ex.edited_by || ""}`;
  return (ex.text + " " + ex.memo + " " + ex.codes.join(" ") + names).toLowerCase().includes(state.query);
}
const matching = () => state.data.excerpts.filter((e) => codeMatches(e) && textMatches(e));

function render() {
  if (!state.data) return;
  const n = matching().length;
  $("stats").textContent = `${n} of ${state.data.excerpts.length} excerpts`
    + (state.filter ? ` · filter: ${leaf(state.filter)}` : "");
  const c = $("content");
  const scroll = c.scrollTop;
  c.replaceChildren();
  if (state.mode === "transcript") renderTranscript(c);
  else renderExcerpts(c);
  if (!state.scrollToSelected) c.scrollTop = scroll;
  state.scrollToSelected = false;
}

// ---- transcript mode ----
function renderTranscript(root) {
  const d = state.data;
  const byLine = new Map();
  const dr = state.draft;
  for (const ex of d.excerpts) {
    if (dr && !dr.isNew && ex.id === dr.id) continue; // drawn from the draft instead
    if (!byLine.has(ex.line)) byLine.set(ex.line, []);
    byLine.get(ex.line).push(ex);
  }
  if (dr) {
    if (!byLine.has(dr.line)) byLine.set(dr.line, []);
    byLine.get(dr.line).push({ id: dr.isNew ? "__draft" : dr.id, start: dr.start, end: dr.end, codes: dr.codes, memo: dr.memo, text: dr.text, draft: true });
  }
  const filtering = state.filter || state.query;
  for (const t of d.turns) {
    const exs = byLine.get(t.line) || [];
    const anyMatch = exs.some((e) => codeMatches(e) && textMatches(e));
    const isParticipant = isPart(d, t.speaker);
    const row = el("div", "turn" + (isParticipant ? "" : " researcher") + (filtering && !anyMatch ? " dim" : ""));
    row.id = `line-${t.line}`;
    const who = el("div", "who");
    who.appendChild(el("b", null, d.speaker_roles[t.speaker] || t.speaker));
    who.appendChild(document.createTextNode(`${t.speaker} · ${t.time.split(" - ")[0]}`));
    who.appendChild(el("span", "lineNo", `line ${t.line}`));
    row.appendChild(who);
    row.appendChild(highlight(t, exs));
    root.appendChild(row);
  }
  if (state.scrollToSelected) {
    const id = dr ? (dr.isNew ? "__draft" : dr.id) : state.selected;
    const node = id && document.querySelector(`[data-ex="${id}"]`);
    if (node) node.scrollIntoView({ block: "center" });
  }
}

// split the turn text at every excerpt boundary so overlapping excerpts still render
function highlight(turn, exs) {
  const text = turn.text;
  const p = el("div", "text");
  p.dataset.line = turn.line;
  const cuts = new Set([0, text.length]);
  for (const e of exs) { cuts.add(e.start); cuts.add(e.end); }
  const pts = [...cuts].sort((a, b) => a - b);
  // neighbouring excerpts get different shades, so each span's edges are visible
  const shade = new Map();
  [...exs].filter((e) => !e.draft).sort((a, b) => a.start - b.start || a.end - b.end)
    .forEach((e, k) => shade.set(e.id, k % 3));
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1];
    const covering = exs.filter((e) => e.start <= a && e.end >= b);
    const chunk = text.slice(a, b);
    if (!covering.length) { p.appendChild(document.createTextNode(chunk)); continue; }
    const top = covering[covering.length - 1];
    const span = el("span", "ex", chunk);
    span.dataset.ex = top.id;
    if (top.draft) span.classList.add("draft");
    else span.classList.add(`shade${shade.get(top.id)}`);
    if (covering.some((e) => e.id === state.selected || e.draft)) span.classList.add("selected");
    else if ((state.filter || state.query) && covering.some((e) => codeMatches(e) && textMatches(e))) span.classList.add("match");
    span.title = covering.flatMap((e) => e.codes.map(leaf)).join(", ") || "(no codes yet)";
    if (top.codes.length) span.style.boxShadow = `inset 0 -3px 0 ${colorFor(top.codes[0]).bar}`;
    span.onclick = () => {
      const s = window.getSelection();
      if (s && !s.isCollapsed) return; // the user is selecting text, not clicking
      if (!top.draft) select(top.id);
    };
    p.appendChild(span);
  }
  return p;
}

// ---- excerpts mode ----
function renderExcerpts(root) {
  const list = matching();
  if (!list.length) { root.appendChild(el("p", "empty", "No excerpts match.")); return; }
  for (const ex of list) {
    const card = el("div", "card" + (ex.id === state.selected ? " selected" : ""));
    const meta = el("div", "meta");
    meta.appendChild(el("span", null, `${ex.id} · line ${ex.line} · ${state.data.speaker_roles[ex.speaker] || ex.speaker} · ${ex.time.split(" - ")[0]}`));
    const jump = el("button", "link", "Show in transcript");
    jump.onclick = (e) => { e.stopPropagation(); select(ex.id); state.scrollToSelected = true; setMode("transcript"); };
    meta.appendChild(jump);
    card.appendChild(meta);
    card.appendChild(el("div", "quote", ex.text));
    card.appendChild(chips(ex.codes));
    if (ex.memo) card.appendChild(el("div", "memo", ex.memo));
    const at = attribution(ex);
    if (at) card.appendChild(at);
    card.onclick = () => select(ex.id);
    root.appendChild(card);
  }
}

function chips(codes) {
  const box = el("div", "chips");
  for (const c of codes) {
    const chip = el("span", "chip");
    const col = colorFor(c);
    chip.style.background = col.bg;
    chip.style.color = col.fg;
    chip.style.borderColor = col.bar;
    chip.title = c.split(" > ").join(" → ");
    chip.appendChild(el("span", null, leaf(c)));
    chip.onclick = (e) => { e.stopPropagation(); setFilter(c); };
    box.appendChild(chip);
  }
  return box;
}

// ---- selection and drafts ----
function confirmDiscard() {
  if (!isChanged(state.draft)) return true;
  return confirm("This excerpt has unsaved changes. Discard them?");
}

// An excerpt has unsaved changes when its codes, memo or span differ from the
// saved version. A new excerpt always counts as changed. The memo is optional.
function isChanged(d) {
  if (!d) return false;
  if (d.isNew) return true;
  if (d.start !== d.expect.start || d.end !== d.expect.end) return true;
  if ((d.memo || "").trim() !== (d.orig.memo || "").trim()) return true;
  const a = [...d.codes].sort(), b = [...d.orig.codes].sort();
  return a.length !== b.length || a.some((c, i) => c !== b[i]);
}

function startDraft(ex) {
  if (!state.editable || !ex) { state.draft = null; return; }
  state.draft = {
    isNew: false, id: ex.id,
    expect: { line: ex.line, start: ex.start, end: ex.end },
    line: ex.line, speaker: ex.speaker, time: ex.time, start: ex.start, end: ex.end, text: ex.text,
    codes: [...ex.codes], memo: ex.memo || "", dirty: false, warnings: [],
    orig: { codes: [...ex.codes], memo: ex.memo || "" },
  };
}

function select(id) {
  if (state.draft && state.draft.id === id && !state.draft.isNew) return;
  if (!confirmDiscard()) return;
  state.selected = id;
  startDraft(state.data.excerpts.find((e) => e.id === id));
  renderDetail();
  if (state.mode === "transcript") render();
  else document.querySelectorAll(".card").forEach((c) => c.classList.toggle("selected", c.querySelector(".meta span").textContent.startsWith(id + " ")));
}

function offsetIn(container, node, offset) {
  const r = document.createRange();
  r.selectNodeContents(container);
  r.setEnd(node, offset);
  return r.toString().length;
}

function readSelection() {
  const s = window.getSelection();
  if (!s || !s.rangeCount || s.isCollapsed) return null;
  const range = s.getRangeAt(0);
  const near = (n) => (n.nodeType === 1 ? n : n.parentElement).closest(".text");
  const box = near(range.startContainer);
  if (!box || box !== near(range.endContainer) || !$("content").contains(box)) return { error: "Select text within a single turn." };
  const line = +box.dataset.line;
  const turn = state.data.turns.find((t) => t.line === line);
  let a = offsetIn(box, range.startContainer, range.startOffset);
  let b = offsetIn(box, range.endContainer, range.endOffset);
  while (a < b && /\s/.test(turn.text[a])) a++;
  while (b > a && /\s/.test(turn.text[b - 1])) b--;
  if (a >= b) return null;
  return { line, start: a, end: b, text: turn.text.slice(a, b), speaker: turn.speaker, time: turn.time, rect: range.getBoundingClientRect() };
}

function setupSelection() {
  const bar = $("selBar");
  bar.onmousedown = (e) => e.preventDefault(); // keep the text selection while clicking
  const hide = () => { bar.hidden = true; state.sel = null; };
  const show = () => {
    if (!state.editable || state.mode !== "transcript") return hide();
    const s = readSelection();
    if (!s) return hide();
    if (s.error) { bar.hidden = false; $("selNew").hidden = true; $("selSpan").hidden = true; $("selMsg").textContent = s.error; }
    else {
      state.sel = s;
      $("selMsg").textContent = "";
      $("selNew").hidden = false;
      const d = state.draft;
      $("selSpan").hidden = !(d && d.line === s.line);
      bar.hidden = false;
    }
    const r = s.rect || window.getSelection().getRangeAt(0).getBoundingClientRect();
    bar.style.top = `${Math.max(60, r.top - 40)}px`;
    bar.style.left = `${Math.min(window.innerWidth - 300, Math.max(8, r.left))}px`;
  };
  $("content").addEventListener("mouseup", () => setTimeout(show, 0));
  $("content").addEventListener("keyup", (e) => { if (e.shiftKey) show(); });
  document.addEventListener("selectionchange", () => { const s = window.getSelection(); if (!s || s.isCollapsed) hide(); });
  $("content").addEventListener("scroll", hide);
  $("selNew").onclick = () => {
    const s = state.sel;
    if (!s || !confirmDiscard()) return;
    state.selected = null;
    state.draft = { isNew: true, line: s.line, speaker: s.speaker, time: s.time, start: s.start, end: s.end, text: s.text, codes: [], memo: "", dirty: true, warnings: [] };
    window.getSelection().removeAllRanges();
    hide();
    render();
    renderDetail();
    setTimeout(openFinder, 0);
  };
  $("selSpan").onclick = () => {
    const s = state.sel, d = state.draft;
    if (!s || !d || d.line !== s.line) return;
    Object.assign(d, { start: s.start, end: s.end, text: s.text, dirty: true });
    window.getSelection().removeAllRanges();
    hide();
    render();
    renderDetail();
  };
}

// ---- detail pane ----
function renderDetail() {
  const box = $("detail");
  box.replaceChildren();
  $("detailTitle").textContent = state.draft && state.draft.isNew ? "New excerpt" : "Excerpt";
  if (state.editable && state.draft) return renderEditor(box, state.draft);
  const ex = state.data && state.data.excerpts.find((e) => e.id === state.selected);
  if (!ex) {
    box.appendChild(el("p", "hint", state.editable
      ? "Click a highlighted passage to edit it. To make a new excerpt, select text in a turn and choose “New excerpt”."
      : "Click a highlighted passage to see its codes."));
    return;
  }
  box.appendChild(el("div", "who", `line ${ex.line} · ${state.data.speaker_roles[ex.speaker] || ex.speaker} · ${ex.time}`));
  box.appendChild(el("blockquote", null, ex.text));
  const at = attribution(ex);
  if (at) box.appendChild(at);
  box.appendChild(el("h3", null, `Codes (${ex.codes.length})`));
  for (const c of ex.codes) {
    const row = el("div", "codeRow");
    row.style.borderLeftColor = colorFor(c).bar;
    row.appendChild(pathPills(c));
    box.appendChild(row);
  }
  if (ex.memo) { box.appendChild(el("h3", null, "Memo")); box.appendChild(el("p", null, ex.memo)); }
}

function markDirty() {
  state.draft.dirty = true;
  const changed = isChanged(state.draft);
  if ($("saveBtn")) $("saveBtn").disabled = !changed;
  if ($("dirtyNote")) $("dirtyNote").hidden = !changed || state.draft.isNew;
}

function renderEditor(box, d) {
  const role = state.data.speaker_roles[d.speaker] || d.speaker;
  box.appendChild(el("div", "who", `${d.isNew ? "Unsaved · " : ""}line ${d.line} · ${role} · ${d.time.split(" - ")[0]}`));
  const changed = !d.isNew && (d.start !== d.expect.start || d.end !== d.expect.end);
  box.appendChild(el("blockquote", changed ? "spanChanged" : null, d.text));
  const orig = !d.isNew && state.data.excerpts.find((e) => e.id === d.id);
  const at = orig && attribution(orig);
  if (at) box.appendChild(at);
  box.appendChild(el("p", "tip", "To change the span, select different text in this turn and choose “Set as span”."));
  const st = settings();
  if (st.warn_non_participant_codes && !isPart(state.data, d.speaker)) {
    const allowed = (st.non_participant_allowed_codes || []).filter((x) => x.trim());
    box.appendChild(el("p", "tip warn", `This is a ${(st.other_role || "researcher").toLowerCase()} turn. `
      + (allowed.length ? `In this project it gets only: ${allowed.join(", ")}.` : "In this project it is not coded.")));
  }

  box.appendChild(el("h3", null, `Codes (${d.codes.length})`));
  d.codes.forEach((c, i) => {
    const row = el("div", "codeRow editRow");
    row.style.borderLeftColor = colorFor(c).bar;
    row.appendChild(pathPills(c));
    const x = el("button", "remove", "×");
    x.title = "Remove this code";
    x.onclick = () => { d.codes.splice(i, 1); markDirty(); renderDetail(); render(); };
    row.appendChild(x);
    box.appendChild(row);
  });
  box.appendChild(codePicker(d));

  box.appendChild(el("h3", null, "Memo"));
  const memo = el("textarea", "memo");
  memo.rows = 3;
  memo.value = d.memo;
  memo.oninput = () => { d.memo = memo.value; markDirty(); };
  box.appendChild(memo);

  for (const w of d.warnings || []) box.appendChild(el("p", "tip warn", w));

  const actions = el("div", "actions");
  const save = el("button", "primary", d.isNew ? "Create excerpt" : "Save");
  save.id = "saveBtn";
  save.disabled = !isChanged(d);
  save.title = `Save (${MOD} S or ${MOD} Enter)`;
  save.appendChild(el("span", "kbdHint", ` ${MOD}S`));
  save.onclick = saveDraft;
  actions.appendChild(save);
  const discard = el("button", null, d.isNew ? "Cancel" : "Discard changes");
  discard.onclick = () => {
    if (d.isNew) { state.draft = null; state.selected = null; }
    else startDraft(state.data.excerpts.find((e) => e.id === d.id));
    renderDetail(); render();
  };
  actions.appendChild(discard);
  if (!d.isNew) {
    const del = el("button", "danger", "Delete excerpt");
    del.onclick = deleteDraft;
    actions.appendChild(del);
  }
  box.appendChild(actions);
  const note = el("p", "tip", "Unsaved changes.");
  note.id = "dirtyNote";
  note.hidden = !isChanged(d) || d.isNew;
  box.appendChild(note);
}

// button in the right pane that opens the code finder
function codePicker(d) {
  const wrap = el("div", "picker");
  const btn = el("button", "finderBtn", "＋ Find a code…");
  btn.title = "Search the codebook (shortcut: /)";
  btn.onclick = () => openFinder();
  wrap.appendChild(btn);
  wrap.appendChild(el("p", "tip", "Shortcut: press /. You can also hover over a code in the codebook and click ✓."));
  return wrap;
}

// ---- code finder: a search window that ranks codes by meaning ----
const finder = { q: "", scope: null, history: [], results: [], active: 0, timer: null, seq: 0 };

function openFinder() {
  if (!state.draft) { toast("Select an excerpt, or make a new one, before adding codes."); return; }
  finder.q = ""; finder.scope = null; finder.history = []; finder.active = 0; finder.results = [];
  $("finderInput").value = "";
  const t = state.draft.text;
  $("finderExcerpt").textContent = t.length > 260 ? t.slice(0, 260) + "…" : t;
  if (!$("finder").open) $("finder").showModal();
  renderFinderApplied();
  drawFinder();
  runFinder(true);
  $("finderInput").focus();
}

function runFinder(now) {
  clearTimeout(finder.timer);
  finder.timer = setTimeout(async () => {
    const my = ++finder.seq;
    const d = state.draft;
    try {
      const r = await fetch("api/codesearch", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q: finder.q, context: d ? d.text : "", exclude: d ? d.codes : [], scope: finder.scope, limit: 15,
          workshop: state.data ? state.data.workshop : null }),
      });
      const j = await r.json();
      if (my !== finder.seq) return; // a newer search is on its way
      if (j.error) throw new Error(j.error);
      finder.results = j.results || [];
      finder.active = 0;
      drawFinder();
    } catch (e) {
      $("finderList").replaceChildren(el("p", "pickEmpty", `Search failed: ${e.message}`));
    }
  }, now ? 0 : 120);
}

// moving into a branch remembers where you were, so Back can return there
function setFinderScope(path, remember = true) {
  if ((path || null) === finder.scope) return;
  if (remember) finder.history.push(finder.scope);
  finder.scope = path || null;
  runFinder(true);
  $("finderInput").focus();
}
function finderBack() {
  if (!finder.history.length) return false;
  setFinderScope(finder.history.pop(), false);
  return true;
}

function drawFinder() {
  const scopeBox = $("finderScope");
  scopeBox.replaceChildren();
  if (finder.scope || finder.history.length) {
    const back = el("button", "backBtn", "← Back");
    back.title = "Go back to where you were (Backspace in the empty search box)";
    back.disabled = !finder.history.length;
    back.onclick = finderBack;
    scopeBox.appendChild(back);
  }
  if (finder.scope) {
    // every level of the branch is clickable, so you can step up any number of levels
    scopeBox.appendChild(el("span", null, "Searching inside:"));
    const trail = el("span", "scopeChip");
    const all = el("button", "crumb", "All codes");
    all.onclick = () => setFinderScope(null);
    trail.appendChild(all);
    const parts = finder.scope.split(" > ");
    parts.forEach((name, k) => {
      trail.appendChild(el("span", "sep", "›"));
      const sub = parts.slice(0, k + 1).join(" > ");
      const c = el("button", "crumb" + (k === parts.length - 1 ? " here" : ""), name);
      c.onclick = () => setFinderScope(sub);
      trail.appendChild(c);
    });
    scopeBox.appendChild(trail);
  }
  $("finderHeading").textContent = finder.q ? "Best matches"
    : finder.scope ? "Codes in this branch" : "Suggested for this excerpt";
  if (state.data && settings().suggest_within_session) $("finderHeading").textContent += ` · ${state.data.workshop} codes only`;

  const list = $("finderList");
  list.replaceChildren();
  if (!finder.results.length) {
    list.appendChild(el("p", "pickEmpty", finder.q ? "No good match. Try other words, or remove the branch filter." : "Type a topic, a code name, or a few words."));
    return;
  }
  finder.results.forEach((r, i) => {
    const it = el("div", "fItem" + (i === finder.active ? " active" : ""));
    const top = el("div", "fTop");
    const sw = el("span", "swatch");
    sw.style.background = colorFor(r.path).bg;
    top.appendChild(sw);
    top.appendChild(el("b", null, leaf(r.path)));
    top.appendChild(el("span", "fCount", r.count ? `used ${r.count}×` : "not used yet"));
    for (const w of r.why) top.appendChild(el("span", "fWhy", w));
    it.appendChild(top);

    // every layer of the path; click a layer to search inside it
    const crumbs = el("div", "fPath");
    const parts = r.path.split(" > ");
    parts.slice(0, -1).forEach((name, k) => {
      if (k) crumbs.appendChild(el("span", "sep", "›"));
      const c = el("button", "crumb", name);
      const sub = parts.slice(0, k + 1).join(" > ");
      c.title = `Search inside ${sub.split(" > ").join(" › ")}`;
      c.onclick = (e) => { e.stopPropagation(); setFinderScope(sub); };
      crumbs.appendChild(c);
    });
    const node = findNode(r.path);
    const kids = node && node.children ? node.children.length : 0;
    if (kids) {
      const inside = el("button", "crumb inside", `${kids} ${kids === 1 ? "code" : "codes"} inside ▸`);
      inside.title = "Show the more specific codes under this one";
      inside.onclick = (e) => { e.stopPropagation(); setFinderScope(r.path); };
      crumbs.appendChild(inside);
    }
    it.appendChild(crumbs);

    if (r.description) it.appendChild(el("div", "fDesc", r.description));
    if (r.example) it.appendChild(el("div", "fExample", `e.g. “${r.example.text}” (${r.example.where})`));
    it.onmouseenter = () => { finder.active = i; list.querySelectorAll(".fItem").forEach((n, k) => n.classList.toggle("active", k === i)); };
    it.onclick = () => addFromFinder(r.path);
    list.appendChild(it);
  });
}

function renderFinderApplied() {
  const box = $("finderApplied");
  box.replaceChildren();
  const d = state.draft;
  if (!d || !d.codes.length) { box.appendChild(el("span", "tip", "No codes on this excerpt yet.")); return; }
  for (const c of d.codes) {
    const chip = el("span", "chip");
    const col = colorFor(c);
    chip.style.background = col.bg;
    chip.style.color = col.fg;
    chip.title = c.split(" > ").join(" › ");
    chip.appendChild(el("span", null, leaf(c)));
    const x = el("button", "chipX", "×");
    x.title = "Remove this code";
    x.onclick = () => {
      d.codes = d.codes.filter((p) => p !== c);
      markDirty(); renderDetail(); render(); renderFinderApplied(); runFinder(true);
      $("finderInput").focus();
    };
    chip.appendChild(x);
    box.appendChild(chip);
  }
}

function addFromFinder(path) {
  const d = state.draft;
  if (!d) return;
  if (!d.codes.includes(path)) d.codes.push(path);
  markDirty(); renderDetail(); render(); renderFinderApplied();
  finder.results = finder.results.filter((r) => r.path !== path);
  finder.active = Math.min(finder.active, Math.max(0, finder.results.length - 1));
  drawFinder();
  toast(`Added ${leaf(path)}. Save the excerpt to keep it.`, "ok");
  $("finderInput").focus();
}

function setupFinder() {
  const input = $("finderInput");
  input.oninput = () => { finder.q = input.value; runFinder(false); };
  input.onkeydown = (e) => {
    const n = finder.results.length;
    if (e.key === "ArrowDown" && n) { finder.active = (finder.active + 1) % n; drawFinder(); scrollActive(); e.preventDefault(); }
    else if (e.key === "ArrowUp" && n) { finder.active = (finder.active - 1 + n) % n; drawFinder(); scrollActive(); e.preventDefault(); }
    else if (e.key === "Enter" && finder.results[finder.active]) { addFromFinder(finder.results[finder.active].path); e.preventDefault(); }
    else if (e.key === "Backspace" && !input.value && finderBack()) { e.preventDefault(); }
  };
  $("finderClose").onclick = () => $("finder").close();
  $("finder").addEventListener("click", (e) => { if (e.target === $("finder")) $("finder").close(); }); // click on backdrop
}
const scrollActive = () => { const n = $("finderList").querySelector(".fItem.active"); if (n) n.scrollIntoView({ block: "nearest" }); };

function addCodeToDraft(path) {
  const d = state.draft;
  if (!d) { toast("Select an excerpt, or make a new one, before adding codes."); return; }
  if (d.codes.includes(path)) { toast(`${leaf(path)} is already on this excerpt.`); return; }
  d.codes.push(path);
  markDirty();
  renderDetail();
  render();
}

async function saveDraft() {
  const d = state.draft;
  if (!isChanged(d)) return;
  const body = {
    op: d.isNew ? "create" : "update", participant: state.data.participant, workshop: state.data.workshop,
    line: d.line, start: d.start, end: d.end, codes: d.codes, memo: d.memo,
  };
  if (!d.isNew) Object.assign(body, { id: d.id, expect: d.expect });
  try {
    const res = await api("api/excerpt", body);
    let started = "";
    if (state.file.startsWith("transcript:")) {
      const [p, w] = state.file.slice(11).split("/");
      state.file = `data/files/${p}/${w}.json`;
      started = ` Started coding ${p} ${w}; its coding is saved in coding/${p}.json.`;
    }
    await refresh(res.select);
    if (state.draft) state.draft.warnings = res.warnings || [];
    renderDetail();
    toast((res.warnings && res.warnings.length ? `Saved, with warnings: ${res.warnings.join(" ")}` : "Saved.") + started, res.warnings && res.warnings.length ? "warn" : "ok");
  } catch (e) { toast(e.message, "error"); }
}

async function deleteDraft() {
  const d = state.draft;
  if (!d || d.isNew) return;
  if (!confirm(`Delete this excerpt on line ${d.line}? You can undo this.`)) return;
  try {
    await api("api/excerpt", { op: "delete", participant: state.data.participant, workshop: state.data.workshop, id: d.id, expect: d.expect });
    state.draft = null;
    await refresh(null);
    toast("Excerpt deleted.", "ok");
  } catch (e) { toast(e.message, "error"); }
}

function renderUndo() {
  const b = $("undoBtn");
  b.hidden = !state.editable;
  b.disabled = !state.undo.length;
  b.title = state.undo.length ? `Undo: ${state.undo[0]}` : "Nothing to undo in this session";
}

async function undo() {
  if (!state.undo.length || !confirmDiscard()) return;
  try {
    const res = await api("api/undo", {});
    await refresh(state.selected);
    if (state.tab === "matrix") showMatrix();
    if (state.tab === "codebook") showCodebook();
    if (state.tab === "excerpts") showCodeExcerpts();
    toast(res.message, "ok");
  } catch (e) { toast(e.message, "error"); }
}

function findNode(path) {
  let nodes = state.codebook, node = null;
  for (const name of path.split(" > ")) {
    node = (nodes || []).find((n) => n.code === name);
    if (!node) return null;
    nodes = node.children;
  }
  return node;
}

// ---- codebook tree ----
function counts() {
  const m = new Map();
  for (const ex of state.data ? state.data.excerpts : []) {
    const seen = new Set();
    for (const c of ex.codes) {
      const parts = c.split(" > ");
      for (let i = 1; i <= parts.length; i++) seen.add(parts.slice(0, i).join(" > "));
    }
    for (const p of seen) m.set(p, (m.get(p) || 0) + 1);
  }
  return m;
}

function renderTree() {
  const root = $("tree");
  const scroll = root.parentElement.scrollTop;
  const collapsed = new Set([...root.querySelectorAll(".node.collapsed")].map((n) => n.dataset.path));
  root.replaceChildren();
  const cnt = counts();
  const build = (nodes, prefix, parent) => {
    for (const n of nodes) {
      const path = prefix ? `${prefix} > ${n.code}` : n.code;
      const k = cnt.get(path) || 0;
      if (state.hideUnused && !k) continue;
      const node = el("div", "node" + (collapsed.has(path) ? " collapsed" : ""));
      node.dataset.path = path;
      const row = el("div", "row" + (k ? "" : " unused") + (state.filter === path ? " selected" : ""));
      const kids = n.children || [];
      const tw = el("span", "twisty", kids.length ? (collapsed.has(path) ? "▸" : "▾") : "");
      tw.onclick = (e) => { e.stopPropagation(); node.classList.toggle("collapsed"); tw.textContent = node.classList.contains("collapsed") ? "▸" : "▾"; };
      row.appendChild(tw);
      const sw = el("span", "swatch");
      sw.style.background = colorFor(path).bg;
      row.appendChild(sw);
      const label = el("span", "label", n.code);
      if (n.description) label.title = n.description;
      row.appendChild(label);
      if (n.added) { const b = el("span", "badge-new", "new"); b.title = `Added: ${n.added}`; row.appendChild(b); }
      row.appendChild(el("span", "count", k ? String(k) : ""));
      if (state.editable) {
        const apply = el("button", "rowBtn apply", "✓");
        apply.title = "Apply this code to the open excerpt";
        apply.onclick = (e) => { e.stopPropagation(); addCodeToDraft(path); };
        row.appendChild(apply);
        const child = el("button", "rowBtn", "+");
        child.title = `Add a new code under “${n.code}”`;
        child.onclick = (e) => { e.stopPropagation(); openChildForm(node, path); };
        row.appendChild(child);
        const more = el("button", "rowBtn", "⋯");
        more.title = "Open in the Codebook tab: rename, merge, describe, add a child, or delete";
        more.onclick = (e) => { e.stopPropagation(); openInCodebook(path); };
        row.appendChild(more);
      }
      row.onclick = () => setFilter(state.filter === path ? null : path);
      node.appendChild(row);
      if (kids.length) {
        const kd = el("div", "kids");
        build(kids, path, kd);
        node.appendChild(kd);
      }
      parent.appendChild(node);
    }
  };
  build(state.codebook, "", root);
  root.parentElement.scrollTop = scroll;
}

// ---- resizable codebook pane ----
// text size of the middle pane, remembered between visits
const FONT = { key: "contentFontSize", min: 11, max: 28, base: 14 };
function setFontSize(px) {
  const size = Math.max(FONT.min, Math.min(FONT.max, Math.round(px)));
  document.documentElement.style.setProperty("--content-fs", size + "px");
  $("fontReset").textContent = size + "px";
  $("fontDown").disabled = size <= FONT.min;
  $("fontUp").disabled = size >= FONT.max;
  if (size === FONT.base) localStorage.removeItem(FONT.key); else localStorage.setItem(FONT.key, size);
}
const fontSize = () => parseInt(localStorage.getItem(FONT.key), 10) || FONT.base;
function setupFontSize() {
  $("fontDown").onclick = () => setFontSize(fontSize() - 1);
  $("fontUp").onclick = () => setFontSize(fontSize() + 1);
  $("fontReset").onclick = () => setFontSize(FONT.base);
  setFontSize(fontSize());
}

function setupResizer() {
  const handle = $("leftResizer");
  const layout = document.querySelector(".layout");
  const KEY = "codebookPaneWidth";
  const MIN = 180;
  const clamp = (w) => Math.round(Math.max(MIN, Math.min(w, window.innerWidth * 0.6)));
  const current = () => $("codebookPane").getBoundingClientRect().width;
  const apply = (w) => layout.style.setProperty("--left-w", `${clamp(w)}px`);
  const save = () => { try { localStorage.setItem(KEY, String(Math.round(current()))); } catch {} };
  try { const w = parseInt(localStorage.getItem(KEY), 10); if (w) apply(w); } catch {}

  handle.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    try { handle.setPointerCapture(e.pointerId); } catch {}
    document.body.classList.add("resizing");
    const left = layout.getBoundingClientRect().left;
    const move = (ev) => apply(ev.clientX - left);
    const up = () => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
      document.body.classList.remove("resizing");
      save();
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  });
  handle.addEventListener("dblclick", () => {
    layout.style.removeProperty("--left-w");
    try { localStorage.removeItem(KEY); } catch {}
  });
  handle.addEventListener("keydown", (e) => {
    const step = e.shiftKey ? 50 : 10;
    if (e.key === "ArrowLeft") apply(current() - step);
    else if (e.key === "ArrowRight") apply(current() + step);
    else return;
    e.preventDefault();
    save();
  });
}
// init() is called at the end of views.js, once both scripts have loaded.

// ---- add a child code straight from the codebook pane ----
function openChildForm(nodeEl, path) {
  document.querySelectorAll(".childForm").forEach((f) => f.remove());
  nodeEl.classList.remove("collapsed");
  const tw = nodeEl.querySelector(":scope > .row > .twisty");
  if (tw && tw.textContent) tw.textContent = "▾";
  const form = el("div", "childForm");
  const input = el("input");
  input.type = "text";
  input.placeholder = `New code under ${leaf(path)}`;
  const hint = el("div", "tip", state.draft
    ? "Enter adds it. Shift+Enter adds it and applies it to the open excerpt. Esc cancels."
    : "Enter adds it. Esc cancels.");
  form.append(input, hint);
  const row = nodeEl.querySelector(":scope > .row");
  row.after(form);
  input.focus();
  let busy = false;
  input.onkeydown = async (e) => {
    if (e.key === "Escape") { e.preventDefault(); form.remove(); return; }
    if (e.key !== "Enter" || busy) return;
    e.preventDefault();
    const name = input.value.trim();
    if (!name) return;
    busy = true;
    const apply = e.shiftKey && state.draft;
    const added = state.data ? `${state.data.participant} ${state.data.workshop}` : "";
    const ok = await codeOp({ op: "add", parent: path, name, added }, `Added “${name}” under “${leaf(path)}”.`);
    busy = false;
    if (ok) {
      form.remove();
      if (apply) addCodeToDraft(`${path} > ${name}`);
    } else input.focus();
  };
  input.onblur = () => setTimeout(() => { if (!busy && !input.value.trim()) form.remove(); }, 150);
}

// ---- keyboard shortcuts ----
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform);
const MOD = IS_MAC ? "⌘" : "Ctrl";
const ALT = IS_MAC ? "⌥" : "Alt";
const TABS = ["coding", "transcripts", "matrix", "codebook", "excerpts"];
const SHORTCUTS = [
  ["Anywhere", [
    [`${MOD} S  or  ${MOD} Enter`, "Save the open excerpt. Works while you are typing in the memo box."],
    [`${MOD} Z`, "Undo the last saved change (when you are not typing in a box)"],
    [`${ALT} 1 – 5`, "Switch tab: Coding, Transcripts, Across participants, Codebook, Code excerpts"],
    ["?", "Show this list"],
  ]],
  ["Coding tab", [
    ["/", "Find a code for the open excerpt"],
    ["N", "Make a new excerpt from the selected text"],
    ["E", "Set the selected text as the open excerpt's span"],
    ["J / K", "Open the next / previous excerpt (follows the search and code filter)"],
    ["T", "Switch between Transcript and Excerpts"],
    ["+ / −", "Make the transcript text larger / smaller"],
    [`${MOD} ⌫`, "Delete the open excerpt (asks first)"],
    ["Esc", "Clear the text selection, cancel a new excerpt, or close the open excerpt"],
  ]],
  ["Code finder", [
    ["↑ / ↓", "Move through the results"],
    ["Enter", "Add the highlighted code"],
    ["⌫ in the empty box", "Go back one level"],
    ["Esc", "Close the finder"],
  ]],
  ["Codebook pane", [
    ["Enter", "Add the new child code"],
    ["Shift Enter", "Add it and apply it to the open excerpt"],
    ["Esc", "Cancel"],
  ]],
];

function openKeys() {
  const box = $("keysList");
  box.replaceChildren();
  for (const [group, items] of SHORTCUTS) {
    box.appendChild(el("h3", null, group));
    const dl = el("dl");
    for (const [k, what] of items) {
      const dt = el("dt");
      dt.appendChild(el("kbd", null, k));
      dl.append(dt, el("dd", null, what));
    }
    box.appendChild(dl);
  }
  $("keys").showModal();
}

function stepExcerpt(dir) {
  const list = matching();
  if (!list.length) return;
  const i = list.findIndex((e) => e.id === state.selected);
  const next = i < 0 ? (dir > 0 ? 0 : list.length - 1) : Math.max(0, Math.min(list.length - 1, i + dir));
  if (i === next) return;
  state.scrollToSelected = true;
  select(list[next].id);
  state.scrollToSelected = false;
  const card = document.querySelector(".card.selected");
  if (state.mode === "excerpts" && card) card.scrollIntoView({ block: "center" });
}

function escapeCoding() {
  if (!$("selBar").hidden) { window.getSelection().removeAllRanges(); $("selBar").hidden = true; return; }
  if (!state.draft || !confirmDiscard()) return;
  state.draft = null;
  state.selected = null;
  renderDetail();
  render();
}

function setupShortcuts() {
  $("keysBtn").onclick = openKeys;
  $("keysClose").onclick = () => $("keys").close();
  document.addEventListener("keydown", (e) => {
    const a = document.activeElement;
    const typing = a && (/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable);
    const mod = e.metaKey || e.ctrlKey;
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    // save works while typing, e.g. with the cursor still in the memo box
    if (mod && key === "s") { e.preventDefault(); if (state.draft) saveDraft(); return; }
    if (mod && key === "Enter" && state.draft && !document.querySelector("dialog[open]")) { e.preventDefault(); saveDraft(); return; }
    if (document.querySelector("dialog[open]")) return;  // the open window handles its own keys
    if (e.altKey && !mod && /^Digit[1-5]$/.test(e.code)) { e.preventDefault(); switchTab(TABS[+e.code.slice(5) - 1]); return; }
    if (typing) return;
    if (mod && key === "z" && !e.shiftKey) { e.preventDefault(); undo(); return; }
    if (mod && (key === "Backspace" || key === "Delete")) {
      if (state.tab === "coding" && state.draft && !state.draft.isNew) { e.preventDefault(); deleteDraft(); }
      return;
    }
    if (mod || e.altKey) return;
    if (e.key === "?") { e.preventDefault(); openKeys(); return; }
    if (state.tab !== "coding") return;
    if (key === "/" && state.draft) { e.preventDefault(); openFinder(); }
    else if (key === "n" && !$("selBar").hidden && !$("selNew").hidden) { e.preventDefault(); $("selNew").click(); }
    else if (key === "e" && !$("selBar").hidden && !$("selSpan").hidden) { e.preventDefault(); $("selSpan").click(); }
    else if (key === "j") { e.preventDefault(); stepExcerpt(1); }
    else if (key === "k") { e.preventDefault(); stepExcerpt(-1); }
    else if (key === "t") { e.preventDefault(); setMode(state.mode === "transcript" ? "excerpts" : "transcript"); }
    else if ((key === "+" || key === "=") && !mod) { e.preventDefault(); setFontSize(fontSize() + 1); }
    else if ((key === "-" || key === "_") && !mod) { e.preventDefault(); setFontSize(fontSize() - 1); }
    else if (key === "Escape") escapeCoding();
  });
}
