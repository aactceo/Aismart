"""Light Arabic normalization so that spelling variants and attached prefixes still match:
إيجار = ايجار ، العقد = عقد ، فاتورة = فاتوره ، الضمان = ضمان."""
from __future__ import annotations

import re

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")  # harakat + tatweel
_MAP = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
})
_WORD = re.compile(r"\w+", re.UNICODE)
# Longest first: definite article with conjunction/preposition prefixes.
_PREFIXES = ("وبال", "فبال", "وال", "فال", "بال", "كال", "لل", "ال")


def _stem(word: str) -> str:
    for p in _PREFIXES:
        if word.startswith(p) and len(word) - len(p) >= 2:
            return word[len(p):]
    return word


def tokens(text: str) -> list[str]:
    text = _DIACRITICS.sub("", text).translate(_MAP).lower()
    return [_stem(w) for w in _WORD.findall(text)]


def normalize(text: str) -> str:
    return " ".join(tokens(text))
