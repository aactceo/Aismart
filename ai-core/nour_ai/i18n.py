"""Pick Arabic or English for messages shown to people, from the session's locale.

The desktop sets LANG/LANGUAGE from the user's choice (Nour Hub writes plasma-localerc), so
command-line output, notifications and errors follow the same language as the rest of the system."""
from __future__ import annotations

import os


def lang() -> str:
    for var in ("NOUR_LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var, "")
        if v and v not in ("C", "POSIX", "C.UTF-8"):
            return "ar" if v.startswith("ar") else "en"
    return "ar"  # Nour's default language


def tr(ar: str, en: str) -> str:
    return ar if lang() == "ar" else en


def join(items) -> str:
    return ("، " if lang() == "ar" else ", ").join(items)
