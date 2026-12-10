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
  if (e === "service_unavailable") return "خدمة الذكاء لا تعمل حالياً. أعد تشغيل الجهاز أو تواصل مع الدعم.";
  if (/no provider could answer|cannot reach/.test(e)) return "لا يتوفر نموذج ذكاء الآن. تأكد من تشغيل النموذج المحلي.";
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
  btn.textContent = "جارٍ العمل…";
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
  const part = hr < 12 ? "صباح الخير" : hr < 18 ? "طاب يومك" : "مساء الخير";
  return name ? `${part}، ${name.split(" ")[0]}` : part;
}
function renderDates() {
  const now = new Date();
  $("#date-greg").textContent = new Intl.DateTimeFormat("ar", { dateStyle: "full", numberingSystem: "latn" }).format(now);
  try {
    $("#date-hijri").textContent = new Intl.DateTimeFormat("ar-SA-u-ca-islamic-umalqura",
      { day: "numeric", month: "long", year: "numeric", numberingSystem: "latn" }).format(now);
  } catch { $("#date-hijri").textContent = ""; }
}

// ---------------------------------------------------------------- status
let lastStatus = null;
async function refreshStatus() {
  let s;
  try { s = await api("/api/status"); } catch (e) { return toast(e.message, true); }
  lastStatus = s;
  const svc = s.service || {};
  const up = !svc.error;
  const pill = $("#net-pill");
  pill.className = "pill " + (up && svc.online ? "online" : "offline");
  $("#net-text").textContent = !up ? "الخدمة متوقفة" : svc.online ? "متصل بالإنترنت" : "يعمل دون إنترنت";

  $("#greeting").textContent = greet((s.profile || {}).name);

  const cloudReady = (svc.cloud || []).filter(c => c.ready).map(c => c.name);
  const ai = $("#ai-big");
  if (!up) { ai.textContent = "غير متاح"; ai.className = "big attn"; }
  else if (svc.local_ready) { ai.textContent = "جاهز على جهازك"; ai.className = "big ok"; }
  else { ai.textContent = "النموذج المحلي متوقف"; ai.className = "big attn"; }
  $("#ai-sub").textContent = cloudReady.length && svc.online
    ? `والخدمات السحابية متاحة: ${cloudReady.join("، ")}` : "يعمل دون إرسال بياناتك لأي جهة";

  const a = s.archive || {};
  $("#arc-big").textContent = `${(a.documents || 0).toLocaleString("ar", { numberingSystem: "latn" })} مستند`;
  $("#arc-sub").textContent = a.ocr_documents ? `منها ${a.ocr_documents} مقروءة ضوئياً` : "مفهرسة للبحث بالكلمة والمعنى";

  renderUpdates(s.updates || {});
  renderFacts(svc, s.mode);
  fillProfile(s.profile || {});
}

function renderUpdates(u) {
  const big = $("#upd-big"), sub = $("#upd-sub"), card = $("#card-updates");
  const parts = [];
  if (u.nour_available) parts.push(`إصدار جديد من نور (${u.nour_available})`);
  if (u.system_packages) parts.push(`${u.system_packages} تحديثاً للنظام`);
  const bdiList = items => items.flatMap((t, i) => i ? ["، ", h("bdi", {}, t)] : [h("bdi", {}, t)]);
  if (u.has_updates) {
    big.textContent = "تحديثات متوفرة"; big.className = "big attn";
    sub.replaceChildren(...bdiList(parts), u.downloaded ? " — جاهزة للتثبيت" : " — جارٍ التنزيل");
    card.classList.add("clickable");
    card.onclick = () => show("settings");
  } else {
    big.textContent = "النظام محدَّث"; big.className = "big ok";
    sub.textContent = u.checked_at ? `آخر فحص: ${new Date(u.checked_at * 1000).toLocaleString("ar", { numberingSystem: "latn" })}`
                                   : "يُفحص تلقائياً عند الاتصال بالإنترنت";
    card.classList.remove("clickable");
    card.onclick = null;
  }
  if (u.has_updates) $("#upd-detail").replaceChildren(...bdiList(parts), ". ", u.notes || "");
  else $("#upd-detail").textContent = sub.textContent;
  $("#upd-install").classList.toggle("hidden", !(u.has_updates && u.downloaded));
}

const MODE_NAMES = { offline_only: "محلي فقط (لا يغادر شيء جهازك)", prefer_local: "المحلي أولاً", prefer_cloud: "السحابة أولاً" };
function renderFacts(svc, mode) {
  const dl = $("#ai-facts");
  dl.replaceChildren();
  const rows = [
    ["وضع التشغيل", MODE_NAMES[svc.mode || mode] || mode],
    ["النموذج المحلي", `${svc.local_model || "-"} ${svc.local_ready ? "(جاهز)" : "(متوقف)"}`],
    ["الخدمات السحابية", (svc.cloud || []).map(c => `${c.name}${c.ready ? "" : " (غير مفعّلة)"}`).join("، ") || "لا يوجد"],
    ["الإنترنت", svc.online ? "متصل" : "غير متصل"],
  ];
  for (const [k, v] of rows) dl.append(h("dt", {}, k), h("dd", {}, v));
}

// ---------------------------------------------------------------- documents
const EXT_LABEL = n => (n.includes(".") ? n.split(".").pop() : "").slice(0, 4).toUpperCase();
// The extension is shown in the icon; showing it inside Arabic names makes the text direction
// algorithm move it ("عقد 2025.txt" renders as "عقد txt.2025").
const baseName = p => p.split("/").pop();
const stem = n => n.replace(/\.[^.]{1,5}$/, "");
function docItem(d, { snippet = true } = {}) {
  const when = d.modified ? new Date(d.modified * 1000).toLocaleDateString("ar", { numberingSystem: "latn" }) : "";
  return h("li", { class: "doc" },
    h("div", { class: "doc-icon" }, EXT_LABEL(d.name || d.path)),
    h("div", {},
      h("div", { class: "doc-name" }, h("bdi", {}, stem(d.name || baseName(d.path))), d.category ? h("span", { class: "tag" }, d.category) : null),
      h("div", { class: "doc-meta" }, [when, d.summary].filter(Boolean).join(" · ")),
      snippet && d.snippet ? h("div", { class: "doc-snippet" }, d.snippet) : null),
    h("div", { class: "doc-actions" },
      h("button", { class: "btn small", onclick: () => openPath(d.path) }, "فتح"),
      h("button", { class: "btn small ghost", onclick: () => openPath(d.path, true) }, "المجلد")));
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
      : [h("li", { class: "empty" }, "لا توجد مستندات مفهرسة بعد. ضع ملفاتك في مجلد المستندات وستُفهرس تلقائياً.")]));
  } catch (e) { list.replaceChildren(h("li", { class: "empty" }, e.message)); }
}

// ---------------------------------------------------------------- home command bar
let mode = "chat";
$$(".mode").forEach(b => b.addEventListener("click", () => {
  mode = b.dataset.mode;
  $$(".mode").forEach(x => x.classList.toggle("active", x === b));
  $("#command-input").placeholder = { chat: "اكتب سؤالك أو طلبك…", archive: "عمّ تبحث في ملفاتك؟", office: "صف المستند الذي تريده…" }[mode];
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
function renderChatEmpty() {
  if (!history.length) $("#chat-log").replaceChildren(h("div", { class: "chat-empty" }, "ابدأ محادثة جديدة. مثال: ساعدني في صياغة رد مهذب على شكوى عميل."));
}
async function sendChat(text) {
  const log = $("#chat-log");
  if (!history.length) log.replaceChildren();
  history.push({ role: "user", content: text });
  log.append(h("div", { class: "msg user" }, text));
  const pending = h("div", { class: "msg assistant pending" }, "يفكر");
  log.append(pending);
  pending.scrollIntoView({ block: "end", behavior: "smooth" });
  try {
    const res = await api("/api/chat", { messages: history, private: $("#chat-private").checked });
    history.push({ role: "assistant", content: res.text });
    pending.className = "msg assistant";
    pending.replaceChildren(res.text, h("span", { class: "via" }, res.local ? "أُجيب على جهازك" : `أُجيب عبر ${res.provider}`));
  } catch (e) {
    history.pop();
    pending.className = "msg assistant";
    pending.textContent = e.message;
  }
  pending.scrollIntoView({ block: "end", behavior: "smooth" });
}
$("#chat-form").addEventListener("submit", e => {
  e.preventDefault();
  const t = $("#chat-input").value.trim();
  if (t) { $("#chat-input").value = ""; sendChat(t); }
});
$("#chat-input").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); }
});
$("#chat-clear").addEventListener("click", () => { history = []; renderChatEmpty(); });

// ---------------------------------------------------------------- archive
let category = null;
function loadCategories() {
  const cats = Object.keys((lastStatus && lastStatus.archive && lastStatus.archive.categories) || {}).filter(c => c !== "غير مصنف");
  const wrap = $("#category-chips");
  wrap.replaceChildren(...(cats.length ? [null, ...cats] : []).map(c =>
    h("button", { type: "button", class: "chip" + (c === category ? " active" : ""), onclick: () => { category = c; loadCategories(); runSearch(); } },
      c || "الكل")));
}
async function runSearch() {
  const q = $("#search-input").value.trim();
  const list = $("#search-results");
  $("#archive-answer").classList.add("hidden");
  if (!q) return list.replaceChildren();
  try {
    const { results } = await api("/api/archive/search", { query: q, category });
    list.replaceChildren(...(results.length ? results.map(d => docItem(d)) : [h("li", { class: "empty" }, "لا توجد نتائج مطابقة.")]));
  } catch (e) { toast(e.message, true); }
}
$("#search-form").addEventListener("submit", e => { e.preventDefault(); runSearch(); });
$("#ask-archive").addEventListener("click", e => busy(e.currentTarget, async () => {
  const q = $("#search-input").value.trim();
  if (!q) return toast("اكتب سؤالك في خانة البحث أولاً");
  const res = await api("/api/archive/ask", { question: q });
  const box = $("#archive-answer");
  box.replaceChildren(res.text, h("div", { class: "sources" }, res.sources.length ? `المصادر: ${res.sources.map(s => stem(baseName(s.path))).join("، ")}` : ""));
  box.classList.remove("hidden");
  $("#search-results").replaceChildren(...res.sources.map(s => docItem({ ...s, name: s.path.split("/").pop() }, { snippet: false })));
}));
$("#scan-now").addEventListener("click", e => busy(e.currentTarget, async () => {
  const r = await api("/api/archive/scan", {});
  toast(`اكتملت الفهرسة: ${r.added} جديد، ${r.updated} محدَّث، ${r.removed} محذوف`);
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
  if (!request) return toast("صف المستند الذي تريده أولاً");
  busy($("#office-submit"), async () => {
    const res = await api("/api/office", { request, format, private: $("#office-private").checked });
    const name = res.path.split("/").pop();
    $("#office-results").prepend(docItem({ path: res.path, name, summary: res.title, modified: Date.now() / 1000 }, { snippet: false }));
    toast(`تم إنشاء «${res.title}»`);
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
  busy(e.submitter, async () => { await api("/api/profile", body); toast("تم حفظ بياناتك"); refreshStatus(); });
});
$("#upd-check").addEventListener("click", e => busy(e.currentTarget, async () => {
  const u = await api("/api/updates/check", {});
  renderUpdates(u);
  toast(u.has_updates ? "توجد تحديثات جديدة" : u.error ? "تعذّر الوصول إلى خادم التحديثات" : "النظام محدَّث");
}));
$("#upd-install").addEventListener("click", e => busy(e.currentTarget, async () => {
  await api("/api/updates/install", {});
  toast("ستُطلب منك كلمة مرور المدير لبدء التثبيت");
}));

// ---------------------------------------------------------------- start
renderDates();
renderChatEmpty();
refreshStatus().then(loadRecent);
setInterval(refreshStatus, 60000);
