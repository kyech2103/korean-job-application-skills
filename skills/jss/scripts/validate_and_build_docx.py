#!/usr/bin/env python3
"""Fact, symbol and length checks plus the 맑은 고딕 .docx builder for jss (standard library only)."""

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jss-prep" / "scripts"))
sys.dont_write_bytecode = True
import jss_config  # noqa: E402

BLACKLIST_TERMS = [
    "꼼꼼한",
    "꼼꼼히",
    "책임감 있는",
    "열정적인",
    "열정으로",
    "차별화된",
    "탁월한",
    "엄청난",
    "최고의 전문가",
    "뼈저리게",
    "혁신적인",
    "완벽한",
    "완벽히",
    "무결점",
    "일탈 zero",
    "일탈 제로",
    "시너지 극대화",
    "레버리지",
    "능숙하게 다뤘습니다",
    "임하였습니다",
]

REDLINES = jss_config.redlines(jss_config.load())

AI_SYMBOL_RE = re.compile(r"[·‧•∙ㆍ・—–―→⇒←↔“”‘’…「」『』《》〈〉■□▲△▶●○◆◇★☆※✓✔]|\*\*")

# Feelings, regrets, rejected options and other people's reactions are never in the sources: only the applicant's own answer covers them.
CLAIM_RISK_PATTERNS = [
    ("감정", "literal", re.compile(r"당혹|당황|막막|답답|뿌듯|보람|설레|두려|걱정|불안|기뻤|기쁨|속상|자랑스러|아쉬움|아쉬웠|좌절|긴장|부담스러|억울|미안|후회")),
    ("가정·후회", "user_only", re.compile(r"(?:했|였|었|았)(?:다면|더라면)\s*[^,.]{0,40}(?:것|텐데)")),
    ("검토한 대안", "user_only", re.compile(r"방법도\s*있었|방법은\s*[^.]{0,40}것이었지만|수도\s*있었지만")),
    ("타인 반응", "literal", re.compile(r"낯설어|좋아했|칭찬|고마워|감사하다는|반응이|호응")),
]
REF_RE = re.compile(r"^(?:EV-[\w-]+#\d+|USER#\d+|CO-\d+)$")
# a sentence without a source may explain or look ahead, but not report something the applicant did
R_PAST_ACTION_RE = re.compile(
    r"(?:(?<!필요)(?<!가능)(?<!충분)(?<!중요)(?<!부족)했|맞췄|남겼|만들었|바꿨|정했|세웠|옮겼|넣었|모았|붙였|챙겼|나눴|물었|찾았|살폈|익혔|배웠|겪었|느꼈)"
    r"(?:습니다|고[\s,]|으며|는데|더니)"
)
COUNT_MODES = {"chars_with_spaces", "chars_no_spaces", "bytes_euckr", "bytes_utf8"}
COUNT_MODE_ALIASES = {
    "char_with_spaces": "chars_with_spaces", "char_no_spaces": "chars_no_spaces", "chars_without_spaces": "chars_no_spaces",
}
BUILT_LOG = jss_config.CACHE / "built.json"


def numbers(t: str) -> set[str]:
    # '2025.11.17' and '2025년 11월 17일' are the same date
    t = re.sub(r"(20\d\d)\.(\d{1,2})\.(\d{1,2})", lambda m: f"{m[1]} {int(m[2])} {int(m[3])}", t)
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", t)}


def parse_refs(ref: str) -> list[str]:
    """'EV-04-01#3+EV-04-01#4' — one sentence may merge two facts."""
    return [r.strip() for r in str(ref).split("+") if r.strip()]


def parse_draft(text: str, handoff: dict | None) -> dict:
    """draft.md -> essays.json payload.

    # <기업명> <직무명> 자기소개서
    ## Q1                      (standalone: ## Q1 | 문항 원문 | max=500 | mode=chars_with_spaces)
    [소제목]
    한 줄에 한 문장. {EV-04-01#2}
    <빈 줄 = 새 문단>
    """
    bps = {q["q_num"]: q for q in (handoff or {}).get("question_blueprints", [])}
    title, questions, problems = "", [], []
    q: dict | None = None
    head, sents, refs = "", [], []

    def flush() -> None:
        nonlocal head, sents, refs
        if q is not None and sents:
            q["paragraphs"].append((head + "\n" if head else "") + " ".join(sents))
            q["trace"].append(refs)
        elif head and q is not None:
            problems.append(f"Q{q['q_num']}: 소제목 {head} 아래에 문장이 없음")
        head, sents, refs = "", [], []

    for no, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        line = raw.strip()
        if not line:
            if sents:
                flush()
            continue
        m = re.match(r"^##\s*Q(\d+)\s*(?:\|(.*))?$", line)
        if m:
            flush()
            n, bp = int(m.group(1)), bps.get(int(m.group(1)), {})
            opts = [x.strip() for x in (m.group(2) or "").split("|") if x.strip()]
            kv = dict(x.split("=", 1) for x in opts if re.match(r"^(max|min|mode)=", x))
            prompt = next((x for x in opts if not re.match(r"^(max|min|mode)=", x)), bp.get("prompt_verbatim", ""))
            lim = bp.get("char_limit", {})
            q = {"q_num": n, "header": f"{n}. {prompt}", "char_limit": {
                "min": int(kv.get("min", lim.get("min", 0))), "max": int(kv.get("max", lim.get("max", 0))),
                "count_mode": kv.get("mode", lim.get("count_mode", "chars_with_spaces"))}, "paragraphs": [], "trace": []}
            questions.append(q)
        elif line.startswith("# "):
            title = line[2:].strip()
        elif q is None:
            problems.append(f"{no}행: '## Q번호' 앞의 본문")
        elif re.fullmatch(r"\[[^\]]+\]", line):
            flush()
            head = line
        else:
            m = re.match(r"^(.*?)\s*\{([^{}]+)\}$", line)
            if not m:
                problems.append(f"{no}행: 끝에 {{출처}}가 없음 — '{line[:30]}'")
                continue
            if len(split_sentences(m.group(1))) != 1:
                problems.append(f"{no}행: 한 줄에 한 문장만 — '{line[:30]}'")
                continue
            sents.append(m.group(1))
            refs.append(m.group(2).strip())
    flush()
    if not title and handoff:
        t = handoff.get("target_profile", {})
        title = f"{t.get('company', '')} {re.sub(r'[(].*', '', t.get('role', '')).strip()} 자기소개서"
    if problems:
        raise ValueError("\n".join(problems))
    return {"document_title": title, "questions": questions}


def safe_out_path(out: Path) -> Path:
    """Never overwrite a .docx this tool did not build unchanged (it may be the submitted copy)."""
    import datetime
    import hashlib
    mark = BUILT_LOG
    try:
        built = json.loads(mark.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        built = {}

    def ours(p: Path) -> bool:
        return not p.exists() or built.get(str(p.resolve())) == hashlib.sha256(p.read_bytes()).hexdigest()
    if ours(out):
        return out
    stem = f"{out.stem}_{datetime.date.today():%Y%m%d}"
    for i in range(1, 100):
        cand = out.with_name(f"{stem}{'' if i == 1 else f'_{i}'}{out.suffix}")
        if ours(cand):
            return cand
    raise RuntimeError(f"no free file name next to {out}")


def mark_built(p: Path) -> None:
    import hashlib
    mark = BUILT_LOG
    mark.parent.mkdir(parents=True, exist_ok=True)
    try:
        built = json.loads(mark.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        built = {}
    built[str(p.resolve())] = hashlib.sha256(p.read_bytes()).hexdigest()
    mark.write_text(json.dumps(built, ensure_ascii=False), encoding="utf-8")


def count_length(text: str, mode: str) -> int:
    if mode == "chars_no_spaces":
        return len(re.sub(r"\s+", "", text))
    if mode == "bytes_euckr":
        return len(text.replace("\n", "\r\n").encode("cp949", errors="replace"))  # ATS counters see CRLF
    if mode == "bytes_utf8":
        return len(text.encode("utf-8"))
    return len(text)


PASTE_PARA = 230  # a web form's box is narrow: longer paragraphs read as one grey block


def _short(body: str) -> list[str]:
    """Cut a long paragraph at sentence ends into even pieces. Words never change."""
    sents = [s for s in re.split(r"(?<=[.!?])\s+", body.strip()) if s]
    k = -(-len(body) // PASTE_PARA)
    if k < 2 or len(sents) < 2:
        return [body.strip()]
    out, goal = [""], len(body) / k
    for s in sents:
        if out[-1] and len(out) < k and len(out[-1]) + len(s) / 2 > goal:
            out.append("")
        out[-1] = f"{out[-1]} {s}".strip()
    if len(out) > 1 and len(out[-1]) < 60:  # no one-line leftover
        tail = out.pop()
        out[-1] += " " + tail
    return out


def paste_text(paragraphs: list[str], cmax: int = 0, mode: str = "chars_with_spaces", strict_crlf: bool = True) -> tuple[str, str, int]:
    """(text for the web form, layout name, characters over the limit).

    Heading on its own line, short paragraphs, a blank line between them. When that does not fit, the blank lines go first.
    Many sites count a line break as two characters, so a chars limit is checked that way too.
    """
    paras = []
    for raw in paragraphs:
        lines = [x.strip() for x in str(raw).replace("\r\n", "\n").replace("\r", "\n").split("\n") if x.strip()]
        if lines and (m := re.match(r"^(\[[^\]]{4,40}\])[ \t]+(\S.+)$", lines[0])):
            lines[:1] = [m.group(1), m.group(2)]
        if lines:
            paras.append(lines)
    head = lambda x: bool(re.fullmatch(r"\[[^\]]{2,40}\]", x[0])) and len(x) > 1

    def split(x: list[str]) -> list[str]:
        h, body = (x[0] + "\n", x[1:]) if head(x) else ("", x)
        if len(body) > 1:  # the writer already broke these lines on purpose
            return [h + "\n".join(body)]
        first, *rest = _short(body[0])
        return [h + first, *rest]

    short, whole = [s for x in paras for s in split(x)], ["\n".join(x) for x in paras]
    gaps = "".join(("" if i == 0 else "\n\n" if head(x) else "\n") + t for i, (x, t) in enumerate(zip(paras, whole)))
    for name, text in (("short", "\n\n".join(short)), ("spacious", "\n\n".join(whole)), ("subheading_gaps", gaps), ("single_newline", "\n".join(whole))):
        size = count_length(text, mode)
        if strict_crlf and mode == "chars_with_spaces":
            size += text.count("\n")
        if not cmax or size <= cmax:
            return text, name, 0
    return text, name, size - cmax


def split_sentences(paragraph_body: str) -> list[str]:
    cleaned = re.sub(r"^\[[^\]]+\]\s*", "", paragraph_body.strip())
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p.strip() for p in parts if p.strip()]


def build_clean_docx(title: str, questions: list[dict], out_path: Path) -> None:
    """Create a valid, clean OOXML .docx using pure Python stdlib with explicit '맑은 고딕' EastAsia binding."""

    def rpr_xml(size_half_pt: int, bold: bool = False) -> str:
        b_tag = "<w:b/><w:bCs/>" if bold else ""
        return (
            "<w:rPr>"
            '<w:rFonts w:ascii="맑은 고딕" w:hAnsi="맑은 고딕" w:eastAsia="맑은 고딕" w:cs="맑은 고딕"/>'
            f"{b_tag}"
            f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>'
            "</w:rPr>"
        )

    def para_xml(text: str, size_half_pt: int = 21, bold: bool = False, space_before: int = 0, space_after: int = 120) -> str:
        lines = text.split("\n")
        runs = []
        for idx, line in enumerate(lines):
            if idx > 0:
                runs.append(f"<w:r>{rpr_xml(size_half_pt, bold)}<w:br/></w:r>")
            runs.append(
                f"<w:r>{rpr_xml(size_half_pt, bold)}"
                f'<w:t xml:space="preserve">{escape(line)}</w:t></w:r>'
            )
        return (
            "<w:p>"
            "<w:pPr>"
            f'<w:spacing w:before="{space_before}" w:after="{space_after}" w:line="288" w:lineRule="auto"/>'
            '<w:jc w:val="both"/>'
            "</w:pPr>"
            + "".join(runs)
            + "</w:p>"
        )

    body_blocks = [para_xml(title, size_half_pt=30, bold=True, space_before=0, space_after=240)]

    for q in questions:
        header = q.get("header", f"{q.get('q_num')}.")
        body_blocks.append(para_xml(header, size_half_pt=24, bold=True, space_before=200, space_after=100))
        for p in q.get("paragraphs", []):
            body_blocks.append(para_xml(p.strip(), size_half_pt=21, bold=False, space_before=0, space_after=120))

    sect_pr = (
        "<w:sectPr>"
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1418" w:right="1418" w:bottom="1418" w:left="1418" '
        'w:header="709" w:footer="709" w:gutter="0"/>'
        "</w:sectPr>"
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(body_blocks)
        + sect_pr
        + "</w:body></w:document>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    word_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:docDefaults>"
        "<w:rPrDefault>"
        f"{rpr_xml(21, False)}"
        "</w:rPrDefault>"
        "</w:docDefaults>"
        "</w:styles>"
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml.encode("utf-8"))
        zf.writestr("_rels/.rels", rels_xml.encode("utf-8"))
        zf.writestr("word/_rels/document.xml.rels", word_rels_xml.encode("utf-8"))
        zf.writestr("word/styles.xml", styles_xml.encode("utf-8"))
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))

def check(payload: dict, handoff: dict | None) -> tuple[list[str], list[str], list[str]]:
    """What code can decide for certain: sources, numbers, forbidden claims, symbols, length. How it reads is the reader's job."""
    h = handoff or {}
    errors, table, summary = [], [], []
    ref_text, names, verbs_of = {}, [], {}
    for e in h.get("evidence_registry", []):
        ref_text |= {f"{e['ev_id']}#{i}": str(f) for i, f in enumerate(e["allowed_facts"], 1)}
        names += [e.get("source_org", ""), *e.get("source_aliases", [])]
        verbs_of[e["ev_id"]] = e.get("forbidden_verbs", [])
    ref_text |= {f"USER#{i}": f"{u.get('fact', '')} {u.get('user_words', '')}"
                 for i, u in enumerate(h.get("unresolved_checks", {}).get("user_confirmed_facts", []) or [], 1)}
    ref_text |= {c["co_id"]: str(c["claim"]) for c in h.get("company_fact_registry", [])}
    blueprints = {b["q_num"]: b for b in h.get("question_blueprints", [])}
    questions = payload.get("questions", [])
    known = numbers(" ".join(ref_text.values()) + " " + " ".join(str(q.get("header", "")) for q in questions))
    absent = sorted(set(blueprints) - {q["q_num"] for q in questions})
    if absent:
        errors.append(f"Q{absent}: 답변이 없음")

    for q in questions:
        n, paras = q["q_num"], [p.strip() for p in q.get("paragraphs", []) if p.strip()]
        body, lim = "\n".join(paras), q.get("char_limit", {})
        mode = COUNT_MODE_ALIASES.get(lim.get("count_mode", "chars_with_spaces"), lim.get("count_mode", "chars_with_spaces"))
        if mode not in COUNT_MODES:
            errors.append(f"Q{n}: count_mode '{mode}'는 없음 (가능: {sorted(COUNT_MODES)})")
        lim["count_mode"] = mode
        cmax, cmin = int(lim.get("max", 0)), int(lim.get("min", 0))
        q["paste"], layout, over = paste_text(paras, cmax, mode if mode in COUNT_MODES else "chars_with_spaces")
        size = count_length(q["paste"], mode)
        summary.append(f"Q{n}: {size}" + (f" / {cmax} ({size / cmax:.0%})" if cmax else "") + f" [{mode}]"
                       + ("" if layout == "short" else " — 분량이 꽉 차 문단 사이 빈 줄을 줄임" if not over else ""))
        if over:
            note = ", 줄바꿈은 두 글자로 셈" if mode in ("chars_with_spaces", "bytes_euckr") else ""
            errors.append(f"Q{n}: {over} 초과 ({size}/{cmax}{note}) — 이야기 하나나 문장 하나를 통째로 뺀다. 두 사실을 한 문장에 구겨 넣지 않는다")
        if size < cmin:
            errors.append(f"Q{n}: 공고가 정한 최소 {cmin}보다 짧음 ({size})")
        blocked = BLACKLIST_TERMS + h.get("global_guardrails", {}).get("site_mismatch_blocklist", [])
        blocked += [v for e in blueprints.get(n, {}).get("assigned_ev_ids", []) for v in verbs_of.get(e, [])]
        errors += [f"Q{n}: 쓰면 안 되는 말 '{t}'" for t in dict.fromkeys(blocked) if t and t in body]
        errors += [f"Q{n}: {msg} ('{m.group(0)}')" for pat, msg in REDLINES if (m := re.search(pat, body))]
        if sym := sorted(set(AI_SYMBOL_RE.findall(body))):
            errors.append(f"Q{n}: 손으로 치지 않는 기호 {sym} — 쉼표나 '와/과', 동사로 풀어 쓴다")

        trace = q.get("trace") or []
        if len(trace) != len(paras) or any(len(t) != len(split_sentences(p)) for t, p in zip(trace, paras)):
            errors.append(f"Q{n}: 문장마다 출처가 하나씩 있어야 함")
            continue
        for i, (para, refs_of) in enumerate(zip(paras, trace), 1):
            for j, (s, ref) in enumerate(zip(split_sentences(para), refs_of), 1):
                tag, refs = f"Q{n}-P{i}-S{j}", parse_refs(ref)
                if len(refs) > 1:  # 'EV-..#1+R': the real source decides what the sentence may say
                    refs = [r for r in refs if r != "R"] or ["R"]
                own = refs == ["R"]
                if not refs or (not own and any(not REF_RE.match(r) for r in refs)):
                    errors.append(f"{tag}: 출처 '{ref}' 형식 오류 (EV-xx-yy#n, USER#n, CO-xx, R)")
                    continue
                if not own and h and (gone := [r for r in refs if r not in ref_text]):
                    errors.append(f"{tag}: handoff에 없는 출처 {gone}")
                    continue
                src = " ".join(ref_text.get(r, "") for r in refs)
                if h:
                    plain = re.sub(r"(?:Annex|ISO|별표)\s*\d+", "", s)
                    for nm in sorted(filter(None, names), key=len, reverse=True):  # '제조1팀' is a name, not a figure
                        plain = plain.replace(nm, "")
                    if stray := numbers(plain) - (known if own else numbers(src)):
                        errors.append(f"{tag}: 숫자 {sorted(stray)}가 {ref}에 없음: '{s[:50]}'")
                if own and (m := R_PAST_ACTION_RE.search(s)):
                    errors.append(f"{tag}: 한 일('{m.group(0)}')을 말하는데 출처가 없음: '{s[:50]}'")
                for label, kind, rx in CLAIM_RISK_PATTERNS:
                    if not (m := rx.search(s)):
                        continue
                    by_user = any(r.startswith("USER#") for r in refs)
                    said = m.group(0)[:2] in src
                    if (kind == "user_only" and not by_user) or (kind == "literal" and h and not said):
                        errors.append(f"{tag}: {label}('{m.group(0)}')은 {ref}에 없는 말 — 본인 답이 있어야 쓸 수 있음")
                if own or any(r.startswith("USER#") for r in refs):
                    table.append(f"{tag} [{'근거 자료에 없는 말' if own else '전에 직접 하신 말'}] {s}")
    return errors, table, summary


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # cp949 consoles crash on '—' otherwise
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Check a draft against its handoff and build the .docx.")
    ap.add_argument("essays_json", type=Path, help="draft.md (preferred) or essays.json")
    ap.add_argument("--out", type=Path, help="Output .docx path (omit to check only)")
    ap.add_argument("--handoff", type=Path, help="prep_handoff.json")
    a = ap.parse_args()
    if a.out and a.out.suffix.lower() != ".docx":  # anything else could overwrite a posting image
        ap.error("--out must be a .docx path")
    for p in filter(None, (a.essays_json, a.handoff)):
        if not p.exists():
            print(f"[FAIL] 파일 없음: {p}", file=sys.stderr)
            return 1
    handoff = json.loads(a.handoff.read_text(encoding="utf-8-sig")) if a.handoff else None
    if handoff and handoff.get("handoff_status") != "READY_FOR_WRITER":
        print("[FAIL] handoff가 READY_FOR_WRITER가 아님 — 먼저 사용자 답을 받는다.", file=sys.stderr)
        return 1
    text = a.essays_json.read_text(encoding="utf-8-sig")
    if a.essays_json.suffix.lower() == ".md":
        try:
            payload = parse_draft(text, handoff)
        except ValueError as exc:
            print("\n".join(f"[FAIL] {x}" for x in str(exc).split("\n")), file=sys.stderr)
            return 1
    else:
        payload = json.loads(text)
    if not payload.get("questions"):
        print("[FAIL] 답변이 하나도 없음", file=sys.stderr)
        return 1
    errors, table, summary = check(payload, handoff)
    if a.essays_json.suffix.lower() == ".md":
        company = str((handoff or {}).get("target_profile", {}).get("company") or payload["document_title"].split(" ")[0] or "draft")
        out = a.essays_json.with_name(re.sub(r'[\\/:*?"<>|\s]', "", company) + "_essays.json")
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"essays.json -> {out}")
    print("=== 글자 수 ===\n  " + "\n  ".join(summary))
    if not handoff:
        print("[WARN] --handoff가 없어 출처를 원문과 대조하지 못함")
    if table:
        print("\n=== 제출 전에 본인이 확인할 문장 ===\n  " + "\n  ".join(table))
    if errors:
        print("\n".join(f"[FAIL] {e}" for e in errors), file=sys.stderr)
        return 1
    if not a.out:
        print("\n[PASS] 검사 통과 (--out이 없어 Word는 만들지 않음)")
        return 0
    out = safe_out_path(a.out)
    if out != a.out:
        print(f"[INFO] {a.out.name}은 제출본일 수 있어 {out.name}으로 저장")
    build_clean_docx(payload.get("document_title", "자기소개서"), payload["questions"], out)
    mark_built(out)
    print(f"\n[PASS] 검사 통과. Word 저장 -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
