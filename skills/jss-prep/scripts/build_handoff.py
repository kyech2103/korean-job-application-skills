#!/usr/bin/env python3
"""Expand a compact plan.json into the full prep_handoff.json (v2.2.0), validate it, write the review brief.

    python build_handoff.py <plan.json> --collect <collect.json> [--out <company>_prep_handoff.json]

The planner writes only decisions; prompts, limits, evidence text, forbidden verbs, guardrails and
defaults come from collect.json and JSS_HOME/evidence_bank.json. See references/plan_format.md.
"""
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

import jss_config

HERE = Path(__file__).resolve().parent
BANK = jss_config.BANK
CLICHES = ["글로벌 선도 기업", "어릴 적부터", "최선을 다하겠습니다", "무한한 가능성"]
SHADOW_IT = "개인 제작 도구는 비핵심 지원 도구로만 서술. 사내 검증 시스템(MES·LIMS·QMS) 대체, GMP 원본 기록 자동 수정, 외부 클라우드 기밀 업로드 표현 금지."


def as_list(x):
    return [] if x is None else x if isinstance(x, list) else [x]


def expand(plan: dict, collect: dict) -> dict:
    bank = {e["ev_id"]: e for e in json.loads(BANK.read_text(encoding="utf-8"))["evidence"]}
    asked = {q["n"]: q for q in collect.get("questions", [])}
    users = [{"q_num": u[0], "fact": u[1], "user_words": u[2]} for u in plan.get("user", [])]
    per, used, blueprints = plan["persona"], [], []

    for q in plan["q"]:
        src = asked.get(q["n"], {})
        cmax = q.get("max") or src.get("max", 0)
        paras, evs, cos = [], [], []
        for i, p in enumerate(q["p"], 1):
            ev, co, sup = as_list(p.get("ev")), as_list(p.get("co")), p.get("support")
            evs += ev + ([sup[0]] if sup else [])
            cos += co
            link = p.get("link")
            paras.append({
                "p_num": i, "subheading_hint": p.get("head"), "point": p["point"], "controlling_question": p["ask"],
                "scene": p.get("scene"), "reader_questions": p["rq"], "turn": p.get("turn"),
                "core_ev_ids": ev, "core_co_ids": co, "support_line": {"ev_id": sup[0], "role": sup[1]} if sup else None,
                "ending": p["end"], "bridge_from_prev": {"relation": link[0], "carry": link[1]} if link else None,
                "target_chars": p["chars"],
            })
        demand = [{"demand": k, "basis": v} for k, v in q["demand"].items()]
        # evidence cited only by the demand map still belongs to this question
        for d in demand:
            for ref in as_list(d["basis"]):
                (evs if str(ref).startswith("EV-") else cos if str(ref).startswith("CO-") else []).append(str(ref).split("#")[0])
        evs, cos = list(dict.fromkeys(evs)), list(dict.fromkeys(cos))
        used += evs
        prompt = q.get("prompt") or src.get("prompt", "")
        blueprints.append({
            "q_num": q["n"], "prompt_verbatim": prompt, "prompt_summary": prompt[:60], "persona_facet": q["facet"],
            "char_limit": {"min": src.get("min", 0), "max": cmax, "count_mode": q.get("mode") or src.get("mode", "chars_with_spaces")},
            "sub_allocations": [], "paragraph_plan": paras, "demand_map": demand, "assigned_ev_ids": evs, "assigned_co_ids": cos,
            "required_gmp_keywords": q.get("kw", []), "tbd_placeholders": [], "conditional_fallbacks": [],
        })

    for a in per["anchors"]:
        used.append(a)
    registry = []
    for eid in dict.fromkeys(used):
        e = bank.get(eid)
        if not e:
            continue  # the validator reports the dangling id
        registry.append({**{k: v for k, v in e.items() if k != "facts"}, "source_modified_time": "",
                         "allowed_facts": [f["fact"] for f in e["facts"]], "grounding_status": "ATTESTED"})
    missing = any("MISSING" in as_list(d["basis"]) for b in blueprints for d in b["demand_map"])
    return {
        "schema_version": "2.2.0",
        "handoff_status": "NEEDS_CLARIFICATION" if missing else "READY_FOR_WRITER",
        "strategic_reasoning": {"track_selection_rationale": plan["why"][0], "allocation_rationale": plan["why"][1], "career_bridge_arc": plan["why"][2]},
        "persona_core": {
            "core_identity": per["core"], "evidence_anchors": per["anchors"], "role_lens_alignment": per["lens"],
            "weakness_to_strength_bridge": per["weak"], "career_transition_logic": per["switch"],
            "contradiction_watch": per["watch"], "contradiction_banned_phrases": per.get("ban", []),
        },
        "target_profile": {
            "company": plan.get("company") or collect.get("company", ""), "site": plan.get("site", ""), "team_unit": plan.get("team", ""),
            "role": plan.get("role") or collect.get("head", {}).get("지원직무", ""),
            "modality_dosage_form": plan.get("modality", ""), "track_enum": plan["track"], "verified_systems": plan.get("systems", []),
            "talent_keywords": plan.get("talent", []), "swap_test_anchors": plan.get("anchors", [c[0] for c in plan.get("co", [])[:2]]),
        },
        "company_fact_registry": [
            {"co_id": c[0], "claim": c[1], "source_tier": c[2], "source_date": c[3], "grounding_status": "ATTESTED"} for c in plan.get("co", [])],
        "evidence_registry": registry,
        "question_blueprints": blueprints,
        "global_guardrails": {
            "whitelist_only_enforcement": True, "rank0_redlines_enforced": True, "max_dx_tools_total": 4 if plan["track"] == "MFG_AX" else 2,
            "max_emotional_words": 3, "banned_cliches": CLICHES + plan.get("cliches", []), "site_mismatch_blocklist": plan.get("block", []),
            "shadow_it_block_rule": SHADOW_IT},
        "unresolved_checks": {"blocking_asks_completed": not missing, "resolved_qa_log": [], "open_tbd_count": 0, "user_confirmed_facts": users},
    }


def brief(h: dict, plan: dict) -> str:
    t, p = h["target_profile"], h["persona_core"]
    title = {e["ev_id"]: e["title_ko"] for e in h["evidence_registry"]}
    facts = {f"{e['ev_id']}#{i}": f for e in h["evidence_registry"] for i, f in enumerate(e["allowed_facts"], 1)}
    facts |= {c["co_id"]: c["claim"] for c in h["company_fact_registry"]}
    facts |= {f"USER#{i}": f"사용자 답변: {u['user_words']}" for i, u in enumerate(h["unresolved_checks"]["user_confirmed_facts"], 1)}
    name = lambda e: f"{title.get(e, e)} ({e})"
    out = [f"# {t['company']} 자소서 기획 검토", "", f"- **타깃**: {t['role']} · {t['site']} {t['team_unit']} · 트랙 {t['track_enum']}",
           f"- **인물상**: {p['core_identity']}", f"- **약점→강점**: {p['weakness_to_strength_bridge']}", f"- **경력 전환 이유**: {p['career_transition_logic']}",
           f"- **회사 사실**: " + " / ".join(f"{c['claim']} ({c['co_id']}, {c['source_tier']} {c['source_date']})" for c in h["company_fact_registry"]), "",
           "## 문항별 소재 배분", "", "| 문항 | 분량 | 문단별 요점 · 장면 | 연결 | 끝 |", "|---|---|---|---|---|"]
    for q in h["question_blueprints"]:
        for i, x in enumerate(q["paragraph_plan"]):
            b = x["bridge_from_prev"]
            sup = f" + 보조 {name(x['support_line']['ev_id'])}" if x["support_line"] else ""
            out.append(f"| {'Q%s' % q['q_num'] if not i else ''} | {q['char_limit']['max'] if not i else ''} | {x['point']} — {x['scene'] or '회사 연결'} · "
                       f"{', '.join(map(name, x['core_ev_ids'])) or '-'}{sup} | {b['relation'] + ': ' + b['carry'] if b else '-'} | {x['ending']} |")
    out += ["", "## 생각의 경로와 근거"]
    asks = []
    for q in h["question_blueprints"]:
        out.append(f"\n### Q{q['q_num']}. {q['prompt_verbatim']}")
        for x in q["paragraph_plan"]:
            out.append(f"- **{x['controlling_question']}** {' → '.join(x['reader_questions'])}" + (f" · 전환점: {x['turn']}" if x["turn"] else ""))
        for d in q["demand_map"]:
            for ref in as_list(d["basis"]):
                if ref == "MISSING":
                    asks.append(f"Q{q['q_num']} — {d['demand']}")
                out.append(f"  - 요구 「{d['demand']}」 ← {facts.get(ref, '근거 없음')} ({ref})")
    out += ["", "## 금지선", "- 레드라인(config.json) 자동 검사 통과분만 저장됨", f"- 타 사업장 용어 차단: {', '.join(h['global_guardrails']['site_mismatch_blocklist']) or '없음'}",
            f"- 모순 감시: {', '.join(p['contradiction_watch'])}", "", "## 확인 필요"]
    custom = plan.get("ask", [])
    out += [f"{i}. {a}" for i, a in enumerate(custom or asks, 1)] or ["없음"]
    if custom and len(custom) < len(asks):
        out.append("\n(근거 없음으로 표시된 요구: " + "; ".join(asks) + ")")
    return "\n".join(out) + "\n"


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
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
    skipped = sorted({q["n"] for q in collect.get("questions", [])} - {q["n"] for q in plan["q"]})
    if skipped:
        need = [q["n"] for q in collect["questions"] if q["n"] in skipped and q["required"]]
        print(f"[{'FAIL' if need else 'WARN'}] plan에 없는 문항 Q{skipped}" + (f" — 필수 Q{need}" if need else " (선택 문항)"))
        if need:
            return 1
    holes = [b["q_num"] for b in h["question_blueprints"] if not b["prompt_verbatim"] or not b["char_limit"]["max"]]
    if holes:
        print(f"[FAIL] Q{holes}: 문항 원문이나 분량이 collect.json에 없음 — jss_collect.py를 다시 실행하거나 plan의 해당 문항에 prompt/max를 적기")
        return 1
    company = re.sub(r'[\\/:*?"<>|\s]', "", h["target_profile"]["company"]) or "company"
    out = a.out or a.plan.parent / f"{company}_prep_handoff.json"
    out.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")
    r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "validate_handoff.py"), str(out)], capture_output=True, text=True, encoding="utf-8")
    print((r.stdout + r.stderr).strip())
    print(f"handoff: {out}  [{h['handoff_status']}]")
    if r.returncode == 0:
        b = out.with_name(out.name.replace("_prep_handoff.json", "") + "_기획검토.md")
        b.write_text(brief(h, plan), encoding="utf-8")
        print(f"brief:   {b}  (사용자에게 링크 + 요약 표만 제시)")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
