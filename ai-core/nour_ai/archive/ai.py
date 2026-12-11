"""The AI parts of the archive: local embeddings, automatic classification, and answering questions."""
from __future__ import annotations

import json
import re
import time

from ..providers._http import post_json
from ..providers.base import Provider, ProviderError
from ..router import Router
from .index import Archive

CATEGORIES = ["عقود", "فواتير", "مراسلات", "تقارير", "هويات ووثائق شخصية", "شهادات",
              "مالية وبنوك", "طبية", "دراسية", "قانونية", "أخرى"]


class OllamaEmbedder:
    """Embeddings from the local multilingual model: works with no internet."""

    def __init__(self, url: str, model: str, batch: int = 16):
        self.url = url.rstrip("/")
        self.model = model
        self.batch = batch

    def __call__(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            data = post_json(f"{self.url}/api/embed", {"model": self.model, "input": texts[i:i + self.batch]})
            out.extend(data["embeddings"])
        return out


def make_classifier(local: Provider):
    """Classification always uses the local model: document contents never leave the machine for it."""
    prompt = (
        "صنّف المستند التالي في فئة واحدة فقط من هذه الفئات: " + "، ".join(CATEGORIES) + ".\n"
        "ثم اكتب ملخصاً من جملة واحدة بلغة المستند.\n"
        'أجب بـ JSON فقط بهذا الشكل: {"category": "...", "summary": "..."}\n\n'
    )

    def classify(name: str, text: str) -> dict:
        reply = local.chat([{"role": "user", "content": f"{prompt}اسم الملف: {name}\n\n{text}"}])
        m = re.search(r"\{.*\}", reply, re.S)
        if not m:
            return {}
        data = json.loads(m.group(0))
        cat = data.get("category", "").strip()
        return {"category": cat if cat in CATEGORIES else "أخرى", "summary": str(data.get("summary", ""))[:300]}

    return classify


def answer(question: str, archive: Archive | None, router: Router, private: bool = True,
           provider: str | None = None, limit: int = 6, hits: list | None = None) -> dict:
    """Find the relevant documents (or use the hits given), then let the assistant answer from them.
    private=True (the default) keeps document contents on this machine."""
    if hits is None:
        hits = archive.search(question, limit=limit)
    if not hits:
        return {"text": "لم أجد مستندات مطابقة في الأرشيف.", "sources": [], "provider": None}
    blocks = []
    for i, h in enumerate(hits, 1):
        modified = time.strftime("%Y-%m-%d", time.localtime(h.modified))
        blocks.append(f"[{i}] الملف: {h.path}\nآخر تعديل: {modified}\nالفئة: {h.category or '-'}\nمقتطف:\n{h.snippet}")
    today = time.strftime("%Y-%m-%d")
    content = (
        f"تاريخ اليوم: {today}\n"
        "أجب عن سؤال المستخدم اعتماداً على المستندات التالية فقط من أرشيفه. "
        "اذكر رقم المستند ومساره عند الإشارة إليه. إذا لم تكفِ المستندات للإجابة فقل ذلك بوضوح.\n\n"
        + "\n\n".join(blocks) + f"\n\nالسؤال: {question}"
    )
    try:
        ans = router.ask([{"role": "user", "content": content}], private=private, prefer=provider)
        text, used = ans.text, ans.provider
    except ProviderError as e:
        text, used = f"تعذّر توليد إجابة ({e}). هذه أقرب المستندات:", None
    return {"text": text, "provider": used,
            "sources": [{"path": h.path, "category": h.category, "summary": h.summary} for h in hits]}
