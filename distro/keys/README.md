# مفاتيح توقيع التحديثات / Update signing keys

كل ملف `*.pub` هنا يُنسخ إلى `/etc/nour/keys/` في النظام، ولا يقبل نور ملف تحديثات إلا إذا كان موقَّعاً بأحد هذه المفاتيح.

**المفتاح الخاص (`.key`) لا يوضع هنا أبداً،** ولا على خادم التحديثات. احفظه على جهاز موثوق، مع نسخة احتياطية في مكان آمن آخر.

إنشاء مفتاح (مرة واحدة):
```bash
nour-release keygen --out ~/nour-keys --name nour-2026
```
ثم انسخ `~/nour-keys/nour-2026.pub` إلى هذا المجلد.

To rotate a key: add the new `.pub`, ship a release signed with the old key, then sign with the new key and remove the old `.pub` in a later release.
