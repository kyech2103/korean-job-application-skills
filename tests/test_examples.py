"""End-to-end check on the fictional example: python -m unittest discover tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREP, JSS, FORM = (ROOT / "skills" / s / "scripts" for s in ("jss-prep", "jss", "korean-resume-autofill"))


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        shutil.copytree(ROOT / "examples" / "jss_home", self.tmp / "home")
        self.env = {**os.environ, "JSS_HOME": str(self.tmp / "home"), "PYTHONDONTWRITEBYTECODE": "1"}

    def run_py(self, *args):
        r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=self.env)
        return r.returncode, r.stdout + r.stderr

    def handoff(self):
        code, out = self.run_py(PREP / "jss_collect.py", "예시바이오", "--out", self.tmp)
        self.assertEqual(code, 0, out)
        self.assertNotIn("STALE", out)
        shutil.copy(ROOT / "examples" / "plan.json", self.tmp)
        code, out = self.run_py(PREP / "build_handoff.py", self.tmp / "plan.json", "--collect", self.tmp / "collect.json")
        self.assertEqual(code, 0, out)
        return self.tmp / "예시바이오_prep_handoff.json"

    def draft(self, handoff, old="", new=""):
        text = (ROOT / "examples" / "draft.md").read_text(encoding="utf-8")
        self.assertIn(old, text)
        (self.tmp / "draft.md").write_text(text.replace(old, new) if old else text, encoding="utf-8")
        return self.run_py(JSS / "validate_and_build_docx.py", self.tmp / "draft.md", "--handoff", handoff, "--out", self.tmp / "out.docx")

    def test_example_builds_docx(self):
        code, out = self.draft(self.handoff())
        self.assertEqual(code, 0, out)
        self.assertTrue((self.tmp / "out.docx").exists())

    def test_inventions_are_rejected(self):
        h = self.handoff()
        for old, new, why in (
            ("사흘 연속 같은", "17일 연속 같은", "17"),                                   # number not in the source
            ("먼저 의심하고 확인합니다. {R}", "먼저 확인하며 뿌듯합니다. {R}", "뿌듯"),    # invented feeling
            ("선임과 함께 표준", "단독으로 고장을 의심해 표준", "레드라인"),                # config.json redline
        ):
            with self.subTest(new):
                code, out = self.draft(h, old, new)
                self.assertEqual(code, 1, out)
                self.assertRegex(out, rf"\[FAIL\].*{why}")

    def test_changed_source_is_flagged(self):
        src = self.tmp / "home" / "sources" / "경력정리.md"
        src.write_text(src.read_text(encoding="utf-8").replace("사흘 연속", "이틀 연속"), encoding="utf-8")
        code, out = self.run_py(PREP / "jss_collect.py", "--sources-only")
        self.assertEqual(code, 1, out)
        self.assertIn("EV-01-01#1", out)

    def test_missing_bank_explains_itself(self):
        (self.tmp / "home" / "evidence_bank.json").unlink()
        code, out = self.run_py(PREP / "jss_collect.py", "--sources-only")
        self.assertEqual(code, 1, out)
        self.assertIn("evidence_bank.json", out)

    def test_master_sheet(self):
        out_file = self.tmp / "profile.json"
        code, out = self.run_py(FORM / "master_to_profile.py", ROOT / "examples" / "master_sheet.md", "--out", out_file)
        self.assertEqual(code, 0, out)
        p = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(p["careers"][0]["company"], "예시제약")
        self.assertEqual(p["awards"], [])
        self.assertEqual(p["license"]["name"], "")


if __name__ == "__main__":
    unittest.main()
