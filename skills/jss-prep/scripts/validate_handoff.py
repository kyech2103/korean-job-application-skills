#!/usr/bin/env python3
"""Deterministic validator for jss-prep Layer 2 prep_handoff.json."""

import json
import re
import sys
from pathlib import Path

import jss_config

REQUIRED_TOP_KEYS = [
    "schema_version",
    "handoff_status",
    "strategic_reasoning",
    "persona_core",
    "target_profile",
    "company_fact_registry",
    "evidence_registry",
    "question_blueprints",
    "global_guardrails",
    "unresolved_checks",
]

SCHEMA_VERSION = "2.2.0"
VALID_HANDOFF_STATUS = {"READY_FOR_WRITER", "NEEDS_CLARIFICATION"}

# v2.2.0 paragraph flow blueprint: hand over the line of thought, never pre-written prose
VALID_BRIDGE_RELATIONS = {"인과", "대조", "심화", "시간", "구체화", "전환"}
VALID_ENDINGS = {"lesson", "handoff", "company_link"}
# A plan field that ends like a finished 합니다체/해라체 sentence is pre-written prose -> jss pastes it verbatim
FINISHED_SENTENCE_RE = re.compile(r"(?:습니다|니다|었다|았다|했다|이다|한다|된다|있다|없다|다)\s*[.!]?\s*$")
ORG_SEPARATOR_RE = re.compile(r"[·/,+&]|\s및\s|\s그리고\s")
MOTIVE_OR_PLAN_RE = re.compile(r"포부|지원\s*동기|입사\s*후|지원한\s*이유|지원\s*이유")
# Fact discipline: every element a prompt explicitly demands must map to a source fact or a user-confirmed fact
BASIS_EV_RE = re.compile(r"^(EV-[\w-]+)#(\d+)$")
BASIS_USER_RE = re.compile(r"^USER#(\d+)$")
VALID_TRACKS = {
    "DS_ENG",
    "DS_OP",
    "MFG_AX",
    "MICRO_QC_STERILE",
    "MICRO_QC_SOLID",
    "CHEM_QC",
    "QA",
    "GENERAL",
}
VALID_ROLE_SCOPES = {
    "observed",
    "assisted",
    "coursework",
    "coursework_team",
    "owned_partial",
    "owned_full",
}
VALID_GROUNDING = {
    "ATTESTED",
    "ATTESTED_MERGED",
    "REFRAMED_SAFE",
    "UNVERIFIED_GAP",
    "BLOCKED_EXAGGERATION",
}
VALID_EXP_CATEGORIES = {
    "WORK_ASEPTIC_DP",
    "WORK_CHEM_QA",
    "WORK_DX_TOOL",
    "UNDERGRAD_RESEARCH",
    "BOOTCAMP_PRACTICUM",
    "OTHER",
}

# Only these are understood downstream; anything else was silently counted as "characters with spaces"
COUNT_MODE_ALIASES = {
    "char_with_spaces": "chars_with_spaces", "char_no_spaces": "chars_no_spaces", "chars_without_spaces": "chars_no_spaces",
}
VALID_COUNT_MODES = {"chars_with_spaces", "chars_no_spaces", "bytes_euckr", "bytes_utf8"}

BANK_PATH, CACHE_DIR = jss_config.BANK, jss_config.CACHE
REDLINE_PATTERNS = jss_config.redlines(jss_config.load())
# allowed_facts not taken from the bank must be restated from ONE place in a source file.
# Calibrated on real packets: lines with invented content scored 16–42%,
# honest paraphrases 47% and up.
SOURCE_FAIL = 0.45
SOURCE_WARN = 0.60


def _grams(text: str) -> set[str]:
    out: set[str] = set()
    for tok in re.findall(r"[가-힣A-Za-z0-9]+", text.lower()):
        out.update(tok[i:i + 2] for i in range(len(tok) - 1))
    return out


def load_source_windows() -> list[set[str]]:
    """Bigram sets of every two-line window in the cached source files (empty when no cache)."""
    wins: list[set[str]] = []
    if not CACHE_DIR.is_dir():
        return wins
    for p in CACHE_DIR.iterdir():
        if p.suffix not in (".md", ".txt"):
            continue
        # lines that only say what NOT to write are not evidence
        lines = [ln for ln in p.read_text(encoding="utf-8-sig").splitlines() if ln.strip() and "❌" not in ln]
        wins.extend(_grams(" ".join(lines[i:i + 2])) for i in range(len(lines)))
    return wins


def load_bank_facts() -> set[str]:
    if not BANK_PATH.exists():
        return set()
    bank = json.loads(BANK_PATH.read_text(encoding="utf-8"))
    return {f["fact"] for ev in bank["evidence"] for f in ev["facts"]}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) < 2:
        print("Usage: python validate_handoff.py <prep_handoff.json>", file=sys.stderr)
        return 2

    path = Path(sys.argv[1])
    if not path.exists():
        print(f"[FAIL] File not found: {path}", file=sys.stderr)
        return 1

    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as exc:
        print(f"[FAIL] Invalid JSON: {exc}", file=sys.stderr)
        return 1

    errors: list[str] = []
    warnings: list[str] = []

    keys = list(data.keys())
    missing = [k for k in REQUIRED_TOP_KEYS if k not in data]
    if missing:
        errors.append(f"Missing required top-level keys: {missing}")
    else:
        if keys.index("strategic_reasoning") > keys.index("question_blueprints"):
            errors.append("'strategic_reasoning' must appear BEFORE 'question_blueprints'.")
        if keys.index("persona_core") > keys.index("question_blueprints"):
            errors.append("'persona_core' must appear BEFORE 'question_blueprints'.")

    status = data.get("handoff_status")
    if status not in VALID_HANDOFF_STATUS:
        errors.append(f"Invalid handoff_status: {status}")

    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"schema_version must be '{SCHEMA_VERSION}' (got {data.get('schema_version')!r}) — "
            f"v2.2.0 replaces pre-written topic_claim/bridge sentences with point/reader_questions/turn/ending."
        )

    tp = data.get("target_profile", {})
    track = tp.get("track_enum")
    if track not in VALID_TRACKS:
        errors.append(f"Invalid target_profile.track_enum: {track}")

    co_reg = data.get("company_fact_registry", [])
    co_ids: set[str] = set()
    for item in co_reg:
        cid = item.get("co_id")
        if not cid or cid in co_ids:
            errors.append(f"Duplicate or missing co_id: {cid}")
        co_ids.add(cid)
        if item.get("grounding_status") not in VALID_GROUNDING:
            errors.append(f"Invalid grounding_status on {cid}: {item.get('grounding_status')}")

    bank_facts, windows = load_bank_facts(), load_source_windows()
    if not windows:
        warnings.append("source cache empty — run jss_collect.py; allowed_facts were NOT checked against the sources.")
    ev_reg = data.get("evidence_registry", [])
    ev_map: dict[str, dict] = {}
    for item in ev_reg:
        eid = item.get("ev_id")
        if not eid or eid in ev_map:
            errors.append(f"Duplicate or missing ev_id: {eid}")
        ev_map[eid] = item
        if item.get("role_scope") not in VALID_ROLE_SCOPES:
            errors.append(f"Invalid role_scope on {eid}: {item.get('role_scope')}")
        if item.get("grounding_status") not in VALID_GROUNDING:
            errors.append(f"Invalid grounding_status on {eid}: {item.get('grounding_status')}")
        cat = item.get("exp_category")
        if cat and cat not in VALID_EXP_CATEGORIES:
            errors.append(f"Invalid exp_category on {eid}: {cat}")

        # Evidence atomicity: one EV = one experience from one organization/program/period
        sorg = item.get("source_org")
        if not isinstance(sorg, str) or not sorg.strip():
            errors.append(
                f"{eid}: missing source_org (single organization/program name, e.g. '예시제약', '예시교육원')."
            )
        elif ORG_SEPARATOR_RE.search(sorg):
            errors.append(
                f"{eid}: source_org '{sorg}' merges several experiences — split into one EV per "
                f"organization/program (merged EVs let 3+ experiences slip into one paragraph)."
            )
        aliases = item.get("source_aliases", [])
        if aliases and not isinstance(aliases, list):
            errors.append(f"{eid}: source_aliases must be a list of strings.")

        allowed_blob = json.dumps(item.get("allowed_facts", []), ensure_ascii=False)
        for verb in item.get("forbidden_verbs", []):
            if verb and verb in allowed_blob:
                errors.append(f"{eid}: forbidden_verb '{verb}' appears inside allowed_facts.")
        for n, fact in enumerate(item.get("allowed_facts", []), start=1):
            if fact in bank_facts or not windows:
                continue
            g = _grams(str(fact))
            cover = max((len(g & w) for w in windows), default=0) / max(1, len(g))
            if cover < SOURCE_FAIL:
                errors.append(
                    f"{eid}#{n}: no source file says this (best match {cover:.0%}): '{str(fact)[:60]}' — "
                    f"use the evidence bank line, or ask the user and register it as user_confirmed_facts."
                )
            elif cover < SOURCE_WARN:
                warnings.append(f"{eid}#{n}: loose paraphrase of the source ({cover:.0%}) — check nothing was added: '{str(fact)[:60]}'")
        for pat, msg in REDLINE_PATTERNS:
            if re.search(pat, allowed_blob):
                errors.append(f"{eid} allowed_facts violation -> {msg}")

    for anchor in tp.get("swap_test_anchors", []):
        if anchor not in co_ids:
            errors.append(f"swap_test_anchor '{anchor}' not found in company_fact_registry.")

    # Validate bottom-up evidence-extracted persona_core
    pcore = data.get("persona_core", {})
    if not isinstance(pcore, dict):
        errors.append("persona_core must be an object.")
    else:
        for req_str in (
            "core_identity",
            "role_lens_alignment",
            "weakness_to_strength_bridge",
            "career_transition_logic",
        ):
            val = pcore.get(req_str, "")
            if not isinstance(val, str) or len(val.strip()) < 15:
                errors.append(f"persona_core.{req_str} must be a non-empty string (>=15 chars).")

        p_anchors = pcore.get("evidence_anchors", [])
        if not isinstance(p_anchors, list) or len(set(p_anchors)) < 2:
            errors.append(
                "persona_core.evidence_anchors must bind >=2 distinct ev_ids from evidence_registry "
                "(bottom-up persona extraction required)."
            )
        else:
            for pa in p_anchors:
                if pa not in ev_map:
                    errors.append(f"persona_core.evidence_anchors '{pa}' missing from evidence_registry.")
                elif ev_map[pa].get("grounding_status") == "BLOCKED_EXAGGERATION":
                    errors.append(f"persona_core.evidence_anchors '{pa}' cannot use BLOCKED_EXAGGERATION.")

        core_id_text = str(pcore.get("core_identity", ""))
        slogan_tokens = [
            kw.split("(")[0].strip()
            for kw in tp.get("talent_keywords", [])
            if isinstance(kw, str) and len(kw.split("(")[0].strip()) >= 3 and ":" not in kw
        ]
        slogan_hits = [tok for tok in slogan_tokens if tok and tok in core_id_text]
        if len(slogan_hits) >= 2:
            errors.append(
                f"persona_core.core_identity copies corporate talent slogans {slogan_hits} — "
                f"extract bottom-up from applicant's real behavioral patterns instead."
            )

        cwatch = pcore.get("contradiction_watch", [])
        if not isinstance(cwatch, list) or not cwatch:
            errors.append("persona_core.contradiction_watch must be a non-empty list of contradiction guards.")

    guardrails = data.get("global_guardrails", {})
    blocklist = guardrails.get("site_mismatch_blocklist", [])
    default_dx_total = 4 if track == "MFG_AX" else 2
    max_dx_total = int(guardrails.get("max_dx_tools_total", default_dx_total))

    check_blob = json.dumps(
        {
            "target_profile": tp,
            "company_fact_registry": co_reg,
            "question_blueprints": data.get("question_blueprints", []),
        },
        ensure_ascii=False,
    )
    for term in blocklist:
        if term and term in check_blob:
            errors.append(f"site_mismatch_blocklist term '{term}' leaked into active plan.")

    exp_prompt_usage: dict[str, set[int]] = {}
    scene_prompt_usage: dict[str, set[int]] = {}
    dx_scenes_used: set[str] = set()

    # User-confirmed facts (answers to BLOCKING_ASK), kept verbatim so later runs never re-infer them
    ucf = data.get("unresolved_checks", {}).get("user_confirmed_facts", [])
    if not isinstance(ucf, list):
        errors.append("unresolved_checks.user_confirmed_facts must be a list of {q_num, fact, user_words}.")
        ucf = []
    for k, item in enumerate(ucf, start=1):
        if not isinstance(item, dict) or not str(item.get("user_words", "")).strip() or not str(item.get("fact", "")).strip():
            errors.append(f"user_confirmed_facts USER#{k}: needs 'fact' and the user's own words in 'user_words'.")

    def resolve_basis(ref: str) -> str | None:
        """Return None if the basis reference resolves, else an error reason."""
        m = BASIS_EV_RE.match(ref)
        if m:
            ev = ev_map.get(m.group(1))
            if not ev:
                return f"{m.group(1)} not in evidence_registry"
            n = int(m.group(2))
            if not (1 <= n <= len(ev.get("allowed_facts", []))):
                return f"{ref}: allowed_facts has {len(ev.get('allowed_facts', []))} items"
            return None
        m = BASIS_USER_RE.match(ref)
        if m:
            return None if 1 <= int(m.group(1)) <= len(ucf) else f"{ref}: no such user_confirmed_facts entry"
        if re.fullmatch(r"CO-\d+", ref):
            # company facts may ground what the applicant wants to do there, never what the applicant did or felt
            return None if ref in co_ids else f"{ref} not in company_fact_registry"
        return f"'{ref}' is not EV-xx#n, USER#n, CO-xx or MISSING"

    for qb in data.get("question_blueprints", []):
        q_num = qb.get("q_num")
        pfacet = qb.get("persona_facet", "")
        if not isinstance(pfacet, str) or len(pfacet.strip()) < 10:
            errors.append(
                f"Q{q_num}: missing or too short persona_facet — specify how Q{q_num} reinforces persona_core."
            )
        climit = qb.get("char_limit", {})
        cmax = climit.get("max", 0)
        mode = climit.get("count_mode")
        if mode in COUNT_MODE_ALIASES:
            warnings.append(f"Q{q_num}: count_mode '{mode}' → use '{COUNT_MODE_ALIASES[mode]}'.")
        elif mode not in VALID_COUNT_MODES:
            errors.append(f"Q{q_num}: count_mode {mode!r} unknown — use one of {sorted(VALID_COUNT_MODES)}.")
        assigned_evs = qb.get("assigned_ev_ids", [])
        assigned_cos = qb.get("assigned_co_ids", [])

        distinct_exps_in_q: set[str] = set()
        dx_in_q: set[str] = set()

        for eid in assigned_evs:
            if eid not in ev_map:
                errors.append(f"Q{q_num}: assigned_ev_id '{eid}' missing from evidence_registry.")
                continue
            ev = ev_map[eid]
            gs = ev.get("grounding_status")
            if gs == "BLOCKED_EXAGGERATION":
                errors.append(f"Q{q_num}: assigned BLOCKED_EXAGGERATION item '{eid}'.")
            if gs == "UNVERIFIED_GAP" and status == "READY_FOR_WRITER":
                if not qb.get("tbd_placeholders") and not qb.get("conditional_fallbacks"):
                    errors.append(
                        f"Q{q_num}: UNVERIFIED_GAP '{eid}' requires tbd_placeholders or conditional_fallbacks."
                    )

            exp_id = ev.get("exp_id", eid)
            scene_id = ev.get("scene_id", eid)
            distinct_exps_in_q.add(exp_id)
            exp_prompt_usage.setdefault(exp_id, set()).add(q_num)
            scene_prompt_usage.setdefault(scene_id, set()).add(q_num)

            if ev.get("exp_category") == "WORK_DX_TOOL":
                dx_scenes_used.add(scene_id)
                dx_in_q.add(scene_id)

        for cid in assigned_cos:
            if cid not in co_ids:
                errors.append(f"Q{q_num}: assigned_co_id '{cid}' missing from company_fact_registry.")

        # Prompt Demand Map: '이유·감정·어려운 점·생각·한계·결과' each needs a source or a user-confirmed fact
        dmap = qb.get("demand_map")
        if not isinstance(dmap, list) or not dmap:
            errors.append(
                f"Q{q_num}: missing demand_map — list every element the prompt explicitly asks for "
                f"(e.g. 이유, 감정, 가장 어려웠던 점, 행동과 생각, 결과) with basis EV-xx#n / USER#n / MISSING."
            )
        else:
            missing = []
            for dm in dmap:
                demand = str(dm.get("demand", "")).strip() if isinstance(dm, dict) else ""
                basis = dm.get("basis") if isinstance(dm, dict) else None
                refs = basis if isinstance(basis, list) else [basis]
                if not demand or not refs or refs == [None]:
                    errors.append(f"Q{q_num}: demand_map entry needs 'demand' and 'basis'.")
                    continue
                for ref in refs:
                    ref = str(ref).strip()
                    if ref == "MISSING":
                        missing.append(demand)
                        continue
                    why = resolve_basis(ref)
                    if why:
                        errors.append(f"Q{q_num}: demand '{demand}' basis invalid — {why}.")
            if missing and status == "READY_FOR_WRITER":
                errors.append(
                    f"Q{q_num}: demands with no source and no user answer {missing} — ask the user (BLOCKING_ASK) "
                    f"or set handoff_status NEEDS_CLARIFICATION. Never let the writer infer them."
                )
            elif missing:
                warnings.append(f"Q{q_num}: waiting on user answers for {missing}.")
        if status == "READY_FOR_WRITER" and qb.get("tbd_placeholders"):
            errors.append(
                f"Q{q_num}: READY_FOR_WRITER with open tbd_placeholders {qb.get('tbd_placeholders')} — resolve them "
                f"into user_confirmed_facts or drop that content; a fallback may never authorize inference."
            )

        # Anti-laundry-list caps
        if cmax and cmax <= 1000 and len(distinct_exps_in_q) > 2:
            errors.append(
                f"Q{q_num}: Anti-Laundry-List violation — {len(distinct_exps_in_q)} distinct experiences "
                f"assigned to a <=1000-char prompt (max 2)."
            )
        if cmax and cmax > 1000 and len(distinct_exps_in_q) > 3:
            errors.append(
                f"Q{q_num}: Anti-Laundry-List violation — {len(distinct_exps_in_q)} distinct experiences "
                f"assigned to Q{q_num} (max 3)."
            )
        orgs_in_q = {
            ev_map[e].get("source_org") for e in assigned_evs if e in ev_map and ev_map[e].get("source_org")
        }
        org_cap = 2 if (cmax and cmax <= 1000) else 3
        if len(orgs_in_q) > org_cap:
            errors.append(
                f"Q{q_num}: Anti-Laundry-List violation — {len(orgs_in_q)} distinct source_org "
                f"{sorted(orgs_in_q)} in one prompt (max {org_cap})."
            )
        dx_prompt_cap = 2 if (track == "MFG_AX" and cmax and cmax > 1000) else 1
        if len(dx_in_q) > dx_prompt_cap:
            errors.append(
                f"Q{q_num}: DX Single-Representative violation — {len(dx_in_q)} WORK_DX_TOOL scenes "
                f"crammed into one prompt (max {dx_prompt_cap} per prompt)."
            )

        subs = qb.get("sub_allocations", [])
        if subs and cmax:
            total_chars = sum(s.get("target_chars", 0) for s in subs)
            total_ratio = sum(s.get("ratio_pct", 0) for s in subs)
            if total_chars > cmax:
                errors.append(f"Q{q_num}: sum(sub_allocations.target_chars)={total_chars} > max={cmax}.")
            if not (98 <= total_ratio <= 102):
                errors.append(f"Q{q_num}: sum(sub_allocations.ratio_pct)={total_ratio} outside 98..102.")

        pplan = qb.get("paragraph_plan", [])
        if not pplan:
            warnings.append(f"Q{q_num}: missing paragraph_plan (recommended for smooth jss paragraph bridges).")
        else:
            if cmax:
                p_chars = sum(p.get("target_chars", 0) for p in pplan)
                if p_chars > cmax:
                    errors.append(f"Q{q_num}: sum(paragraph_plan.target_chars)={p_chars} > max={cmax}.")
                elif not str(mode).startswith("bytes") and p_chars < cmax * 0.88:
                    warnings.append(f"Q{q_num}: paragraph_plan covers only {p_chars}/{cmax} chars — ask for more facts now or note a shorter answer.")
            prompt_text = f"{qb.get('prompt_verbatim', '')} {qb.get('prompt_summary', '')}"
            is_motive_or_plan = bool(MOTIVE_OR_PLAN_RE.search(prompt_text))
            company_links = 0
            for idx, pp in enumerate(pplan):
                pnum = pp.get("p_num", idx + 1)
                tag = f"Q{q_num}-P{pnum}"

                # Pre-written prose leaking from the plan (v2.1 root cause of glued, self-contained sentences)
                if "topic_claim" in pp:
                    errors.append(
                        f"{tag}: legacy 'topic_claim' found — replace with 'point' (메모체 요점, not a sentence)."
                    )
                point = pp.get("point")
                if not isinstance(point, str) or not point.strip():
                    errors.append(f"{tag}: missing 'point' (the one thing this paragraph makes the reader believe).")
                else:
                    if len(point) > 60:
                        errors.append(f"{tag}: point is {len(point)} chars (max 60) — one idea in 메모체.")
                    if FINISHED_SENTENCE_RE.search(point):
                        errors.append(
                            f"{tag}: point is a finished sentence ('{point[-12:]}') — write it as a memo "
                            f"(e.g. '이상 결과는 원인 확인 전까지 다음 단계로 안 넘김'); jss must phrase it itself."
                        )
                if not str(pp.get("controlling_question", "")).strip():
                    errors.append(f"{tag}: missing controlling_question (the evaluator's question this paragraph answers).")

                rq = pp.get("reader_questions")
                if not isinstance(rq, list) or not (3 <= len(rq) <= 6):
                    errors.append(
                        f"{tag}: reader_questions must be an ordered list of 3–6 questions "
                        f"(each next question arises from the previous answer)."
                    )
                elif int(pp.get("target_chars", 0) or 0) < 350 and len(rq) > 4:
                    warnings.append(f"{tag}: {len(rq)} reader_questions for <350 chars — keep at most 4.")

                if "narrative_focus" in pp:
                    warnings.append(f"{tag}: deprecated 'narrative_focus' (arrow chains become one sentence per arrow) — remove it.")

                p_evs = pp.get("core_ev_ids", []) or []
                if p_evs and not str(pp.get("scene", "") or "").strip():
                    errors.append(f"{tag}: core_ev_ids given but no 'scene' (one concrete moment from one source_org).")
                p_orgs = {ev_map[e].get("source_org") for e in p_evs if e in ev_map}
                if len(p_orgs) > 1:
                    errors.append(
                        f"{tag}: core_ev_ids span {len(p_orgs)} source_org {sorted(p_orgs)} — one paragraph = one scene; "
                        f"move the other experience to support_line (one clause) or another paragraph."
                    )
                for e in p_evs:
                    if e not in ev_map:
                        errors.append(f"{tag}: core_ev_id '{e}' missing from evidence_registry.")

                sl = pp.get("support_line")
                if sl is not None:
                    if isinstance(sl, list):
                        errors.append(f"{tag}: support_line must be ONE object {{ev_id, role}}, not a list.")
                    elif not isinstance(sl, dict) or sl.get("ev_id") not in ev_map:
                        errors.append(f"{tag}: support_line needs an existing ev_id and a one-clause role.")
                    elif sl.get("ev_id") not in assigned_evs:
                        errors.append(
                            f"{tag}: support_line ev_id '{sl.get('ev_id')}' must also be in assigned_ev_ids "
                            f"(a supporting clause still counts toward the experience cap)."
                        )
                    elif int(pp.get("target_chars", 0) or 0) < 350:
                        warnings.append(f"{tag}: support_line in a <350-char paragraph — usually drop it.")

                ending = pp.get("ending")
                if ending not in VALID_ENDINGS:
                    errors.append(f"{tag}: ending must be one of {sorted(VALID_ENDINGS)} (got {ending!r}).")
                elif ending == "company_link":
                    company_links += 1

                bridge = pp.get("bridge_from_prev")
                starts_subpart = bool(pp.get("subheading_hint"))
                if idx == 0 or (starts_subpart and bridge in (None, {}, "")):
                    # P1, or the first paragraph of a labeled sub-part ([지식]/[기술]/[태도]) — no bridge needed
                    if idx == 0 and bridge not in (None, {}, ""):
                        warnings.append(f"{tag}: first paragraph should have bridge_from_prev = null.")
                elif isinstance(bridge, str):
                    errors.append(
                        f"{tag}: bridge_from_prev is a pre-written sentence — use "
                        f"{{\"relation\": 인과|대조|심화|시간|구체화|전환, \"carry\": \"메모체 개념\"}}."
                    )
                elif not isinstance(bridge, dict):
                    errors.append(f"{tag}: bridge_from_prev must be {{relation, carry}} for paragraphs after P1.")
                else:
                    if bridge.get("relation") not in VALID_BRIDGE_RELATIONS:
                        errors.append(f"{tag}: bridge relation {bridge.get('relation')!r} not in {sorted(VALID_BRIDGE_RELATIONS)}.")
                    carry = str(bridge.get("carry", "")).strip()
                    if not carry:
                        errors.append(f"{tag}: bridge_from_prev.carry is empty.")
                    elif len(carry) > 40 or FINISHED_SENTENCE_RE.search(carry):
                        errors.append(f"{tag}: bridge carry must be a short memo (<=40 chars, not a sentence): '{carry[:30]}'")

                if pp.get("core_co_ids") and not p_evs:
                    warnings.append(
                        f"{tag}: core_co_ids only without core_ev_ids — verify Applicant Swap Test "
                        f"(avoid generic press-release paragraph anyone could write)."
                    )

                sh = pp.get("subheading_hint")
                if sh:
                    if len(sh.strip("[] ")) > 26:
                        warnings.append(f"{tag}: subheading_hint is long ({len(sh)} chars) — keep it <= 22.")
                    if re.search(r"에서\s*[^\]]*(?:까지|으로|로)\]?$", sh):
                        warnings.append(f"{tag}: subheading uses the 'A에서 B까지/로' formula — say the concrete action instead.")

            link_cap = 2 if is_motive_or_plan else 1
            if company_links > link_cap:
                errors.append(
                    f"Q{q_num}: {company_links} paragraphs end with company_link (max {link_cap}) — "
                    f"paragraphs that each close on the company read as separate closed blocks."
                )

        for kw in qb.get("required_gmp_keywords", []):
            if re.search(r"(?:USP|EP|KP|JP)\s*<\d+>|<\d+>", str(kw)):
                errors.append(
                    f"Q{q_num}: Unnatural pharmacopoeia angle-bracket code '{kw}' in required_gmp_keywords — "
                    f"use natural Korean test names ('무균시험', '미생물한도시험', '엔도톡신 시험') in cover letter prose."
                )

    for exp_id, qs in exp_prompt_usage.items():
        if len(qs) > 3:
            errors.append(f"Max_Reuse_Cap exceeded for {exp_id}: used in prompts {sorted(qs)} (hard max 3).")
        elif len(qs) > 2:
            warnings.append(f"{exp_id} used in 3 prompts {sorted(qs)} — verify 0% scene overlap.")

    for scene_id, qs in scene_prompt_usage.items():
        if len(qs) > 1:
            errors.append(f"Scene overlap violation: {scene_id} reused across prompts {sorted(qs)}.")

    if len(dx_scenes_used) > max_dx_total:
        errors.append(
            f"DX cap violation: {len(dx_scenes_used)} WORK_DX_TOOL scenes used across cover letter "
            f"(max_dx_tools_total={max_dx_total})."
        )

    if status == "READY_FOR_WRITER":
        if not data.get("unresolved_checks", {}).get("blocking_asks_completed", False):
            errors.append("READY_FOR_WRITER requires unresolved_checks.blocking_asks_completed == true.")

    for w in warnings:
        print(f"[WARN] {w}")

    if errors:
        for e in errors:
            print(f"[FAIL] {e}", file=sys.stderr)
        print(f"\nValidation FAILED with {len(errors)} error(s).", file=sys.stderr)
        return 1

    print(
        f"[PASS] {path.name} passed all schema, Rank-0 redline, anti-laundry-list, "
        f"DX-cap, and referential checks ({len(data.get('question_blueprints', []))} questions)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
