"""Text extraction from documents, with OCR (Arabic + English) for scans and images.
Uses poppler-utils, tesseract and ocrmypdf from the OS image; Office formats are read directly."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".log", ".rtf"}
OFFICE_EXT = {".docx": ("word/document.xml",), ".pptx": ("ppt/slides/",), ".xlsx": ("xl/sharedStrings.xml",),
              ".odt": ("content.xml",), ".ods": ("content.xml",), ".odp": ("content.xml",)}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED = TEXT_EXT | set(OFFICE_EXT) | IMAGE_EXT | {".pdf"}
OCR_LANGS = "ara+eng"
MIN_PDF_TEXT = 40  # fewer characters than this means the PDF is a scan


class ExtractError(RuntimeError):
    pass


def _run(cmd: list[str], timeout: int = 600) -> str:
    if not shutil.which(cmd[0]):
        raise ExtractError(f"{cmd[0]} is not installed")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise ExtractError(f"{cmd[0]} failed: {r.stderr.strip()[:200]}")
    return r.stdout


def _office(path: Path, members: tuple[str, ...]) -> str:
    parts = []
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if any(n == m or (m.endswith("/") and n.startswith(m) and n.endswith(".xml")) for m in members))
        for name in names:
            root = ElementTree.fromstring(z.read(name))
            # One line per paragraph-like element keeps words from running together.
            for el in root.iter():
                tag = el.tag.rsplit("}", 1)[-1]
                if tag in ("p", "si", "h") :
                    line = "".join(el.itertext()).strip()
                    if line:
                        parts.append(line)
    return "\n".join(parts)


def _ocr_image(path: Path) -> str:
    return _run(["tesseract", str(path), "stdout", "-l", OCR_LANGS])


def _pdf(path: Path) -> tuple[str, bool]:
    text = _run(["pdftotext", "-layout", str(path), "-"])
    if len(text.strip()) >= MIN_PDF_TEXT:
        return text, False
    with tempfile.TemporaryDirectory() as tmp:
        sidecar = Path(tmp) / "text.txt"
        try:
            _run(["ocrmypdf", "--quiet", "--skip-text", "-l", OCR_LANGS, "--sidecar", str(sidecar),
                  str(path), str(Path(tmp) / "out.pdf")], timeout=1800)
            return sidecar.read_text(errors="replace"), True
        except ExtractError:
            # Fallback with fewer dependencies: render pages to images, OCR each one.
            _run(["pdftoppm", "-r", "300", "-png", str(path), str(Path(tmp) / "page")], timeout=1800)
            pages = sorted(Path(tmp).glob("page*.png"))
            return "\n".join(_ocr_image(p) for p in pages), True


def extract(path: Path) -> tuple[str, bool]:
    """Return (text, used_ocr)."""
    ext = path.suffix.lower()
    if ext in TEXT_EXT:
        return path.read_text(errors="replace"), False
    if ext in OFFICE_EXT:
        try:
            return _office(path, OFFICE_EXT[ext]), False
        except (zipfile.BadZipFile, ElementTree.ParseError, KeyError) as e:
            raise ExtractError(f"cannot read {path.name}: {e}") from e
    if ext == ".pdf":
        return _pdf(path)
    if ext in IMAGE_EXT:
        return _ocr_image(path), True
    raise ExtractError(f"unsupported type {ext}")
