"use strict";
// Nour Hub front end. All text from documents and models is inserted with textContent, never as HTML.

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const res = await fetch(path, { credentials: "same-origin", ...opts });
  let data = {};
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok) throw new Error(friendlyError(data.error || `HTTP ${res.status}`));
  return data;
}

function friendlyError(e) {
  if (e === "service_unavailable") return t("err_service");
  if (/no provider could answer|cannot reach/.test(e)) return t("err_no_model");
  return e;
}

let toastTimer;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = "toast"), isError ? 6000 : 3000);
}

async function busy(btn, fn) {
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = t("working");
  try { return await fn(); }
  catch (e) { toast(e.message, true); }
  finally { btn.disabled = false; btn.textContent = label; }
}

// ---------------------------------------------------------------- navigation
function show(view) {
  $$(".view").forEach(v => v.classList.toggle("active", v.id === `view-${view}`));
  $$(".nav-item").forEach(b => b.classList.toggle("active", b.dataset.view === view));
  $(".main").scrollTop = 0;
  if (view === "archive") loadCategories();
}
$$(".nav-item").forEach(b => b.addEventListener("click", () => show(b.dataset.view)));
$$("[data-goto]").forEach(b => b.addEventListener("click", () => show(b.dataset.goto)));

// ---------------------------------------------------------------- dates
function greet(name) {
  const hr = new Date().getHours();
  const part = t(hr < 12 ? "morning" : hr < 18 ? "day" : "evening");
  return name ? `${part}${LANG === "ar" ? "،" : ","} ${name.split(" ")[0]}` : part;
}
function renderDates() {
  const now = new Date();
  $("#date-greg").textContent = new Intl.DateTimeFormat(LOCALE(), { dateStyle: "full", numberingSystem: "latn" }).format(now);
  try {
    $("#date-hijri").textContent = new Intl.DateTimeFormat(`${LANG === "ar" ? "ar-SA" : "en"}-u-ca-islamic-umalqura`,
      { day: "numeric", month: "long", year: "numeric", numberingSystem: "latn" }).format(now);
  } catch { $("#date-hijri").textContent = ""; }
}

// ---------------------------------------------------------------- status
let lastStatus = null;
async function refreshStatus() {
  let s;
  try { s = await api("/api/status"); } catch (e) { return toast(e.message, true); }
  lastStatus = s;
  renderStatus(s);
  return s;
}

function renderStatus(s) {
  const svc = s.service || {};
  const up = !svc.error;
  const pill = $("#net-pill");
  pill.className = "pill " + (up && svc.online ? "online" : "offline");
  $("#net-text").textContent = t(!up ? "svc_down" : svc.online ? "online" : "offline");

  $("#greeting").textContent = greet((s.profile || {}).name);

  const cloudReady = (svc.cloud || []).filter(c => c.ready).map(c => c.name);
  const ai = $("#ai-big");
  if (!up) { ai.textContent = t("unavailable"); ai.className = "big attn"; }
  else if (svc.local_ready) { ai.textContent = t("ai_ready"); ai.className = "big ok"; }
  else { ai.textContent = t("ai_stopped"); ai.className = "big attn"; }
  $("#ai-sub").textContent = cloudReady.length && svc.online
    ? t("cloud_avail", { c: cloudReady.join(t("list_sep")) }) : t("private_note");

  const a = s.archive || {};
  $("#arc-big").textContent = t("docs_count", { n: fmtNum(a.documents || 0) });
  $("#arc-sub").textContent = a.ocr_documents ? t("ocr_count", { n: fmtNum(a.ocr_documents) }) : t("indexed");

  renderUpdates(s.updates || {});
  renderFacts(svc, s.mode);
  renderAbout(s);
  renderManaged(svc);
  fillProfile(s.profile || {});
}

const noteText = n => (n && typeof n === "object" ? n[LANG] || n.ar || n.en || "" : n || "");
function renderUpdates(u) {
  const big = $("#upd-big"), sub = $("#upd-sub"), card = $("#card-updates");
  const parts = [];
  if (u.nour_available) parts.push(t("new_nour", { v: u.nour_available }));
  if (u.system_packages) parts.push(t("sys_updates", { n: fmtNum(u.system_packages) }));
  const bdiList = items => items.flatMap((x, i) => i ? [t("list_sep"), h("bdi", {}, x)] : [h("bdi", {}, x)]);
  if (u.has_updates) {
    big.textContent = t("updates_avail"); big.className = "big attn";
    sub.replaceChildren(...bdiList(parts), t(u.downloaded ? "ready_install" : "downloading"));
    card.classList.add("clickable");
    card.onclick = () => show("settings");
  } else {
    big.textContent = t("up_to_date"); big.className = "big ok";
    sub.textContent = u.checked_at ? t("last_check", { t: fmtDateTime(new Date(u.checked_at * 1000)) }) : t("auto_check");
    card.classList.remove("clickable");
    card.onclick = null;
  }
  if (u.has_updates) $("#upd-detail").replaceChildren(...bdiList(parts), ". ", h("bdi", {}, noteText(u.notes)));
  else $("#upd-detail").textContent = (u.error || "").startsWith("untrusted:") ? t("update_untrusted") : sub.textContent;
  $("#upd-install").classList.toggle("hidden", !(u.has_updates && u.downloaded));
}

function renderFacts(svc, mode) {
  const dl = $("#ai-facts");
  dl.replaceChildren();
  const rows = [
    ["run_mode", t(`mode_${svc.mode || mode}`)],
    ["local_model", `${svc.local_model || "-"} ${t(svc.local_ready ? "ready" : "stopped")}`],
    ["cloud_services", (svc.cloud || []).map(c => `${c.name}${c.ready ? "" : t("not_enabled")}`).join(t("list_sep")) || t("none")],
    ["internet", t(svc.online ? "connected" : "disconnected")],
  ];
  for (const [k, v] of rows) dl.append(h("dt", {}, t(k)), h("dd", {}, v));
}

function renderAbout(status) {
  $("#about-facts").replaceChildren(
    h("dt", {}, t("version")), h("dd", {}, h("bdi", {}, status.version || "-")),
    h("dt", {}, t("developer")), h("dd", {}, h("bdi", {}, status.developer || "a.altarawneh")),
    h("dt", {}, t("license")), h("dd", {}, h("bdi", {}, status.license || "Apache-2.0")));
}

// An organization policy: show who manages the machine, and lock what the policy fixed.
function renderManaged(svc) {
  const org = svc.organization;
  $("#org-badge").classList.toggle("hidden", !org);
  if (org) $("#org-text").replaceChildren(t("managed_by", { o: "" }), h("bdi", {}, org.name));
  for (const id of ["#chat-private", "#office-private"]) {
    const box = $(id);
    box.disabled = !!svc.force_private;
    if (svc.force_private) box.checked = true;
    box.closest("label").title = svc.force_private ? t("locked_note") : "";
  }
  if (org) {
    $("#ai-facts").append(h("dt", {}, t("managed")), h("dd", {}, h("bdi", {}, org.name)));
    if (org.support) $("#ai-facts").append(h("dt", {}, t("support")), h("dd", {}, h("bdi", {}, org.support)));
  }
}

// ---------------------------------------------------------------- documents
const EXT_LABEL = n => (n.includes(".") ? n.split(".").pop() : "").slice(0, 4).toUpperCase();
// The extension is shown in the icon; showing it inside Arabic names makes the text direction
// algorithm move it ("عقد 2025.txt" renders as "عقد txt.2025").
const baseName = p => p.split("/").pop();
const stem = n => n.replace(/\.[^.]{1,5}$/, "");
function docItem(d, { snippet = true } = {}) {
  const when = d.modified ? fmtDate(new Date(d.modified * 1000)) : "";
  return h("li", { class: "doc" },
    h("div", { class: "doc-icon" }, EXT_LABEL(d.name || d.path)),
    h("div", {},
      h("div", { class: "doc-name" }, h("bdi", {}, stem(d.name || baseName(d.path))), d.category ? h("span", { class: "tag" }, catName(d.category)) : null),
      h("div", { class: "doc-meta" }, [when, d.summary].filter(Boolean).join(" · ")),
      snippet && d.snippet ? h("div", { class: "doc-snippet" }, d.snippet) : null),
    h("div", { class: "doc-actions" },
      h("button", { class: "btn small", onclick: () => openPath(d.path) }, t("open")),
      h("button", { class: "btn small ghost", onclick: () => openPath(d.path, true) }, t("folder"))));
}

async function openPath(path, folder = false) {
  try { await api("/api/open", { path, folder }); }
  catch (e) { toast(e.message, true); }
}

async function loadRecent() {
  const list = $("#recent-list");
  try {
    const { results } = await api("/api/archive/recent");
    list.replaceChildren(...(results.length ? results.map(d => docItem(d, { snippet: false }))
      : [h("li", { class: "empty" }, t("no_docs"))]));
  } catch (e) { list.replaceChildren(h("li", { class: "empty" }, e.message)); }
}

// ---------------------------------------------------------------- home command bar
let mode = "chat";
$$(".mode").forEach(b => b.addEventListener("click", () => {
  mode = b.dataset.mode;
  $$(".mode").forEach(x => x.classList.toggle("active", x === b));
  $("#command-input").dataset.i18nPh = `ph_${mode}`;
  $("#command-input").placeholder = t(`ph_${mode}`);
  $("#command-input").focus();
}));
$("#command-form").addEventListener("submit", e => {
  e.preventDefault();
  const text = $("#command-input").value.trim();
  if (!text) return;
  $("#command-input").value = "";
  if (mode === "chat") { show("chat"); sendChat(text); }
  else if (mode === "archive") { show("archive"); $("#search-input").value = text; runSearch(); }
  else { show("office"); $("#office-input").value = text; $("#office-input").focus(); }
});

// ---------------------------------------------------------------- chat
let history = [];
let chatAbort = null;   // the answer being written, if any
function renderChatEmpty() {
  if (!history.length) $("#chat-log").replaceChildren(h("div", { class: "chat-empty" }, t("chat_empty")));
}

// Reads a JSON-lines answer as it arrives and calls onEvent for each line.
async function streamApi(path, body, onEvent, signal) {
  const res = await fetch(path, { method: "POST", credentials: "same-origin", signal,
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok || !res.body) {
    let data = {}; try { data = await res.json(); } catch { /* empty */ }
    throw new Error(friendlyError(data.error || `HTTP ${res.status}`));
  }
  const reader = res.body.getReader(), dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
      if (line) onEvent(JSON.parse(line));
    }
  }
}

function setChatBusy(on) {
  $("#chat-send").classList.toggle("hidden", on);
  $("#chat-stop").classList.toggle("hidden", !on);
}

async function sendChat(text) {
  if (chatAbort) return;
  const log = $("#chat-log");
  if (!history.length) log.replaceChildren();
  history.push({ role: "user", content: text });
  log.append(h("div", { class: "msg user" }, text));
  const body = h("div", { class: "msg-text" });
  const status = h("div", { class: "wait" }, h("span", { class: "dots" }, h("i"), h("i"), h("i")), h("span", {}, t("thinking")));
  const bubble = h("div", { class: "msg assistant pending" }, status, body);
  log.append(bubble);
  bubble.scrollIntoView({ block: "end", behavior: "smooth" });

  // If the first words take a while, say why instead of looking frozen.
  const started = Date.now();
  const loaded = (lastStatus && lastStatus.service && lastStatus.service.local_loaded) !== false;
  const tick = setInterval(() => {
    const s = Math.round((Date.now() - started) / 1000);
    status.lastChild.textContent = s < 6 ? t("thinking") : t(loaded ? "still_thinking" : "loading_model", { s });
  }, 1000);

  chatAbort = new AbortController();
  setChatBusy(true);
  let text_ = "", via = null, failed = null;
  try {
    await streamApi("/api/chat/stream", { messages: history, private: $("#chat-private").checked }, ev => {
      if (ev.error) { failed = friendlyError(ev.error); return; }
      if (ev.provider) via = ev;
      if (ev.text) {
        if (!text_) { status.remove(); bubble.classList.remove("pending"); bubble.classList.add("writing"); }
        text_ += ev.text;
        body.textContent = text_;
        bubble.scrollIntoView({ block: "end" });
      }
    }, chatAbort.signal);
  } catch (e) {
    failed = e.name === "AbortError" ? (text_ ? null : t("stopped")) : e.message;
  } finally {
    clearInterval(tick);
    chatAbort = null;
    setChatBusy(false);
  }
  status.remove();
  bubble.className = "msg assistant";
  if (text_) {
    history.push({ role: "assistant", content: text_ });
    if (failed) bubble.append(h("span", { class: "via attn" }, failed));
    else if (via) bubble.append(h("span", { class: "via" }, via.local ? t("answered_local") : t("answered_via", { p: via.provider })));
  } else {
    history.pop();
    bubble.classList.add("failed");
    body.textContent = failed || t("no_answer");
    bubble.append(h("button", { class: "btn small", type: "button", onclick: () => { bubble.previousSibling.remove(); bubble.remove(); sendChat(text); } }, t("retry")));
  }
  bubble.scrollIntoView({ block: "end", behavior: "smooth" });
}
$("#chat-form").addEventListener("submit", e => {
  e.preventDefault();
  const t = $("#chat-input").value.trim();
  if (t && !chatAbort) { $("#chat-input").value = ""; sendChat(t); }
});
$("#chat-stop").addEventListener("click", () => chatAbort && chatAbort.abort());
$("#chat-input").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); }
});
$("#chat-clear").addEventListener("click", () => { if (chatAbort) chatAbort.abort(); history = []; renderChatEmpty(); });

// ---------------------------------------------------------------- archive
let category = null;
function loadCategories() {
  const cats = Object.keys((lastStatus && lastStatus.archive && lastStatus.archive.categories) || {}).filter(c => c !== "غير مصنف");
  const wrap = $("#category-chips");
  wrap.replaceChildren(...(cats.length ? [null, ...cats] : []).map(c =>
    h("button", { type: "button", class: "chip" + (c === category ? " active" : ""), onclick: () => { category = c; loadCategories(); runSearch(); } },
      c ? catName(c) : t("all"))));
}
async function runSearch() {
  const q = $("#search-input").value.trim();
  const list = $("#search-results");
  $("#archive-answer").classList.add("hidden");
  if (!q) return list.replaceChildren();
  try {
    const { results } = await api("/api/archive/search", { query: q, category });
    list.replaceChildren(...(results.length ? results.map(d => docItem(d)) : [h("li", { class: "empty" }, t("no_results"))]));
  } catch (e) { toast(e.message, true); }
}
$("#search-form").addEventListener("submit", e => { e.preventDefault(); runSearch(); });
$("#ask-archive").addEventListener("click", e => busy(e.currentTarget, async () => {
  const q = $("#search-input").value.trim();
  if (!q) return toast(t("ask_first"));
  const res = await api("/api/archive/ask", { question: q });
  const box = $("#archive-answer");
  box.replaceChildren(res.text, h("div", { class: "sources" }, res.sources.length ? t("sources", { s: res.sources.map(s => stem(baseName(s.path))).join(t("list_sep")) }) : ""));
  box.classList.remove("hidden");
  $("#search-results").replaceChildren(...res.sources.map(s => docItem({ ...s, name: s.path.split("/").pop() }, { snippet: false })));
}));
$("#scan-now").addEventListener("click", e => busy(e.currentTarget, async () => {
  const r = await api("/api/archive/scan", {});
  toast(t("scan_done", { a: r.added, u: r.updated, r: r.removed }));
  refreshStatus(); loadRecent();
}));

// ---------------------------------------------------------------- office
let format = "native";
$$(".seg").forEach(b => b.addEventListener("click", () => {
  format = b.dataset.format;
  $$(".seg").forEach(x => x.classList.toggle("active", x === b));
}));
$$("#templates .chip").forEach(b => b.addEventListener("click", () => {
  $("#office-input").value = b.dataset.template;
  $("#office-input").focus();
}));
$("#office-form").addEventListener("submit", e => {
  e.preventDefault();
  const request = $("#office-input").value.trim();
  if (!request) return toast(t("describe_first"));
  busy($("#office-submit"), async () => {
    const res = await api("/api/office", { request, format, private: $("#office-private").checked });
    const name = res.path.split("/").pop();
    $("#office-results").prepend(docItem({ path: res.path, name, summary: res.title, modified: Date.now() / 1000 }, { snippet: false }));
    toast(t("created", { t: res.title }));
    $("#office-input").value = "";
  });
});

// ---------------------------------------------------------------- settings
let profileFilled = false;
function fillProfile(p) {
  if (profileFilled) return;
  for (const el of $("#profile-form").elements) if (el.name) el.value = p[el.name] || "";
  profileFilled = true;
}
$("#profile-form").addEventListener("submit", e => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.currentTarget));
  busy(e.submitter, async () => { await api("/api/profile", body); toast(t("saved")); refreshStatus(); });
});
$("#upd-check").addEventListener("click", e => busy(e.currentTarget, async () => {
  const u = await api("/api/updates/check", {});
  renderUpdates(u);
  const untrusted = (u.error || "").startsWith("untrusted:");
  toast(t(untrusted ? "update_untrusted" : u.has_updates ? "found_updates" : u.error ? "update_server_err" : "up_to_date"), untrusted);
}));
$("#upd-install").addEventListener("click", e => busy(e.currentTarget, async () => {
  await api("/api/updates/install", {});
  toast(t("password_prompt"));
}));

// ---------------------------------------------------------------- language
function relabel() {
  applyLanguage(LANG);
  $("#lang-quick").textContent = LANG === "ar" ? "English" : "العربية";
  $("#lang-quick").lang = LANG === "ar" ? "en" : "ar";
  renderDates();
  renderChatEmpty();
  if (lastStatus) { renderStatus(lastStatus); loadRecent(); }
  if ($("#view-archive").classList.contains("active")) loadCategories();
}
let languageChosen = false;  // a click wins over the saved setting still being loaded
async function setLanguage(lang) {
  languageChosen = true;
  if (lang === LANG) return;
  LANG = lang;
  relabel();
  try { await api("/api/language", { language: lang }); toast(t("language_saved")); }
  catch (e) { toast(e.message, true); }
}
$("#lang-quick").addEventListener("click", () => setLanguage(LANG === "ar" ? "en" : "ar"));
$$("#lang-switch [data-lang]").forEach(b => b.addEventListener("click", () => setLanguage(b.dataset.lang)));

// ---------------------------------------------------------------- start
relabel();
refreshStatus().then(s => {
  if (!languageChosen && s && s.language && s.language !== LANG) { LANG = s.language; relabel(); }
  loadRecent();
});
setInterval(refreshStatus, 60000);
