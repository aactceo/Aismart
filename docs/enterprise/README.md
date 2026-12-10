# نور للمؤسسات — دليل مسؤول النظام

يتيح هذا الإصدار لمؤسسة (وزارة، شركة، جامعة) أن تدير إعدادات الذكاء الاصطناعي على كل أجهزة نور من مكان واحد، دون أن تحمل الأجهزة أي مفاتيح سرية، ومع سجل تدقيق لا يحتوي على نصوص المستخدمين.

## الفكرة باختصار

1. تكتب المؤسسة **سياسة** في ملف `policy.toml` وتوقّعها بمفتاحها الخاص.
2. تضع الملف وتوقيعه `policy.toml.sig` على خادم داخلي أو مجلد مشترك.
3. يسحب كل جهاز مسجَّل السياسة كل ساعة (`nour-policy.timer`)، ويتحقق من التوقيع ومن الرقم التسلسلي، ثم يطبّقها.
4. ما تفرضه السياسة يُقفل في واجهة نور ولا يستطيع المستخدم تغييره، وتظهر شارة «يُدار من قِبل: اسم المؤسسة».

لا يقبل الجهاز سياسة:
- غير موقّعة، أو موقّعة بمفتاح غير مسجَّل.
- رقمها التسلسلي أقدم من الحالية، وهذا يمنع إرجاع سياسة قديمة.
- فيها أقسام غير معروفة أو قيم غير صالحة.

إذا انقطع الاتصال يبقى الجهاز على آخر سياسة صحيحة.

## 1) إنشاء مفتاح المؤسسة (مرة واحدة)

على جهاز آمن، ويُفضَّل أن يكون غير متصل:

```bash
nour-release keygen --out ~/org-keys --name org
```

ينتج ملفان:
- `org.key`: المفتاح الخاص، مشفّر بعبارة مرور. احفظه في خزنة ولا تنسخه إلى الأجهزة.
- `org.pub`: المفتاح العام، ويوزَّع على كل الأجهزة.

## 2) كتابة السياسة وتوقيعها

ابدأ من [`policy.example.toml`](policy.example.toml)، ثم تحقق منها ووقّعها:

```bash
nour-enterprise check policy.toml
```

```bash
nour-enterprise sign policy.toml --key ~/org-keys/org.key
```

| القسم | أهم الخيارات |
|---|---|
| `[organization]` | `name` (إلزامي)، `support` (نص يظهر للمستخدم للتواصل مع الدعم) |
| `[policy]` | `serial` (إلزامي، يزيد مع كل تعديل)، `force_private`، `audit`، `allowed_cloud` |
| `[ai]` | `mode`: `offline_only` أو `prefer_local` أو `prefer_cloud` |
| `[[cloud]]` | مزوّدو السحابة المسموحون، ومنها `base_url` لبوابة المؤسسة |
| `[updates]` | `manifest_url` لمرآة التحديثات الداخلية |
| `[archive]` | مجلدات الأرشفة الذكية |

**تنبيه:** ارفع `serial` في كل مرة تعدّل فيها السياسة، وإلا رفضتها الأجهزة لأنها ليست أحدث من الحالية.

## 3) نشر السياسة

ضع `policy.toml` و`policy.toml.sig` معًا في المكان نفسه، مثلًا:

```
https://it.example.internal/nour/policy.toml
https://it.example.internal/nour/policy.toml.sig
```

يكفي أي خادم ويب داخلي. يمكن أيضًا استخدام مسار `file://` على مجلد شبكي مركّب.

## 4) تسجيل الأجهزة

### جهاز واحد

```bash
sudo nour-enterprise enroll --url https://it.example.internal/nour/policy.toml --key org.pub
```

يسجّل الأمر المفتاح في `/etc/nour/org-keys/`، ويحفظ العنوان في `/etc/nour/enterprise.toml`، ثم يطبّق السياسة فورًا.

أوامر أخرى:

```bash
nour-enterprise status
```

```bash
sudo nour-enterprise apply
```

```bash
sudo nour-enterprise leave
```

### نشر جماعي بنسخة ISO خاصة بالمؤسسة

لتجهيز مئات الأجهزة، اجعل التسجيل جزءًا من نسخة التثبيت نفسها. قبل بناء النسخة (`distro/build.sh`) أضف الملفين:

```
distro/config/includes.chroot/etc/nour/enterprise.toml
distro/config/includes.chroot/etc/nour/org-keys/org.pub
```

ويكون محتوى `enterprise.toml`:

```toml
[enterprise]
policy_url = "https://it.example.internal/nour/policy.toml"
```

بعد التثبيت يسحب كل جهاز السياسة خلال دقيقتين من أول إقلاع.

## 5) بوابة الذكاء الاصطناعي: لا مفاتيح على الأجهزة

بدل وضع مفتاح Claude على كل جهاز، تشغّل المؤسسة **بوابة** داخلية تحمل المفتاح وتمرّر الطلبات إلى Claude. يمكن أن تتولى البوابة أيضًا الحصص والتصفية والسجلات المركزية. في السياسة:

```toml
[[cloud]]
name = "gateway"
kind = "claude"
base_url = "https://ai-gateway.example.internal"
```

على الأجهزة المُدارة تمر كل طلبات السحابة عبر خدمة `nour-aid`، فيسري عليها سجل التدقيق وقيود السياسة حتى لو طلبها تطبيق آخر.

## 6) الخصوصية والتدقيق

- مع `force_private = true` لا يغادر أي نص الجهاز. يُقفل «الوضع الخاص» في الواجهة، ويعمل الذكاء المحلي وحده.
- مع `audit = true` يُكتب في `/var/log/nour/audit.jsonl` سطر لكل إجابة فيه: الوقت، والمزوّد، وهل كانت محلية، وطول الإجابة. **لا يُكتب السؤال ولا الإجابة.** صلاحيات الملف `0640`.

## 7) حدود هذا الإصدار (بصراحة)

- السياسة تحكم **مكوّنات نور** فقط: الذكاء الاصطناعي والتحديثات والأرشفة. هي ليست بديلًا عن أدوات إدارة الأجهزة الشاملة (حسابات المستخدمين، الجدار الناري، التطبيقات). لهذه يُنصح بأدوات مثل Ansible أو FreeIPA.
- لا يوجد بعد تقرير مركزي يبيّن الأجهزة وحالتها، فكل جهاز يسحب فقط ولا يرسل. هذا مخطط لإصدار لاحق.
- يستطيع مستخدم يملك صلاحية `root` على جهازه أن يزيل التسجيل. احمِ صلاحيات المسؤول بالطرق المعتادة.

---

# Nour for organizations — admin summary (English)

- Write `policy.toml` (see the example) and bump `[policy] serial` on every change.
- Check it, sign it, and serve the file with its `.sig`:

  ```bash
  nour-enterprise check policy.toml
  ```

  ```bash
  nour-enterprise sign policy.toml --key org.key
  ```

- Enroll a machine:

  ```bash
  sudo nour-enterprise enroll --url <policy url> --key org.pub
  ```

  For mass deployment, bake `/etc/nour/enterprise.toml` and `/etc/nour/org-keys/org.pub` into an organization ISO.
- Machines pull the policy hourly. Each machine rejects a policy that is unsigned, signed by an unknown key, older than its current one (rollback), or invalid, and keeps its last good policy when offline.
- `force_private` keeps all text on the machine. `audit` logs metadata only (never content) to `/var/log/nour/audit.jsonl`. A `base_url` gateway means machines hold no API keys.
- Limits: the policy covers Nour components only, and there is no central inventory reporting yet.
