# تشغيل نور وتثبيته على جهاز حقيقي — Running and installing Nour on a real PC

نور نظام لينكس كامل مبني على Debian 13، فيعمل على أي حاسوب أو لابتوب 64-bit مثل أي توزيعة لينكس: من فلاشة USB أولاً دون أن يمسّ القرص، ثم يُثبَّت على القرص إن أعجبك.

## 1. ما تحتاجه

| | الحد الأدنى | المُستحسن |
|---|---|---|
| المعالج | 64-bit (Intel أو AMD) من آخر ~10 سنوات | 4 أنوية أو أكثر |
| الذاكرة | 8 GB | 16 GB (الذكاء الاصطناعي المحلي أسرع) |
| القرص | 64 GB | SSD بسعة 128 GB أو أكثر |
| فلاشة USB | 16 GB (سيُمسح ما عليها) | USB 3 |

- **نسخة احتياطية أولاً.** التثبيت قد يمسح القرص. جرّب على جهاز احتياطي أو قرص فارغ إن أمكن.
- معالجات ARM (مثل أجهزة Mac بشرائح Apple M و Snapdragon) غير مدعومة في هذا الإصدار.

## 2. تجهيز الفلاشة (على ويندوز)

1. نزّل أجزاء الـ ISO وملف `SHA256SUMS` من صفحة الإصدار في مجلد واحد، ثم اجمعها من **موجه الأوامر cmd** (وليس PowerShell):
   ```
   copy /b nour-os-0.7.1-amd64.iso.part00 + nour-os-0.7.1-amd64.iso.part01 + nour-os-0.7.1-amd64.iso.part02 nour-os-0.7.1-amd64.iso
   ```
   أو من PowerShell: `cmd /c "copy /b ... "` بالسطر نفسه.
2. (اختياري) تأكد أن الأجزاء سليمة بمطابقتها مع `SHA256SUMS` قبل جمعها: `certutil -hashfile <اسم الجزء> SHA256`.
3. نزّل **Rufus** من موقعه الرسمي rufus.ie وشغّله:
   - Device: الفلاشة.
   - Boot selection: ملف `nour-os-0.7.1-amd64.iso`.
   - Partition scheme: **GPT** (للأجهزة الحديثة UEFI).
   - اضغط START، وعندما يسأل اختر **Write in DD Image mode**.
   - انتظر حتى ينتهي (Ready).

بدائل: **balenaEtcher** (ويندوز/ماك/لينكس) أو **Ventoy** (انسخ ملف ISO إلى الفلاشة مباشرة). على لينكس: `sudo dd if=nour-os-0.7.1-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync` (تأكد من اسم الجهاز sdX).

## 3. الإقلاع من الفلاشة

1. أدخل الفلاشة وأعد تشغيل الجهاز، واضغط مفتاح **قائمة الإقلاع** فور ظهور الشعار:

   | الشركة | المفتاح |
   |---|---|
   | Dell | F12 |
   | HP | F9 (أو Esc ثم F9) |
   | Lenovo | F12 (أو زر Novo الصغير) |
   | ASUS | F8 أو Esc |
   | Acer | F12 |
   | MSI | F11 |
   | Toshiba/Dynabook | F12 |

2. اختر الفلاشة (غالباً باسم `UEFI: <اسم الفلاشة>`).
3. تظهر قائمة نور: اختر التشغيل المباشر. يعمل نور الآن من الفلاشة **دون أي تغيير على القرص**: جرّب الشبكة والصوت والشاشة واللمس والطابعة والمساعد.

إذا لم يقلع:
- **Secure Boot**: ابتداءً من الإصدار 0.7.1 يأتي نور بمحمّل إقلاع موقّع (shim)، فيعمل مع Secure Boot مفعّلاً. في 0.7.0 وما قبله، أو إن رفض الجهاز الإقلاع، عطّل Secure Boot مؤقتاً من إعدادات BIOS/UEFI (F2 أو Del عند التشغيل).
- بعض أجهزة Intel الحديثة تضبط القرص على **RAID/Intel RST**: غيّره إلى **AHCI** في BIOS لكي يرى المثبّت القرص (وفي جهاز عليه ويندوز اقرأ عن ذلك قبل التغيير لأنه قد يمنع ويندوز من الإقلاع).
- شاشة سوداء بعد القائمة: اختر من قائمة الإقلاع خيار **fail-safe** أو اضغط `e` وأضف `nomodeset` إلى سطر `linux`.

## 4. التثبيت على القرص

من سطح المكتب في التشغيل المباشر شغّل **«تثبيت نور»** (Calamares):

1. اللغة: العربية أو English.
2. الموقع والمنطقة الزمنية ولوحة المفاتيح.
3. التقسيم:
   - **مسح القرص**: نور وحده على الجهاز (يُمسح كل شيء).
   - **التثبيت بجانب ويندوز**: يختار المثبّت مساحة من القرص ويضع قائمة إقلاع تختار منها بين نور وويندوز. خذ نسخة احتياطية، وعطّل BitLocker/تشفير الجهاز في ويندوز أولاً.
   - يمكنك تفعيل **تشفير القرص** (موصى به للّابتوبات والجهات الحكومية).
4. اسم المستخدم وكلمة المرور.
5. ثبّت، ثم أعد التشغيل وانزع الفلاشة.

بعد التثبيت: الذكاء الاصطناعي المحلي يعمل فوراً دون إنترنت، والتحديثات من داخل نور تُحفظ (في التشغيل المباشر من الفلاشة تضيع التغييرات عند إعادة التشغيل).

## 5. للمؤسسات والجهات الحكومية

- جرّب أولاً على جهاز أو جهازين من كل طراز موجود لديكم (الشبكة اللاسلكية، الصوت، الطابعات، الماسح الضوئي، النوم والاستئناف) وسجّل النتائج قبل التعميم.
- للنشر على عدد كبير من الأجهزة: ثبّت على جهاز واحد واضبط الإعدادات، ثم انظر [docs/enterprise](enterprise/README.md) لإعدادات السياسات المركزية.

---

## English summary

1. Back up first. Needs a 64-bit PC, 8 GB RAM (16 GB better), a 16 GB+ USB stick.
2. Join the ISO parts (`copy /b` in cmd, or `cat` on Linux/macOS), then write the ISO with **Rufus** (GPT, *DD Image mode*), balenaEtcher or Ventoy.
3. Boot from USB with the boot-menu key (F12 Dell/Lenovo/Acer, F9 HP, F8/Esc ASUS, F11 MSI). Nour runs live without touching the disk.
4. From 0.7.1, builds ship a signed shim, so Secure Boot can stay on; for 0.7.0, disable Secure Boot if the machine refuses to boot. Set Intel RST/RAID to AHCI if the installer sees no disk. Use the fail-safe entry or `nomodeset` on a black screen.
5. Run **Install Nour** (Calamares): erase disk or install alongside Windows (suspend BitLocker first), optional full-disk encryption.
