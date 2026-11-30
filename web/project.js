// QCo: the start screen, the Project dialog, sharing, attribution and the user's name.

function applyStatus(s) {
  state.status = s;
  state.editable = true;
  state.undo = s.undo || [];
  document.body.classList.add("editable");
  document.body.classList.toggle("hideAttr", !s.user.show_attribution);
  $("attrBtn").textContent = s.user.show_attribution ? "Names: on" : "Names: off";
  $("attrBtn").classList.toggle("off", !s.user.show_attribution);
  $("userBtn").textContent = s.user.name ? `You: ${s.user.name}` : "Set your name";
  $("projBtn").textContent = s.project ? s.project.name : "Project";
  document.title = s.project ? `${s.project.name} · QCo` : "QCo";
  showProblems(s.problems || []);
  renderUndo();
  showBackupBadge(s.project ? s.backup : null);
}

// ---------- personal backup ----------
function showBackupBadge(b) {
  const n = b ? (b.missing || 0) + (b.changed || 0) : 0;
  const btn = $("backupBtn");
  btn.hidden = !n;
  btn.textContent = `⚠ ${n} of your change${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} attention`;
  state.backup = b;
}

function backupInfo(b) {
  if (!b) return "";
  const n = (b.missing || 0) + (b.changed || 0);
  return `Everything you add or change in this project is also copied to a backup on this computer, outside the project. `
    + `Nothing that happens to the project can overwrite it. It holds ${b.kept} item${b.kept === 1 ? "" : "s"} of your work. `
    + (n ? `${n} of them are missing from the project or were changed by someone else.` : "All of them are in the project as you left them.");
}

function codesLine(codes) { return (codes || []).map((c) => c.split(" > ").pop()).join(", ") || "no codes"; }

function bkVersion(cls, title, v, kind) {
  const d = el("div", `ver ${cls}`);
  d.appendChild(el("b", null, title + " "));
  if (kind === "code") d.appendChild(document.createTextNode(v.description || "(no description)"));
  else d.appendChild(document.createTextNode(`${codesLine(v.codes)}${v.memo ? " · memo: " + v.memo : ""} · “${v.start}…”`));
  return d;
}

async function openBackup() {
  try {
    const r = await getJSON("api/backup");
    const box = $("bkItems");
    box.replaceChildren();
    $("bkIntro").textContent = r.items.length
      ? `These parts of your work (saved as ${r.user || "unnamed"}) are missing from the project or were changed by someone else. `
        + "Restoring puts your version back. You can undo a restore."
      : `Everything in your backup (${r.kept} item${r.kept === 1 ? "" : "s"}, saved as ${r.user || "unnamed"}) is in the project as you left it. Nothing needs restoring.`;
    $("bkAllRow").hidden = $("bkRestore").hidden = $("bkDismiss").hidden = !r.items.length;
    $("bkAll").checked = false;
    for (const it of r.items) {
      const row = el("div", "bkItem");
      const cb = el("input"); cb.type = "checkbox"; cb.value = it.key;
      const body = el("div", "bkBody");
      const where = it.kind === "excerpt" ? `${it.participant} · ${it.session} · line ${it.line}`
        : it.kind === "code" ? `Code: ${it.path}` : `Transcript ${it.participant} · ${it.session}`;
      const w = el("div", "where", where);
      w.appendChild(el("span", `badge ${it.status}`, it.status === "missing" ? "Missing" : `Changed${it.by ? " by " + it.by : ""}`));
      body.appendChild(w);
      if (it.mine) body.appendChild(bkVersion("mine", "Yours:", it.mine, it.kind));
      if (it.now) body.appendChild(bkVersion("", "Now:", it.now, it.kind));
      const lab = el("label"); lab.appendChild(cb);
      row.append(lab, body);
      box.appendChild(row);
    }
    if (!$("backupDlg").open) $("backupDlg").showModal();
  } catch (e) { toast(e.message, "error"); }
}

function bkChosen() { return [...$("bkItems").querySelectorAll("input:checked")].map((x) => x.value); }

async function bkRestore() {
  const keys = bkChosen();
  if (!keys.length) return toast("Tick the items to restore first.", "warn");
  if (isChanged(state.draft) && !confirm("The open excerpt has unsaved changes that will be lost. Continue?")) return;
  try {
    const r = await api("api/backup/restore", { keys });
    state.draft = null;
    await refreshAll();
    await openBackup();
    toast(`Restored ${r.restored} item${r.restored === 1 ? "" : "s"}.` + (r.failed.length ? ` ${r.failed.length} could not be restored: ${r.failed.slice(0, 2).join(" ")}` : " You can undo this."),
      r.failed.length ? "warn" : "ok");
  } catch (e) { toast(e.message, "error"); }
}

async function bkDismiss() {
  const keys = bkChosen();
  if (!keys.length) return toast("Tick the items first.", "warn");
  if (!confirm(`Stop showing ${keys.length} item${keys.length === 1 ? "" : "s"}? Your backup still keeps your version.`)) return;
  try { await api("api/backup/dismiss", { keys }); await openBackup(); toast("Done. These changes will not be shown again.", "ok"); }
  catch (e) { toast(e.message, "error"); }
}

function showProblems(list) {
  const bar = $("problemBar");
  bar.replaceChildren();
  bar.hidden = !list.length;
  if (!list.length) return;
  const d = el("details");
  d.appendChild(el("summary", null, `${list.length} problem${list.length === 1 ? "" : "s"} in this project's files. Click to see them.`));
  const ul = el("ul");
  for (const p of list.slice(0, 200)) ul.appendChild(el("li", null, p));
  d.appendChild(ul);
  d.appendChild(el("p", "tip", "Excerpts with a problem are not shown until it is fixed. Usually a transcript was edited after coding, so a start or end phrase no longer matches."));
  bar.appendChild(d);
}

// ---------- start screen (home) ----------
function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

function ago(seconds) {
  if (!seconds) return "";
  const d = (Date.now() / 1000 - seconds) / 60;
  if (d < 1) return "Updated just now";
  if (d < 60) return `Updated ${Math.round(d)} min ago`;
  if (d < 60 * 24) return `Updated ${Math.round(d / 60)} h ago`;
  if (d < 60 * 24 * 7) { const n = Math.round(d / 1440); return `Updated ${n} day${n === 1 ? "" : "s"} ago`; }
  return "Updated " + new Date(seconds * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

// distinct hues for project tiles; each project gets one by its place in the
// alphabetical list, so neighbours never share a colour and a colour stays put
const TILE_HUES = [214, 340, 152, 28, 265, 190, 4, 95, 300, 45];

function plural(n, word) { return `${n} ${word}${n === 1 ? "" : "s"}`; }

function projectCard(p, hueValue) {
  const card = el("div", "projCard");
  card.tabIndex = 0;
  card.setAttribute("role", "button");
  card.title = p.path;
  card.onclick = () => openProject(p.path);
  card.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openProject(p.path); } };
  const tile = el("div", "projTile", (p.name.trim()[0] || "?").toUpperCase());
  tile.style.setProperty("--h", hueValue);
  const body = el("div", "projBody");
  body.appendChild(el("div", "projName", p.name));
  body.appendChild(el("div", "projStats", p.sessions
    ? `${plural(p.participants, "participant")} · ${plural(p.sessions, "session")}`
    : "No transcripts yet"));
  if (p.excerpts) body.appendChild(el("div", "projStats", plural(p.excerpts, "excerpt")));
  const foot = el("div", "projFoot", ago(p.updated));
  card.append(tile, body, foot);
  if (!p.in_data) {
    const corner = el("div", "projCorner");
    const tag = el("span", "elsewhere", "Elsewhere");
    tag.title = `Kept outside QCo's data folder: ${p.path}`;
    const x = el("button", "forget", "×");
    x.title = "Remove from this list. The folder is not deleted.";
    x.onclick = async (e) => {
      e.stopPropagation();
      applyStatus(await api("api/recent/forget", { path: p.path }));
      showStart();
    };
    corner.append(tag, x);
    card.appendChild(corner);
  }
  return card;
}

function showStart() {
  document.body.classList.add("noProject");
  for (const t of TABS) $(`view-${t}`).hidden = true;
  $("view-start").hidden = false;
  const name = state.status.user.name || "";
  $("startName").value = name;
  $("greet").hidden = !name;
  $("nameAsk").hidden = !!name;
  $("greetText").textContent = `${greeting()}, ${name}.`;
  const list = [...(state.status.projects || [])].sort((a, b) => (b.updated || 0) - (a.updated || 0));
  $("projCount").textContent = list.length ? String(list.length) : "";
  const grid = $("projectsBox");
  for (const c of [...grid.children]) if (c.id !== "newCard") c.remove();
  closeNewCard();
  const byName = [...list].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  for (const p of list) grid.appendChild(projectCard(p, TILE_HUES[byName.indexOf(p) % TILE_HUES.length]));
  if (!list.length) openNewCard(false);
}

function openNewCard(focus = true) {
  $("newCard").classList.add("open");
  if (focus) setTimeout(() => $("newName").focus(), 0);
}

function closeNewCard() {
  $("newCard").classList.remove("open");
  $("newName").value = "";
}

function hideStart() {
  document.body.classList.remove("noProject");
  $("view-start").hidden = true;
  if (!state.status.user.name) setTimeout(() => $("nameDlg").showModal(), 300);
}

async function saveStartName() {
  if (!document.body.classList.contains("noProject")) return;  // the name box is only shown on the start screen
  const name = $("startName").value.trim();
  if (name !== (state.status.user.name || "")) applyStatus(await api("api/prefs", { name }));
}

async function pickFolder(title) {
  const r = await api("api/pick", { kind: "folder", title });
  if (!r.path) toast("No folder was chosen. If no dialog appeared, use “Type a folder path” at the bottom.", "warn");
  return r.path;
}

async function openProject(path) {
  try {
    await saveStartName();
    const s = await api("api/project/open", { path });
    location.hash = "";
    applyStatus(s);
    await init();
  } catch (e) { toast(e.message, "error"); }
}

async function newProject(path) {
  try {
    await saveStartName();
    const s = await api("api/project/new", { path: path || "", name: $("newName").value.trim() });
    location.hash = "";
    applyStatus(s);
    await init();
    switchTab("transcripts");
    toast("Project created. Add transcripts to begin.", "ok");
  } catch (e) { toast(e.message, "error"); }
}

async function goHome() {
  if (!state.status.project) return;
  if (!confirmDiscard()) return;
  await api("api/project/close", {});
  location.hash = "";
  await init();
}

async function importShared(file, intoOpen = false) {
  if (!intoOpen) return receiveShared(file);
  try {
    await saveStartName();
    const data = await file.arrayBuffer();
    const peek = await (await fetch("api/peek", { method: "POST", body: data })).json();
    if (!peek.ok) throw new Error(peek.error || "This is not a QCo shared project file.");
    const from = peek.exported_by ? ` from ${peek.exported_by}` : "";
    // a copy of this project already exists here: show what the file would change
    let target = intoOpen ? peek.open : null;
    if (!target && peek.match) {
      const ok = confirm(`You already have “${peek.project}” at ${peek.match}.\n\n`
        + `Press OK to review what this file${from} would change in it, and choose what to apply.\n`
        + `Press Cancel to unpack it as a separate new copy instead.`);
      if (ok) target = peek.match;
    }
    if (target) {
      if (isChanged(state.draft) && !confirm("The open excerpt has unsaved changes that will be lost. Continue?")) return;
      state.draft = null;
      const r = await fetch(`api/update/preview?path=${encodeURIComponent(target)}`, { method: "POST", body: data });
      const plan = await r.json();
      if (!r.ok || !plan.ok) throw new Error(plan.error || `Server error ${r.status}`);
      // if another project had to be opened, init() shows the waiting file itself
      if (!state.status.project || state.status.project.root !== target) { location.hash = ""; await init(); }
      else showReceive(plan);
      return;
    }
    toast(`“${peek.project}”${from}. Choose the folder to put it in.`);
    const parent = await pickFolder(`Where should “${peek.project}” be unpacked?`) || $("typedPath").value.trim();
    if (!parent) return;
    const safe = (peek.project || "project").replace(/[^A-Za-z0-9 _.-]+/g, "-").trim() || "project";
    const r = await fetch(`api/import?parent=${encodeURIComponent(parent)}&name=${encodeURIComponent(safe)}`, { method: "POST", body: data });
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error(j.error || `Server error ${r.status}`);
    location.hash = "";
    await init();
    toast(`Opened “${peek.project}” in ${j.root}.` + (j.notes.length ? ` ${j.notes.length} note(s): ${j.notes.slice(0, 2).join(" ")}` : ""),
      j.notes.length ? "warn" : "ok");
  } catch (e) { toast(e.message, "error"); }
}

// A file dropped on the start screen: unpack a new project into the data folder,
// add to an existing copy, or (if they disagree) open the review window.
async function receiveShared(file) {
  try {
    await saveStartName();
    const r = await fetch("api/receive", { method: "POST", body: await file.arrayBuffer() });
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error(j.error || `Server error ${r.status}`);
    location.hash = "";
    await init();  // shows the review window itself when the file is waiting for one
    if (j.action === "imported") {
      toast(`Added “${j.project}” to your projects.` + (j.notes.length ? ` ${j.notes.length} note(s): ${j.notes.slice(0, 2).join(" ")}` : ""),
        j.notes.length ? "warn" : "ok");
    } else if (j.action === "applied") {
      const d = j.done, parts = [];
      if (d.added) parts.push(`${d.added} new session${d.added === 1 ? "" : "s"} of coding`);
      if (d.transcripts) parts.push(`${d.transcripts} transcript${d.transcripts === 1 ? "" : "s"}`);
      if (d.codes_added) parts.push(`${d.codes_added} new code${d.codes_added === 1 ? "" : "s"}`);
      toast(parts.length ? `Added to “${j.project}”: ${parts.join(", ")}. A snapshot was taken first.`
        : `“${j.project}” already has everything in this file.`, "ok");
    }
  } catch (e) { toast(e.message, "error"); }
}

// ---------- sharing: choose what to send ----------
function openShare() {
  if (isChanged(state.draft)) toast("Note: the open excerpt has unsaved changes, which will not be in the shared file.", "warn");
  const have = {};
  for (const f of state.index || []) have[`${f.participant}/${f.workshop}`] = { coded: f.excerpts, transcript: true };
  for (const t of state.transcripts || []) (have[`${t.participant}/${t.workshop}`] ||= { coded: 0 }).transcript = true;
  const table = el("table");
  const head = el("tr");
  for (const h of ["Participant", "Session", "Coding", "Transcript"]) head.appendChild(el("th", null, h));
  table.appendChild(head);
  let last = null;
  for (const p of scopeSessions()) {
    for (const w of scopeSessions(p)) {
      const h = have[`${p}/${w}`] || {};
      const tr = el("tr");
      tr.appendChild(el("td", "p", p === last ? "" : p));
      last = p;
      tr.appendChild(el("td", null, w));
      for (const [kind, ok, label] of [["c", h.coded > 0, h.coded ? `${h.coded} excerpts` : "none"], ["t", h.transcript, ""]]) {
        const td = el("td", "c");
        if (ok) {
          const cb = el("input"); cb.type = "checkbox"; cb.checked = true; cb.dataset.kind = kind; cb.dataset.key = `${p}/${w}`;
          cb.onchange = shareCount;
          td.append(cb, el("span", "tip", label));
        } else td.appendChild(el("span", "tip", label || "—"));
        tr.appendChild(td);
      }
      table.appendChild(tr);
    }
  }
  $("shTable").replaceChildren(table);
  shareCount();
  $("shareDlg").showModal();
}

function shareBoxes(kind) { return [...$("shTable").querySelectorAll(`input[data-kind="${kind}"]`)]; }

function shareCount() {
  const c = shareBoxes("c"), t = shareBoxes("t");
  const nc = c.filter((x) => x.checked).length, nt = t.filter((x) => x.checked).length;
  $("shAllC").checked = nc === c.length; $("shAllC").indeterminate = nc > 0 && nc < c.length;
  $("shAllT").checked = nt === t.length; $("shAllT").indeterminate = nt > 0 && nt < t.length;
  $("shCount").textContent = `${nc} of ${c.length} coded sessions and ${nt} of ${t.length} transcripts will be sent, with the codebook.`;
}

async function downloadShare() {
  const c = shareBoxes("c"), t = shareBoxes("t");
  const pick = (xs) => xs.filter((x) => x.checked).map((x) => x.dataset.key);
  const everything = c.every((x) => x.checked) && t.every((x) => x.checked);
  try {
    const r = await fetch("api/share", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(everything ? {} : { coding: pick(c), transcripts: pick(t) }) });
    if (!r.ok) throw new Error((await r.json()).error || `Server error ${r.status}`);
    const name = (r.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/)?.[1] || "project.qco";
    const url = URL.createObjectURL(await r.blob());
    const a = el("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    $("shareDlg").close();
    toast(`Downloaded ${name}. Send it to your collaborator. They drop it on QCo's start screen, or use “Apply a received file” in the Project window.`, "ok");
  } catch (e) { toast(e.message, "error"); }
}

// ---------- receiving: review and apply ----------
const RC_LABEL = { replace: "Replace with theirs", merge: "Merge", keep: "Keep mine", add: "Add", skip: "Skip" };
const RC_STATUS = { new: "new", same: "same", different: "different", unreadable: "cannot use" };

function showReceive(plan) {
  $("rcTitle").textContent = `Apply “${plan.project || "shared file"}” to ${plan.this_project}`;
  const when = plan.exported_at ? new Date(plan.exported_at) : null;
  $("rcFrom").textContent = (plan.exported_by ? `Sent by ${plan.exported_by}` : "Sender unknown")
    + (when && !isNaN(when) ? ` on ${when.toLocaleString()}.` : ".")
    + (plan.plain_zip ? " This is a plain zip without QCo's file list, so it could not be checked for damage." : "");
  $("rcOther").hidden = plan.same_project;
  $("rcOther").textContent = "This file seems to come from a different project, or from a copy made before QCo gave projects an ID. "
    + "Check that it is the project you expect before applying it.";
  const box = $("rcItems");
  box.replaceChildren();
  const same = [];
  for (const kind of ["transcript", "coding"]) {
    const list = plan.items.filter((it) => it.kind === kind);
    if (!list.length) continue;
    box.appendChild(el("h3", null, kind === "coding" ? "Coding" : "Transcripts"));
    for (const it of list) {
      if (it.status === "same") { same.push(`${it.participant} ${it.session}`); continue; }
      const row = el("div", `rcItem ${it.status}`);
      const what = el("div", "what", `${it.participant} · ${it.session}`);
      what.appendChild(el("span", "status", RC_STATUS[it.status] || it.status));
      row.append(what, el("div", "detail", it.detail));
      if (it.warning) row.appendChild(el("div", "warn", it.warning));
      if (it.lose_on_replace) row.appendChild(el("div", "detail", `Replace would discard ${it.lose_on_replace} of your excerpts or recent edits.`));
      const opts = el("div");
      for (const o of it.options) {
        const lab = el("label", "choice");
        const r = el("input"); r.type = "radio"; r.name = it.key; r.value = o; r.checked = o === it.default;
        lab.append(r, document.createTextNode(RC_LABEL[o] || o));
        opts.appendChild(lab);
      }
      row.appendChild(opts);
      box.appendChild(row);
    }
  }
  if (same.length) box.appendChild(el("p", "rcSame", `Already identical, nothing to do: ${same.join(", ")}.`));
  if (!plan.items.some((it) => it.options.length)) box.appendChild(el("p", "rcSame", "Nothing in this file differs from your copy, apart from the codebook below."));
  const cb = $("rcCodebook");
  cb.replaceChildren(el("h3", null, "Codebook"));
  const a = plan.codebook.added, d = plan.codebook.descriptions_differ;
  cb.appendChild(el("p", "tip", a.length ? `${a.length} new code${a.length === 1 ? "" : "s"} will be added: ${a.slice(0, 8).join("; ")}${a.length > 8 ? "; …" : ""}.`
    : "Their codebook has no codes that you lack."));
  if (d.length) cb.appendChild(el("p", "tip", `${d.length} code${d.length === 1 ? " has" : "s have"} a different description in theirs: ${d.slice(0, 5).join("; ")}${d.length > 5 ? "; …" : ""}.`));
  $("rcDesc").hidden = !d.length;
  document.querySelector('input[name="rcDesc"][value="keep"]').checked = true;
  cb.appendChild(el("p", "tip", "If one of you renamed a code, it will appear under both names. Merge them in the Codebook tab afterwards."));
  if (plan.notes && plan.notes.length) cb.appendChild(el("p", "warn", "Notes: " + plan.notes.slice(0, 4).join(" ")));
  $("rcSettings").hidden = !plan.settings_differ;
  $("receiveDlg").showModal();
}

async function applyReceived() {
  const choices = {};
  for (const r of $("rcItems").querySelectorAll("input[type=radio]:checked")) choices[r.name] = r.value;
  const s = document.querySelector('input[name="rcSet"]:checked');
  if (s) choices.settings = s.value;
  if (!$("rcDesc").hidden) choices.descriptions = document.querySelector('input[name="rcDesc"]:checked').value;
  try {
    const r = await api("api/update/apply", { choices });
    $("receiveDlg").close();
    state.draft = null;
    applyStatus(await getJSON("api/status"));
    await refreshAll();
    const parts = [];
    if (r.replaced) parts.push(`${r.replaced} replaced`);
    if (r.merged) parts.push(`${r.merged} merged`);
    if (r.added) parts.push(`${r.added} added`);
    if (r.transcripts) parts.push(`${r.transcripts} transcript${r.transcripts === 1 ? "" : "s"} updated`);
    if (r.codes_added) parts.push(`${r.codes_added} codes added`);
    toast(`Applied: ${parts.join(", ") || "nothing changed in the coding"}. A snapshot of the earlier state was taken.`
      + (r.problems.length ? ` ${r.problems.length} problem(s) are listed at the top.` : ""), r.problems.length ? "warn" : "ok");
  } catch (e) { toast(e.message, "error"); }
}

async function cancelReceived() {
  $("receiveDlg").close();
  try { await api("api/update/cancel", {}); } catch {}
}

// ---------- project dialog ----------
async function openProjectDialog() {
  const p = state.status.project;
  if (!p) return;
  const s = p.settings;
  $("pdTitle").textContent = p.name;
  $("pdRoot").textContent = `Folder: ${p.root}`;
  $("pdName").value = p.name;
  $("pdSpeakers").value = (s.participant_speakers || []).join(", ");
  $("pdOther").value = s.other_role || "";
  $("pdSuggest").checked = !!s.suggest_within_session;
  $("pdWarn").checked = !!s.warn_non_participant_codes;
  $("pdAllowed").value = (s.non_participant_allowed_codes || []).join("\n");
  fillScope();
  await drawSnapshots();
  $("pdBackupInfo").textContent = backupInfo(state.backup);
  $("projectDlg").showModal();
}

// ---------- clearing and restoring one participant or session ----------
function scopeSessions(pid) {
  const all = (state.index || []).map((f) => [f.participant, f.workshop])
    .concat((state.transcripts || []).map((t) => [t.participant, t.workshop]));
  const byP = {};
  for (const [p, w] of all) (byP[p] = byP[p] || new Set()).add(w);
  const cmp = (a, b) => a.localeCompare(b, undefined, { numeric: true });
  if (pid === undefined) return Object.keys(byP).sort(cmp);
  return [...(byP[pid] || [])].sort(cmp);
}

function fillScope() {
  const sp = $("pdScopeP"), keep = sp.value;
  sp.replaceChildren(new Option("The whole project", ""));
  for (const p of scopeSessions()) sp.appendChild(new Option(p, p));
  sp.value = scopeSessions().includes(keep) ? keep : "";
  scopeChanged();
}

function scopeChanged() {
  const pid = $("pdScopeP").value, ss = $("pdScopeS"), keep = ss.value;
  ss.replaceChildren(new Option("All their sessions", ""));
  for (const w of scopeSessions(pid)) ss.appendChild(new Option(w, w));
  ss.value = scopeSessions(pid).includes(keep) ? keep : "";
  ss.hidden = $("pdClear").hidden = !pid;
}

function scope() {
  const participant = $("pdScopeP").value, session = participant ? $("pdScopeS").value : "";
  const label = participant ? (session ? `${participant} ${session}` : `all of ${participant}`) : "the whole project";
  return { participant, session, label };
}

async function clearScoped() {
  const sc = scope();
  if (!sc.participant) return;
  if (isChanged(state.draft) && !confirm("The open excerpt has unsaved changes that will be lost. Continue?")) return;
  if (!confirm(`Remove every excerpt in ${sc.label}? A snapshot is taken first, so you can restore it later from the list below.`)) return;
  try {
    const r = await api("api/snapshot", { op: "clear", participant: sc.participant, session: sc.session });
    state.draft = null;
    await refreshAll();
    fillScope();
    await drawSnapshots();
    toast(`Cleared ${r.removed} excerpts from ${sc.label}. The snapshot “Before clearing” holds them.`, "ok");
  } catch (e) { toast(e.message, "error"); }
}

async function drawSnapshots() {
  const box = $("pdSnaps");
  box.replaceChildren();
  const { snapshots } = await getJSON("api/snapshots");
  if (!snapshots.length) { box.appendChild(el("p", "tip", "No snapshots yet.")); return; }
  for (const sn of snapshots) {
    const row = el("div", "snapRow");
    const when = new Date(sn.created);
    row.appendChild(el("span", null, `${isNaN(when) ? sn.id : when.toLocaleString()} · ${sn.excerpts} excerpts`
      + (sn.label ? ` · ${sn.label}` : "") + (sn.by ? ` · ${sn.by}` : "")));
    const b = el("button", null, "Restore");
    b.onclick = async () => {
      if (isChanged(state.draft) && !confirm("The open excerpt has unsaved changes that will be lost. Continue?")) return;
      const sc = scope();
      const what = sc.participant
        ? `Replace the current coding of ${sc.label} with the version in this snapshot? Everything else stays as it is now.`
        : "Replace the current codebook and coding with this snapshot?";
      if (!confirm(what + " A snapshot of the current state is taken first.")) return;
      try {
        const r = await api("api/snapshot", { op: "restore", id: sn.id, participant: sc.participant, session: sc.session });
        state.draft = null;
        await refreshAll();
        fillScope();
        await drawSnapshots();
        toast(sc.participant ? `Restored ${r.restored} excerpts for ${sc.label}.` : "Snapshot restored.", "ok");
      } catch (e) { toast(e.message, "error"); }
    };
    row.appendChild(b);
    box.appendChild(row);
  }
}

function setupProjectUI() {
  $("newBtn").onclick = () => newProject(null);
  $("homeLink").onclick = (e) => { e.preventDefault(); goHome(); };
  $("openBtn").onclick = async () => { const f = await pickFolder("Choose a QCo project folder"); if (f) openProject(f); };
  $("typedOpen").onclick = () => { const v = $("typedPath").value.trim(); if (v) openProject(v); };
  $("typedNew").onclick = () => { const v = $("typedPath").value.trim(); if (v) newProject(v); };
  const saveName = async () => { await saveStartName(); if (state.status.user.name) showStart(); };
  $("startNameSave").onclick = saveName;
  $("startName").onkeydown = (e) => { if (e.key === "Enter") saveName(); };
  $("greetChange").onclick = () => { $("greet").hidden = true; $("nameAsk").hidden = false; $("startName").select(); };
  $("newCard").onclick = (e) => { if (!$("newCard").classList.contains("open")) openNewCard(); };
  $("newCard").onkeydown = (e) => {
    if (e.target === $("newCard") && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openNewCard(); }
  };
  $("newName").onkeydown = (e) => { if (e.key === "Enter") newProject(null); if (e.key === "Escape") closeNewCard(); };
  $("newCancel").onclick = (e) => { e.stopPropagation(); closeNewCard(); };
  $("qcoFile").onchange = () => { const f = $("qcoFile").files[0]; if (f) importShared(f); $("qcoFile").value = ""; };
  // a shared file can be dropped anywhere on the home page
  const home = $("view-start"), dz = $("dropZone");
  let depth = 0;
  home.ondragenter = (e) => { e.preventDefault(); depth++; dz.classList.add("over"); };
  home.ondragover = (e) => e.preventDefault();
  home.ondragleave = () => { if (--depth <= 0) { depth = 0; dz.classList.remove("over"); } };
  home.ondrop = (e) => {
    e.preventDefault(); depth = 0; dz.classList.remove("over");
    const f = e.dataTransfer.files[0];
    if (f) importShared(f);
  };

  $("projBtn").onclick = openProjectDialog;
  $("backupBtn").onclick = openBackup;
  $("pdBackupReview").onclick = () => { $("projectDlg").close(); openBackup(); };
  $("pdBackupDownload").onclick = () => { const a = el("a"); a.href = "api/backup/download"; a.download = ""; document.body.appendChild(a); a.click(); a.remove(); };
  $("bkAll").onchange = () => { for (const x of $("bkItems").querySelectorAll("input[type=checkbox]")) x.checked = $("bkAll").checked; };
  $("bkRestore").onclick = bkRestore;
  $("bkDismiss").onclick = bkDismiss;
  $("bkClose").onclick = $("bkDone").onclick = () => $("backupDlg").close();
  $("pdClose").onclick = () => $("projectDlg").close();
  $("pdSave").onclick = async () => {
    try {
      await api("api/settings", {
        name: $("pdName").value.trim(),
        participant_speakers: $("pdSpeakers").value.split(",").map((x) => x.trim()).filter(Boolean),
        other_role: $("pdOther").value.trim() || "Researcher",
        suggest_within_session: $("pdSuggest").checked,
        warn_non_participant_codes: $("pdWarn").checked,
        non_participant_allowed_codes: $("pdAllowed").value.split("\n").map((x) => x.trim()).filter(Boolean),
      });
      applyStatus(await getJSON("api/status"));
      await refreshAll();
      $("projectDlg").close();
      toast("Settings saved.", "ok");
    } catch (e) { toast(e.message, "error"); }
  };
  $("pdScopeP").onchange = scopeChanged;
  $("pdClear").onclick = clearScoped;
  $("pdSnap").onclick = async () => {
    try { await api("api/snapshot", { op: "take", label: $("pdSnapLabel").value }); $("pdSnapLabel").value = ""; await drawSnapshots(); toast("Snapshot taken.", "ok"); }
    catch (e) { toast(e.message, "error"); }
  };
  $("shareBtn").onclick = openShare;
  $("pdShare").onclick = () => { $("projectDlg").close(); openShare(); };
  $("shAllC").onchange = () => { for (const x of shareBoxes("c")) x.checked = $("shAllC").checked; shareCount(); };
  $("shAllT").onchange = () => { for (const x of shareBoxes("t")) x.checked = $("shAllT").checked; shareCount(); };
  $("shGo").onclick = downloadShare;
  $("shCancel").onclick = $("shClose").onclick = () => $("shareDlg").close();
  $("pdReceive").onchange = () => {
    const f = $("pdReceive").files[0];
    $("pdReceive").value = "";
    if (f) { $("projectDlg").close(); importShared(f, true); }
  };
  $("rcApply").onclick = applyReceived;
  $("rcCancel").onclick = $("rcClose").onclick = cancelReceived;
  $("receiveDlg").addEventListener("cancel", () => api("api/update/cancel", {}).catch(() => {}));
  $("pdCloseProject").onclick = async () => {
    if (!confirmDiscard()) return;
    await api("api/project/close", {});
    $("projectDlg").close();
    location.hash = "";
    await init();
  };

  $("attrBtn").onclick = async () => {
    applyStatus(await api("api/prefs", { show_attribution: !state.status.user.show_attribution }));
    renderDetail(); render();
    if (state.tab === "matrix") showMatrix();
    if (state.tab === "codebook") showCodebook();
    if (state.tab === "excerpts") showCodeExcerpts();
  };
  $("userBtn").onclick = () => { $("nameInput").value = state.status.user.name || ""; $("nameDlg").showModal(); };
  $("nameCancel").onclick = () => $("nameDlg").close();
  $("nameSave").onclick = async () => {
    applyStatus(await api("api/prefs", { name: $("nameInput").value.trim() }));
    $("nameDlg").close();
    toast("Name saved.", "ok");
  };
}
