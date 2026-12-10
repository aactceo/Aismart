"""SQLite archive index: full-text search (FTS5, Arabic-normalized) plus semantic vectors."""
from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
import time
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from .arabic import normalize, tokens
from .extract import SUPPORTED, ExtractError, extract

log = logging.getLogger("nour.archive")

Embedder = Callable[[list[str]], list[list[float]]]
Classifier = Callable[[str, str], dict]   # (file name, text) -> {"category": ..., "summary": ...}

CHUNK_CHARS = 900
CHUNK_OVERLAP = 120
MAX_FILE_BYTES = 200 * 1024 * 1024
RRF_K = 60
# Below this cosine similarity a passage is not considered related to the query.
# Tuned for bge-m3; measure on real documents before changing.
DEFAULT_MIN_SIMILARITY = 0.45
STOPWORDS = {normalize(w) for w in (
    "في من على الى إلى عن مع هذا هذه ذلك التي الذي الذين ما ماذا أين اين كيف متى هل لماذا او أو و ثم "
    "كان كانت يكون قد لقد لم لن ان أن إن كل بعض عند لدي لدى انا أنا نحن هو هي هم ابحث اعطني أريد اريد "
    "the a an of to in on for and or is are was where what which find show me my"
).split()}

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
  id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, mtime REAL NOT NULL, size INTEGER NOT NULL,
  ocr INTEGER NOT NULL DEFAULT 0, category TEXT, summary TEXT, indexed_at REAL NOT NULL, error TEXT);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL REFERENCES docs(id) ON DELETE CASCADE,
  ord INTEGER NOT NULL, text TEXT NOT NULL, embedding BLOB);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(norm, tokenize='unicode61');
"""


@dataclass
class SearchHit:
    path: str
    score: float
    snippet: str
    category: str | None
    summary: str | None
    modified: float


@dataclass
class ScanReport:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    failed: list[str] = field(default_factory=list)


def chunk(text: str) -> list[str]:
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if len(text) <= CHUNK_CHARS:
        return [text] if text else []
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + CHUNK_CHARS)
        if end < len(text):  # cut at a line or word boundary when possible
            cut = max(text.rfind("\n", start, end), text.rfind(" ", start, end))
            if cut > start + CHUNK_CHARS // 2:
                end = cut
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return [c for c in out if c]


def _unit(vec: list[float]) -> array:
    n = math.sqrt(sum(x * x for x in vec)) or 1.0
    return array("f", (x / n for x in vec))


def _fts_query(query: str) -> str | None:
    terms = [t for t in tokens(query) if t not in STOPWORDS and len(t) > 1]
    if not terms:
        return None
    return " OR ".join(f'"{t}"*' for t in dict.fromkeys(terms))


class Archive:
    def __init__(self, db_path: Path, embedder: Embedder | None = None, classifier: Classifier | None = None,
                 min_similarity: float = DEFAULT_MIN_SIMILARITY):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        self.embedder = embedder
        self.classifier = classifier
        self.min_similarity = min_similarity

    # ---------- indexing ----------
    @staticmethod
    def _walk(folders: Iterable[Path]) -> Iterable[Path]:
        for folder in folders:
            if not folder.is_dir():
                continue
            for root, dirs, files in os.walk(folder):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for name in files:
                    p = Path(root) / name
                    if not name.startswith(".") and p.suffix.lower() in SUPPORTED:
                        yield p

    def scan(self, folders: list[Path], classify_limit: int = 50) -> ScanReport:
        report = ScanReport()
        folders = [f.expanduser().resolve() for f in folders]
        seen: set[str] = set()
        classified = 0
        for path in self._walk(folders):
            try:
                st = path.stat()
            except OSError:
                continue
            key = str(path)
            seen.add(key)
            row = self.db.execute("SELECT id, mtime, size, error FROM docs WHERE path = ?", (key,)).fetchone()
            # Unchanged files are skipped; files that failed before are retried (e.g. OCR now installed).
            if row and row[1] == st.st_mtime and row[2] == st.st_size and row[3] is None:
                report.unchanged += 1
                continue
            if st.st_size > MAX_FILE_BYTES:
                continue
            do_classify = self.classifier is not None and classified < classify_limit
            ok = self._index_file(path, st, row[0] if row else None, do_classify)
            classified += do_classify and ok
            if not ok:
                report.failed.append(key)
            elif row:
                report.updated += 1
            else:
                report.added += 1
        # Forget files that were deleted from the scanned folders.
        for doc_id, p in self.db.execute("SELECT id, path FROM docs").fetchall():
            if p not in seen and any(Path(p).is_relative_to(f) for f in folders):
                self._delete(doc_id)
                report.removed += 1
        self.db.commit()
        return report

    def _delete(self, doc_id: int) -> None:
        ids = [r[0] for r in self.db.execute("SELECT id FROM chunks WHERE doc_id = ?", (doc_id,))]
        self.db.executemany("DELETE FROM chunks_fts WHERE rowid = ?", [(i,) for i in ids])
        self.db.execute("DELETE FROM docs WHERE id = ?", (doc_id,))

    def _index_file(self, path: Path, st: os.stat_result, doc_id: int | None, do_classify: bool) -> bool:
        if doc_id is not None:
            self._delete(doc_id)
        try:
            text, ocr = extract(path)
            error = None
        except (ExtractError, OSError, UnicodeError, ValueError) as e:
            log.warning("cannot extract %s: %s", path, e)
            text, ocr, error = "", False, str(e)
        pieces = chunk(text)
        vectors: list[array | None] = [None] * len(pieces)
        if self.embedder and pieces:
            try:
                vectors = [_unit(v) for v in self.embedder(pieces)]
            except Exception as e:  # embedding model missing or busy: keyword search still works
                log.warning("embedding failed for %s: %s", path, e)
        meta = {}
        if do_classify and text.strip():
            try:
                meta = self.classifier(path.name, text[:3000]) or {}
            except Exception as e:
                log.warning("classification failed for %s: %s", path, e)
        cur = self.db.execute(
            "INSERT INTO docs(path, mtime, size, ocr, category, summary, indexed_at, error) VALUES (?,?,?,?,?,?,?,?)",
            (str(path), st.st_mtime, st.st_size, int(ocr), meta.get("category"), meta.get("summary"), time.time(), error))
        new_id = cur.lastrowid
        # The file name is searchable too.
        name_terms = normalize(path.stem.replace("_", " ").replace("-", " "))
        for i, (piece, vec) in enumerate(zip(pieces or [""], vectors or [None])):
            c = self.db.execute("INSERT INTO chunks(doc_id, ord, text, embedding) VALUES (?,?,?,?)",
                                (new_id, i, piece, vec.tobytes() if vec is not None else None))
            self.db.execute("INSERT INTO chunks_fts(rowid, norm) VALUES (?, ?)",
                            (c.lastrowid, f"{name_terms} {normalize(piece)}"))
        return error is None

    # ---------- search ----------
    def _keyword_ranks(self, query: str, limit: int) -> dict[int, int]:
        q = _fts_query(query)
        if not q:
            return {}
        rows = self.db.execute(
            "SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?", (q, limit))
        return {r[0]: rank for rank, r in enumerate(rows)}

    def _semantic_ranks(self, query: str, limit: int) -> dict[int, int]:
        if not self.embedder:
            return {}
        try:
            qv = _unit(self.embedder([query])[0])
        except Exception as e:
            log.warning("query embedding failed: %s", e)
            return {}
        scored = []
        for cid, blob in self.db.execute("SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL"):
            v = array("f")
            v.frombytes(blob)
            if len(v) == len(qv):
                sim = sum(a * b for a, b in zip(qv, v))
                if sim >= self.min_similarity:
                    scored.append((sim, cid))
        scored.sort(reverse=True)
        return {cid: rank for rank, (_, cid) in enumerate(scored[:limit])}

    def search(self, query: str, limit: int = 10, category: str | None = None) -> list[SearchHit]:
        pool = max(50, limit * 5)
        fused: dict[int, float] = {}
        for ranks in (self._keyword_ranks(query, pool), self._semantic_ranks(query, pool)):
            for cid, rank in ranks.items():
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
        best: dict[int, tuple[float, int]] = {}  # doc_id -> (score, chunk_id)
        for cid, score in fused.items():
            row = self.db.execute("SELECT doc_id FROM chunks WHERE id = ?", (cid,)).fetchone()
            if row and score > best.get(row[0], (0, 0))[0]:
                best[row[0]] = (score, cid)
        hits = []
        for doc_id, (score, cid) in sorted(best.items(), key=lambda kv: -kv[1][0]):
            path, cat, summ, mtime = self.db.execute(
                "SELECT path, category, summary, mtime FROM docs WHERE id = ?", (doc_id,)).fetchone()
            if category and cat != category:
                continue
            text = self.db.execute("SELECT text FROM chunks WHERE id = ?", (cid,)).fetchone()[0]
            hits.append(SearchHit(path, round(score, 5), text[:400], cat, summ, mtime))
            if len(hits) == limit:
                break
        return hits

    def recent(self, limit: int = 8) -> list[SearchHit]:
        rows = self.db.execute(
            "SELECT d.path, d.category, d.summary, d.mtime, COALESCE(c.text, '') FROM docs d "
            "LEFT JOIN chunks c ON c.doc_id = d.id AND c.ord = 0 ORDER BY d.mtime DESC LIMIT ?", (limit,))
        return [SearchHit(p, 0.0, (t or "")[:200], cat, summ, m) for p, cat, summ, m, t in rows]

    def stats(self) -> dict:
        q = lambda sql: self.db.execute(sql).fetchone()[0]
        cats = dict(self.db.execute("SELECT COALESCE(category, 'غير مصنف'), COUNT(*) FROM docs GROUP BY 1").fetchall())
        return {"documents": q("SELECT COUNT(*) FROM docs"), "chunks": q("SELECT COUNT(*) FROM chunks"),
                "ocr_documents": q("SELECT COUNT(*) FROM docs WHERE ocr = 1"),
                "failed": q("SELECT COUNT(*) FROM docs WHERE error IS NOT NULL"),
                "with_vectors": q("SELECT COUNT(*) FROM chunks WHERE embedding IS NOT NULL"),
                "categories": cats}

    def close(self) -> None:
        self.db.close()
