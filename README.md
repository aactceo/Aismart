# نور OS — نظام تشغيل مبني على الذكاء الاصطناعي

**تطوير: a.altarawneh** · *Developed by a.altarawneh*

نظام تشغيل قابل للتثبيت مبني على Debian 13. فيه مساعد ذكي يعمل **بدون إنترنت تماماً** عبر نموذج محلي مدمج، ويمكنه الاتصال بخدمات سحابية مثل Claude عند توفر الإنترنت. يكتشف التحديثات تلقائياً عند الاتصال، وينزّلها، ويُشعر المستخدم بها.

النظام **ثنائي اللغة بالكامل: العربية والإنجليزية**: واجهة نور، وسطح المكتب وبرامجه، وسطر الأوامر، والإشعارات، والتدقيق الإملائي، ولوحة المفاتيح (التبديل بـ Alt+Shift)، والمتصفح، وبرنامج التثبيت.

التفاصيل في [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

*English:* Nour OS is an installable, AI-based operating system built on Debian 13. Its assistant works fully offline with a bundled local model (Qwen3 1.7B, Apache-2.0) and can use cloud services such as Claude when online. It includes smart mail (IMAP/SMTP, sorted and drafted by the assistant) and audio/video meetings with offline AI minutes. The whole system is bilingual, Arabic and English: switch with the language button in Nour (it also switches the desktop at next login).

## مكونات المشروع
| المجلد | المحتوى |
|---|---|
| `ai-core/` | خدمة الذكاء `nour-aid` وأداة الأوامر `nour` (Python) |
| `distro/` | إعدادات بناء ملف ISO (live-build)، والحزم، وخدمات systemd |
| `.github/workflows/` | بناء ISO آلياً على GitHub |

## تشغيل الاختبارات
```bash
cd ai-core && python3 -m unittest discover -s tests -v
```

## تنزيل النظام ومعاينته
كل إصدار يُبنى آلياً على GitHub (`.github/workflows/build-iso.yml`): عند دفع وسم مثل `v0.5.0`، أو يدوياً من تبويب Actions. بعد البناء يُشغَّل النظام في جهاز افتراضي وتُلتقط صور لشاشته بالعربية والإنجليزية، ثم يُنشر كل شيء في صفحة Releases.

**على ويندوز (الأسهل):** نزّل `NourOS-Setup.exe` من صفحة الإصدار وشغّله. البرنامج:
- ينزّل النظام إلى `المستندات\Nour`، ويكمل التنزيل من حيث توقف إذا انقطع.
- يتحقق من سلامة كل جزء ثم يجمع الأجزاء في ملف ISO واحد.
- يعرض تثبيت VirtualBox إن لم يكن مثبتًا، ثم ينشئ الجهاز الافتراضي «Nour OS» ويشغّله.

إعادة تشغيله بعد صدور إصدار جديد تحدّث الجهاز الافتراضي نفسه إلى الإصدار الجديد. لأن الملف غير موقّع رقميًا بعد، قد يظهر تحذير SmartScreen: اختر «مزيد من المعلومات» ثم «تشغيل على أي حال».

ملف ISO مقسّم إلى أجزاء أصغر من 2GB؛ لتنزيله يدويًا نزّل الأجزاء كلها ثم اجمعها:
```bash
cat nour-os-*.iso.part* > nour-os.iso
```
وفي ويندوز: `copy /b part00 + part01 + ... nour-os.iso`.

**التجربة في VirtualBox:** أنشئ جهازاً من نوع Linux / Debian (64-bit)، بذاكرة 8GB على الأقل، و4 معالجات، وقرص 40GB، وفعّل EFI. ثم اختر ملف ISO كقرص ضوئي وشغّل الجهاز. يبدأ النظام مباشرة دون تثبيت، وزر "تثبيت نور" يشغّل برنامج التثبيت (Calamares) الذي يتيح اختيار العربية أو الإنجليزية.

**على جهاز حقيقي (حاسوب أو لابتوب):** اكتب ملف ISO على فلاشة USB بسعة 16GB أو أكثر باستخدام Rufus (وضع DD)، وأقلع منها لتجربة نور دون لمس القرص، ثم ثبّته من زر «تثبيت نور». الخطوات الكاملة ومفاتيح قائمة الإقلاع لكل شركة في [docs/INSTALL-REAL-HARDWARE.md](docs/INSTALL-REAL-HARDWARE.md). On a real PC: see that guide (English summary at the end).

**التوقيع الرقمي:** سياسة توقيع برنامج الإعداد في [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md). Code signing policy: [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md).

## بناء ملف ISO محلياً
على جهاز بنظام Debian 13 وبصلاحيات المدير:
```bash
sudo apt-get install -y live-build xorriso curl zstd python3-venv
```
```bash
sudo ./distro/build.sh
```
الناتج في `distro/work/*.iso`، ويُحرق على فلاشة USB للتثبيت.

## واجهة نور
تُفتح تلقائياً عند تسجيل الدخول، أو من قائمة التطبيقات باسم "نور"، أو بالاختصار Meta+N. تجمع في مكان واحد المساعد والبريد والاجتماعات والأرشيف والمكتب والإعدادات والتحديثات، بأيقونات ثلاثية الأبعاد (تُولَّد بـ `distro/tools/make-icons.py`).
```bash
nour-hub
```
```bash
nour-hub --view mail
```

- **المساعد:** تظهر الإجابة كلمة بكلمة أثناء كتابتها، ويمكن إيقافها. يبقى النموذج المحلي في الذاكرة، ويتوقف الأرشيف عن التصنيف أثناء استخدام المساعد، فلا يتأخر الرد.
- **البريد الذكي (بريد نور):** يعمل مع أي بريد يدعم IMAP وSMTP، مثل بريد الجهة وGmail وYahoo وiCloud. تُحفظ كلمة المرور في حافظة كلمات المرور. يفرز المساعد الوارد على الجهاز نفسه إلى: عاجل، ويحتاج رداً، واجتماعات، وفواتير، ونشرات، وللاطلاع. ويلخّص الرسائل ويستخرج المهام ويترجم ويكتب الردود والرسائل الجديدة ويحسّن الصياغة. تُعرض الرسائل نصاً فقط، فلا صور خارجية ولا سكربتات. يمكن للجهة تحديد خادم بريدها في السياسة (القسم `[mail]`). بريد Microsoft (Outlook) يتطلب تسجيل دخول OAuth، وهو غير مدعوم بعد.
- **الاجتماعات (اجتماعات نور):** اجتماعات بالصوت والصورة عبر Jitsi Meet، برابط عشوائي يصعب تخمينه، ويمكن للجهة تشغيل خادمها الخاص (القسم `[meet]`). يكتب المساعد الدعوة بالبريد. وبعد موافقة المشاركين، يسجّل نور الاجتماع ويحوّله إلى نص على الجهاز دون إنترنت (faster-whisper)، ثم يكتب محضراً فيه الملخص والقرارات والمهام. يُحفظ المحضر مستنداً في «اجتماعات نور» ويمكن إرساله بالبريد، ويُحذف التسجيل الصوتي بعد كتابة المحضر.

## الاستخدام من سطر الأوامر
```bash
nour ask "لخص لي هذا الخطاب في ثلاث نقاط"
```
```bash
nour ask --private "معلومات سرية لا تخرج من الجهاز"
```
```bash
nour ask --provider claude "حلل هذا العقد"
```
```bash
nour status
```
```bash
sudo nour updates install
```

### الأرشفة الذكية
```bash
nour archive scan
```
```bash
nour archive search "عقد الإيجار"
```
```bash
nour archive ask "أين عقد الإيجار الذي وقّعته العام الماضي؟"
```
```bash
nour archive stats
```
الفهرسة تعمل تلقائياً كل 15 دقيقة، والسؤال يبقى على الجهاز ما لم تضف `--provider claude`.

### المساعد المكتبي
```bash
nour office "اكتب خطاب طلب إجازة سنوية لمدير الموارد البشرية من 20 إلى 30 ديسمبر"
```
```bash
nour office -f office "جدول مصروفات ديسمبر: إيجار 12000، كهرباء 450، قرطاسية 380 مع الإجمالي"
```
```bash
nour office -f pdf --open "تقرير موجز عن أداء المبيعات في الربع الرابع"
```
`-f native` ينتج ODT/ODS (الافتراضي)، و`-f office` ينتج DOCX/XLSX، و`-f pdf` ينتج PDF. اكتب اسمك ووظيفتك في `~/.config/nour/profile.toml` ليظهرا في التوقيع.

**تفعيل Claude:** من نور ← الإعدادات ← «Claude — المساعد السحابي»: الصق مفتاحك من console.anthropic.com واضغط «تفعيل Claude». يتحقق نور من المفتاح ويحفظه للجهاز. عند تفعيله يجيب Claude أولاً عند الاتصال بالإنترنت، والنموذج المحلي عند انقطاعه، وإذا تأخر النموذج المحلي أكثر من 25 ثانية ينتقل السؤال إلى Claude تلقائياً. الأسئلة المعلَّمة «خاص» تبقى على الجهاز دائماً.

أو يدوياً من الطرفية، بإضافة المفتاح إلى `/etc/nour/secrets.env`:
```
ANTHROPIC_API_KEY=...
```
ثم أعد تشغيل الخدمة: `sudo systemctl restart nour-ai`

## المطوّر / Developer
نظام نور من تصميم وتطوير **أشرف الطراونة (a.altarawneh)**.

Nour OS is designed and developed by **Ashraf Al Tarawneh (a.altarawneh)**.

## الترخيص / License
نور مرخّص بترخيص **Apache 2.0** (انظر [LICENSE](LICENSE) و[NOTICE](NOTICE)). يحق لك استخدامه وتعديله وتوزيعه، بما في ذلك الاستخدام التجاري، مع الإبقاء على إشعار الحقوق. أما اسم «نور» وشعاره فلا يشملهما الترخيص. للمساهمة انظر [CONTRIBUTING.md](CONTRIBUTING.md).

Nour is licensed under the **Apache License 2.0** (see [LICENSE](LICENSE) and [NOTICE](NOTICE)). You may use, modify and distribute it, commercially too, keeping the copyright notice. The name "Nour" and its logo are not covered by the license. To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md).
