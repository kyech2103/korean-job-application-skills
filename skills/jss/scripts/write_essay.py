#!/usr/bin/env python3
"""handoff -> essay. Writer, first-time reader and fact checker are separate conversations.

  python write_essay.py <prep_handoff.json> --work <dir> [--engine agy|files] [--model ID] [--drafts 2]

The writer gets the plan as spoken notes (who this person is, what they answer, each story as situation, judgment,
action, result) and the applicant's own words, never the list of resume lines: shown finished lines, it copies them.
write (2 drafts) -> a reader who never saw the plan reacts -> the writer rewrites -> a new reader keeps the better one,
while a fact checker, who does see the resume lines, already compares every sentence of the rewrite -> validate_and_build_docx.py
checks what code can decide -> only the questions with wrong sentences are repaired and checked again -> a reader reports on
the repaired text. Progress is printed step by step; two questions take about 12 minutes, four about 18.

--engine agy    each step is one `agy -p` call in a new conversation.
--engine files  no model is called: prompts are left in <work>/steps/*.prompt.md. Put the JSON answer next to each as
                *.answer.json and run the same command again. Also the way to go on when the agy quota runs out.
Answers are cached, so re-running continues where it stopped. Exit 0 = draft.md ready, 3 = answers needed, 1 = facts still wrong.
"""
from __future__ import annotations
import argparse, difflib, hashlib, json, re, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def obj(**p):
    return {"type": "object", "properties": p, "required": list(p)}


def arr(x):
    return {"type": "array", "items": x}


S, N, B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
WRITE_SCHEMA = obj(answers=arr(obj(n=N, title=S, text=S)))
READ_SCHEMA = obj(questions=arr(obj(n=N, versions=arr(obj(version=N, title_says=S, title_clear=B, answer=S, missing=arr(S),
                                                          paragraphs=arr(obj(says=S, clear=B)), stumbles=arr(obj(sentence=S, why=S)))), best=N)),
                  person=S, conflicts=arr(S))
AUDIT_SCHEMA = obj(sentences=arr(obj(sentence=S, ref=arr(S), wrong=S)))

NO_TOOLS = "파일이나 웹은 보지 말고 아래 내용만으로 한다."
VOICE = """{person}
위 메모와 네가 한 말에 없는 행동, 수치, 결과, 감정, 계기, 빈도, 습관은 쓰지 않는다. 메모에 판단이 비어 있으면 이유를 지어내지 말고 한 일만 말한다. 앞으로 하고 싶은 일은 써도 된다. 교육이나 실습을 실제 업무처럼 쓰지 않는다.
메모는 네 기억을 적어 둔 것이지 문장이 아니다. 메모의 말을 옮겨 이어 붙이지 말고, 처음 듣는 사람에게 말하듯 네 말로 풀어 합니다체로 쓴다."""
WRITE = """너는 아래 일을 직접 겪은 지원자다. {job}에 낼 자기소개서를 쓴다. {no_tools}

{questions}

문항마다 첫 문장에서 그 문항에 대답하고, 나머지는 그 대답을 읽는 사람이 믿게 만드는 데 쓴다. 주로 할 이야기는 무슨 일이 있었고, 네가 어떻게 판단했고, 그래서 무엇을 했고, 어떻게 됐는지 처음 듣는 사람도 따라올 수 있게 푼다. 짧게 붙일 이야기는 한두 문장으로 지나간다. 한 문단에서는 한 가지만 말하고, 문장은 앞 문장에서 이어진다. 문단은 빈 줄로 나눈다.
title은 본문을 안 읽은 사람도 무슨 이야기인지 바로 아는 22자 이내 소제목이다. 평소 입으로 하는 말로 쓰고, 명사를 이어 붙여 새 말을 만들지 않는다. 괄호 없이 쓴다.
모든 문항은 한 사람이 쓴 글이어야 한다.

{voice}"""
READ = """너는 {company} 채용 담당자다. 뽑는 자리는 {job}이다. 지원자를 모르고, 아래 문항과 답변만 처음 읽는다. {no_tools}

문항마다 답변이 {k}개 있다. 답변마다 적는다.
- title_says: 본문을 읽기 전에 소제목만 보고 짐작한 내용. title_clear: 소제목만 보고도 무슨 이야기인지 바로 떠올랐고 읽어 보니 맞았으면 true. 뜻이 여러 갈래로 읽히거나, 평소 안 쓰는 말이거나, 명사를 이어 붙여 만든 말이면 false.
- answer: 이 사람이 문항에 한 대답을 한 문장으로. missing: 문항에 적힌 요구 가운데 답이 없는 것만. 더 알고 싶은 것은 적지 않는다. 이유를 물었는데 회사 소개나 경력 소개만 있으면 이유가 없는 것이다.
- paragraphs: 문단마다 결국 하려는 말(says). 문항에 대한 답으로 바로 이해되면 clear는 true. "그래서 무슨 말이지?", "그냥 자랑인가?", "한 일을 늘어놓았네" 싶으면 false.
- stumbles: 읽다가 걸린 문장을 그대로 옮기고 왜 걸렸는지 적는다. 앞 문장과 이어지지 않는다, 이력서를 옮긴 것 같다, 다른 지원자가 써도 똑같을 말이다, 뭉뚱그려 말해 무엇을 했는지 모르겠다, 처음 보는 말이거나 자기소개서에서 안 쓰는 말이다, 이 자리에서 하는 일과 맞지 않는 말이다, 논문 같다. 이런 느낌이 들면 걸린 것이다. 걸린 곳이 없으면 비운다.
- best: 이 사람을 만나 보고 싶어지는 답변의 번호. 길이나 사실의 개수는 따지지 않는다.
다 읽고 나서 best로 고른 답변들만 놓고 person에 이 사람이 어떤 사람으로 떠오르는지 한 문장으로 적는다. 떠오르지 않으면 그렇다고 적는다. conflicts에는 문항끼리 어긋나거나 같은 말을 되풀이하는 곳을 적는다.

{essays}"""
FIX = """너는 아래 일을 직접 겪은 지원자다. {job}에 낸 네 답변을 처음 읽은 사람의 반응이 왔다. {no_tools}

{questions}

지적된 문장만 땜질하지 말고, 왜 그렇게 읽혔는지 생각해서 필요하면 문단을 다시 쓴다. 지적이 맞지 않으면 그대로 둔다. 읽는 사람을 이해시키려고 없는 사실을 보태지 않는다. 설명이 모자란 이야기는 덜어 낸다. 새로 쓰거나 바꾼 문장은 하나씩 메모와 네가 한 말에서 근거를 찾아 보고, 없으면 쓰지 않는다. 무엇을 얼마나 했는지, 누가 했는지, 무엇 때문에 했는지를 바꾸지 않는다. 공고의 담당업무는 앞으로 할 일이지 이미 해 봤거나 할 줄 아는 일이 아니다. 고칠 것이 없는 문항도 그대로 돌려준다. 문단은 빈 줄로 나누고, title은 22자 이내로 괄호 없이 쓴다.

{voice}"""
REPAIR = """{job}에 낼 네 답변을 네 경력 자료와 대조했더니 사실과 다른 문장이 나왔다. {no_tools}

{questions}

지적된 문장만 고친다. 지적한 내용은 메모에 있더라도 사실이 아니니 빼거나 지적대로 바로잡고, 비슷한 말로 바꿔 다시 넣지 않는다. 문장을 뺀 자리는 앞뒤가 이어지게 다듬는다. 나머지 문장은 글자 그대로 둔다. title은 22자 이내로 괄호 없이 쓴다.

{voice}"""
AUDIT = """사실 확인만 한다. 글솜씨는 보지 않는다. {no_tools} 답변의 모든 문장을 빠짐없이 순서대로, 글자를 바꾸지 말고 옮겨 적고 사실과 대조한다. '대조할 문장'이 따로 적혀 있으면 그 문장만 옮겨 적고, 답변의 나머지는 앞뒤 뜻을 볼 때만 쓴다.
지원하는 자리는 {job}이다. 입사해서 이 일을 하겠다는 말은 틀린 것이 아니다. 이 일을 이미 해 봤거나 할 줄 안다고 했으면 사실에 있어야 한다.
사실은 '그 문항의 사실'과 맨 끝의 '그 밖의 경력 자료' 어느 쪽에 있어도 된다. 다만 다른 회사나 다른 직무에 지원하며 한 말은 이 회사에 지원한 이유의 근거가 아니다.
ref: 그 문장이 말하는 사실의 번호. 앞으로 하고 싶은 일이거나 바로 앞 사실에서 나오는 생각이면 빈 목록.
wrong: 문항이 고르라고 한 것을 고른 말("가장 ~한 경험")은 틀린 것이 아니다. 사실에 없는 행동, 수치, 결과, 감정, 계기, 빈도, 습관이 들어 있거나 순서, 원인, 주체, 범위가 사실과 다르면 무엇이 다른지 적는다. 쉬운 말로 바꾼 것은 뜻이 같으면 문제가 아니다. 문제가 없으면 빈 문자열.

{essays}

그 밖의 경력 자료:
{others}"""


class NeedAnswers(Exception):
    pass


def covers(a: dict, schema: dict, ns: set[int], k: int) -> None:
    """An answer that skips a question or points at a version that is not there would only fail later, so refuse it here."""
    assert isinstance(a, dict), "JSON 객체가 아님"
    assert all(x in a for x in schema["required"]), f"빠진 칸: {[x for x in schema['required'] if x not in a]}"
    rows = a["answers"] if "answers" in a else a.get("questions")
    if rows is not None:
        assert ns <= {x["n"] for x in rows}, f"빠진 문항: {sorted(ns - {x['n'] for x in rows})}"
    for x in a.get("questions", []):
        assert 1 <= x["best"] <= k and any(v["version"] == x["best"] for v in x["versions"]), f"문항 {x['n']}의 best가 없는 답변을 가리킴"


class Engine:
    def __init__(self, work: Path, kind: str, model: str):
        self.dir, self.kind, self.model = work / "steps", kind, model
        self.t0, self.lock = time.time(), threading.Lock()
        (self.dir / "empty").mkdir(parents=True, exist_ok=True)

    def say(self, text: str) -> None:
        m, sec = divmod(int(time.time() - self.t0), 60)
        with self.lock:
            print(f"[{m:02d}:{sec:02d}] {text}", flush=True)

    def call(self, name: str, prompt: str, schema: dict, sf: Path) -> tuple[dict | None, str]:
        try:
            r = subprocess.run(["agy", "-p", prompt, "--model", self.model, "--new-project", "--disable-slash-commands", "--output-format", "json",
                                "--json-schema", str(sf), "--print-timeout", "400s"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", cwd=self.dir / "empty", stdin=subprocess.DEVNULL, timeout=430)
        except subprocess.TimeoutExpired:
            return None, "430초 안에 답이 없음"
        except OSError as e:  # agy not installed, or a prompt longer than a Windows command line
            return None, f"agy를 실행하지 못함: {e}"
        try:
            d = json.loads(r.stdout)
            a = d.get("structured_output") or d.get("response")
            if a is None:
                return None, str(d.get("error") or r.stderr or r.stdout or "빈 답")[:200]
            return (json.loads(a) if isinstance(a, str) else a), ""
        except (ValueError, AttributeError):
            why = re.search(r'"error":\s*"([^"]+)"', r.stdout)
            return None, why.group(1) if why else (r.stderr or r.stdout or "빈 답")[:200]

    def ask(self, name: str, prompt: str, schema: dict, ns: set[int] = frozenset(), k: int = 9) -> dict:
        key = f"{name}-{hashlib.sha1(prompt.encode()).hexdigest()[:8]}"
        ans, why = self.dir / f"{key}.answer.json", ""
        if not ans.exists() and self.kind == "agy":
            sf, t = self.dir / f"{key}.schema.json", time.time()
            sf.write_text(json.dumps(schema), encoding="utf-8")
            for _ in range(2):  # one more try: a dropped connection is common, a used-up quota does not come back
                a, why = self.call(name, prompt, schema, sf)
                if a is not None:
                    try:
                        covers(a, schema, ns, k)
                        ans.write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
                        self.say(f"{name} ({time.time() - t:.0f}초)")
                        break
                    except (AssertionError, KeyError, TypeError) as e:
                        why = f"답이 불완전함: {e}"
                if re.search(r"quota|exhausted|429|실행하지 못함", why, re.I):
                    break
            if not ans.exists():
                self.say(f"[agy 실패] {name}: {why}")
        if ans.exists():
            a = json.loads(ans.read_text(encoding="utf-8-sig"))
            try:
                covers(a, schema, ns, k)
                return a
            except (AssertionError, KeyError, TypeError) as e:
                self.say(f"[답 다시 필요] {ans.name}: {e}")
        (self.dir / f"{key}.prompt.md").write_text(
            prompt + "\n\n---\n아래 JSON 스키마에 맞는 JSON만 " + f"`{ans}` 에 저장한다.\n" + json.dumps(schema, ensure_ascii=False), encoding="utf-8")
        raise NeedAnswers(str(self.dir / f"{key}.prompt.md"))

    def ask_all(self, jobs: list[tuple]) -> list[dict]:
        def one(j):
            try:
                return self.ask(*j)
            except NeedAnswers as e:
                return e
        with ThreadPoolExecutor(8) as ex:
            out = list(ex.map(one, jobs))
        miss = [str(x) for x in out if isinstance(x, NeedAnswers)]
        if miss:
            raise NeedAnswers("\n".join(miss))
        return out


STORY = {"situation": "상황", "judgment": "내 판단", "action": "한 일", "result": "결과"}


def budget(max: int, count_mode: str = "chars_with_spaces", **_) -> int:
    """Characters the writer may use: a byte limit in Korean characters, less a little for the line breaks a web form counts."""
    per = {"bytes_euckr": 1.8, "bytes_utf8": 2.7}.get(count_mode, 1)
    return int(max / per * 0.97) // 10 * 10 or max


def load_questions(h: dict) -> list[dict]:
    """memo = what the writer sees (the plan); facts = what the fact checker sees (the sources)."""
    ev = {e["ev_id"]: e for e in h["evidence_registry"]}
    co = {c["co_id"]: c["claim"] for c in h["company_fact_registry"]}
    users = {f"USER#{i}": u for i, u in enumerate(h["unresolved_checks"]["user_confirmed_facts"], 1)}
    out = []
    for q in h["question_blueprints"]:
        memo = [f"하려는 대답: {q['answer']}"]
        for s in q["story"]:
            memo.append(f"{'주로 할 이야기' if s['main'] else '짧게 붙일 이야기'}: {s['about']}")
            memo += [f"  {ko}: {s[k]}" for k, ko in STORY.items() if s.get(k)]
        cited = dict.fromkeys([r for d in q["demand_map"] for r in d["basis"]] + [r for s in q["story"] for r in s["refs"]])
        said = [r for r in cited if r in users]
        if said:
            memo.append("네가 직접 한 말 (뜻을 바꾸지 말고 자기소개서 말투로만 다듬는다):")
            memo += [f'  {users[r]["fact"]}: "{users[r]["user_words"]}"' for r in said]
        memo += [f"회사: {co[c]}" for c in q["assigned_co_ids"] if c in co]
        facts = []
        for e in q["assigned_ev_ids"]:
            facts.append(f"[{ev[e]['title_ko']}]")
            facts += [f"{e}#{i}: {f}" for i, f in enumerate(ev[e]["allowed_facts"], 1)]
        facts += [f"{r}: ({users[r]['fact']}) {users[r]['user_words']}" for r in said]
        facts += [f"{c}: 회사 사실. {co[c]}" for c in q["assigned_co_ids"] if c in co]
        out.append({"n": q["q_num"], "prompt": q["prompt_verbatim"], "max": budget(**q["char_limit"]), "memo": "\n".join(memo), "facts": "\n".join(facts),
                    "asks": ", ".join(d["demand"] for d in q["demand_map"])})
    return out


def q_block(q: dict, extra: str = "") -> str:
    return (f"## 문항 {q['n']}\n{q['prompt']}\n답해야 하는 것: {q['asks']}\n분량: 공백 포함 {q['max']}자 이하(소제목 포함). 할 말을 다 했으면 짧아도 된다.\n"
            f"{q['memo']}\n{extra}")


def clean(a: dict) -> dict:
    a["title"] = a["title"].strip().strip("[]").strip()
    a["text"] = re.sub(r"\n\s*\n+", "\n\n", a["text"].strip())
    return a


def by_n(answer: dict) -> dict[int, dict]:
    return {a["n"]: clean(a) for a in answer["answers"]}


def reaction(v: dict) -> list[str]:
    out = [] if v["title_clear"] else [f"- 소제목만 보고는 이렇게 짐작했는데 본문과 달랐거나 말이 어색했다: {v['title_says']}"]
    out += [f"- 문항이 물었는데 답이 없다: {m}" for m in v["missing"]]
    out += [f"- {i}번째 문단은 무슨 말을 하려는지 모르겠다. 이렇게 읽혔다: {p['says']}" for i, p in enumerate(v["paragraphs"], 1) if not p["clear"]]
    out += [f"- 걸린 문장: {s['sentence']} / {s['why']}" for s in v["stumbles"]]
    return out + [f"- (참고) 대답은 이렇게 들렸다: {v['answer']}"] if out else []


def essays_md(qs: list[dict], versions: list[dict]) -> str:
    return "\n\n".join(f"## 문항 {q['n']}\n{q['prompt']}\n\n" + "\n\n".join(
        f"### 답변 {i}\n[{d[q['n']]['title']}]\n{d[q['n']]['text']}" for i, d in enumerate(versions, 1)) for q in qs)


def choose(read: dict, versions: list[dict]) -> tuple[dict, dict]:
    cur, notes = {}, {}
    for r in read["questions"]:
        cur[r["n"]] = versions[r["best"] - 1][r["n"]]
        notes[r["n"]] = reaction(next(v for v in r["versions"] if v["version"] == r["best"]))
    return cur, notes


def norm(t: str) -> str:
    return re.sub(r"\W", "", t)


def sentences(text: str) -> list[str]:
    from validate_and_build_docx import split_sentences
    return [t for para in text.split("\n\n") for t in split_sentences(para.replace("\n", " "))]


def other_facts(h: dict, qs: list[dict]) -> str:
    """What the applicant has done or said beyond the facts given to these questions: true is true, whichever question it was filed under."""
    seen = "\n".join(q["facts"] for q in qs)
    out = [f"{e['ev_id']}#{i}: ({e['title_ko']}) {f}" for e in h["evidence_registry"] for i, f in enumerate(e["allowed_facts"], 1)]
    out += [f"USER#{i}: ({u['fact']}) {u['user_words']}" for i, u in enumerate(h["unresolved_checks"]["user_confirmed_facts"], 1)]
    return "\n".join(x for x in out if x.split(": ")[0] + ": " not in seen) or "없음"


def match_audit(cur: dict, audit: dict) -> tuple[dict, list[dict]]:
    """Pair essay sentences with audit rows by text, not by any number the checker wrote."""
    from validate_and_build_docx import split_sentences
    rows = {norm(x["sentence"]): x for x in audit["sentences"]}
    paired, used = {}, set()
    for n, c in cur.items():
        paired[n] = []
        for para in c["text"].split("\n\n"):
            line = []
            for t in split_sentences(para.replace("\n", " ")):
                k = norm(t)
                if k not in rows:  # retyped slightly
                    k = next(iter(difflib.get_close_matches(k, rows, 1, 0.8)), None)
                used.add(k)
                line.append((t, rows.get(k)))
            paired[n].append(line)
    return paired, [x for k, x in rows.items() if k not in used and x["wrong"].strip()]


def surface(h: dict, by_q: dict, cur: dict) -> dict[int, list[str]]:
    """Length, banned words and symbols: code knows these now, so the rewrite can fix them instead of a later repair."""
    from validate_and_build_docx import check, split_sentences
    lims = {b["q_num"]: b["char_limit"] for b in h["question_blueprints"]}
    qs = []
    for n, c in cur.items():
        paras = [x.replace("\n", " ") for x in c["text"].split("\n\n")]
        qs.append({"q_num": n, "header": by_q[n]["prompt"], "char_limit": dict(lims[n]), "trace": [["R"] * len(split_sentences(x)) for x in paras],
                   "paragraphs": [f"[{c['title']}]\n{paras[0]}", *paras[1:]]})
    errors = check({"questions": qs}, h)[0]
    return {n: [f"- 검사 오류: {e}" for e in errors if e.startswith(f"Q{n}:")] for n in cur}


def draft_md(title: str, qs: list[dict], cur: dict, paired: dict) -> str:
    """Tag each sentence with what the fact checker matched it to."""
    out = [f"# {title}"]
    for q in qs:
        out += [f"## Q{q['n']}", f"[{cur[q['n']]['title']}]"]
        for line in paired[q["n"]]:
            for t, row in line:
                ok = [x for x in (row or {}).get("ref", []) if re.match(r"(EV-\d+-\d+#\d+|USER#\d+|CO-\d+)$", x)]
                out.append(f"{t} {{{'+'.join(ok) or 'R'}}}")
            out.append("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("handoff", type=Path)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--engine", choices=["agy", "files"], default="agy")
    ap.add_argument("--model", default="gemini-4-neon-high")
    ap.add_argument("--drafts", type=int, default=2)
    a = ap.parse_args()
    a.work, a.handoff = a.work.resolve(), a.handoff.resolve()  # agy runs in another folder
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    h = json.loads(a.handoff.read_text(encoding="utf-8"))
    if h.get("handoff_status") != "READY_FOR_WRITER":
        print("handoff가 READY_FOR_WRITER가 아님 — 먼저 사용자 답을 받는다.")
        return 1
    qs, t, eng = load_questions(h), h["target_profile"], Engine(a.work, a.engine, a.model)
    duties = "(공고의 담당업무: " + " / ".join(t["duties"]) + ")" if t.get("duties") else ""
    p = h["persona_core"]
    who = f"다 읽은 사람에게 이런 사람으로 떠올라야 한다: {p['core_identity']} 이 말을 그대로 쓰지는 말고 이야기에서 보이게 한다."
    if p["career_transition_logic"]:
        who += f" 직장을 옮기는 이유는 어느 문항에서든 이것과 어긋나지 않는다: {p['career_transition_logic']}"
    common = {"job": f"{t['company']} {t['role']}{duties}", "company": t["company"], "no_tools": NO_TOOLS, "voice": VOICE.format(person=who)}
    by_q = {q["n"]: q for q in qs}
    draft = a.work / "draft.md"
    try:
        ns = set(by_q)
        # 1. write: independent drafts (the invisible variant number only separates the cache entries)
        eng.say(f"{t['company']} {len(qs)}문항 시작 (보통 {8 + 5 * len(qs) // 2}~{14 + 3 * len(qs)}분)")
        p = WRITE.format(questions="\n\n".join(map(q_block, qs)), **common)
        drafts = [by_n(x) for x in eng.ask_all([(f"1-write{i}", p + "\n" * i, WRITE_SCHEMA, ns) for i in range(1, a.drafts + 1)])]
        read_job = lambda name, vs, only=ns: (name, READ.format(essays=essays_md([q for q in qs if q["n"] in only], vs), k=len(vs), **common), READ_SCHEMA, set(only), len(vs))
        again = lambda n: q_block(by_q[n], f"\n네 답변:\n[{cur[n]['title']}]\n{cur[n]['text']}\n\n반응:\n" + ("\n".join(notes[n]) or "- 고칠 것 없음"))

        # Fact checks are kept per sentence: one that passed is not checked again unless it or the sentence before it changed.
        checked, passed = {}, {n: {} for n in ns}

        def changed(n: int, text: str) -> list[str]:
            ss = sentences(text)
            prevs = [""] + [norm(s) for s in ss[:-1]]
            return [ss[i] for i in range(len(ss)) if passed[n].get(norm(ss[i]), (None,))[0] != prevs[i]]

        def answer_md(n: int, text: str) -> str:
            todo = changed(n, text)
            return text + ("" if len(todo) == len(sentences(text)) else "\n\n대조할 문장:\n" + "\n".join(todo))

        def audit_jobs(ver: dict) -> tuple[list, list]:
            queue = []
            for n in sorted(ver):
                if checked.get(n, ("",))[0] == ver[n]["text"]:
                    continue
                if changed(n, ver[n]["text"]):
                    queue.append(n)
                else:  # only title, paragraph breaks, or a trailing sentence changed: reuse cached checks
                    pairs, _ = match_audit({n: ver[n]}, {"sentences": [row for _, row in passed[n].values()]})
                    checked[n] = (ver[n]["text"], pairs[n], [])
            groups = [[n] for n in queue] if a.engine == "agy" else [queue] if queue else []
            return groups, [("4-audit-Q" + "_".join(map(str, g)), AUDIT.format(essays="\n\n".join(
                f"## 문항 {n}\n{by_q[n]['prompt']}\n\n사실:\n{by_q[n]['facts']}\n\n답변:\n{answer_md(n, ver[n]['text'])}" for n in g),
                others=other_facts(h, [by_q[n] for n in g]), **common), AUDIT_SCHEMA) for g in groups]

        def keep(ver: dict, groups: list, answers: list) -> None:
            for g, x in zip(groups, answers):
                fresh = {norm(r["sentence"]) for r in x["sentences"]}
                old = [hit[1] for n in g for ss in [sentences(ver[n]["text"])] for i, s in enumerate(ss)
                       if (hit := passed[n].get(norm(s))) and hit[0] == (norm(ss[i - 1]) if i else "") and norm(s) not in fresh]
                pairs, orphans = match_audit({n: ver[n] for n in g}, {"sentences": old + x["sentences"]})
                by_orphan = {n: [] for n in g}
                for ox in orphans:
                    tgt = g[0] if len(g) == 1 else max(g, key=lambda n: difflib.SequenceMatcher(None, norm(ox["sentence"]), norm(ver[n]["text"])).ratio())
                    by_orphan[tgt].append(ox)
                for n in g:
                    checked[n] = (ver[n]["text"], pairs[n], by_orphan[n])
                    flat = [item for line in pairs[n] for item in line]
                    passed[n] = {norm(t): (norm(flat[i - 1][0]) if i else "", row) for i, (t, row) in enumerate(flat) if row and not row["wrong"].strip()}

        # 2. read: sees prompts and texts only. 3. rewrite with that reaction, then another reader chooses before or after,
        #    while the rewrite (which readers nearly always choose, and where most wrong facts come in) is already fact-checked
        read = eng.ask(*read_job("2-read", drafts))
        cur, notes = choose(read, drafts)
        for n, more in surface(h, by_q, cur).items():
            notes[n] += more
        if any(notes.values()) or read["conflicts"]:
            after = cur | by_n(eng.ask("3-fix", FIX.format(questions="\n\n".join(again(n) for n in sorted(cur)) + "\n\n전체를 이어 읽은 느낌:\n" + "\n".join(
                f"- {x}" for x in [f"이런 사람으로 떠올랐다: {read['person']}", *read["conflicts"]]), **common), WRITE_SCHEMA, ns))
            groups, jobs = audit_jobs(after)
            read, *answers = eng.ask_all([read_job("3-reread", [cur, after]), *jobs])
            keep(after, groups, answers)
            cur, notes = choose(read, [cur, after])
        left = notes
        # 4. facts, with at most two repairs
        title = f"{t['company']} {re.sub(r'[(].*', '', t['role']).strip()} 자기소개서"
        repaired = False
        for rnd in range(3):
            if rnd:
                bad = [n for n in sorted(notes) if notes[n]]
                if not bad:  # an error no rewrite can fix
                    break
                repaired = True
                groups = [[n] for n in bad] if a.engine == "agy" else [bad]
                for x in eng.ask_all([(f"4-repair{rnd}-Q" + "_".join(map(str, g)), REPAIR.format(questions="\n\n".join(map(again, g)), **common), WRITE_SCHEMA, set(g)) for g in groups]):
                    cur |= {n: c for n, c in by_n(x).items() if n in bad}
            groups, jobs = audit_jobs(cur)
            # 5. a repair may have cut something the question asked for, so a reader reports on the text as it is now
            tail = [read_job("5-read", [cur], bad)] if rnd and a.engine == "agy" else []
            answers = eng.ask_all(jobs + tail)
            if tail:
                left = left | choose(answers.pop(), [cur])[1]
            keep(cur, groups, answers)
            draft.write_text(draft_md(title, qs, cur, {n: checked[n][1] for n in cur}), encoding="utf-8")
            v = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "validate_and_build_docx.py"), str(draft), "--handoff", str(a.handoff)],
                               capture_output=True, text=True, encoding="utf-8")
            code = [l[7:] for l in (v.stdout + v.stderr).splitlines() if l.startswith("[FAIL]")]
            sizes = [l.strip() for l in v.stdout.splitlines() if re.match(r"\s+Q\d+: ", l)]
            notes = {n: [f"- 사실과 다름: {t} / {row['wrong']}" for line in checked[n][1] for t, row in line if row and row["wrong"].strip()]
                     + [f"- 사실과 다름: {x['sentence']} / {x['wrong']}" for x in checked[n][2]]
                     + [f"- 사실 대조에서 빠진 문장: {t}" for line in checked[n][1] for t, row in line if row is None]
                     + [f"- 검사 오류: {l}" for l in code if re.match(rf"Q{n}\b", l)] for n in cur}
            if not any(notes.values()) and not code:
                break
            eng.say(f"사실 확인 {rnd + 1}회: 고칠 곳 {sum(map(len, notes.values()))}개 (문항 {', '.join(str(n) for n in notes if notes[n])})")
        if repaired and a.engine != "agy":
            read = eng.ask(*read_job("5-read", [cur]))
            left = choose(read, [cur])[1]
        left = [f"문항 {n}\n" + "\n".join(v) for n, v in sorted(left.items()) if v]
        wrong = [x for v in notes.values() for x in v] or code
        print(f"{'사실 확인에서 남은 문제' if wrong else '완료'}: {draft}")
        print("\n".join([*wrong, *(f"글자 수 {x}" for x in sizes), f"읽은 사람에게 떠오른 모습: {read['person']}"]))
        if left or read["conflicts"]:
            print("아직 걸리는 곳 (직접 읽고 판단한다):\n" + "\n".join(left + [f"문항끼리: {c}" for c in read["conflicts"]]))
        eng.say("끝")
        return 1 if wrong else 0
    except NeedAnswers as e:
        print("NEEDS_ANSWER (답을 채운 뒤 같은 명령을 다시 실행하면 이어서 진행)\n" + str(e))
        return 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jss-prep" / "scripts"))
        try:
            import updates
            updates.notice()
        except ImportError:
            pass
