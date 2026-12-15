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
  if (/^[a-z_]+$/.test(e) && t(`err_${e}`) !== `err_${e}`) return t(`err_${e}`);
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
  if (view === "mail") mailOpen();
  if (view === "meet") meetRefresh();
  if (location.hash.slice(1) !== view) window.history.replaceState(null, "", view === "home" ? "/" : `#${view}`);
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
  renderClaude(svc);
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

// Settings -> Claude: turn the cloud assistant on with the user's own key, or off.
function renderClaude(svc) {
  const c = (svc.cloud || []).find(x => x.name === "claude");
  const locked = !!svc.force_private || (svc.locked || []).some(k => ["ai", "cloud", "policy", "private"].includes(k));
  const on = !!(c && c.ready);
  $("#claude-state").textContent = locked ? t("err_locked")
    : on ? (svc.online ? t("claude_on", { m: t(svc.mode === "prefer_cloud" ? "claude_mode_cloud" : "claude_mode_local") }) : t("claude_offline"))
    : t("claude_off");
  $$("#claude-form input, #claude-form button").forEach(x => (x.disabled = locked));
  $("#claude-off").classList.toggle("hidden", !on);
  $("#claude-form").elements.prefer.checked = on ? svc.mode === "prefer_cloud" : true;
}
$("#claude-form").addEventListener("submit", e => {
  e.preventDefault();
  const f = e.target;
  const key = f.elements.key.value.trim();
  if (!key) { f.elements.key.focus(); return; }
  busy(e.submitter, async () => {
    await api("/api/cloud/setup", { key, prefer_cloud: f.elements.prefer.checked });
    f.elements.key.value = "";
    toast(t("claude_saved"));
    await refreshStatus();
  });
});
$("#claude-off").addEventListener("click", e => busy(e.currentTarget, async () => {
  await api("/api/cloud/setup", { remove: true });
  toast(t("claude_stopped"));
  await refreshStatus();
}));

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
  const cloudReady = ((lastStatus && lastStatus.service && lastStatus.service.cloud) || []).some(c => c.ready);
  let switched = null, hint = null;
  const tick = setInterval(() => {
    const s = Math.round((Date.now() - started) / 1000);
    status.lastChild.textContent = switched || (s < 6 ? t("thinking") : t(loaded ? "still_thinking" : "loading_model", { s }));
    if (s >= 40 && !cloudReady && !hint && !$("#chat-private").checked) {
      hint = h("div", { class: "via attn" }, t("slow_hint"), " ",
        h("button", { class: "btn small", type: "button", onclick: () => show("settings") }, t("open_settings")));
      bubble.append(hint);
    }
  }, 1000);

  chatAbort = new AbortController();
  setChatBusy(true);
  let text_ = "", via = null, failed = null;
  try {
    await streamApi("/api/chat/stream", { messages: history, private: $("#chat-private").checked }, ev => {
      if (ev.error) { failed = friendlyError(ev.error); return; }
      if (ev.switch) { switched = t(`switch_${ev.switch}`, { p: "Claude" }); status.lastChild.textContent = switched; return; }
      if (ev.provider) via = ev;
      if (ev.text) {
        if (!text_) { status.remove(); if (hint) hint.remove(); bubble.classList.remove("pending"); bubble.classList.add("writing"); }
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
    else if (via) bubble.append(h("span", { class: "via" }, via.local ? t("answered_local") : t("answered_via", { p: via.provider === "claude" ? "Claude" : via.provider })));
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
// Machines without graphics acceleration (many virtual machines) get the same look without motion.
(function detectLite() {
  let soft = navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 2;
  try {
    const gl = document.createElement("canvas").getContext("webgl");
    const info = gl && gl.getExtension("WEBGL_debug_renderer_info");
    const r = info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl ? "" : "none";
    if (!gl || /llvmpipe|swiftshader|software|virgl|vmware|virtualbox/i.test(r)) soft = true;
  } catch { soft = true; }
  if (soft) document.documentElement.classList.add("lite");
})();
// A gentle 3D tilt that follows the pointer.
function tilt(el) {
  el.classList.add("tilt");
  el.addEventListener("pointermove", e => {
    if (document.documentElement.classList.contains("lite") || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const r = el.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
    el.style.transform = `perspective(700px) rotateX(${(-y * 7).toFixed(2)}deg) rotateY(${(x * 9).toFixed(2)}deg) translateY(-3px)`;
  });
  el.addEventListener("pointerleave", () => (el.style.transform = ""));
}
$$(".tile, .action-card, .stat").forEach(tilt);
relabel();
refreshStatus().then(s => {
  if (!languageChosen && s && s.language && s.language !== LANG) { LANG = s.language; relabel(); }
  loadRecent();
  const first = location.hash.slice(1);
  if (first && $(`#view-${first}`)) show(first);
  mailBadge();
});
setInterval(refreshStatus, 60000);
setInterval(mailBadge, 120000);

// ---------------------------------------------------------------- mail
const CATS = ["urgent", "reply", "meeting", "billing", "newsletter", "fyi"];
const mail = { status: null, cat: null, query: "", current: null, triaging: false };
const cloudName = () => {
  const c = ((lastStatus && lastStatus.service && lastStatus.service.cloud) || []).find(x => x.ready);
  return $("#mail-cloud").checked && c ? c.name : null;
};

async function mailBadge() {
  try {
    const st = await api("/api/mail/status");
    mail.status = st;
    const n = st.configured ? st.unread : 0;
    $("#mail-badge").textContent = n > 99 ? "99+" : fmtNum(n);
    $("#mail-badge").classList.toggle("hidden", !n);
    $("#tile-mail").textContent = n ? fmtNum(n) : "";
  } catch { /* the badge is optional */ }
}

async function mailOpen() {
  let st;
  try { st = await api("/api/mail/status"); } catch (e) { return toast(e.message, true); }
  mail.status = st;
  $("#mail-setup").classList.toggle("hidden", st.configured);
  $("#mailbox").classList.toggle("hidden", !st.configured);
  $("#mail-actions").classList.toggle("hidden", !st.configured);
  if (!st.configured) return;
  renderFolders();
  await mailList();
  mailSync(true);
}

function renderFolders() {
  const st = mail.status || {}, cats = st.categories || {};
  const item = c => h("button", { type: "button", class: "folder" + (c === mail.cat ? " active" : ""),
    onclick: () => { mail.cat = c; renderFolders(); mailList(); } },
    h("i", { class: `c-${c || "all"}` }), t(`cat_${c || "all"}`),
    h("span", { class: "n" }, c ? (cats[c] ? fmtNum(cats[c]) : "") : (st.unread ? fmtNum(st.unread) : "")));
  $("#mail-cats").replaceChildren(item(null), ...CATS.map(item),
    h("button", { type: "button", class: "btn ghost small", onclick: mailSignOut }, t("mail_signout")));
}

async function mailSync(quiet = false) {
  const btn = $("#mail-sync");
  btn.disabled = true;
  try {
    const r = await api("/api/mail/sync", {});
    Object.assign(mail.status, r);
    if (!quiet || r.added) toast(r.added ? t("mail_synced", { n: fmtNum(r.added) }) : t("mail_nothing"));
    renderFolders();
    await mailList();
    mailTriage();
  } catch (e) { if (!quiet) toast(e.message, true); }
  finally { btn.disabled = false; mailBadge(); }
}

// The local model sorts the inbox a few messages at a time, while the user keeps reading.
async function mailTriage() {
  if (mail.triaging) return;
  mail.triaging = true;
  const strip = $("#mail-triage");
  try {
    for (let i = 0; i < 30 && (mail.status.untriaged || 0) > 0; i++) {
      strip.classList.remove("hidden");
      $("#mail-triage-text").textContent = t("mail_sorting", { n: fmtNum(mail.status.untriaged) });
      const r = await api("/api/mail/triage", {});
      Object.assign(mail.status, r);
      renderFolders();
      if (!r.sorted) break;
      await mailList();
    }
  } catch { /* sorting is a bonus: the mail is readable without it */ }
  finally { mail.triaging = false; strip.classList.add("hidden"); }
}

const ago = ts => {
  const d = new Date(ts * 1000), now = new Date();
  return d.toDateString() === now.toDateString()
    ? d.toLocaleTimeString(LOCALE(), { hour: "2-digit", minute: "2-digit", numberingSystem: "latn" })
    : fmtDate(d, { day: "numeric", month: "short" });
};

async function mailList() {
  const list = $("#mail-list");
  try {
    const { messages } = await api("/api/mail/list", { category: mail.cat, query: mail.query });
    list.replaceChildren(...(messages.length ? messages.map(m => h("li", {
      class: "msg-item" + (m.seen ? "" : " unread") + (mail.current === m.id ? " active" : ""), tabindex: "0",
      onclick: () => openMessage(m.id), onkeydown: e => e.key === "Enter" && openMessage(m.id) },
      h("i", { class: `c-${m.category || "all"}`, title: m.category ? t(`cat_${m.category}`) : "" }),
      h("div", { class: "from" }, h("bdi", {}, m.sender || m.sender_email), h("span", { class: "when" }, ago(m.date))),
      h("div", { class: "subj" }, h("bdi", {}, m.subject || "—")),
      h("div", { class: "sum" }, h("bdi", {}, m.summary || m.snippet || "")))) : [h("li", { class: "empty" }, t("mail_empty"))]));
  } catch (e) { list.replaceChildren(h("li", { class: "empty" }, e.message)); }
}
$("#mail-search-form").addEventListener("submit", e => { e.preventDefault(); mail.query = $("#mail-search").value.trim(); mailList(); });
$("#mail-sync").addEventListener("click", () => mailSync());

async function openMessage(id) {
  let m;
  try { ({ message: m } = await api("/api/mail/message", { id })); } catch (e) { return toast(e.message, true); }
  mail.current = id;
  $$(".msg-item").forEach(x => x.classList.remove("active"));
  const out = h("div", { class: "ai-out hidden" });
  const how = h("input", { dir: "auto", placeholder: t("reply_how"), class: "grow" });
  const act = (action, label) => h("button", { class: "btn small", type: "button", onclick: e => mailAI(e.currentTarget, action, m, out, how) }, t(label));
  const who = x => x.map(a => a.name ? `${a.name} <${a.email}>` : a.email).join(", ");
  $("#mail-reader").replaceChildren(...[
    h("div", { class: "ai-bar" }, h("span", { class: "label" }, h("span", { class: "spark" }), t("ai_label")),
      act("summarize", "ai_summarize"), act("tasks", "ai_tasks"), act("translate", "ai_translate"), act("reply", "ai_reply")),
    out,
    h("h2", {}, m.subject || "—"),
    h("div", { class: "meta" }, `${t("from")}: `, h("bdi", {}, m.sender ? `${m.sender} <${m.sender_email}>` : m.sender_email),
      " · ", fmtDateTime(new Date(m.date * 1000)), m.to.length ? h("div", {}, `${t("to_me")}: `, h("bdi", {}, who(m.to))) : null),
    h("div", { class: "body" }, m.body || ""),
    m.attachments.length ? h("div", { class: "atts" }, ...m.attachments.map(a => h("span", { class: "tag" }, h("bdi", {}, a)))) : null,
    h("div", { class: "row" },
      h("button", { class: "btn primary", type: "button", onclick: () => openComposer({ to: m.sender_email, subject: /^(re|رد)\s*:/i.test(m.subject) ? m.subject : `Re: ${m.subject}`, reply_to: m.id }) }, t("reply")),
      h("button", { class: "btn", type: "button", onclick: () => openComposer({ subject: `Fwd: ${m.subject}`, body: `\n\n---------- ${t("forward")} ----------\n${t("from")}: ${m.sender_email}\n${m.subject}\n\n${m.body}` }) }, t("forward")),
      how)].filter(Boolean));
  if (!m.seen) { mailList(); mailBadge(); }
}

async function mailAI(btn, action, m, out, how) {
  await busy(btn, async () => {
    const r = await api("/api/mail/assist", { action, id: m.id, instruction: action === "reply" ? how.value.trim() : action === "translate" ? t("translate_to") : "", provider: cloudName() });
    const via = h("span", { class: "via" }, r.local ? t("answered_local") : t("answered_via", { p: r.provider }));
    if (action === "reply") return openComposer({ to: m.sender_email, subject: r.subject, body: r.body, reply_to: m.id });
    if (action === "tasks") {
      out.replaceChildren(...(r.tasks.length ? [h("ul", {}, ...r.tasks.map(x => h("li", {}, x.task, x.owner || x.due ? ` (${[x.owner, x.due].filter(Boolean).join(" · ")})` : "")))] : [t("no_tasks")]), via);
    } else out.replaceChildren(r.text, via);
    out.classList.remove("hidden");
  });
}

function openComposer(fields = {}) {
  if (!(mail.status && mail.status.configured)) { show("mail"); return toast(t("mail_needed"), true); }
  const f = $("#compose-form");
  for (const k of ["to", "cc", "subject", "body", "reply_to"]) f.elements[k].value = fields[k] || "";
  $("#composer-title").textContent = t(fields.reply_to ? "reply" : "mail_new");
  $("#composer").classList.remove("hidden");
  (fields.to ? f.elements.body : f.elements.to).focus();
}
const closeComposer = () => $("#composer").classList.add("hidden");
$("#mail-new").addEventListener("click", () => openComposer());
$("#compose-close").addEventListener("click", closeComposer);
$("#composer").addEventListener("click", e => { if (e.target.id === "composer") closeComposer(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeComposer(); });
$("#compose-ai").addEventListener("click", e => busy(e.currentTarget, async () => {
  const ask = $("#compose-ask").value.trim();
  if (!ask) return $("#compose-ask").focus();
  const r = await api("/api/mail/assist", { action: "compose", instruction: ask, provider: cloudName() });
  const f = $("#compose-form");
  if (r.to && !f.elements.to.value) f.elements.to.value = r.to;
  f.elements.subject.value = r.subject || f.elements.subject.value;
  f.elements.body.value = r.body;
}));
$("#compose-improve").addEventListener("click", e => busy(e.currentTarget, async () => {
  const f = $("#compose-form");
  if (!f.elements.body.value.trim()) return;
  const r = await api("/api/mail/assist", { action: "improve", draft: f.elements.body.value, provider: cloudName() });
  f.elements.body.value = r.text;
}));
$("#compose-form").addEventListener("submit", e => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.currentTarget));
  busy(e.submitter, async () => {
    await api("/api/mail/send", body);
    toast(t("mail_sent"));
    closeComposer();
    $("#compose-ask").value = "";
  });
});

// Setup: suggest the servers and say what the provider needs as soon as the address is typed.
$("#mail-setup").elements.email.addEventListener("change", async e => {
  const note = $("#mail-note");
  try {
    const r = await api("/api/mail/suggest", { email: e.target.value });
    const f = $("#mail-setup");
    f.elements.imap_host.placeholder = r.account.imap_host; f.elements.smtp_host.placeholder = r.account.smtp_host;
    f.elements.imap_port.placeholder = r.account.imap_port; f.elements.smtp_port.placeholder = r.account.smtp_port;
    note.textContent = r.note ? t(`mail_note_${r.note === "organization" ? "org" : r.note}`) : "";
    note.classList.toggle("hidden", !r.note);
  } catch { note.classList.add("hidden"); }
});
$("#mail-setup").addEventListener("submit", e => {
  e.preventDefault();
  const body = Object.fromEntries([...new FormData(e.currentTarget)].filter(([, v]) => v));
  busy(e.submitter, async () => {
    const r = await api("/api/mail/setup", body);
    toast(t("mail_connected", { e: r.email }));
    e.target.reset();
    mailOpen();
  });
});
async function mailSignOut() {
  if (!confirm(t("mail_signout") + "?")) return;
  try { await api("/api/mail/signout", {}); mail.status = null; mailOpen(); mailBadge(); } catch (e) { toast(e.message, true); }
}

// ---------------------------------------------------------------- meet
let meetTimer = null, meetState = null;
async function meetRefresh() {
  clearTimeout(meetTimer);
  let st;
  try { st = await api("/api/meet/status"); } catch (e) { return toast(e.message, true); }
  const before = meetState && meetState.job && meetState.job.state;
  meetState = st;
  const m = st.meeting;
  $("#meet-current").classList.toggle("hidden", !(m && m.url));
  if (m && m.url) { $("#meet-current-title").textContent = m.title || t("meet_untitled"); $("#meet-link").value = m.url; }
  $("#rec-start").classList.toggle("hidden", st.recording);
  $("#rec-stop").classList.toggle("hidden", !st.recording);
  $("#rec-start").disabled = !st.speech || (st.job && st.job.state === "working");
  $("#speech-missing").classList.toggle("hidden", st.speech);
  $("#meet-badge").classList.toggle("hidden", !st.recording);
  const timer = $("#rec-timer");
  timer.classList.toggle("hidden", !st.recording);
  timer.textContent = `${String(Math.floor(st.elapsed / 60)).padStart(2, "0")}:${String(st.elapsed % 60).padStart(2, "0")}`;
  renderJob(st);
  if (before === "working" && st.job.state === "done") toast(t("minutes_ready", { t: st.job.title }));
  if (st.recording || (st.job && st.job.state === "working")) meetTimer = setTimeout(meetRefresh, st.recording ? 1000 : 2500);
}

function renderJob(st) {
  const box = $("#meet-job"), j = st.job || {};
  if (!st.recording && j.state === "idle") return box.classList.add("hidden");
  box.classList.remove("hidden");
  const step = st.recording ? 0 : j.state === "working" ? (j.step === "writing" ? 2 : 1) : j.state === "done" ? 3 : -1;
  const steps = ["step_rec", "step_transcribe", "step_write", "step_done"].map((k, i) =>
    h("span", { class: i < step || step === 3 ? "done" : i === step ? "on" : "" }, (i < step || step === 3 ? "✓ " : i === step ? "• " : "") + t(k)));
  const kids = [h("div", { class: "steps" }, steps)];
  if (j.state === "failed") kids.push(h("div", { class: "via attn" }, t("minutes_failed", { e: j.error })));
  if (j.state === "done") {
    kids.push(h("div", {}, j.text));
    kids.push(h("div", { class: "row" },
      h("button", { class: "btn primary", type: "button", onclick: () => openPath(j.path) }, t("open_doc")),
      h("button", { class: "btn", type: "button", onclick: () => { show("mail"); setTimeout(() => openComposer({ subject: j.title, body: j.text }), 300); } }, t("send_minutes"))));
  }
  box.replaceChildren(...kids);
}

$("#meet-new-form").addEventListener("submit", e => {
  e.preventDefault();
  busy(e.submitter, async () => { await api("/api/meet/new", { title: e.target.elements.title.value.trim() }); e.target.reset(); meetRefresh(); });
});
$("#meet-join-form").addEventListener("submit", e => {
  e.preventDefault();
  busy(e.submitter, async () => { await api("/api/meet/join", { link: e.target.elements.link.value.trim() }); e.target.reset(); meetRefresh(); });
});
$("#meet-copy").addEventListener("click", async () => {
  const input = $("#meet-link");
  try { await navigator.clipboard.writeText(input.value); } catch { input.select(); document.execCommand("copy"); }
  toast(t("copied"));
});
$("#meet-reopen").addEventListener("click", () => api("/api/meet/join", { link: $("#meet-link").value, title: $("#meet-current-title").textContent }).catch(e => toast(e.message, true)));
$("#meet-invite").addEventListener("click", e => busy(e.currentTarget, async () => {
  if (!(mail.status && mail.status.configured)) await mailBadge();
  const r = await api("/api/meet/invite", { when: $("#meet-when").value.trim(), provider: cloudName() });
  show("mail");
  setTimeout(() => openComposer({ subject: r.subject, body: r.body }), 300);
}));
$("#rec-start").addEventListener("click", e => {
  if (!$("#rec-consent").checked) return toast(t("consent_first"), true);
  busy(e.currentTarget, async () => { await api("/api/meet/record/start", { consent: true }); meetRefresh(); });
});
$("#rec-stop").addEventListener("click", e => busy(e.currentTarget, async () => {
  await api("/api/meet/record/stop", {});
  $("#rec-consent").checked = false;
  meetRefresh();
}));
