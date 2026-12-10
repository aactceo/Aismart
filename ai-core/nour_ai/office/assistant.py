"""Turns a request in plain language into a saved document: the model writes a plan (JSON),
the plan is validated, and the file is generated locally."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

from ..providers.base import ProviderError
from ..i18n import tr
from ..router import Router
from . import spec as specmod
from .odf import write_odt, write_ods

PROFILE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "nour" / "profile.toml"
FORMATS = {"native": {"text": "odt", "sheet": "ods"},
           "office": {"text": "docx", "sheet": "xlsx"},
           "pdf": {"text": "pdf", "sheet": "pdf"}}

INSTRUCTIONS = """أنت المساعد المكتبي في نظام نور. حوّل طلب المستخدم إلى خطة مستند بصيغة JSON فقط، بلا أي نص قبلها أو بعدها.
You are the office assistant of Nour OS. Turn the user's request into a document plan, as JSON only.

The JSON schema:
{schema}

Rules:
- kind: "letter" for formal letters, "memo" for internal memos, "report" for reports, "spreadsheet" for tables of data.
- Write in the language of the request (language "ar" or "en"), in a formal, professional style.
- Write the full content, not placeholders. If a detail is missing (a name, a number), use a short clear placeholder in brackets such as [اسم الموظف] in Arabic or [Employee name] in English.
- Do not put the date or the signature in the blocks: they are added automatically. Leave "signature" empty unless the user names a different signer.
- For spreadsheets put numbers as numbers, and list in "totals" the columns that should be summed.
- filename: a short descriptive file name without extension.

Today's date: {today}
The user: {profile}"""


class OfficeError(RuntimeError):
    pass


def load_profile(path: Path = PROFILE) -> dict:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh).get("profile", {})
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def documents_dir() -> Path:
    for name in ("المستندات", "Documents"):
        p = Path.home() / name
        if p.is_dir():
            return p
    try:
        out = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=5).stdout.strip()
        if out and Path(out).is_dir():
            return Path(out)
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home()


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(2, 1000):
        p = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not p.exists():
            return p
    raise OfficeError("too many files with the same name")


def parse_plan(reply: str) -> dict:
    reply = re.sub(r"^```(?:json)?|```$", "", reply.strip(), flags=re.M)
    start, end = reply.find("{"), reply.rfind("}")
    if start < 0 or end <= start:
        raise specmod.SpecError("the reply contains no JSON object")
    try:
        return specmod.validate(json.loads(reply[start:end + 1]))
    except json.JSONDecodeError as e:
        raise specmod.SpecError(f"invalid JSON: {e}") from e


def plan(request: str, router: Router, private: bool = False, provider: str | None = None,
         profile: dict | None = None, today: str | None = None) -> tuple[dict, str]:
    """Ask the model for a plan; if it is invalid, show it the error once and ask again."""
    profile = profile if profile is not None else load_profile()
    system_hint = INSTRUCTIONS.format(schema=specmod.__doc__, today=today or time.strftime("%Y-%m-%d"),
                                      profile=json.dumps(profile, ensure_ascii=False) if profile else "-")
    messages = [{"role": "user", "content": f"{system_hint}\n\nالطلب / Request:\n{request}"}]
    last_error = None
    for _ in range(2):
        try:
            ans = router.ask(messages, private=private, prefer=provider)
        except ProviderError as e:
            raise OfficeError(tr(f"لا يتوفر نموذج للكتابة: {e}", f"No model is available to write: {e}")) from e
        try:
            return parse_plan(ans.text), ans.provider
        except specmod.SpecError as e:
            last_error = e
            messages += [{"role": "assistant", "content": ans.text},
                         {"role": "user", "content": f"The plan is invalid: {e}. Reply again with corrected JSON only."}]
    raise OfficeError(tr(f"تعذّر الحصول على خطة صالحة: {last_error}", f"Could not get a valid document plan: {last_error}"))


def convert(src: Path, fmt: str) -> Path:
    """Convert with LibreOffice in headless mode, using a separate profile so it works
    even while the user has LibreOffice open."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise OfficeError("LibreOffice is not installed")
    target = _unique(src.with_suffix("." + fmt))
    with tempfile.TemporaryDirectory() as tmp:
        profile_dir = Path(tempfile.gettempdir()) / f"nour-lo-{os.getuid()}"
        r = subprocess.run([soffice, f"-env:UserInstallation=file://{profile_dir}", "--headless",
                            "--convert-to", fmt, "--outdir", tmp, str(src)],
                           capture_output=True, text=True, timeout=180)
        produced = Path(tmp) / (src.stem + "." + fmt)
        if r.returncode != 0 or not produced.exists():
            raise OfficeError(f"conversion to {fmt} failed: {r.stderr.strip()[:200]}")
        shutil.move(str(produced), target)
    return target


def render(doc: dict, out_dir: Path, fmt: str = "native", profile: dict | None = None,
           today: str | None = None) -> Path:
    if fmt not in FORMATS:
        raise OfficeError(f"unknown format {fmt!r}; use one of {list(FORMATS)}")
    profile = profile if profile is not None else load_profile()
    today = today or time.strftime("%Y-%m-%d")
    sheet = doc["kind"] == "spreadsheet"
    native = _unique(out_dir / f"{doc['filename']}.{'ods' if sheet else 'odt'}")
    if sheet:
        write_ods(doc, native)
    else:
        write_odt(doc, native, today, profile)
    wanted = FORMATS[fmt]["sheet" if sheet else "text"]
    if wanted == native.suffix[1:]:
        return native
    try:
        return convert(native, wanted)
    finally:
        native.unlink(missing_ok=True)


def create(request: str, router: Router, out_dir: Path | None = None, fmt: str = "native",
           private: bool = False, provider: str | None = None) -> dict:
    profile = load_profile()
    doc, used = plan(request, router, private=private, provider=provider, profile=profile)
    path = render(doc, out_dir or documents_dir(), fmt, profile)
    return {"path": str(path), "kind": doc["kind"], "title": doc["title"], "provider": used, "plan": doc}
