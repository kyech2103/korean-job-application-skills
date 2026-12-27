#!/usr/bin/env python3
"""Check a prep_handoff.json: every demand has a source, every source exists, nothing forbidden or invented is in the plan.

    python validate_handoff.py <prep_handoff.json>
"""
import json
import re
import sys
from pathlib import Path

import jss_config

COUNT_MODES = {"chars_with_spaces", "chars_no_spaces", "bytes_euckr", "bytes_utf8"}
TRACKS = {"DS_ENG", "DS_OP", "MFG_AX", "MICRO_QC_STERILE", "MICRO_QC_SOLID", "CHEM_QC", "QA", "GENERAL"}
STORY = {"situation": "상황", "judgment": "판단", "action": "행동", "result": "결과"}
# A record of work says what was done, never why or what the applicant wants: only their own words answer these.
OWN_WORDS = re.compile(r"(?:입사|지원|선택|옮긴|이직).{0,12}이유|동기|계기|포부|하고\s*싶|목표|신조|가치관|느낀|배운\s*점")
REDLINES = jss_config.redlines(jss_config.load())


def numbers(t: str) -> set[str]:
    t = re.sub(r"(20\d\d)\.(\d{1,2})\.(\d{1,2})", lambda m: f"{m[1]} {int(m[2])} {int(m[3])}", t)
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", t)}


def faults(h: dict) -> list[str]:
    out = []
    try:
        bank = {e["ev_id"]: {f["fact"] for f in e["facts"]} for e in json.loads(jss_config.require_bank().read_text(encoding="utf-8"))["evidence"]}
        t, users = h["target_profile"], h["unresolved_checks"]["user_confirmed_facts"]
        text, verbs, names = {}, {}, set()
        for e in h["evidence_registry"]:
            names |= {x for x in (e.get("source_org", ""), *e.get("source_aliases", [])) if x}
            verbs[e["ev_id"]] = e["forbidden_verbs"]
            for i, f in enumerate(e["allowed_facts"], 1):
                text[f"{e['ev_id']}#{i}"] = f
                if f not in bank.get(e["ev_id"], ()):
                    out.append(f"{e['ev_id']}#{i}: 근거 은행에 없는 문장 — '{f[:40]}'")
        text |= {f"USER#{i}": f"{u['fact']} {u['user_words']}" for i, u in enumerate(users, 1)}
        for c in h["company_fact_registry"]:
            text[c["co_id"]] = c["claim"]
            if not c.get("source_tier"):
                out.append(f"{c['co_id']}: 출처가 없음")
        if t["track_enum"] not in TRACKS:
            out.append(f"track '{t['track_enum']}' 없음 (가능: {sorted(TRACKS)})")
        if not t["company"] or not t["role"]:
            out.append("회사나 직무가 비어 있음")
        if len(set(h["persona_core"]["evidence_anchors"])) < 2:
            out.append("person.from: 인물상은 실제 경험 두 개 이상에서 나와야 함")
        missing, home = False, {}
        for q in h["question_blueprints"]:
            n = f"Q{q['q_num']}"
            if not q["prompt_verbatim"] or q["char_limit"]["max"] <= 0:
                out.append(f"{n}: 문항 원문이나 분량이 없음")
            if q["char_limit"]["count_mode"] not in COUNT_MODES:
                out.append(f"{n}: count_mode '{q['char_limit']['count_mode']}' 없음")
            refs = [(d["demand"], r) for d in q["demand_map"] for r in d["basis"]]
            refs += [(s["about"], r) for s in q["story"] for r in s["refs"]]
            if not q["demand_map"] or any(not d["basis"] for d in q["demand_map"]):
                out.append(f"{n}: 문항의 요구마다 근거가 하나는 있어야 함 (없으면 MISSING)")
            for d in q["demand_map"]:
                if OWN_WORDS.search(d["demand"]) and not any(r == "MISSING" or r.startswith("USER#") or "이직 사유" in text.get(r, "") for r in d["basis"]):
                    out.append(f"{n} 「{d['demand']}」: 본인이 한 말(USER#n)이 있어야 답이 됨 — 저장된 말에 없으면 MISSING")
            for where, r in refs:
                if r == "MISSING":
                    missing = True
                elif r not in text:
                    out.append(f"{n} 「{where}」: {r}가 없음")
            for s in q["story"]:
                memo = " ".join(s.get(k) or "" for k in STORY)
                if not s["refs"]:
                    out.append(f"{n} 「{s['about']}」: refs가 비어 있음")
                for nm in sorted(names, key=len, reverse=True):  # '제조1팀' is a name, not a figure
                    memo = memo.replace(nm, "")
                if stray := numbers(memo) - numbers(" ".join(text.get(r, "") for r in s["refs"])):
                    out.append(f"{n} 「{s['about']}」: 숫자 {sorted(stray)}가 근거에 없음")
                for v in {v for r in s["refs"] for v in verbs.get(r.split("#")[0], []) if v in memo}:
                    out.append(f"{n} 「{s['about']}」: 하지 않은 일 '{v}'")
                if s["main"]:
                    key = s["refs"][0].split("#")[0] if s["refs"] else ""
                    if key.startswith("EV-") and home.setdefault(key, n) != n:
                        out.append(f"{n} 「{s['about']}」: {home[key]}와 같은 이야기를 주로 씀 — 한쪽을 다른 경험으로")
        said = " ".join([h["persona_core"]["core_identity"], h["persona_core"]["career_transition_logic"]]
                        + [q["answer"] + " " + " ".join(str(s.get(k) or "") for s in q["story"] for k in STORY) for q in h["question_blueprints"]]
                        + [c["claim"] for c in h["company_fact_registry"]])
        out += [msg for pat, msg in REDLINES if re.search(pat, said)]
        done, status = h["unresolved_checks"]["blocking_asks_completed"], h["handoff_status"]
        if status not in ("READY_FOR_WRITER", "NEEDS_CLARIFICATION") or (status == "READY_FOR_WRITER") != (not missing) or done != (not missing):
            out.append(f"handoff_status '{status}'가 MISSING 유무({missing})와 맞지 않음")
    except (KeyError, TypeError, AttributeError) as e:
        out.append(f"필요한 칸이 없음: {e!r}")
    return out


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) != 2:
        print("Usage: python validate_handoff.py <prep_handoff.json>", file=sys.stderr)
        return 2
    bad = faults(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")))
    print("\n".join(f"[FAIL] {b}" for b in bad) or "[PASS] 근거와 금지선 검사 통과")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
