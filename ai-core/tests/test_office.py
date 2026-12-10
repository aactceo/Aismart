import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from nour_ai.office import SpecError, validate, write_ods, write_odt
from nour_ai.office import assistant
from nour_ai.office.odf import as_number, col_letter
from nour_ai.office.spec import safe_filename
from nour_ai.providers.base import Provider
from nour_ai.router import Router

LETTER = {"kind": "letter", "title": "طلب إجازة", "recipient": "مدير الموارد البشرية", "subject": "إجازة سنوية",
          "blocks": [{"type": "paragraph", "text": "أطلب إجازة من 2026-12-20 إلى 2026-12-30."},
                     {"type": "bullets", "items": ["تسليم المهام"]},
                     {"type": "table", "columns": ["البند", "القيمة"], "rows": [["المدة", "10 أيام"]]}],
          "closing": "وتفضلوا بقبول الاحترام"}
SHEET = {"kind": "spreadsheet", "title": "مصروفات", "sheets": [
    {"name": "ديسمبر", "columns": ["البند", "المبلغ"], "rows": [["إيجار", "12000"], ["كهرباء", "٤٥٠"], ["قرطاسية", 380.5]],
     "totals": ["المبلغ", "عمود غير موجود"]}]}


class SpecTests(unittest.TestCase):
    def test_valid_letter(self):
        doc = validate(LETTER)
        self.assertEqual(doc["language"], "ar")
        self.assertEqual(doc["filename"], "طلب إجازة")

    def test_rejects_bad_plans(self):
        for bad in ({}, {"kind": "poem", "title": "x"}, {"kind": "letter", "title": "x", "blocks": []},
                    {"kind": "letter", "blocks": [{"type": "paragraph", "text": "x"}]},
                    {"kind": "report", "title": "x", "blocks": [{"type": "image"}]},
                    {"kind": "spreadsheet", "title": "x", "sheets": [{"columns": [], "rows": []}]}):
            with self.assertRaises(SpecError):
                validate(bad)

    def test_rows_padded_and_totals_filtered(self):
        doc = validate({**SHEET, "sheets": [{**SHEET["sheets"][0], "rows": [["a"], ["b", 1, 2]]}]})
        self.assertEqual(doc["sheets"][0]["rows"], [["a", ""], ["b", 1]])
        self.assertEqual(doc["sheets"][0]["totals"], ["المبلغ"])

    def test_safe_filename(self):
        self.assertEqual(safe_filename('../../etc/pass:wd*'), "etc pass wd")
        self.assertEqual(safe_filename("   "), "document")

    def test_numbers(self):
        self.assertEqual(as_number("٤٥٠"), 450.0)
        self.assertEqual(as_number("1,250.5"), 1250.5)
        self.assertIsNone(as_number("10 أيام"))
        self.assertEqual([col_letter(i) for i in (0, 25, 26, 27)], ["A", "Z", "AA", "AB"])


class OdfTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def _parts(self, path):
        with zipfile.ZipFile(path) as z:
            first = z.infolist()[0]
            self.assertEqual((first.filename, first.compress_type), ("mimetype", zipfile.ZIP_STORED))
            for name in ("content.xml", "styles.xml", "meta.xml", "META-INF/manifest.xml"):
                ElementTree.fromstring(z.read(name))  # well-formed XML
            return z.read("content.xml").decode(), z.read("styles.xml").decode()

    def test_arabic_letter(self):
        p = write_odt(validate(LETTER), self.dir / "l.odt", "2026-12-10",
                      {"name": "محمد العلي", "job_title": "محاسب"})
        content, styles = self._parts(p)
        self.assertIn('style:writing-mode="rl-tb"', styles)
        self.assertIn("محمد العلي", content)
        self.assertIn("‪2026‑12‑20‬", content)  # dates kept in order
        self.assertIn("table:table ", content)

    def test_english_report_is_ltr(self):
        doc = validate({"kind": "report", "title": "Q4 report", "blocks": [{"type": "paragraph", "text": "Sales grew."}]})
        _, styles = self._parts(write_odt(doc, self.dir / "r.odt", "2026-12-10"))
        self.assertNotIn("rl-tb", styles)

    def test_spreadsheet_totals(self):
        content, _ = self._parts(write_ods(validate(SHEET), self.dir / "s.ods"))
        self.assertIn('table:formula="of:=SUM([.B2:.B4])"', content)
        self.assertIn('office:value="12830.5"', content)
        self.assertIn('office:value="450.0"', content)


class FakeModel(Provider):
    def __init__(self, replies, local=True, name="local"):
        self.replies, self.is_local, self.name, self.seen = list(replies), local, name, []

    def chat(self, messages, system=None):
        self.seen.append(messages)
        return self.replies.pop(0)


class AssistantTests(unittest.TestCase):
    def test_parse_fenced_json(self):
        self.assertEqual(assistant.parse_plan("هذه الخطة:\n```json\n" + json.dumps(LETTER) + "\n```")["kind"], "letter")

    def test_retries_once_with_error(self):
        model = FakeModel(["ليس JSON", json.dumps(LETTER)])
        doc, used = assistant.plan("اكتب خطاب", Router("prefer_local", model, [], lambda: False), profile={})
        self.assertEqual(doc["title"], "طلب إجازة")
        self.assertIn("invalid", model.seen[1][-1]["content"])

    def test_gives_up_after_second_failure(self):
        model = FakeModel(["x", "y"])
        with self.assertRaises(assistant.OfficeError):
            assistant.plan("اكتب", Router("prefer_local", model, [], lambda: False), profile={})

    def test_private_request_stays_local(self):
        local, cloud = FakeModel([json.dumps(LETTER)]), FakeModel([], local=False, name="claude")
        _, used = assistant.plan("اكتب", Router("prefer_cloud", local, [cloud], lambda: True), private=True, profile={})
        self.assertEqual((used, cloud.seen), ("local", []))

    def test_create_end_to_end_no_overwrite(self):
        out = Path(tempfile.mkdtemp())
        router = Router("prefer_local", FakeModel([json.dumps(LETTER), json.dumps(LETTER)]), [], lambda: False)
        a = assistant.create("اكتب خطاب إجازة", router, out)
        b = assistant.create("اكتب خطاب إجازة", router, out)
        self.assertTrue(a["path"].endswith("طلب إجازة.odt"))
        self.assertTrue(b["path"].endswith("طلب إجازة (2).odt"))


@unittest.skipUnless(shutil.which("soffice"), "LibreOffice not installed")
class LibreOfficeConversionTests(unittest.TestCase):
    def test_converts_to_docx_xlsx_pdf(self):
        out = Path(tempfile.mkdtemp())
        docx = assistant.render(validate(LETTER), out, "office", profile={})
        xlsx = assistant.render(validate(SHEET), out, "office", profile={})
        pdf = assistant.render(validate(LETTER), out, "pdf", profile={})
        self.assertEqual([p.suffix for p in (docx, xlsx, pdf)], [".docx", ".xlsx", ".pdf"])
        self.assertEqual(sorted(p.name for p in out.iterdir()), sorted([docx.name, xlsx.name, pdf.name]))
        if shutil.which("pdftotext"):
            text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
            self.assertIn("إجازة", text)

    def test_formula_survives_in_xlsx(self):
        out = Path(tempfile.mkdtemp())
        xlsx = assistant.render(validate(SHEET), out, "office", profile={})
        with zipfile.ZipFile(xlsx) as z:
            sheet = z.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn("SUM(B2:B4)", sheet)


if __name__ == "__main__":
    unittest.main()
