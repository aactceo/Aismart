"""Writes OpenDocument files (ODT text, ODS spreadsheet) directly, with right-to-left
layout and Arabic fonts when the document is Arabic. LibreOffice opens them natively."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
      'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
      'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
      'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
      'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
      'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
      'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
      'xmlns:dc="http://purl.org/dc/elements/1.1/" '
      'xmlns:of="urn:oasis:names:tc:opendocument:xmlns:of:1.2" '
      'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" '
      'office:version="1.3"')

FONTS = ('<office:font-face-decls>'
         '<style:font-face style:name="Noto Naskh Arabic" svg:font-family="\'Noto Naskh Arabic\'"/>'
         '<style:font-face style:name="Noto Sans" svg:font-family="\'Noto Sans\'"/>'
         '</office:font-face-decls>')

LABELS = {
    "ar": {"date": "التاريخ", "subject": "الموضوع", "total": "الإجمالي"},
    "en": {"date": "Date", "subject": "Subject", "total": "Total"},
}

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
# Dates, phone numbers and similar runs such as 2026-12-20 or 0555-123-456: inside Arabic text the
# bidirectional algorithm reverses their parts (2026-12-20 shows as 20-12-2026) and LibreOffice may
# wrap them at the hyphen. Tested in LibreOffice: an LTR embedding (LRE ... PDF) with non-breaking
# hyphens is the variant that renders them correctly; LRI/PDI isolates and word joiners did not.
_LTR_RUN = re.compile(r"[0-9\u0660-\u0669]+(?:[-/.:][0-9\u0660-\u0669]+)+")
LRE, PDF, NB_HYPHEN = "\u202a", "\u202c", "\u2011"


def _isolate(text: str) -> str:
    return _LTR_RUN.sub(lambda m: LRE + m.group(0).replace("-", NB_HYPHEN) + PDF, text)


def _x(text: str) -> str:
    """Escape text, keep line breaks, and keep dates/numbers in the right order."""
    return "<text:line-break/>".join(escape(_isolate(line)) for line in str(text).split("\n"))


def _text_props(size: float, bold: bool = False, color: str | None = None) -> str:
    w = ' fo:font-weight="bold" style:font-weight-complex="bold"' if bold else ""
    c = f' fo:color="{color}"' if color else ""
    return (f'<style:text-properties style:font-name="Noto Sans" style:font-name-complex="Noto Naskh Arabic" '
            f'fo:font-size="{size}pt" style:font-size-complex="{size + 2}pt"{w}{c} '
            f'fo:language="en" fo:country="US" style:language-complex="ar" style:country-complex="SA"/>')


def _para_style(name: str, rtl: bool, size: float = 12, bold: bool = False, align: str = "start",
                space_after: str = "0.25cm", space_before: str = "0cm", color: str | None = None) -> str:
    mode = "rl-tb" if rtl else "lr-tb"
    # LibreOffice reads start/end as left/right, so resolve them for the writing direction.
    align = {"start": "right" if rtl else "left", "end": "left" if rtl else "right"}.get(align, align)
    return (f'<style:style style:name="{name}" style:family="paragraph">'
            f'<style:paragraph-properties style:writing-mode="{mode}" fo:text-align="{align}" '
            f'fo:margin-top="{space_before}" fo:margin-bottom="{space_after}" fo:line-height="130%"/>'
            f'{_text_props(size, bold, color)}</style:style>')


def _write_zip(path: Path, mimetype: str, files: dict[str, str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), mimetype, compress_type=zipfile.ZIP_STORED)  # must be first, uncompressed
        entries = "".join(f'<manifest:file-entry manifest:full-path="{n}" manifest:media-type="text/xml"/>' for n in files)
        z.writestr("META-INF/manifest.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest '
                   'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
                   f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{mimetype}"/>{entries}'
                   '</manifest:manifest>', compress_type=zipfile.ZIP_DEFLATED)
        for name, xml in files.items():
            z.writestr(name, '<?xml version="1.0" encoding="UTF-8"?>' + xml, compress_type=zipfile.ZIP_DEFLATED)
    return path


def _meta(title: str) -> str:
    return (f'<office:document-meta {NS}><office:meta><dc:title>{escape(title)}</dc:title>'
            '<meta:generator>Nour OS office assistant</meta:generator></office:meta></office:document-meta>')


# ---------------------------------------------------------------- ODT
def _odt_styles(rtl: bool) -> str:
    mode = "rl-tb" if rtl else "lr-tb"
    styles = "".join([
        _para_style("Body", rtl, align="justify"),
        _para_style("Title", rtl, size=18, bold=True, align="center", space_after="0.5cm", color="#1F3A5F"),
        _para_style("Heading", rtl, size=14, bold=True, space_before="0.4cm", color="#1F3A5F"),
        _para_style("Subject", rtl, size=13, bold=True, align="center", space_before="0.3cm", space_after="0.4cm"),
        _para_style("DateLine", rtl, size=11, align="end", space_after="0.5cm"),
        _para_style("Recipient", rtl, bold=True),
        _para_style("Closing", rtl, space_before="0.4cm"),
        _para_style("Signature", rtl, bold=True, align="end", space_after="0cm"),
        _para_style("TableText", rtl, size=11, space_after="0cm"),
        _para_style("TableHead", rtl, size=11, bold=True, align="center", space_after="0cm"),
    ])
    bullets = ('<text:list-style style:name="Bullets"><text:list-level-style-bullet text:level="1" text:bullet-char="•">'
               '<style:list-level-properties text:list-level-position-and-space-mode="label-alignment">'
               '<style:list-level-label-alignment text:label-followed-by="listtab" text:list-tab-stop-position="0.8cm" '
               'fo:text-indent="-0.5cm" fo:margin-left="0.8cm"/></style:list-level-properties>'
               '</text:list-level-style-bullet></text:list-style>')
    page = (f'<office:automatic-styles><style:page-layout style:name="A4"><style:page-layout-properties '
            f'fo:page-width="21cm" fo:page-height="29.7cm" fo:margin-top="2cm" fo:margin-bottom="2cm" '
            f'fo:margin-left="2.2cm" fo:margin-right="2.2cm" style:writing-mode="{mode}"/></style:page-layout>'
            '</office:automatic-styles><office:master-styles>'
            '<style:master-page style:name="Standard" style:page-layout-name="A4"/></office:master-styles>')
    return f'<office:document-styles {NS}>{FONTS}<office:styles>{styles}{bullets}</office:styles>{page}</office:document-styles>'


def _odt_table(block: dict, n: int, rtl: bool) -> str:
    cols = block["columns"]
    head = "".join(f'<table:table-cell table:style-name="HeadCell" office:value-type="string">'
                   f'<text:p text:style-name="TableHead">{_x(c)}</text:p></table:table-cell>' for c in cols)
    rows = "".join(
        "<table:table-row>" + "".join(
            f'<table:table-cell table:style-name="Cell" office:value-type="string">'
            f'<text:p text:style-name="TableText">{_x(v)}</text:p></table:table-cell>' for v in row)
        + "</table:table-row>" for row in block["rows"])
    return (f'<table:table table:name="Table{n}" table:style-name="Tbl">'
            f'<table:table-column table:number-columns-repeated="{len(cols)}"/>'
            f'<table:table-header-rows><table:table-row>{head}</table:table-row></table:table-header-rows>'
            f'{rows}</table:table><text:p text:style-name="Body"/>')


def _odt_blocks(blocks: list[dict], rtl: bool) -> str:
    out, tables = [], 0
    for b in blocks:
        if b["type"] == "heading":
            out.append(f'<text:h text:style-name="Heading" text:outline-level="2">{_x(b["text"])}</text:h>')
        elif b["type"] == "paragraph":
            out.extend(f'<text:p text:style-name="Body">{_x(p)}</text:p>' for p in b["text"].split("\n\n"))
        elif b["type"] == "bullets":
            items = "".join(f'<text:list-item><text:p text:style-name="Body">{_x(i)}</text:p></text:list-item>'
                            for i in b["items"])
            out.append(f'<text:list text:style-name="Bullets">{items}</text:list>')
        elif b["type"] == "table":
            tables += 1
            out.append(_odt_table(b, tables, rtl))
    return "".join(out)


def write_odt(spec: dict, path: Path, date: str, profile: dict | None = None) -> Path:
    rtl = spec["language"] == "ar"
    L = LABELS[spec["language"]]
    profile = profile or {}
    mode = "rl-tb" if rtl else "lr-tb"
    body = []
    if spec["kind"] in ("letter", "memo"):
        body.append(f'<text:p text:style-name="DateLine">{L["date"]}: {_x(date)}</text:p>')
        if spec["kind"] == "memo" or not spec.get("recipient"):
            body.append(f'<text:p text:style-name="Title">{_x(spec["title"])}</text:p>')
        if spec.get("recipient"):
            body.append(f'<text:p text:style-name="Recipient">{_x(spec["recipient"])}</text:p>')
        if spec.get("subject"):
            body.append(f'<text:p text:style-name="Subject">{L["subject"]}: {_x(spec["subject"])}</text:p>')
        if spec.get("greeting"):
            body.append(f'<text:p text:style-name="Body">{_x(spec["greeting"])}</text:p>')
    else:
        body.append(f'<text:p text:style-name="Title">{_x(spec["title"])}</text:p>')
        body.append(f'<text:p text:style-name="DateLine">{L["date"]}: {_x(date)}</text:p>')
    body.append(_odt_blocks(spec["blocks"], rtl))
    if spec.get("closing"):
        body.append(f'<text:p text:style-name="Closing">{_x(spec["closing"])}</text:p>')
    signature = spec.get("signature") or "\n".join(
        v for v in (profile.get("name"), profile.get("job_title"), profile.get("organization")) if v)
    if signature and spec["kind"] != "report":
        body.extend(f'<text:p text:style-name="Signature">{_x(line)}</text:p>' for line in signature.split("\n"))
    auto = (f'<office:automatic-styles>'
            f'<style:style style:name="Tbl" style:family="table"><style:table-properties style:width="16.6cm" '
            f'table:align="margins" style:writing-mode="{mode}" fo:margin-bottom="0.2cm"/></style:style>'
            '<style:style style:name="Cell" style:family="table-cell"><style:table-cell-properties '
            'fo:border="0.5pt solid #7F8FA6" fo:padding="0.12cm"/></style:style>'
            '<style:style style:name="HeadCell" style:family="table-cell"><style:table-cell-properties '
            'fo:border="0.5pt solid #7F8FA6" fo:padding="0.12cm" fo:background-color="#DCE6F2"/></style:style>'
            '</office:automatic-styles>')
    content = (f'<office:document-content {NS}>{FONTS}{auto}<office:body><office:text>'
               f'{"".join(body)}</office:text></office:body></office:document-content>')
    return _write_zip(path, "application/vnd.oasis.opendocument.text",
                      {"content.xml": content, "styles.xml": _odt_styles(rtl), "meta.xml": _meta(spec["title"])})


# ---------------------------------------------------------------- ODS
def col_letter(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def as_number(v) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).translate(_DIGITS).replace(",", "").replace(" ", "").strip()
    return float(s) if _NUMBER.match(s) else None


def _cell(v) -> str:
    n = as_number(v)
    if n is not None:
        shown = int(n) if n.is_integer() else n
        return (f'<table:table-cell table:style-name="Num" office:value-type="float" office:value="{n}">'
                f'<text:p>{shown}</text:p></table:table-cell>')
    return f'<table:table-cell office:value-type="string"><text:p>{_x(v)}</text:p></table:table-cell>'


def write_ods(spec: dict, path: Path) -> Path:
    rtl = spec["language"] == "ar"
    L = LABELS[spec["language"]]
    sheets = []
    for sh in spec["sheets"]:
        cols, rows = sh["columns"], sh["rows"]
        xml = [f'<table:table table:name="{escape(sh["name"])}" table:style-name="Sheet">',
               f'<table:table-column table:style-name="Col" table:number-columns-repeated="{len(cols)}"/>',
               '<table:table-row table:style-name="Row">' + "".join(
                   f'<table:table-cell table:style-name="Head" office:value-type="string"><text:p>{_x(c)}</text:p>'
                   '</table:table-cell>' for c in cols) + "</table:table-row>"]
        xml += ['<table:table-row table:style-name="Row">' + "".join(_cell(v) for v in row) + "</table:table-row>" for row in rows]
        if sh["totals"] and rows:
            cells = []
            for i, c in enumerate(cols):
                if c in sh["totals"]:
                    L_ = col_letter(i)
                    value = sum(as_number(r[i]) or 0 for r in rows)
                    cells.append(f'<table:table-cell table:style-name="TotalNum" '
                                 f'table:formula="of:=SUM([.{L_}2:.{L_}{len(rows) + 1}])" '
                                 f'office:value-type="float" office:value="{value}"><text:p>{value:g}</text:p>'
                                 '</table:table-cell>')
                elif i == 0:
                    cells.append(f'<table:table-cell table:style-name="Total" office:value-type="string">'
                                 f'<text:p>{L["total"]}</text:p></table:table-cell>')
                else:
                    cells.append('<table:table-cell table:style-name="Total"/>')
            xml.append('<table:table-row table:style-name="Row">' + "".join(cells) + "</table:table-row>")
        xml.append("</table:table>")
        sheets.append("".join(xml))
    mode = "rl-tb" if rtl else "lr-tb"
    num = '<number:number-style style:name="N0"><number:number number:decimal-places="2" number:min-decimal-places="0" number:grouping="true"/></number:number-style>'
    auto = ('<office:automatic-styles>' + num +
            f'<style:style style:name="Sheet" style:family="table"><style:table-properties table:display="true" '
            f'style:writing-mode="{mode}"/></style:style>'
            '<style:style style:name="Row" style:family="table-row"><style:table-row-properties '
            'style:row-height="0.8cm" style:use-optimal-row-height="false"/></style:style>'
            '<style:style style:name="Col" style:family="table-column"><style:table-column-properties '
            'style:column-width="4cm"/></style:style>'
            '<style:style style:name="Head" style:family="table-cell"><style:table-cell-properties '
            'fo:background-color="#DCE6F2" fo:border="0.5pt solid #7F8FA6"/>'
            f'<style:paragraph-properties fo:text-align="center"/>{_text_props(11, True)}</style:style>'
            '<style:style style:name="Num" style:family="table-cell" style:data-style-name="N0"/>'
            '<style:style style:name="Total" style:family="table-cell"><style:table-cell-properties '
            f'fo:background-color="#F2F2F2" fo:border-top="1pt solid #1F3A5F"/>{_text_props(11, True)}</style:style>'
            '<style:style style:name="TotalNum" style:family="table-cell" style:data-style-name="N0">'
            '<style:table-cell-properties fo:background-color="#F2F2F2" fo:border-top="1pt solid #1F3A5F"/>'
            f'{_text_props(11, True)}</style:style></office:automatic-styles>')
    content = (f'<office:document-content {NS}>{FONTS}{auto}<office:body><office:spreadsheet>'
               f'{"".join(sheets)}</office:spreadsheet></office:body></office:document-content>')
    styles = f'<office:document-styles {NS}>{FONTS}<office:styles>' \
             f'<style:default-style style:family="table-cell">{_text_props(11)}</style:default-style>' \
             '</office:styles></office:document-styles>'
    return _write_zip(path, "application/vnd.oasis.opendocument.spreadsheet",
                      {"content.xml": content, "styles.xml": styles, "meta.xml": _meta(spec["title"])})
