import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from nour_ai.meet import minutes
from nour_ai.meet.recorder import Recorder
from nour_ai.meet.service import MeetService
from nour_ai.providers.base import Provider
from nour_ai.router import Router

NOTES = '{"summary": ["مراجعة الميزانية"], "decisions": ["اعتماد الخطة"], "actions": [{"task": "إرسال التقرير", "owner": "سارة", "due": "الخميس"}]}'


class Local(Provider):
    name, is_local = "local:test", True

    def __init__(self):
        self.prompts = []

    def available(self):
        return True

    def chat(self, messages, system=None):
        self.prompts.append(messages[-1]["content"])
        if "short notes" in messages[-1]["content"]:
            return "- ملاحظة"
        if "invitation" in messages[-1]["content"]:
            return '{"subject": "دعوة اجتماع", "body": "تفضلوا بالحضور"}'
        return NOTES


class MeetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.local = Local()
        self.opened, self.saved = [], []
        cfg = SimpleNamespace(meet_server="https://meet.example.org", speech_model="small", speech_dir=str(self.tmp))
        # A recorder that runs a harmless command that waits for "q" on stdin.
        rec = Recorder(command=lambda out: ["sh", "-c", f'read x; echo audio > "{out}"'])
        self.svc = MeetService(cfg, Router("prefer_local", self.local, [], lambda: False), docs_dir=lambda: self.tmp,
                               recorder=rec, opener=self.opened.append, on_saved=self.saved.append,
                               transcribe=lambda p: {"text": "نراجع الميزانية اليوم. سارة ترسل التقرير يوم الخميس.",
                                                     "language": "ar", "duration": 600})

    def test_new_room_is_unguessable_and_opened(self):
        a = self.svc.new({"title": "مراجعة"})["meeting"]["url"]
        b = self.svc.new({})["meeting"]["url"]
        self.assertTrue(a.startswith("https://meet.example.org/Nour-"))
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a.rsplit("-", 1)[1]), 12)
        self.assertEqual(self.opened, [a, b])
        self.assertEqual(self.svc.join({"link": "javascript:alert(1)"})["_status"], 400)
        self.assertIn("meeting", self.svc.join({"link": "https://meet.jit.si/abc"}))

    def test_invite_keeps_link(self):
        self.svc.new({"title": "مراجعة"})
        r = self.svc.invite_draft({"when": "غداً 10 صباحاً"})
        self.assertIn(self.svc.meeting["url"], r["body"])
        self.assertEqual(r["subject"], "دعوة اجتماع")

    def test_recording_needs_consent_then_minutes_are_saved(self):
        self.assertEqual(self.svc.record_start({})["_status"], 400)
        self.svc.new({"title": "الميزانية", "open": False})
        st = self.svc.record_start({"consent": True})
        self.assertTrue(st["recording"])
        self.svc.record_stop({})
        for _ in range(100):
            if self.svc.job["state"] != "working":
                break
            time.sleep(0.05)
        job = self.svc.job
        self.assertEqual(job["state"], "done", job)
        path = Path(job["path"])
        self.assertEqual(path.parent.name, "اجتماعات نور")
        self.assertEqual(self.saved, [str(path)])
        content = zipfile.ZipFile(path).read("content.xml").decode()
        self.assertIn("إرسال التقرير", content)
        self.assertIn("سارة", content)
        self.assertIn("اعتماد الخطة", job["text"])
        self.assertFalse(self.svc.recorder.path.exists())  # the recording is deleted once the minutes exist

    def test_long_transcript_is_summarized_in_parts(self):
        long = "\n".join(["جملة طويلة عن الموضوع رقم %d" % i for i in range(800)])
        notes = minutes.summarize(long, "x", Router("prefer_local", self.local, [], lambda: False), "ar")
        self.assertGreater(sum("short notes" in p for p in self.local.prompts), 1)
        self.assertEqual(notes["actions"][0]["owner"], "سارة")


if __name__ == "__main__":
    unittest.main()
