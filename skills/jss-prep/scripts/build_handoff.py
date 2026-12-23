#!/usr/bin/env python3
"""plan.json (decisions) + collect.json (prompts, the applicant's stored words) + evidence bank -> prep_handoff.json and a review brief.

    python build_handoff.py <plan.json> --collect <collect.json> [--out <company>_prep_handoff.json]

What the plan decides is what the writer gets: see references/plan_format.md.
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import jss_config  # noqa: E402
from validate_handoff import STORY, faults  # noqa: E402


def as_list(x):
    return [] if x is None else x if isinstance(x, list) else [x]


def expand(plan: dict, collect: dict) -> dict:
    bank = {e["ev_id"]: e for e in json.loads(jss_config.require_bank().read_text(encoding="utf-8"))["evidence"]}
    asked = {q["n"]: q for q in collect.get("questions", [])}
    users = [{"q_num": 0, "fact": f"{s['about']}, {s['item']}", "user_words": s["words"]} for s in collect.get("said", [])]
    person, used, blueprints = plan["person"], [], []
    for q in plan["q"]:
        src = asked.get(q["n"], {})
        story = [{"about": s["about"], "main": not s.get("support", False), **{k: s.get(k) for k in STORY}, "refs": as_list(s["refs"])} for s in q["story"]]
        demand = [{"demand": k, "basis": as_list(v)} for k, v in q["asks"].items()]
        refs = [r for d in demand for r in d["basis"]] + [r for s in story for r in s["refs"]]
        cos = list(dict.fromkeys(as_list(q.get("co")) + [r for r in refs if r.startswith("CO-")]))
        evs = list(dict.fromkeys(r.split("#")[0] for r in refs if r.startswith("EV-")))
        used += evs
        blueprints.append({
            "q_num": q["n"], "prompt_verbatim": q.get("prompt") or src.get("prompt", ""),
            "char_limit": {"min": src.get("min", 0), "max": q.get("max") or src.get("max", 0), "count_mode": q.get("mode") or src.get("mode", "chars_with_spaces")},
            "answer": q["answer"], "demand_map": demand, "story": story, "assigned_ev_ids": evs, "assigned_co_ids": cos,
        })
    used += [r.split("#")[0] for r in person["from"]]
    missing = any("MISSING" in d["basis"] for b in blueprints for d in b["demand_map"])
    return {
        "schema_version": "3.0.0",
        "handoff_status": "NEEDS_CLARIFICATION" if missing else "READY_FOR_WRITER",
        "persona_core": {"core_identity": person["line"], "evidence_anchors": [r.split("#")[0] for r in person["from"]], "career_transition_logic": person.get("switch") or ""},
        "target_profile": {"company": plan.get("company") or collect.get("company", ""), "site": plan.get("site", ""), "team_unit": plan.get("team", ""),
                           "role": plan.get("role") or collect.get("head", {}).get("지원직무", ""), "track_enum": plan["track"], "duties": plan.get("duties", [])},
        "company_fact_registry": [{"co_id": c[0], "claim": c[1], "source_tier": c[2], "source_date": c[3]} for c in plan.get("co", [])],
        "evidence_registry": [{**{k: v for k, v in bank[e].items() if k != "facts"}, "allowed_facts": [f["fact"] for f in bank[e]["facts"]]}
                              for e in dict.fromkeys(used) if e in bank],
        "question_blueprints": blueprints,
        "global_guardrails": {"site_mismatch_blocklist": plan.get("block", [])},
        "unresolved_checks": {"blocking_asks_completed": not missing, "user_confirmed_facts": users},
    }


def brief(h: dict, plan: dict) -> str:
    """What the applicant approves: who they come across as and what they will answer, in plain words."""
    t, p = h["target_profile"], h["persona_core"]
    title = {e["ev_id"]: e["title_ko"] for e in h["evidence_registry"]}
    out = [f"# {t['company']} 자소서 기획 검토", "", f"- **지원**: {t['role']} {t['site']} {t['team_unit']} (트랙 {t['track_enum']})",
           f"- **다 읽고 나면 남을 사람**: {p['core_identity']}", f"  - 근거: {', '.join(title.get(e, e) for e in p['evidence_anchors'])}"]
    if p["career_transition_logic"]:
        out.append(f"- **옮기는 이유**: {p['career_transition_logic']}")
    out += [f"- **회사 사실**: {c['claim']} ({c['source_tier']}, {c['source_date']})" for c in h["company_fact_registry"]]
    asks = []
    for q in h["question_blueprints"]:
        out += ["", f"## 문항 {q['q_num']}. {q['prompt_verbatim']}", f"**이렇게 대답합니다**: {q['answer']}", ""]
        for s in q["story"]:
            out.append(f"- {'주로 할 이야기' if s['main'] else '짧게 붙일 이야기'}: **{s['about']}** " + " → ".join(f"({ko}) {s[k]}" for k, ko in STORY.items() if s.get(k)))
        for d in q["demand_map"]:
            if "MISSING" in d["basis"]:
                asks.append(f"문항 {q['q_num']}: {d['demand']}")
    out += ["", "## 답이 필요한 것"] + ([f"{i}. {a}" for i, a in enumerate(plan.get("ask") or asks, 1)] or ["없음"])
    return "\n".join(out) + "\n"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("plan", type=Path)
    ap.add_argument("--collect", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    plan = json.loads(a.plan.read_text(encoding="utf-8-sig"))
    collect = json.loads(a.collect.read_text(encoding="utf-8"))
    try:
        h = expand(plan, collect)
    except (KeyError, IndexError, TypeError) as e:
        print(f"[FAIL] plan.json에 필요한 값이 없음: {e!r} — references/plan_format.md 참고")
        return 1
    bad = faults(h)
    left = [q for q in collect.get("questions", []) if q["n"] not in {x["n"] for x in plan["q"]}]
    bad += [f"plan에 없는 필수 문항 Q{q['n']}" for q in left if q["required"]]
    for q in left:
        if not q["required"]:
            print(f"[WARN] 선택 문항 Q{q['n']}은 plan에 없음")
    if bad:
        print("\n".join(f"[FAIL] {b}" for b in bad))
        return 1
    company = re.sub(r'[\\/:*?"<>|\s]', "", h["target_profile"]["company"]) or "company"
    out = a.out or a.plan.parent / f"{company}_prep_handoff.json"
    out.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")
    b = out.with_name(out.name.replace("_prep_handoff.json", "").replace(".json", "") + "_기획검토.md")
    b.write_text(brief(h, plan), encoding="utf-8")
    print(f"[PASS] handoff: {out}  [{h['handoff_status']}]\nbrief:   {b}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
