import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from nour_ai.archive import Archive, normalize
from nour_ai.archive import extract as extract_mod
from nour_ai.archive.ai import answer, make_classifier
from nour_ai.archive.arabic import tokens
from nour_ai.archive.index import chunk
from nour_ai.providers.base import Provider
from nour_ai.router import Router

# Tiny "semantic" embedder: words that mean the same thing share a dimension.
CONCEPTS = [{"ايجار", "سكن", "شقه", "مستاجر", "rent", "lease"},
            {"فاتوره", "دفع", "مبلغ", "invoice"},
            {"طالب", "جامعه", "دراسه", "student"}]


def fake_embed(texts):
    out = []
    for t in texts:
        toks = set(tokens(t))
        vec = [float(len(toks & c)) for c in CONCEPTS]
        out.append(vec + [0.0 if any(vec) else 1.0])  # last dimension: "about something else"
    return out


def make_docx(path: Path, paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


class ArabicTests(unittest.TestCase):
    def test_variants_match(self):
        self.assertEqual(normalize("إيجار"), normalize("ايجار"))
        self.assertEqual(normalize("العقد"), normalize("عقد"))
        self.assertEqual(normalize("فاتورة"), normalize("فاتوره"))
        self.assertEqual(normalize("وبالمستند"), normalize("مستند"))
        self.assertEqual(normalize("مُحَمَّد"), normalize("محمد"))
        self.assertEqual(normalize("٢٠٢٥"), "2025")

    def test_short_words_not_stripped(self):
        self.assertEqual(normalize("الف"), "الف")


class ChunkTests(unittest.TestCase):
    def test_long_text_overlaps(self):
        text = " ".join(f"كلمة{i}" for i in range(600))
        parts = chunk(text)
        self.assertGreater(len(parts), 3)
        self.assertTrue(all(len(p) <= 900 for p in parts))
        self.assertEqual(" ".join(parts).split()[-1], "كلمة599")


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.docs = self.dir / "Documents"
        (self.docs / "عقود").mkdir(parents=True)
        (self.docs / "عقود" / "عقد_الإيجار_2025.txt").write_text(
            "عقد إيجار شقة سكنية بين المؤجر والمستأجر لمدة سنة، القيمة 30000 ريال.")
        make_docx(self.docs / "فاتورة الكهرباء.docx", ["فاتورة كهرباء شهر مارس", "المبلغ المستحق 450 ريال"])
        (self.docs / "notes.md").write_text("Student enrollment letter from the university.")
        (self.docs / ".hidden.txt").write_text("عقد سري")
        (self.docs / "photo.xyz").write_text("ignored")
        self.arc = Archive(self.dir / "db" / "a.db", embedder=fake_embed)

    def tearDown(self):
        self.arc.close()

    def test_scan_and_keyword_search(self):
        r = self.arc.scan([self.docs])
        self.assertEqual((r.added, r.failed), (3, []))
        hits = self.arc.search("أين العقد؟")
        self.assertTrue(hits[0].path.endswith("عقد_الإيجار_2025.txt"))

    def test_search_inside_docx(self):
        self.arc.scan([self.docs])
        self.assertTrue(self.arc.search("المبلغ المستحق")[0].path.endswith(".docx"))

    def test_semantic_search_finds_meaning(self):
        self.arc.scan([self.docs])
        hits = self.arc.search("سكن")  # the word is not in any file
        self.assertTrue(hits and hits[0].path.endswith("عقد_الإيجار_2025.txt"))

    def test_incremental_scan(self):
        self.arc.scan([self.docs])
        r = self.arc.scan([self.docs])
        self.assertEqual((r.added, r.updated, r.unchanged), (0, 0, 3))
        f = self.docs / "notes.md"
        f.write_text("Rent receipt for the apartment")
        os.utime(f, (time.time() + 5, time.time() + 5))
        r = self.arc.scan([self.docs])
        self.assertEqual(r.updated, 1)
        self.assertTrue(self.arc.search("receipt")[0].path.endswith("notes.md"))
        self.assertEqual(self.arc.search("enrollment"), [])

    def test_deleted_files_removed(self):
        self.arc.scan([self.docs])
        (self.docs / "notes.md").unlink()
        self.assertEqual(self.arc.scan([self.docs]).removed, 1)
        self.assertEqual(self.arc.stats()["documents"], 2)
        self.assertEqual(self.arc.search("university"), [])

    def test_keyword_only_without_embedder(self):
        arc = Archive(self.dir / "k.db")
        arc.scan([self.docs])
        self.assertTrue(arc.search("الكهرباء")[0].path.endswith(".docx"))
        self.assertEqual(arc.stats()["with_vectors"], 0)
        arc.close()

    def test_embedder_failure_falls_back(self):
        def broken(_):
            raise ConnectionError("model not loaded")
        arc = Archive(self.dir / "b.db", embedder=broken)
        self.assertEqual(arc.scan([self.docs]).failed, [])
        self.assertTrue(arc.search("عقد"))
        arc.close()

    def test_classifier_and_category_filter(self):
        arc = Archive(self.dir / "c.db", embedder=fake_embed,
                      classifier=lambda name, text: {"category": "عقود" if "عقد" in name else "أخرى", "summary": "ملخص"})
        arc.scan([self.docs])
        hits = arc.search("ريال", category="عقود")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].summary, "ملخص")
        self.assertEqual(arc.stats()["categories"]["عقود"], 1)
        arc.close()

    def test_failed_extraction_is_retried(self):
        img = self.docs / "scan.png"
        img.write_bytes(b"\x89PNG")
        with mock.patch.object(extract_mod.shutil, "which", return_value=None):
            r = self.arc.scan([self.docs])
        self.assertEqual(len(r.failed), 1)
        with mock.patch.object(extract_mod, "_ocr_image", return_value="هوية وطنية رقم 123"):
            r = self.arc.scan([self.docs])
        self.assertEqual(r.updated, 1)
        self.assertTrue(self.arc.search("هوية")[0].path.endswith("scan.png"))


class OcrRoutingTests(unittest.TestCase):
    def test_scanned_pdf_goes_to_ocr(self):
        calls = []
        def fake_run(cmd, timeout=600):
            calls.append(cmd[0])
            if cmd[0] == "pdftotext":
                return "   "
            Path(cmd[cmd.index("--sidecar") + 1]).write_text("نص مستخرج بالتعرف الضوئي")
            return ""
        with mock.patch.object(extract_mod, "_run", side_effect=fake_run):
            text, ocr = extract_mod.extract(Path("/tmp/x.pdf"))
        self.assertTrue(ocr)
        self.assertEqual(calls, ["pdftotext", "ocrmypdf"])
        self.assertIn("الضوئي", text)


    def test_ocrmypdf_failure_falls_back_to_page_images(self):
        calls = []
        def fake_run(cmd, timeout=600):
            calls.append(cmd[0])
            if cmd[0] == "pdftotext":
                return ""
            if cmd[0] == "ocrmypdf":
                raise extract_mod.ExtractError("ocrmypdf failed")
            if cmd[0] == "pdftoppm":
                for i in (1, 2):
                    Path(f"{cmd[-1]}-{i}.png").write_bytes(b"png")
                return ""
            return f"صفحة {Path(cmd[1]).stem}"
        with mock.patch.object(extract_mod, "_run", side_effect=fake_run):
            text, ocr = extract_mod.extract(Path("/tmp/x.pdf"))
        self.assertTrue(ocr)
        self.assertEqual(calls, ["pdftotext", "ocrmypdf", "pdftoppm", "tesseract", "tesseract"])
        self.assertEqual(text, "صفحة page-1\nصفحة page-2")


class Recorder(Provider):
    def __init__(self, name, local):
        self.name, self.is_local, self.prompts = name, local, []

    def chat(self, messages, system=None):
        self.prompts.append(messages[-1]["content"])
        return '{"category": "عقود", "summary": "عقد إيجار سنوي"}' if self.is_local else "cloud answer"


class AskTests(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        (d / "lease.txt").write_text("عقد إيجار شقة")
        self.arc = Archive(d / "a.db", embedder=fake_embed)
        self.arc.scan([d])
        self.local, self.cloud = Recorder("local", True), Recorder("claude", False)
        self.router = Router("prefer_cloud", self.local, [self.cloud], lambda: True)

    def test_private_by_default(self):
        res = answer("أين عقد الإيجار؟", self.arc, self.router)
        self.assertEqual(res["provider"], "local")
        self.assertEqual(self.cloud.prompts, [])
        self.assertIn("lease.txt", self.local.prompts[0])
        self.assertTrue(res["sources"][0]["path"].endswith("lease.txt"))

    def test_cloud_only_when_asked(self):
        res = answer("أين عقد الإيجار؟", self.arc, self.router, private=False, provider="claude")
        self.assertEqual(res["provider"], "claude")

    def test_no_documents(self):
        res = answer("جواز السفر", self.arc, self.router)
        self.assertEqual(res["sources"], [])
        self.assertEqual(self.local.prompts, [])

    def test_classifier_parses_json(self):
        self.assertEqual(make_classifier(self.local)("a.txt", "x")["category"], "عقود")


if __name__ == "__main__":
    unittest.main()
