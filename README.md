# نور OS — نظام تشغيل مبني على الذكاء الاصطناعي

نظام تشغيل قابل للتثبيت مبني على Debian 13. فيه مساعد ذكي يعمل **بدون إنترنت تماماً** عبر نموذج محلي مدمج، ويمكنه الاتصال بخدمات سحابية مثل Claude عند توفر الإنترنت. يكتشف التحديثات تلقائياً عند الاتصال، وينزّلها، ويُشعر المستخدم بها.

التفاصيل في [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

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

## بناء ملف ISO
على جهاز بنظام Debian 13 وبصلاحيات المدير:
```bash
sudo apt-get install -y live-build curl zstd
```
```bash
sudo ./distro/build.sh
```
الناتج في `distro/work/*.iso`، ويُحرق على فلاشة USB للتثبيت.

## الاستخدام بعد التثبيت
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

لتفعيل Claude، أضف المفتاح إلى `/etc/nour/secrets.env`:
```
ANTHROPIC_API_KEY=...
```
ثم أعد تشغيل الخدمة: `sudo systemctl restart nour-ai`
