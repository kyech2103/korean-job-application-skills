"""python test_write_essay.py — the essay pipeline with a stand-in model: no network, no quota, a few seconds."""
import json, sys, tempfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "skills" / "jss" / "scripts"
sys.path.insert(0, str(HERE))
import write_essay as W  # noqa: E402
REAL_CALL = W.Engine.call
from validate_and_build_docx import check, count_length, paste_text  # noqa: E402

FACTS = ["배치 기록을 표로 정리함", "누락 칸을 색으로 표시함"]


def handoff(tmp: Path, n: int = 3, limit: int = 1000, mode: str = "chars_with_spaces") -> Path:
    qs = [{"q_num": i, "prompt_verbatim": f"경험 {i}을 쓰세요.", "char_limit": {"min": 0, "max": limit, "count_mode": mode}, "answer": "기록을 정리했다",
           "story": [{"about": "기록 정리", "main": True, "situation": "기록이 흩어짐", "judgment": "", "action": FACTS[0], "result": "", "refs": ["EV-90-01#1"]}],
           "demand_map": [{"demand": "경험", "basis": ["EV-90-01#1"]}], "assigned_ev_ids": ["EV-90-01"], "assigned_co_ids": []} for i in range(1, n + 1)]
    h = {"handoff_status": "READY_FOR_WRITER", "target_profile": {"company": "시험제약", "role": "품질"}, "persona_core": {"core_identity": "정리하는 사람", "career_transition_logic": ""},
         "evidence_registry": [{"ev_id": "EV-90-01", "title_ko": "기록", "source_org": "가상회사 생산3팀", "allowed_facts": FACTS, "forbidden_verbs": []},
                               {"ev_id": "EV-91-01", "title_ko": "학력", "source_org": "가상대학교", "allowed_facts": ["생명과학을 전공함"], "forbidden_verbs": []}],
         "company_fact_registry": [], "unresolved_checks": {"user_confirmed_facts": []}, "question_blueprints": qs}
    f = tmp / "h.json"
    f.write_text(json.dumps(h, ensure_ascii=False), encoding="utf-8")
    return f


class Model:
    """Writes the same honest text everywhere; the rewrite slips one invented sentence into question 2."""
    def __init__(self, stubborn=False, flaky=()):
        self.log, self.busy, self.peak, self.lock, self.stubborn, self.flaky = [], 0, 0, threading.Lock(), stubborn, set(flaky)

    def __call__(self, eng, name, prompt, schema, sf):
        with self.lock:
            self.log.append(name); self.busy += 1; self.peak = max(self.peak, self.busy)
        time.sleep(0.03)
        try:
            if name in self.flaky:
                self.flaky.discard(name)
                return None, "connection reset"
            return self.answer(name, prompt), ""
        finally:
            with self.lock:
                self.busy -= 1

    def answer(self, name, prompt):
        ns = [int(x) for x in dict.fromkeys(W.re.findall(r"^## 문항 (\d+)", prompt, W.re.M))]
        good, lie = "흩어진 배치 기록을 표로 정리했습니다.\n\n빠진 칸은 색으로 표시했습니다.", " 덕분에 상을 받았습니다."
        if name.startswith("1-") or "repair" in name or "fix" in name:
            bad = lambda n: n == 2 and ("fix" in name or self.stubborn)
            more = " 이제는 제가 먼저 표를 만듭니다." if self.stubborn and "repair" in name else ""
            return {"answers": [{"n": n, "title": "흩어진 기록을 한 표로", "text": good + (lie if bad(n) else "") + more} for n in ns]}
        if "read" in name:
            k = prompt.count("### 답변") // len(ns)
            v = lambda i: {"version": i, "title_says": "기록", "title_clear": k == 1 or i == 2 and "reread" in name, "answer": "정리함", "missing": [], "paragraphs": [], "stumbles": []}
            return {"questions": [{"n": n, "versions": [v(i) for i in range(1, k + 1)], "best": k} for n in ns], "person": "정리하는 사람", "conflicts": []}
        prompt, others = prompt.split("\n\n그 밖의 경력 자료:\n")
        assert "EV-91-01#1" in others and "EV-90-01#1" not in others and "시험제약 품질" in prompt, "the checker must see facts filed under other questions"
        self.asked = getattr(self, "asked", []) + [(name, prompt)]
        body = prompt.split("답변:\n", 1)[1]
        rows = [s for part in prompt.split("답변:\n")[1:] for s in W.re.findall(r"[^\n.]+\.", part.split("## 문항")[0].split("대조할 문장:\n")[-1])]
        assert body
        return {"sentences": [{"sentence": s.strip(), "ref": ["EV-90-01#1"], "wrong": "사실에 없음" if "상을" in s else ""} for s in rows]}


def run(model, *extra, **kw):
    tmp = Path(tempfile.mkdtemp())
    W.Engine.call = lambda self, *a: model(self, *a)
    sys.argv = ["write_essay.py", str(handoff(tmp, **kw)), "--work", str(tmp / "w"), *extra]
    return W.main(), tmp


m = Model()
code, tmp = run(m)
assert code == 0, code
assert m.peak >= 3, "reading and fact checks should overlap"
assert sorted(x for x in m.log if "audit" in x) == ["4-audit-Q1", "4-audit-Q2", "4-audit-Q3"], m.log  # trailing wrong sentence deleted -> no re-audit needed
assert [x for x in m.log if "repair" in x] == ["4-repair1-Q2"], m.log
reads = [x for x in m.log if x == "5-read"]
assert len(reads) == 1, m.log
assert "상을" not in (tmp / "w/draft.md").read_text(encoding="utf-8")
essays = json.loads((tmp / "w/시험제약_essays.json").read_text(encoding="utf-8"))["questions"]
assert essays[0]["paste"] == "[흩어진 기록을 한 표로]\n흩어진 배치 기록을 표로 정리했습니다.\n\n빠진 칸은 색으로 표시했습니다.", essays[0]
n = len(m.log)
assert W.main() == 0 and len(m.log) == n, "a second run must come from the cache"

m = Model(stubborn=True)
assert run(m)[0] == 1 and sum("repair" in x for x in m.log) == 2, m.log
last = [p for n, p in m.asked if n == "4-audit-Q2"][1].split("대조할 문장:\n")[1]
assert "상을" in last and "표를 만듭니다" in last and "흩어진" not in last, "sentences that passed are not checked again"
m = Model(flaky=["2-read"])
assert run(m)[0] == 0 and m.log.count("2-read") == 2, "one dropped call must not stop the run"

# files engine: all open prompts are listed at once and nothing is called
m = Model()
code, tmp = run(m, "--engine", "files")
assert code == 3 and not m.log and len(list((tmp / "w/steps").glob("1-write*.prompt.md"))) == 2

# byte limits are given to the writer in characters; the layout never changes a word and always fits when it says so
assert W.budget(1000) == 970 and W.budget(1000, "bytes_euckr") == 530
long = " ".join(f"{i}번째 문장은 문단이 길 때 나누는지 보려고 적은 예문이라서 조금 길게 씁니다." for i in range(1, 15))
for cap in (0, 700, 660, 650):
    text, name, over = paste_text(["[제목입니다]\n" + long, "끝 문단입니다."], cap)
    assert "".join(text.split()) == "".join(f"[제목입니다]{long}끝 문단입니다.".split())
    assert over or not cap or len(text) + text.count("\n") <= cap, (cap, name)
q = {"q_num": 1, "header": "1. 경험", "char_limit": {"max": 500}, "paragraphs": ["[제목]\n가상회사 생산3팀에서 기록을 정리했습니다."], "trace": [["EV-90-01#1+R"]]}
h = json.loads(handoff(Path(tempfile.mkdtemp()), 1).read_text(encoding="utf-8"))
assert check({"questions": [q]}, h)[0] == [], check({"questions": [q]}, h)[0]
q2 = q | {"paragraphs": ["[제목]\n생산4팀에서 기록 7건을 정리했습니다."]}
assert any("숫자" in e for e in check({"questions": [q2]}, h)[0])

# Empty answers list must fail covers(); JSON 429 error must stop retrying immediately
try:
    W.covers({"answers": []}, W.WRITE_SCHEMA, {1}, 1)
    raise AssertionError("empty answers passed covers()")
except AssertionError as e:
    assert "빠진 문항" in str(e), e

orig_run, calls = W.subprocess.run, []
def fake_429(*args, **kw):
    calls.append(1)
    return type("R", (), {"stdout": '{"error": "429 quota exhausted"}', "stderr": ""})()
W.Engine.call = REAL_CALL
W.subprocess.run = fake_429
try:
    e_tmp = Path(tempfile.mkdtemp())
    eng = W.Engine(e_tmp, "agy", "m")
    try:
        eng.ask("t429", "hi", W.WRITE_SCHEMA, {1})
        raise AssertionError("429 should raise NeedAnswers")
    except W.NeedAnswers:
        pass
    assert len(calls) == 1, f"expected no retry on 429 JSON error, got {len(calls)}"
finally:
    W.subprocess.run = orig_run

# Deleting a middle wrong sentence re-checks its successor; deleting the last wrong sentence triggers 0 audit calls
class DeleteModel(Model):
    def __init__(self, drop_where):
        super().__init__()
        self.drop_where, self.recheck = drop_where, []

    def answer(self, name, prompt):
        ns = [int(x) for x in dict.fromkeys(W.re.findall(r"^## 문항 (\d+)", prompt, W.re.M))]
        if name.startswith("1-") or "fix" in name or "repair" in name:
            if self.drop_where == "middle":
                text = "첫 문장입니다. 틀린 중간입니다. 그래서 끝 문장입니다." if "repair" not in name else "첫 문장입니다. 그래서 끝 문장입니다."
            else:
                text = "첫 문장입니다. 둘째 문장입니다. 틀린 끝입니다." if "repair" not in name else "첫 문장입니다. 둘째 문장입니다."
            return {"answers": [{"n": n, "title": "제목입니다", "text": text} for n in ns]}
        if "read" in name:
            k = prompt.count("### 답변") // len(ns)
            v = lambda i: {"version": i, "title_says": "제목", "title_clear": True, "answer": "답", "missing": [], "paragraphs": [], "stumbles": []}
            return {"questions": [{"n": n, "versions": [v(i) for i in range(1, k + 1)], "best": k} for n in ns], "person": "사람", "conflicts": []}
        body = prompt.split("\n\n그 밖의 경력 자료:\n")[0].split("답변:\n", 1)[1]
        if "대조할 문장:\n" in body:
            self.recheck.append(body.split("대조할 문장:\n", 1)[1])
            rows = [s.strip() for s in self.recheck[-1].splitlines() if s.strip()]
        else:
            rows = [s.strip() for s in W.re.findall(r"[^\n.]+\.", body)]
        return {"sentences": [{"sentence": s, "ref": ["EV-90-01#1"], "wrong": "사실에 없음" if "틀린" in s else ""} for s in rows]}

mm = DeleteModel("middle")
assert run(mm, n=1)[0] == 0
assert mm.recheck and "그래서 끝 문장입니다." in mm.recheck[-1], mm.recheck
ml = DeleteModel("last")
assert run(ml, n=1)[0] == 0
assert sum("audit" in x for x in ml.log) == 1, ml.log

print("ALL_TESTS_PASS")
