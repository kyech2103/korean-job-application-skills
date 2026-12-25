#!/usr/bin/env python3
"""Turn the exported master resume sheet (Markdown) into profile.json for krform.mjs.

The long 원문 blocks are copied byte-for-byte from the sheet, so the agent never retypes them.
Fails loudly when the sheet's layout changed instead of guessing.
Usage: python master_to_profile.py <master_common.md> --out <profile.json>
"""
import argparse
import json
import re
import sys
from pathlib import Path

EMPTY = re.compile(r"^\(?(?:비워둠|해당 없음|입력 안 함)")


def unescape(s: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\(mailto:[^)]*\)", r"\1", s.strip())
    return re.sub(r"\\([\\`*_{}\[\]()#+\-.!~|&<>])", r"\1", s).strip().strip("`").strip()


def parse_sections(md: str) -> dict[str, dict]:
    """heading number ('4-1') -> {title, rows{필드: (값, 비고)}, code}"""
    out: dict[str, dict] = {}
    cur = None
    fence = False
    buf: list[str] = []
    for line in md.replace("\r\n", "\n").split("\n"):
        if line.strip().startswith("```"):
            if fence and cur is not None and cur["code"] is None:
                cur["code"] = "\n".join(buf)
            fence, buf = not fence, []
            continue
        if fence:
            buf.append(line)
            continue
        m = re.match(r"^#{2,3}\s+(\d+(?:-\d+)?)\\?\.?\s*(.*)$", line)
        if m:
            cur = out.setdefault(m.group(1), {"title": unescape(m.group(2)), "rows": {}, "code": None})
            continue
        if cur is not None and line.startswith("|") and not re.match(r"^\|\s*:?-", line):
            cells = [unescape(c) for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            if len(cells) >= 2 and cells[0] not in ("필드", "구분", "상황 / 양식 제약"):
                cur["rows"][re.sub(r"\s+", "", cells[0])] = (cells[1], cells[2] if len(cells) > 2 else "")
    return out


class Sheet:
    def __init__(self, md: str):
        self.sec = parse_sections(md)
        self.problems: list[str] = []
        self.absent: set[str] = set()  # whole sections the applicant left out (병역, 면허 …)

    def val(self, sec: str, *keys: str, optional: bool = False) -> str:
        if sec not in self.sec:
            self.absent.add(sec)
            return ""
        rows = self.sec[sec]["rows"]
        for k in keys:
            for name, (v, _) in rows.items():
                if name.startswith(k.replace(" ", "")):
                    return "" if EMPTY.match(v) else v
        if not optional:
            self.problems.append(f"§{sec} '{keys[0]}' 행 없음")
        return ""

    def date(self, sec: str, *keys: str) -> dict | None:
        v = self.val(sec, *keys)
        m = re.search(r"\d{4}\.\d{2}(?:\.\d{2})?", v)
        if not m:
            return None
        d = m.group(0)
        return {"ymd": d if d.count(".") == 2 else None, "ym": d[:7]}

    def span(self, sec: str, *keys: str) -> tuple[dict | None, dict | None]:
        ds = re.findall(r"\d{4}\.\d{2}(?:\.\d{2})?", self.val(sec, *keys))
        if sec not in self.sec:
            return None, None
        if len(ds) != 2:
            self.problems.append(f"§{sec} '{keys[0]}' 기간을 읽지 못함")
            return None, None
        a, b = ({"ymd": d if d.count(".") == 2 else None, "ym": d[:7]} for d in ds)
        return a, b

    def code(self, sec: str) -> str:
        if sec not in self.sec:
            return ""
        c = self.sec[sec]["code"]
        if not c:
            self.problems.append(f"§{sec} 원문 코드블록 없음")
        return c or ""

    def subs(self, major: str, title_re: str) -> list[str]:
        return [k for k, s in self.sec.items() if k.startswith(major + "-") and re.search(title_re, s["title"])]


def num(s: str) -> str:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s)
    return m.group(0).replace(",", "") if m else ""


def build(md: str) -> tuple[dict, list[str], list[str]]:
    s = Sheet(md)
    region, _, campus = s.val("3-2", "학교지역").partition("/")
    gpa, _, gpa_max = s.val("3-2", "학점").partition("/")
    careers = []
    for k in s.subs("4", "직장경력"):
        state = s.val(k, "근무기간구분")
        careers.append({
            "company": s.val(k, "회사명"), "type": s.val(k, "고용형태"), "working": "재직" in state,
            "start": s.date(k, "입사일"), "end": None if "재직" in state else s.date(k, "퇴사일"),
            "dept": s.val(k, "부서"), "position": s.val(k, "직급"), "task": s.val(k, "담당업무"),
            "salary": num(s.val(k, "연봉")), "reason": s.val(k, "퇴직(이직)사유"), "summary": s.code(k),
        })
    awards = [{"name": s.val(k, "상훈명"), "org": s.val(k, "수여기관"), "date": s.date(k, "발급일"), "detail": s.code(k)}
              for k in s.subs("6", "수상경력")]
    educations = []
    for k in s.subs("6", "교육이수사항"):
        a, b = s.span(k, "이수기간(YMD)")
        h = s.val(k, "교육시간")
        educations.append({"name": s.val(k, "교육명"), "org": s.val(k, "교육기관명"), "start": a, "end": b,
                           "hours": num(h) if re.match(r"\d", h) else "", "detail": s.code(k)})
    act = (s.subs("6", "학내외활동") or ["6-6"])[0]
    a0, a1 = s.span(act, "활동기간")
    lang_score, _, lang_max = s.val("5-1", "취득점수").partition("/")
    p = {
        "basic": {"name": s.val("1", "이름"), "eng": s.val("1", "영문이름"), "birth": s.date("1", "생년월일"),
                  "gender": s.val("1", "성별"), "email": s.val("1", "이메일"), "nation": s.val("1", "국적")},
        "military": {"type": s.val("2", "병역구분"), "start": s.date("2", "입대일"), "end": s.date("2", "제대일"),
                     "branch": s.val("2", "군별"), "rank": s.val("2", "계급"), "discharge": s.val("2", "전역"),
                     "role": s.val("2", "병과"), "handicap": s.val("2", "장애여부"), "patriot": s.val("2", "보훈여부")},
        "highschool": {"status": s.val("3-1", "졸업구분"), "name": s.val("3-1", "학교명"), "region": s.val("3-1", "학교지역"),
                       "track": s.val("3-1", "계열"), "day": s.val("3-1", "주간/야간"),
                       "start": s.date("3-1", "입학일"), "end": s.date("3-1", "졸업일")},
        "university": {"degree": s.val("3-2", "학위구분"), "name": s.val("3-2", "학교명"), "region": region.strip(),
                       "campus": campus.strip(), "start": s.date("3-2", "입학일"), "end": s.date("3-2", "졸업일"),
                       "entrance": s.val("3-2", "입학구분"), "status": s.val("3-2", "졸업구분"),
                       "category": s.val("3-2", "학과계열"), "major": s.val("3-2", "전공"),
                       "majorType": s.val("3-2", "전공구분"), "majorCategory": s.val("3-2", "전공세부계열"),
                       "day": s.val("3-2", "주간/야간"), "gpa": gpa.strip(), "gpaMax": gpa_max.strip()},
        "careers": careers,
        "careerMerged": "\n\n".join(f"[{i}. {c['company']}]\n{c['summary']}" for i, c in enumerate(careers, 1)),
        "language": {"name": s.val("5-1", "시험명"), "regNo": s.val("5-1", "등록번호"), "date": s.date("5-1", "응시일"),
                     "grade": s.val("5-1", "등급"), "score": lang_score.strip(), "max": lang_max.strip()},
        "license": {"name": s.val("5-2", "자격증명"), "org": s.val("5-2", "발급기관"), "date": s.date("5-2", "취득일")},
        "awards": awards, "educations": educations,
        "activity": {"type": s.val(act, "활동구분"), "org": s.val(act, "기관"), "start": a0, "end": a1,
                     "role": s.val(act, "역할"), "detail": s.code(act)},
    }
    for name, lst in (("경력", careers), ("수상", awards), ("교육", educations)):
        if not lst:
            s.absent.add(name)
    return p, s.problems, sorted(s.absent)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("master", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    p, problems, absent = build(a.master.read_text(encoding="utf-8-sig"))
    if problems:
        print("[FAIL] 마스터 시트 구조가 바뀜 — 아래 항목은 시트를 직접 읽어 확인:")
        for x in problems:
            print("  -", x)
        return 1
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[PASS] {a.out} | 경력 {len(p['careers'])} · 수상 {len(p['awards'])} · 교육 {len(p['educations'])} · 통합 경력기술 {len(p['careerMerged'])}자")
    if absent:
        print(f"[INFO] 시트에 없어서 비워 둔 항목: {', '.join(absent)}")
    print("$경로: basic military highschool university careers[i] careerMerged language license awards[i] educations[i] activity")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jss-prep" / "scripts"))
        try:
            import updates
            updates.notice()
        except ImportError:  # 이 스킬만 따로 설치한 경우
            pass
