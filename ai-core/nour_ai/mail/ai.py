"""The assistant inside Nour Mail. Sorting the inbox always runs on the local model: nobody's
mail leaves the machine to be sorted. The other actions follow the user's privacy choice."""
from __future__ import annotations

import json
import re
import time

from ..providers.base import Provider, ProviderError
from ..router import Router

CATEGORIES = ("urgent", "reply", "meeting", "billing", "newsletter", "fyi")
ACTIONS = ("summarize", "reply", "compose", "tasks", "translate", "improve")
_BILLING = re.compile(r"invoice|receipt|payment|bill|statement|فاتورة|إيصال|دفع|سداد|كشف حساب", re.I)
_MEETING = re.compile(r"meeting|invitation|zoom|teams|meet\.|webinar|اجتماع|دعوة|لقاء", re.I)
MAX_BODY = 6000

TRIAGE_PROMPT = """Sort this email for a busy office worker. Answer with JSON only:
{{"category": one of {cats}, "priority": 1 (high) to 3 (low), "summary": one short sentence in the email's language}}
- urgent: needs action today or has a close deadline.
- reply: a person asks a question or waits for an answer.
- meeting: an invitation, a schedule or a meeting change.
- billing: invoices, payments, bank or account statements.
- newsletter: marketing, newsletters, automatic notifications.
- fyi: anything else to read.

From: {sender}
Subject: {subject}

{body}"""


def _json(reply: str) -> dict:
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        raise ValueError("no JSON in the answer")
    return json.loads(m.group(0))


def quick_category(m: dict) -> str | None:
    """Rules first: mailing lists and invitations are recognised without asking the model."""
    if m.get("invite"):
        return "meeting"
    if m.get("list"):
        return "newsletter"
    return None


def triage(m: dict, local: Provider) -> dict:
    """Category, priority and a one-line summary for one message, from the local model."""
    quick = quick_category(m)
    body = (m.get("body") or "")[:2500]
    try:
        data = _json(local.chat([{"role": "user", "content": TRIAGE_PROMPT.format(
            cats="|".join(CATEGORIES), sender=f'{m.get("sender", "")} <{m.get("sender_email", "")}>',
            subject=m.get("subject", ""), body=body)}]))
        cat = quick or (data.get("category") if data.get("category") in CATEGORIES else "fyi")
        prio = data.get("priority")
        prio = int(prio) if str(prio).isdigit() and 1 <= int(prio) <= 3 else 2
        summary = str(data.get("summary", "")).strip()[:240]
    except (ProviderError, ValueError):
        text = f'{m.get("subject", "")} {body[:500]}'
        cat = quick or ("billing" if _BILLING.search(text) else "meeting" if _MEETING.search(text) else "fyi")
        prio, summary = 2, ""
    if cat == "newsletter":
        prio = 3
    if cat == "urgent":
        prio = 1
    return {"category": cat, "priority": prio, "summary": summary}


def _quote(m: dict) -> str:
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(m.get("date") or time.time()))
    return (f'From: {m.get("sender", "")} <{m.get("sender_email", "")}>\nDate: {when}\n'
            f'Subject: {m.get("subject", "")}\n\n{(m.get("body") or "")[:MAX_BODY]}')


def _me(profile: dict) -> str:
    return ", ".join(v for v in (profile.get("name"), profile.get("job_title"), profile.get("organization")) if v) or "-"


def assist(action: str, router: Router, msg: dict | None = None, instruction: str = "", draft: str = "",
           profile: dict | None = None, private: bool = True, provider: str | None = None) -> dict:
    """One assistant action on an email. Returns {"text"| "subject"+"body" | "tasks", "provider"}."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    profile = profile or {}
    me = _me(profile)
    if action == "summarize":
        prompt = ("Summarize this email in 2-4 short bullet points in the email's language, then one line "
                  "starting with '→' saying what the reader should do (or that nothing is needed).\n\n" + _quote(msg))
    elif action == "tasks":
        prompt = ("List the tasks, requests and deadlines in this email as JSON only: "
                  '{"tasks": [{"task": "...", "due": "date or empty", "owner": "who or empty"}]}. '
                  'Use the email\'s language. If there are none, answer {"tasks": []}.\n\n' + _quote(msg))
    elif action == "translate":
        target = instruction or "Arabic"
        prompt = (f"Translate this email into {target}. Keep names, numbers and dates. "
                  "Give only the translation.\n\n" + _quote(msg))
    elif action == "improve":
        prompt = ("Improve this email draft: clear, polite and professional, same language and meaning. "
                  f"{instruction}\nGive only the improved text.\n\n{draft}")
    elif action == "reply":
        prompt = ("Write a reply to the email below, in the email's language unless asked otherwise. "
                  f"The writer of the reply: {me}. What the reply should say: {instruction or 'a suitable, brief reply'}.\n"
                  'Answer with JSON only: {"subject": "...", "body": "..."}. The body includes the greeting and the '
                  "sign-off with the writer's name; no placeholders unless a detail is unknown.\n\n" + _quote(msg))
    else:  # compose
        prompt = ("Write a new email from this request, in the request's language, professional and concise. "
                  f"The writer: {me}. Today's date: {time.strftime('%Y-%m-%d')}.\n"
                  'Answer with JSON only: {"to": "addresses named in the request, or empty", "subject": "...", '
                  '"body": "..."}. The body includes the greeting and the sign-off.\n\nRequest: ' + instruction)
    ans = router.ask([{"role": "user", "content": prompt}], private=private, prefer=provider)
    out: dict = {"provider": ans.provider, "local": ans.local}
    if action in ("reply", "compose"):
        try:
            data = _json(ans.text)
            out |= {"subject": str(data.get("subject", "")).strip(), "body": str(data.get("body", "")).strip()}
            if action == "compose":
                out["to"] = str(data.get("to", "")).strip()
        except ValueError:
            out |= {"subject": "", "body": ans.text.strip()}
        if action == "reply" and msg and not out["subject"]:
            s = msg.get("subject", "")
            out["subject"] = s if re.match(r"^(re|رد)\s*:", s, re.I) else f"Re: {s}"
    elif action == "tasks":
        try:
            tasks = _json(ans.text).get("tasks", [])
            out["tasks"] = [{k: str(t.get(k, "")) for k in ("task", "due", "owner")} for t in tasks if isinstance(t, dict)]
        except ValueError:
            out["tasks"] = []
    else:
        out["text"] = ans.text.strip()
    return out
