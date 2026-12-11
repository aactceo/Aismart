"use strict";
// Nour Hub strings in Arabic and English. Every visible string comes from here; elements in
// index.html name their string with data-i18n (text), data-i18n-ph (placeholder),
// data-i18n-aria (aria-label) or data-i18n-tpl (office template).

const STRINGS = {
  ar: {
    app: "نور", sections: "الأقسام",
    nav_home: "الرئيسية", nav_chat: "المساعد", nav_archive: "الأرشيف", nav_office: "المكتب", nav_settings: "الإعدادات",
    welcome: "أهلاً بك", morning: "صباح الخير", day: "طاب يومك", evening: "مساء الخير",
    req_kind: "نوع الطلب", mode_chat: "اسأل نور", mode_archive: "ابحث في ملفاتي", mode_office: "أنشئ مستنداً",
    ph_chat: "اكتب سؤالك أو طلبك…", ph_archive: "عمّ تبحث في ملفاتك؟", ph_office: "صف المستند الذي تريده…",
    request: "الطلب", go: "انطلق",
    card_ai: "الذكاء الاصطناعي", card_archive: "الأرشيف", card_updates: "التحديثات",
    recent: "أحدث المستندات",
    chat_title: "المساعد", chat_sub: "اسأل بالعربية أو الإنجليزية. الطلبات الخاصة لا تغادر جهازك.",
    ph_message: "اكتب رسالتك…", message: "الرسالة", private: "خاص: على الجهاز فقط",
    new_chat: "محادثة جديدة", send: "إرسال",
    chat_empty: "ابدأ محادثة جديدة. مثال: ساعدني في صياغة رد مهذب على شكوى عميل.",
    thinking: "يفكر", still_thinking: "ما زال يكتب الإجابة… ({s} ث)", loading_model: "يُحمِّل النموذج في الذاكرة لأول مرة، قد يستغرق ذلك دقيقة… ({s} ث)", stopped: "أوقفتَ الإجابة.", no_answer: "لم تصل إجابة.", retry: "أعد المحاولة", stop: "إيقاف", answered_local: "أُجيب على جهازك", answered_via: "أُجيب عبر {p}",
    archive_title: "الأرشيف الذكي", archive_sub: "ابحث بالكلمات أو بالمعنى في مستنداتك، بما فيها الممسوحة ضوئياً.",
    ph_search: "مثال: عقد الإيجار، فاتورة الكهرباء…", search: "بحث", ask_files: "اسأل عن ملفاتك", scan_now: "فهرسة الآن",
    all: "الكل", no_results: "لا توجد نتائج مطابقة.", ask_first: "اكتب سؤالك في خانة البحث أولاً",
    sources: "المصادر: {s}", scan_done: "اكتملت الفهرسة: {a} جديد، {u} محدَّث، {r} محذوف",
    office_title: "المساعد المكتبي", office_sub: "صف المستند الذي تريده، وسيُكتب ويُحفظ في مجلد المستندات.",
    tpl_leave: "خطاب إجازة", tpl_memo: "مذكرة داخلية", tpl_report: "تقرير", tpl_expenses: "جدول مصروفات",
    tpl_leave_text: "اكتب خطاب طلب إجازة سنوية لمدير الموارد البشرية من تاريخ [من] إلى تاريخ [إلى]",
    tpl_memo_text: "اكتب مذكرة داخلية لجميع الموظفين بخصوص [الموضوع]",
    tpl_report_text: "اكتب تقريراً موجزاً عن [الموضوع] يتضمن مقدمة ونتائج وتوصيات",
    tpl_expenses_text: "أنشئ جدول مصروفات فيه البند والمبلغ والملاحظات مع الإجمالي: [البنود والمبالغ]",
    ph_office_long: "مثال: اكتب خطاب شكر لفريق المبيعات على تحقيق المستهدف السنوي",
    doc_desc: "وصف المستند", format: "الصيغة", create_doc: "إنشاء المستند",
    describe_first: "صف المستند الذي تريده أولاً", created: "تم إنشاء «{t}»",
    settings_title: "الإعدادات", my_details: "بياناتي", my_details_sub: "تظهر في توقيع الخطابات التي يكتبها المساعد المكتبي.",
    f_name: "الاسم", f_job: "المسمى الوظيفي", f_org: "الجهة", f_phone: "الهاتف", f_email: "البريد الإلكتروني",
    save: "حفظ", saved: "تم حفظ بياناتك",
    language: "اللغة", language_sub: "لغة واجهة نور وسطح المكتب وجميع البرامج.",
    language_saved: "تم التبديل إلى العربية. سجّل الخروج ثم الدخول ليتحول سطح المكتب بالكامل.",
    check_updates: "البحث عن تحديثات", install_updates: "تثبيت التحديثات",
    open: "فتح", folder: "المجلد", working: "جارٍ العمل…",
    svc_down: "الخدمة متوقفة", online: "متصل بالإنترنت", offline: "يعمل دون إنترنت",
    unavailable: "غير متاح", ai_ready: "جاهز على جهازك", ai_stopped: "النموذج المحلي متوقف",
    cloud_avail: "والخدمات السحابية متاحة: {c}", private_note: "يعمل دون إرسال بياناتك لأي جهة",
    docs_count: "{n} مستند", ocr_count: "منها {n} مقروءة ضوئياً", indexed: "مفهرسة للبحث بالكلمة والمعنى",
    new_nour: "إصدار جديد من نور ({v})", sys_updates: "{n} تحديثاً للنظام",
    updates_avail: "تحديثات متوفرة", ready_install: " — جاهزة للتثبيت", downloading: " — جارٍ التنزيل",
    up_to_date: "النظام محدَّث", last_check: "آخر فحص: {t}", auto_check: "يُفحص تلقائياً عند الاتصال بالإنترنت",
    found_updates: "توجد تحديثات جديدة", update_server_err: "تعذّر الوصول إلى خادم التحديثات",
    update_untrusted: "رُفض ملف التحديثات لأنه غير موقَّع من نور أو منتهي الصلاحية. لم يُنزَّل شيء منه. إن تكرر ذلك فأبلغ الدعم الفني.",
    password_prompt: "ستُطلب منك كلمة مرور المدير لبدء التثبيت",
    mode_offline_only: "محلي فقط (لا يغادر شيء جهازك)", mode_prefer_local: "المحلي أولاً", mode_prefer_cloud: "السحابة أولاً",
    run_mode: "وضع التشغيل", local_model: "النموذج المحلي", ready: "(جاهز)", stopped: "(متوقف)",
    cloud_services: "الخدمات السحابية", not_enabled: " (غير مفعّلة)", none: "لا يوجد",
    internet: "الإنترنت", connected: "متصل", disconnected: "غير متصل",
    no_docs: "لا توجد مستندات مفهرسة بعد. ضع ملفاتك في مجلد المستندات وستُفهرس تلقائياً.",
    err_service: "خدمة الذكاء لا تعمل حالياً. أعد تشغيل الجهاز أو تواصل مع الدعم.",
    err_no_model: "لا يتوفر نموذج ذكاء الآن. تأكد من تشغيل النموذج المحلي.",
    list_sep: "، ",
    managed_by: "تديره: {o}", managed: "الإدارة", locked_note: "مقفل بسياسة الجهة",
    support: "الدعم الفني",
    about: "حول نور", version: "الإصدار", developer: "تطوير", license: "الترخيص",
  },
  en: {
    app: "Nour", sections: "Sections",
    nav_home: "Home", nav_chat: "Assistant", nav_archive: "Archive", nav_office: "Office", nav_settings: "Settings",
    welcome: "Welcome", morning: "Good morning", day: "Good afternoon", evening: "Good evening",
    req_kind: "Request type", mode_chat: "Ask Nour", mode_archive: "Search my files", mode_office: "Create a document",
    ph_chat: "Type a question or request…", ph_archive: "What are you looking for in your files?", ph_office: "Describe the document you need…",
    request: "Request", go: "Go",
    card_ai: "AI", card_archive: "Archive", card_updates: "Updates",
    recent: "Recent documents",
    chat_title: "Assistant", chat_sub: "Ask in English or Arabic. Private requests never leave your computer.",
    ph_message: "Type your message…", message: "Message", private: "Private: on this computer only",
    new_chat: "New chat", send: "Send",
    chat_empty: "Start a new chat. For example: help me write a polite reply to a customer complaint.",
    thinking: "Thinking", still_thinking: "Still writing the answer… ({s}s)", loading_model: "Loading the model into memory for the first time; this can take a minute… ({s}s)", stopped: "You stopped the answer.", no_answer: "No answer arrived.", retry: "Try again", stop: "Stop", answered_local: "Answered on your computer", answered_via: "Answered via {p}",
    archive_title: "Smart archive", archive_sub: "Search your documents by words or meaning, scanned ones included.",
    ph_search: "e.g. lease contract, electricity bill…", search: "Search", ask_files: "Ask about your files", scan_now: "Index now",
    all: "All", no_results: "No matching results.", ask_first: "Type your question in the search box first",
    sources: "Sources: {s}", scan_done: "Indexing finished: {a} new, {u} updated, {r} removed",
    office_title: "Office assistant", office_sub: "Describe the document you need; it is written and saved in your Documents folder.",
    tpl_leave: "Leave request", tpl_memo: "Internal memo", tpl_report: "Report", tpl_expenses: "Expense sheet",
    tpl_leave_text: "Write an annual leave request letter to the HR manager from [start date] to [end date]",
    tpl_memo_text: "Write an internal memo to all staff about [subject]",
    tpl_report_text: "Write a short report on [subject] with an introduction, findings and recommendations",
    tpl_expenses_text: "Create an expense sheet with item, amount and notes columns and a total: [items and amounts]",
    ph_office_long: "e.g. Write a thank-you letter to the sales team for reaching the annual target",
    doc_desc: "Document description", format: "Format", create_doc: "Create document",
    describe_first: "Describe the document you need first", created: "Created “{t}”",
    settings_title: "Settings", my_details: "My details", my_details_sub: "Used in the signature of letters the office assistant writes.",
    f_name: "Name", f_job: "Job title", f_org: "Organization", f_phone: "Phone", f_email: "Email",
    save: "Save", saved: "Your details were saved",
    language: "Language", language_sub: "Language of Nour, the desktop and all applications.",
    language_saved: "Switched to English. Log out and back in to switch the whole desktop.",
    check_updates: "Check for updates", install_updates: "Install updates",
    open: "Open", folder: "Folder", working: "Working…",
    svc_down: "Service stopped", online: "Online", offline: "Working offline",
    unavailable: "Unavailable", ai_ready: "Ready on your computer", ai_stopped: "Local model stopped",
    cloud_avail: "Cloud services available: {c}", private_note: "Works without sending your data anywhere",
    docs_count: "{n} documents", ocr_count: "{n} of them read by OCR", indexed: "Indexed for word and meaning search",
    new_nour: "New Nour release ({v})", sys_updates: "{n} system updates",
    updates_avail: "Updates available", ready_install: " — ready to install", downloading: " — downloading",
    up_to_date: "System is up to date", last_check: "Last checked: {t}", auto_check: "Checked automatically when you go online",
    found_updates: "New updates are available", update_server_err: "Could not reach the update server",
    update_untrusted: "The update list was rejected: it is not signed by Nour or has expired. Nothing was downloaded from it. If this keeps happening, contact support.",
    password_prompt: "You will be asked for the administrator password to start installing",
    mode_offline_only: "Local only (nothing leaves your computer)", mode_prefer_local: "Local first", mode_prefer_cloud: "Cloud first",
    run_mode: "Mode", local_model: "Local model", ready: "(ready)", stopped: "(stopped)",
    cloud_services: "Cloud services", not_enabled: " (not enabled)", none: "None",
    internet: "Internet", connected: "Connected", disconnected: "Not connected",
    no_docs: "No documents indexed yet. Put your files in the Documents folder and they are indexed automatically.",
    err_service: "The AI service is not running. Restart the computer or contact support.",
    err_no_model: "No AI model is available right now. Make sure the local model is running.",
    list_sep: ", ",
    managed_by: "Managed by {o}", managed: "Management", locked_note: "Locked by your organization",
    support: "Support",
    about: "About Nour", version: "Version", developer: "Developed by", license: "License",
  },
};

// Archive categories are stored in Arabic (the classifier's fixed list); English names for display.
const CATEGORY_EN = {
  "عقود": "Contracts", "فواتير": "Invoices", "مراسلات": "Correspondence", "تقارير": "Reports",
  "هويات ووثائق شخصية": "IDs & personal documents", "شهادات": "Certificates", "مالية وبنوك": "Finance & banking",
  "طبية": "Medical", "دراسية": "Education", "قانونية": "Legal", "أخرى": "Other", "غير مصنف": "Unclassified",
};

let LANG = document.documentElement.lang === "en" ? "en" : "ar";

function t(key, vars = {}) {
  const s = STRINGS[LANG][key] ?? STRINGS.ar[key] ?? key;
  return s.replace(/\{(\w+)\}/g, (_, k) => (k in vars ? vars[k] : ""));
}
const catName = c => (LANG === "en" ? CATEGORY_EN[c] || c : c);
const LOCALE = () => (LANG === "ar" ? "ar" : "en-GB");
const fmtNum = n => Number(n).toLocaleString(LOCALE(), { numberingSystem: "latn" });
const fmtDate = (d, opts) => d.toLocaleDateString(LOCALE(), { numberingSystem: "latn", ...opts });
const fmtDateTime = d => d.toLocaleString(LOCALE(), { numberingSystem: "latn" });

function applyLanguage(lang) {
  LANG = lang === "en" ? "en" : "ar";
  const root = document.documentElement;
  root.lang = LANG;
  root.dir = LANG === "ar" ? "rtl" : "ltr";
  document.title = t("app");
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-ph]")) el.placeholder = t(el.dataset.i18nPh);
  for (const el of document.querySelectorAll("[data-i18n-aria]")) el.setAttribute("aria-label", t(el.dataset.i18nAria));
  for (const el of document.querySelectorAll("[data-i18n-tpl]")) el.dataset.template = t(el.dataset.i18nTpl);
  for (const el of document.querySelectorAll("[data-lang]")) el.classList.toggle("active", el.dataset.lang === LANG);
}
