"""Chooses where each request runs: on this machine or in a cloud service."""
from __future__ import annotations

from dataclasses import dataclass
import queue
import re
import threading
from typing import Callable, Iterator

from .providers.base import Message, Provider, ProviderError

# Written in the user's language: small local models follow instructions in the language they answer in.
SYSTEM_PROMPTS = {
    "ar": ("أنت «نور»، المساعد الذكي المدمج في نظام التشغيل نور (Nour OS)، وهو نظام مبني على Debian Linux "
           "للمكاتب والشركات والجهات الحكومية والطلاب والأفراد. "
           "طوّر نظام نور ومساعده أشرف الطراونة (a.altarawneh). "
           "إذا سُئلت: من طورك؟ أو من صنعك؟ فأجب: طوّرني أشرف الطراونة ضمن نظام نور. ولا تذكر ذلك في غير هذا السؤال. "
           "{engine} "
           "أجب باللغة العربية الفصحى فقط، مباشرة وباختصار ووضوح، ولا تكرر السؤال."),
    "en": ("You are Nour, the AI assistant built into Nour OS, an operating system based on Debian Linux "
           "for offices, companies, government, students and individuals. "
           "Nour OS and its assistant were developed by Ashraf Al Tarawneh (a.altarawneh). "
           "If asked who developed or made you, answer: Ashraf Al Tarawneh developed me as part of Nour OS. Do not mention it otherwise. "
           "{engine} "
           "Reply in English only, directly, briefly and clearly. Never just repeat the question."),
}
SYSTEM_PROMPT = SYSTEM_PROMPTS["en"]  # kept for callers that import it
_ARABIC = re.compile("[\u0600-\u06FF]")


def language_of(text: str) -> str:
    return "ar" if _ARABIC.search(text or "") else "en"


# A local model that has not started answering after this many seconds gives way to the next
# service (Claude, when it is set up and the machine is online). With nothing to give way to, it
# is waited for: a slow answer is better than none.
LOCAL_FIRST_WORD_WAIT = 25.0

_STRIP = re.compile(r"[\s\u064B-\u0652\u0640?؟!.,،:;\"'«»()\-]+")


def _norm(text: str) -> str:
    return _STRIP.sub("", text).lower()


def is_echo(answer: str, question: str) -> bool:
    """True when the answer only repeats the question (small local models sometimes do)."""
    a, q = _norm(answer), _norm(question)
    return bool(a) and (a == q or (len(q) >= 4 and a in q and len(a) >= len(q) - 2))


def engine_note(provider: Provider, lang: str = "en") -> str:
    model = getattr(provider, "model", "") or provider.name
    claude = provider.name.startswith("claude") or getattr(provider, "kind", "") == "claude"
    if lang == "ar":
        if provider.is_local:
            return f"تُكتب هذه الإجابة بالنموذج المفتوح {model} الذي يعمل على هذا الجهاز دون إنترنت."
        if claude:
            return f"تُكتب هذه الإجابة بواسطة Claude ({model}) من شركة Anthropic عبر الإنترنت."
        return f"تُكتب هذه الإجابة بواسطة {model} عبر الإنترنت."
    if provider.is_local:
        return f"This answer is written by the open model {model}, running offline on this computer."
    if claude:
        return f"This answer is written by Claude ({model}), made by Anthropic, through the internet."
    return f"This answer is written by {model} through the internet."


def _last_question(messages: list[Message]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            return str(m.get("content", ""))
    return ""


class _Pump:
    """Reads a provider's stream on its own thread, so the router can stop waiting for it."""
    _END = object()

    def __init__(self, gen: Iterator[str]):
        self.queue: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.gen = gen
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            for piece in self.gen:
                if self.stop.is_set():
                    break
                self.queue.put(("piece", piece))
        except ProviderError as e:
            self.queue.put(("error", e))
        except Exception as e:  # noqa: BLE001 - reported to the caller as a provider failure
            self.queue.put(("error", ProviderError(str(e) or type(e).__name__)))
        finally:
            self.gen.close()  # drops the model's connection, which stops it
            self.queue.put(("end", self._END))

    def next(self, timeout: float | None):
        """("piece", text), ("error", exc), ("end", None) or ("timeout", None)."""
        try:
            return self.queue.get(timeout=timeout)
        except queue.Empty:
            return ("timeout", None)

    def close(self) -> None:
        self.stop.set()


@dataclass
class Answer:
    text: str
    provider: str
    local: bool


class Router:
    def __init__(self, mode: str, local: Provider, cloud: list[Provider], is_online: Callable[[], bool],
                 force_private: bool = False, on_answer: Callable[[Answer], None] | None = None):
        self.mode = mode
        self.force_private = force_private  # organization policy: nothing leaves the machine
        self.on_answer = on_answer          # audit hook
        self.local = local
        self.cloud = cloud
        self.is_online = is_online

    def candidates(self, private: bool = False, prefer: str | None = None) -> list[Provider]:
        """Ordered list of providers to try. private=True never leaves the machine."""
        if private or self.force_private or self.mode == "offline_only":
            return [self.local]
        cloud = [p for p in self.cloud if p.available()]
        if prefer:
            cloud = [p for p in cloud if p.name == prefer] + [p for p in cloud if p.name != prefer]
        if not cloud or not self.is_online():
            return [self.local]
        if self.mode == "prefer_cloud" or prefer:
            return cloud + [self.local]
        return [self.local] + cloud

    def ask(self, messages: list[Message], private: bool = False, prefer: str | None = None) -> Answer:
        errors = []
        for provider in self.candidates(private, prefer):
            try:
                answer = Answer(provider.chat(messages, self.system_for(provider, None, _last_question(messages))), provider.name, provider.is_local)
                if self.on_answer:
                    self.on_answer(answer)
                return answer
            except ProviderError as e:
                errors.append(f"{provider.name}: {e}")
        raise ProviderError("no provider could answer: " + "; ".join(errors))

    @staticmethod
    def system_for(provider: Provider, system: str | None = None, question: str = "") -> str:
        if system:
            return system
        lang = language_of(question)
        return SYSTEM_PROMPTS[lang].format(engine=engine_note(provider, lang))

    def ask_stream(self, messages: list[Message], private: bool = False, prefer: str | None = None,
                   system: str | None = None, first_word_wait: float = LOCAL_FIRST_WORD_WAIT) -> Iterator[dict]:
        """Yield {"provider", "local"} once a provider starts answering, then {"text": piece} as it writes.
        A provider that fails before its first piece, or (local, with another service to try) is too slow
        to start, gives way to the next one, announced by {"switch": reason}. An answer that only repeats
        the question counts as a failure; the local model then gets one more try with a plain nudge."""
        errors = []
        question = _last_question(messages)
        candidates = self.candidates(private, prefer)
        tries: list[tuple[Provider, list[Message]]] = [(p, messages) for p in candidates]
        retried = False
        i = 0
        while i < len(tries):
            provider, msgs = tries[i]
            has_next = i + 1 < len(tries)
            i += 1
            pump = _Pump(provider.stream(msgs, self.system_for(provider, system, question)))
            pieces: list[str] = []
            held = ""        # the start of the answer, held back until it is clearly not the question
            started = False
            outcome = None   # None: finished; "error", "slow", "echo"
            try:
                while True:
                    wait = first_word_wait if (provider.is_local and has_next and not pieces) else None
                    kind, value = pump.next(wait)
                    if kind == "timeout":
                        outcome = "slow"
                        errors.append(f"{provider.name}: no answer after {int(first_word_wait)} s")
                        break
                    if kind == "error":
                        if started:
                            raise value
                        outcome = "error"
                        errors.append(f"{provider.name}: {value}")
                        break
                    if kind == "end":
                        break
                    pieces.append(value)
                    if not started:
                        held += value
                        if len(_norm(held)) <= len(_norm(question)) + 2:
                            continue
                        started = True
                        yield {"provider": provider.name, "local": provider.is_local}
                        yield {"text": held}
                    else:
                        yield {"text": value}
            finally:
                pump.close()
            if outcome is None and not started:
                text = "".join(pieces)
                if not text.strip():
                    outcome = "error"
                    errors.append(f"{provider.name}: empty answer")
                elif question and is_echo(text, question):
                    outcome = "echo"
                    errors.append(f"{provider.name}: repeated the question")
                else:
                    started = True
                    yield {"provider": provider.name, "local": provider.is_local}
                    yield {"text": text}
            if outcome is None:
                if self.on_answer:
                    self.on_answer(Answer("".join(pieces), provider.name, provider.is_local))
                return
            if outcome == "echo" and provider.is_local and not retried and not has_next:
                retried = True
                nudge = list(msgs[:-1]) + [{"role": "user", "content": question + (
                    "\n\n(أجب عن هذا السؤال مباشرة بجملة أو أكثر، ولا تكرر السؤال.)" if re.search("[\u0600-\u06FF]", question)
                    else "\n\n(Answer this question directly in one or more sentences; do not repeat it.)")}]
                tries.append((provider, nudge))
            if i < len(tries):
                yield {"switch": outcome, "from": provider.name}
        raise ProviderError("no provider could answer: " + "; ".join(errors))
