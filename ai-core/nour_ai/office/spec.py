"""The document plan the model produces, and its validation.

Text document (kind = letter | memo | report):
  {"kind": "letter", "language": "ar", "title": "...", "filename": "...",
   "recipient": "...", "subject": "...", "greeting": "...",
   "blocks": [{"type": "heading", "text": "..."},
              {"type": "paragraph", "text": "..."},
              {"type": "bullets", "items": ["...", "..."]},
              {"type": "table", "columns": ["..."], "rows": [["..."]]}],
   "closing": "...", "signature": "..."}

Spreadsheet (kind = spreadsheet):
  {"kind": "spreadsheet", "language": "ar", "title": "...", "filename": "...",
   "sheets": [{"name": "...", "columns": ["..."], "rows": [["...", 12.5]], "totals": ["column name"]}]}
"""
from __future__ import annotations

import re

TEXT_KINDS = ("letter", "memo", "report")
KINDS = TEXT_KINDS + ("spreadsheet",)
BLOCK_TYPES = ("heading", "paragraph", "bullets", "table")
_ARABIC = re.compile(r"[؀-ۿ]")
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


class SpecError(ValueError):
    pass


def _str(v, field: str = "value", required: bool = False) -> str:
    if v is None:
        if required:
            raise SpecError(f"'{field}' is required")
        return ""
    if not isinstance(v, (str, int, float)):
        raise SpecError(f"'{field}' must be text")
    return str(v).strip()


def is_arabic(text: str) -> bool:
    return bool(_ARABIC.search(text or ""))


def safe_filename(name: str, fallback: str = "document") -> str:
    name = _UNSAFE.sub(" ", name).strip(" .")
    name = re.sub(r"\s+", " ", name)[:80]
    return name or fallback


def _table(t: dict, where: str) -> dict:
    cols = t.get("columns")
    rows = t.get("rows")
    if not isinstance(cols, list) or not cols:
        raise SpecError(f"{where}: 'columns' must be a non-empty list")
    if not isinstance(rows, list):
        raise SpecError(f"{where}: 'rows' must be a list")
    cols = [_str(c, f"{where}.columns") for c in cols]
    clean_rows = []
    for i, row in enumerate(rows):
        if not isinstance(row, list):
            raise SpecError(f"{where}: row {i + 1} must be a list")
        row = [c if isinstance(c, (int, float)) and not isinstance(c, bool) else _str(c, f"{where}.rows") for c in row]
        # Pad or trim so every row matches the header.
        clean_rows.append((row + [""] * len(cols))[: len(cols)])
    return {"columns": cols, "rows": clean_rows}


def validate(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise SpecError("the plan must be a JSON object")
    kind = spec.get("kind")
    if kind not in KINDS:
        raise SpecError(f"'kind' must be one of {KINDS}")
    title = _str(spec.get("title"), "title", required=True)
    out = {"kind": kind, "title": title,
           "filename": safe_filename(_str(spec.get("filename"), "filename") or title)}
    lang = spec.get("language")
    out["language"] = lang if lang in ("ar", "en") else ("ar" if is_arabic(title) else "en")

    if kind == "spreadsheet":
        sheets = spec.get("sheets")
        if not isinstance(sheets, list) or not sheets:
            raise SpecError("'sheets' must be a non-empty list")
        out["sheets"] = []
        for i, sh in enumerate(sheets):
            if not isinstance(sh, dict):
                raise SpecError(f"sheet {i + 1} must be an object")
            t = _table(sh, f"sheet {i + 1}")
            totals = [c for c in (sh.get("totals") or []) if c in t["columns"]]
            name = safe_filename(_str(sh.get("name")), f"Sheet{i + 1}")[:31]
            out["sheets"].append({"name": name, **t, "totals": totals})
        return out

    blocks = spec.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise SpecError("'blocks' must be a non-empty list")
    out["blocks"] = []
    for i, b in enumerate(blocks):
        where = f"block {i + 1}"
        if not isinstance(b, dict) or b.get("type") not in BLOCK_TYPES:
            raise SpecError(f"{where}: 'type' must be one of {BLOCK_TYPES}")
        if b["type"] in ("heading", "paragraph"):
            out["blocks"].append({"type": b["type"], "text": _str(b.get("text"), f"{where}.text", required=True)})
        elif b["type"] == "bullets":
            items = b.get("items")
            if not isinstance(items, list) or not items:
                raise SpecError(f"{where}: 'items' must be a non-empty list")
            out["blocks"].append({"type": "bullets", "items": [_str(x, f"{where}.items") for x in items]})
        else:
            out["blocks"].append({"type": "table", **_table(b, where)})
    for field in ("recipient", "subject", "greeting", "closing", "signature"):
        out[field] = _str(spec.get(field), field)
    return out
