#!/usr/bin/env python3
"""Zero-dependency validator, cohesion linter, and '맑은 고딕' .docx builder for jss."""

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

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

ENUMERATION_PATTERNS = [
    (r"(?:^|\s)(첫째|둘째|셋째)\s*,", "AI 열거 패턴('첫째, 둘째, 셋째') 사용 금지"),
    (r"(?:^|\s)[123]\)\s*[가-힣A-Za-z]", "본문 내 번호 열거('1), 2), 3)') 사용 금지"),
]

# Detect Korean(English) or English(Korean) translation pairs like 품질관리(QC), 오염관리전략(CCS)
BILINGUAL_PAREN_RE = re.compile(
    r"[가-힣]{2,}\(\s*[A-Za-z][A-Za-z0-9+/.\-\s]{1,25}\s*\)|"
    r"\b[A-Za-z][A-Za-z0-9+/.\-]{1,15}\(\s*[가-힣]{2,15}\s*\)"
)

# The applicant's own red lines, source names and tool names live in JSS_HOME/config.json, never in this repo.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jss-prep" / "scripts"))
import jss_config  # noqa: E402

CONFIG = jss_config.load()
REDLINE_PATTERNS = jss_config.redlines(CONFIG)

INITIAL_CONJUNCTION_RE = re.compile(
    r"^(또한|더불어|아울러|실제로|구체적으로|나아가|뿐만 아니라|이와 함께)[,\s]"
)
PURPOSE_TEMPLATE_RE = re.compile(r"(하려고|하고자|위하여|위해)\s+[^.]{5,70}했습니다\.$")
DX_TOOL_MARKERS: list[str] = CONFIG.get("dx_tool_markers", [])  # regexes, one per self-made tool

# Unnatural cover-letter jargon, Resume/Paper dump & Applicant-Swap / Deductive-Opening (두괄식) lints
PHARMACOPOEIA_CODE_RE = re.compile(r"(?:USP|EP|KP|JP)\s*<\d+>|<\d+>")
ACRONYM_PILEUP_RE = re.compile(r"\b[A-Z]{2,6}(?:\s*[,·/]\s*[A-Z]{2,6}){3,}\b")
# Catch intra-sentence pipeline/technique dumps like 'A·B·C부터 D, E, F까지' (2+ commas/middle-dots stacked inside a 부터...까지 span)
PIPELINE_DUMP_RE = re.compile(
    r"[가-힣A-Za-z0-9]+(?:[·,]\s*[가-힣A-Za-z0-9]+)*부터\s+[^.]{6,95}?(?:,\s*[^.,]{2,30}){2,}까지"
)
# Catch lab-paper minutiae stuffed into cover letter prose (multi-kDa band weights, reagent/plasmid product codes)
LAB_REPORT_TMI_RE = re.compile(
    r"\d+(?:\.\d+)?\s*kDa[^\n.]{1,35}\d+(?:\.\d+)?\s*kDa|Lipofectamine\s*\d+|pET\d+[a-z]?-[A-Za-z0-9]+"
)
PRESS_RELEASE_OPENER_RE = re.compile(
    r"^(?:20\d{2}년\s*)?(?:연결\s*기준\s*)?(?:매출|영업이익|수출액?|전년\s*대비\s*\d)"
)
NON_DEDUCTIVE_STORY_RE = re.compile(
    r"(?:하던\s*중|하다\s*보니|진행하던\s*중|배양하던\s*중|공유하다\s*보니)"
)
CHRONO_COMPANY_OPENER_RE = re.compile(
    r"^[가-힣A-Za-z0-9·]{2,15}(?:제약|글로벌|바이오|랩|연구원|교육|공장)\s+[^.]{2,55}(?:하며|맡아|근무하며|재직하며)"
)
DEDUCTIVE_CLAIM_HINT_RE = re.compile(
    r"(?:강점|원칙|신조|기준|역량|핵심|성과|목표|기여하겠습니다|지키겠습니다|되겠습니다|뒷받침하겠습니다|출발점|바탕으로|잇는)"
)
GENERIC_JD_PARROT_RE = re.compile(
    r"(?:SOP|절차)[^\n.]{0,30}정확히\s*숙지해\s*재현성\s*있는\s*결과를\s*도출"
)
# ---------------------------------------------------------------------------
# Flow Engine v3 lints — calibrated on real drafts that read as
# "independent sentences glued into a paragraph" (avg sentence 82–120 chars, 2–4 sentences
# per paragraph, demonstrative-label glue, company-name endings, 2–3 experiences per paragraph)
# versus rewritten paragraphs (avg 59–64 chars, max 96).
# ---------------------------------------------------------------------------
SENT_HARD_MAX = 105          # FAIL: a sentence longer than this cannot be read in one breath
PARA_AVG_FAIL = 75           # FAIL: paragraph average sentence length
PARA_AVG_WARN = 70           # WARN
MIDDOT_SENT_MAX = 2          # FAIL: more than one '·' list per sentence
MIDDOT_PARA_WARN = 3
GLUE_PARA_MAX = 1            # FAIL above: abstract-label demonstrative glue per paragraph
GLUE_DOC_MAX = 3             # FAIL above: per document
FIRST_SENT_WARN = 75         # WARN: claim sentence should be plain words, <= ~70 chars

# '이 습관은', '이 실무 지식은', '이러한 경험을' — label glue instead of real links
LABEL_GLUE_RE = re.compile(
    r"(?:^|[\s,])(?:이|이러한|이런|이와\s*같은)\s+(?:[가-힣A-Za-z]+\s+){0,2}"
    r"(?:습관|역량|경험|태도|기준|원칙|지식|검증력|강점|과정|성향|자세|노력|실행력|시야)"
    r"(?:은|는|이|가|을|를|으로|로|에서|과|와)?(?=[\s,.])"
)
SENT_INITIAL_GLUE_RE = re.compile(r"^(?:이처럼|이를\s*통해|이를\s*바탕으로|이러한|이와\s*같이)")
# Settlement formulas: '~로 이어졌습니다', '~에 직결됩니다', '~와도 맞닿아 있습니다', '~의 기반이 됩니다'
SETTLEMENT_RE = re.compile(
    # predicate forms only — '텍스트로 이어진 양식' (adnominal, literal) is not a settlement formula
    r"(?:으로|로)\s*이어(?:졌습니다|집니다|졌고|지며|진다|졌다|질\s*것)|직결|맞닿아\s*있|"
    r"(?:기반|바탕|밑거름|토대)이\s*(?:됩니다|될|되었|되어|됐)"
)
LABEL_CLAIM_RE = re.compile(
    r"^(?P<label>.+?)(?:이|가)\s*저의\s*(?:[가-힣]+\s*){0,2}(?:강점|역량|장점|생활신조|신조)"
    r"(?:이자\s*[^.]*)?입니다\.$"
)
MOTIVE_OR_PLAN_HEADER_RE = re.compile(r"포부|지원\s*동기|입사\s*후|지원한\s*이유|지원\s*이유")
# Closing-lesson formula that becomes a template when every paragraph ends on 'lesson'
LESSON_FORMULA_RE = re.compile(r"^(?:그\s*뒤로|그\s*뒤부터|그때부터|이후로|지금도|이\s*일을\s*하며|이\s*경험으로|이\s*경험\s*이후)")
TRACKED_CONNECTORS = {"그래서", "다만", "그런데", "하지만", "그러나", "또", "그리고", "이후", "결국"}

# ---------------------------------------------------------------------------
# Zero-Fabrication claim lint. Sentences that state a feeling, motive, alternative considered,
# counterfactual regret, other people's reaction, frequency, current habit, or perception are
# the places where writers invent facts to fill the char budget. Each such sentence needs a
# claim_basis entry: EV-xx-yy#n (n-th allowed_facts line) or USER#n (n-th user_confirmed_facts).
# kind: "user_only"  -> sources never record these; only the user's own answer counts
#       "literal"    -> an EV line must literally contain the keyword stem, else USER
#       "any"        -> EV or USER
# ---------------------------------------------------------------------------
CLAIM_RISK_PATTERNS = [
    ("감정", "literal", re.compile(r"당혹|당황|막막|답답|뿌듯|보람|설레|두려|걱정|불안|기뻤|기쁨|속상|자랑스러|아쉬움|아쉬웠|좌절|긴장|부담스러|억울|미안|후회")),
    ("가정·후회", "user_only", re.compile(r"(?:했|였|었|았)(?:다면|더라면)\s*[^,.]{0,40}(?:것|텐데)")),
    ("검토한 대안", "user_only", re.compile(r"방법도\s*있었|방법은\s*[^.]{0,40}것이었지만|수도\s*있었지만")),
    ("타인 반응", "literal", re.compile(r"낯설어|좋아했|칭찬|고마워|감사하다는|반응이|호응")),
    ("빈도", "any", re.compile(r"매일|매주|매번|매달|항상|언제나|(?:^|\s)늘\s")),
    ("과거 동기", "any", re.compile(r"싶어서?[\s,]|싶었")),
    ("현재 습관", "any", re.compile(r"^(?:지금도|요즘도|그\s*뒤로\s*저는|그때부터\s*저는|그\s*뒤부터)")),
    ("지각·깨달음", "any", re.compile(r"느꼈습니다|느낍니다|깨달았|체감|보였습니다|보이기\s*시작")),
    ("과거 생각·판단", "any", re.compile(r"(?:라고|다고|다는)\s*(?:생각|판단)|생각했|판단했|다고\s*봤")),
]
BASIS_EV_RE = re.compile(r"^(EV-[\w-]+)#(\d+)$")
BASIS_USER_RE = re.compile(r"^USER#(\d+)$")
BASIS_CO_RE = re.compile(r"^(CO-\d+)$")
# A reasoning (R) sentence may explain or connect facts, but it may not report something the applicant did:
# a past action stated as R is an invented action wearing a reasoning label.
R_PAST_ACTION_RE = re.compile(
    r"(?:(?<!필요)(?<!가능)(?<!충분)(?<!중요)(?<!부족)했|맞췄|남겼|만들었|바꿨|정했|세웠|옮겼|넣었|모았|붙였|챙겼|나눴|물었|찾았|살폈|익혔|배웠|겪었|느꼈)"
    r"(?:습니다|고[\s,]|으며|는데|더니)"
)
# Reasoning sentences (R) connect attested facts; past this share of a question, the answer is
# being filled with the writer's interpretation instead of the applicant's facts.
REASONING_MAX_RATIO = 0.40
_BIGRAM_STOP = {
    "습니", "니다", "했습", "었습", "였습", "았습", "으로", "에서", "하고", "하는", "하며", "있는", "있었",
    "에게", "까지", "부터", "이다", "한다", "것을", "것이", "것은", "에는", "에도", "했고", "했으", "으며",
}


def bigram_overlap(sentence: str, fact: str) -> int:
    """Count content character bigrams (Hangul/Latin/digits) shared by a sentence and a source fact."""
    def grams(t: str) -> set[str]:
        out: set[str] = set()
        for tok in re.findall(r"[가-힣A-Za-z0-9]+", t):
            tok = tok.lower()
            out.update(tok[j:j + 2] for j in range(len(tok) - 1))
        return out - _BIGRAM_STOP
    return len(grams(sentence) & grams(fact))
# Episode paragraphs (성장과정·성격·강점·실패) that close on a promise or a 'this becomes my strength' landing
LANDING_END_RE = re.compile(
    r"(?:겠습니다|기반입니다|강점이\s*됩니다|힘이\s*됩니다|맞닿아\s*있습니다|기여할\s*[^.]{0,20}입니다)\.$"
)
# Experience aliases (extended by config.json source_aliases and handoff evidence_registry source_org/source_aliases)
DEFAULT_SOURCE_ALIASES: dict[str, list[str]] = {
    "군 복무": ["군 복무", "병과"],
    "학술경진대회": ["경진대회"],
    "동아리": ["동아리"],
    "학업성적": ["학점", "성적우수상", "성적 우수상"],
    **CONFIG.get("source_aliases", {}),
}

CROSS_PROMPT_POLARITY_PAIRS = [
    (
        re.compile(r"사전\s*점검|체크리스트|절차를\s*생략하지\s*않|기준을\s*우선"),
        re.compile(r"일단\s*부딪히|직관에\s*의존|절차보다\s*속도|임기응변으로|일단\s*실행부터"),
        "사전 점검·원칙 우선 인물상 vs 즉흥·임기응변 행동 서술 충돌",
    ),
    (
        re.compile(r"선제적으로\s*(?:맞추는|공유)|소통\s*가교"),
        re.compile(r"혼자서만\s*해결하|소통을\s*피하|공유하지\s*않고\s*단독으로"),
        "구조적 공유·협업 인물상 vs 고립·단독 처리 서술 충돌",
    ),
]


COUNT_MODES = {"chars_with_spaces", "chars_no_spaces", "bytes_euckr", "bytes_utf8"}
COUNT_MODE_ALIASES = {
    "char_with_spaces": "chars_with_spaces", "char_no_spaces": "chars_no_spaces", "chars_without_spaces": "chars_no_spaces",
}
PRIOR_ESSAYS = jss_config.path(CONFIG, "postings_dir")
BUILT_LOG = jss_config.CACHE / "built.json"
ADDED_SHARE = 0.55  # an EV sentence whose wording is mostly outside its cited line goes to the user's check list
DUP_FAIL = 0.60  # Dice overlap of two sentences' bigrams: same sentence reused in another answer


def _bigrams(t: str) -> set[str]:
    out: set[str] = set()
    for tok in re.findall(r"[가-힣A-Za-z0-9]+", t.lower()):
        out.update(tok[j:j + 2] for j in range(len(tok) - 1))
    return out - _BIGRAM_STOP


def dice(a: set[str], b: set[str]) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def numbers(t: str) -> set[str]:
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
                "count_mode": kv.get("mode", lim.get("count_mode", "chars_with_spaces"))}, "paragraphs": [], "trace": [], "length_waiver": ""}
            questions.append(q)
        elif line.startswith("# "):
            title = line[2:].strip()
        elif q is None:
            problems.append(f"{no}행: '## Q번호' 앞의 본문")
        elif line.lower().startswith("waiver:"):
            q["length_waiver"] = line.split(":", 1)[1].strip()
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


def docx_paragraphs(p: Path) -> list[str]:
    xml = zipfile.ZipFile(p).read("word/document.xml").decode("utf-8")
    return ["".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", x)) for x in xml.split("</w:p>")]


def prior_sentences(company: str) -> list[tuple[str, str]]:
    """(file, sentence) from essays already written for OTHER companies — style reuse check only, never facts."""
    out: list[tuple[str, str]] = []
    try:
        files = [f for f in PRIOR_ESSAYS.glob("*/*자기소개서*.docx") if company not in f.parent.name and "테스트" not in f.name] if PRIOR_ESSAYS else []
    except OSError:
        return out
    for f in files:
        try:
            for para in docx_paragraphs(f):
                out += [(f.parent.name, s) for s in split_sentences(para) if len(s) > 25]
        except (OSError, KeyError, zipfile.BadZipFile):
            continue
    return out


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
    mark.parent.mkdir(exist_ok=True)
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


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # cp949 consoles crash on '—' otherwise
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Validate Korean essays and build clean .docx.")
    parser.add_argument("essays_json", type=Path, help="Path to draft.md (preferred) or essays.json")
    parser.add_argument("--out", type=Path, default=None, help="Output .docx path (omit to validate only)")
    parser.add_argument("--no-prior", action="store_true", help="Skip the reuse check against earlier essays")
    parser.add_argument("--handoff", type=Path, default=None, help="Optional prep_handoff.json path")
    parser.add_argument("--min-ratio", type=float, default=0.90, help="Min ratio of max_chars (default 0.90)")
    parser.add_argument("--max-ratio", type=float, default=0.975, help="Max ratio of max_chars (default 0.975)")
    args = parser.parse_args()

    if not args.essays_json.exists():
        print(f"[FAIL] File not found: {args.essays_json}", file=sys.stderr)
        return 1

    handoff = None
    if args.handoff:
        if not args.handoff.exists():
            print(f"[FAIL] Handoff not found: {args.handoff}", file=sys.stderr)
            return 1
        handoff = json.loads(args.handoff.read_text(encoding="utf-8-sig"))
        if handoff.get("handoff_status") == "NEEDS_CLARIFICATION":
            print("[FAIL] Handoff is NEEDS_CLARIFICATION — get the user's answers and rebuild it before drafting.", file=sys.stderr)
            return 1
    if args.essays_json.suffix.lower() == ".md":
        try:
            payload = parse_draft(args.essays_json.read_text(encoding="utf-8-sig"), handoff)
        except ValueError as exc:
            print(f"[FAIL] draft format:\n{exc}", file=sys.stderr)
            return 1
        company = str((handoff or {}).get("target_profile", {}).get("company") or payload["document_title"].split(" ")[0] or "draft")
        essays_path = args.essays_json.with_name(re.sub(r'[\\/:*?"<>|\s]', "", company) + "_essays.json")
        essays_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"essays.json -> {essays_path}")
    else:
        payload = json.loads(args.essays_json.read_text(encoding="utf-8-sig"))

    extra_blocklist: list[str] = []
    contradiction_phrases: list[str] = []
    q_forbidden_verbs: dict[int, list[str]] = {}
    source_aliases: dict[str, list[str]] = {k: list(v) for k, v in DEFAULT_SOURCE_ALIASES.items()}
    ev_facts: dict[str, list[str]] = {}
    user_facts: list[dict] = []
    if handoff:
        ev_facts = {
            e["ev_id"]: [str(x) for x in e.get("allowed_facts", [])]
            for e in handoff.get("evidence_registry", []) if "ev_id" in e
        }
        user_facts = handoff.get("unresolved_checks", {}).get("user_confirmed_facts", []) or []
    co_claims: dict[str, str] = {
        c["co_id"]: str(c.get("claim", "")) for c in (handoff or {}).get("company_fact_registry", []) if "co_id" in c
    }
    company_tokens: set[str] = set()
    title_head = str(payload.get("document_title", "")).split()
    if title_head:
        company_tokens.add(title_head[0])
    if handoff:
        tprof = handoff.get("target_profile", {})
        for key in ("company", "site"):
            val = str(tprof.get(key, "") or "")
            for tok in re.split(r"[\s/(),·]+", val):
                tok = re.sub(r"^(?:주식회사|\(주\))", "", tok)
                if len(tok) >= 2 and not re.fullmatch(r"\d+|공장|사업장|캠퍼스|충북|충남|경기|전남|전북|경북|경남", tok):
                    company_tokens.add(tok)
            # '예시공장', '예시2공장', '예시바이오밸리', '예시생산단지' -> '예시'
            company_tokens.update(re.findall(r"([가-힣]{2,})(?:\s*제?\d*\s*공장|바이오밸리|생산단지|캠퍼스|사업장)", val))
        team = str(tprof.get("team_unit", "") or "").split("(")[0].split()
        if team:
            company_tokens.add(team[0])
        for ev in handoff.get("evidence_registry", []):
            org = str(ev.get("source_org", "") or "").strip()
            if org:
                names = [org] + [a for a in ev.get("source_aliases", []) if isinstance(a, str) and a.strip()]
                source_aliases.setdefault(org, [])
                for nm in names:
                    if nm not in source_aliases[org]:
                        source_aliases[org].append(nm)
        gg = handoff.get("global_guardrails", {})
        extra_blocklist.extend(gg.get("site_mismatch_blocklist", []))
        extra_blocklist.extend(gg.get("banned_cliches", []))
        pcore = handoff.get("persona_core", {})
        if not pcore or not pcore.get("core_identity") or len(pcore.get("evidence_anchors", [])) < 2:
            print(
                "[FAIL] Handoff packet missing valid persona_core (core_identity + >=2 evidence_anchors).",
                file=sys.stderr,
            )
            return 1
        contradiction_phrases.extend(pcore.get("contradiction_banned_phrases", []))
        ev_map = {e["ev_id"]: e for e in handoff.get("evidence_registry", []) if "ev_id" in e}
        for qb in handoff.get("question_blueprints", []):
            q_id = qb.get("q_num")
            verbs: set[str] = set()
            for eid in qb.get("assigned_ev_ids", []):
                verbs.update(ev_map.get(eid, {}).get("forbidden_verbs", []))
            q_forbidden_verbs[q_id] = sorted(v for v in verbs if v)

    errors: list[str] = []
    warnings: list[str] = []
    summaries: list[str] = []
    trace_table: list[str] = []
    doc_glue = 0
    doc_settlements: list[str] = []
    doc_label_claims = 0
    doc_paragraphs = 0
    doc_company_endings = 0
    doc_lesson_formulas: list[str] = []
    doc_connectors: dict[str, int] = {}

    questions = payload.get("questions", [])
    if not questions:
        print("[FAIL] No questions found in essays.json.", file=sys.stderr)
        return 1

    blueprints = {qb.get("q_num"): qb for qb in (handoff or {}).get("question_blueprints", [])}
    absent = sorted(set(blueprints) - {q.get("q_num") for q in questions})
    if absent:
        errors.append(f"Planned question(s) Q{absent} have no answer in the draft.")
    ref_text: dict[str, str] = {f"{e}#{i}": f for e, fs in ev_facts.items() for i, f in enumerate(fs, 1)}
    ref_text |= {f"USER#{i}": f"{u.get('fact', '')} {u.get('user_words', '')}" for i, u in enumerate(user_facts, 1)}
    ref_text |= co_claims
    known_numbers = numbers(" ".join(ref_text.values())) | numbers(" ".join(str(q.get("header", "")) for q in questions))
    all_sents: list[tuple[str, int, str, set[str]]] = []

    for q in questions:
        q_num = q.get("q_num")
        paragraphs = [p.strip() for p in q.get("paragraphs", []) if p.strip()]
        full_body = "\n".join(paragraphs)
        clim = q.get("char_limit", {})
        cmax = int(clim.get("max", 0))
        cmin = int(clim.get("min", 0))
        cmode = clim.get("count_mode", "chars_with_spaces")
        cmode = COUNT_MODE_ALIASES.get(cmode, cmode)
        if cmode not in COUNT_MODES:
            errors.append(f"Q{q_num}: unknown count_mode '{cmode}' (use one of {sorted(COUNT_MODES)}).")
        clim["count_mode"] = cmode

        actual = count_length(full_body, cmode)
        if cmax > 0:
            ratio = actual / cmax
            summaries.append(f"Q{q_num}: {actual} / {cmax} ({ratio * 100:.1f}%) [{cmode}]")
            low = max(cmin, int(cmax * args.min_ratio))
            high = int(cmax * args.max_ratio)
            if actual > cmax:
                errors.append(f"Q{q_num}: Length OVERFLOW ({actual} > max {cmax}).")
            elif actual < low and str(q.get("length_waiver", "")).strip():
                # The user chose a shorter answer over inventing content (facts ran out)
                warnings.append(
                    f"Q{q_num}: Length {actual} ({ratio * 100:.1f}%) below {low} — accepted by length_waiver: "
                    f"'{str(q.get('length_waiver'))[:60]}'"
                )
            elif actual < low or actual > high:
                errors.append(
                    f"Q{q_num}: Length {actual} ({ratio * 100:.1f}%) — "
                    f"{f'add {low - actual}+' if actual < low else f'cut {actual - high}+'} to reach {low}..{high} "
                    f"({args.min_ratio * 100:.0f}%~{args.max_ratio * 100:.1f}% of {cmax}). If the attested facts "
                    f"are used up, ask the user for more — never pad with inferred feelings, motives or details."
                )
        else:
            summaries.append(f"Q{q_num}: {actual} [{cmode}]")

        # Lexical & formatting checks
        for term in BLACKLIST_TERMS + extra_blocklist:
            if term and term in full_body:
                errors.append(f"Q{q_num}: Forbidden/blacklisted term detected: '{term}'")

        for verb in q_forbidden_verbs.get(q_num, []):
            if verb in full_body:
                errors.append(f"Q{q_num}: Role-scope forbidden_verb detected: '{verb}'")

        for pat, msg in ENUMERATION_PATTERNS + REDLINE_PATTERNS:
            m = re.search(pat, full_body, flags=re.MULTILINE)
            if m:
                errors.append(f"Q{q_num}: {msg} (matched: '{m.group(0).strip()}')")

        bilingual_hits = BILINGUAL_PAREN_RE.findall(full_body)
        if bilingual_hits:
            errors.append(
                f"Q{q_num}: Redundant Korean-English parenthetical detected (한영 병기 금지): {bilingual_hits}"
            )

        pharma_code_hits = PHARMACOPOEIA_CODE_RE.findall(full_body)
        if pharma_code_hits:
            errors.append(
                f"Q{q_num}: Unnatural pharmacopoeia angle-bracket code in cover letter prose "
                f"(자소서 부적합 표기 금지 — 자연스러운 한글 시험명 사용): {pharma_code_hits}"
            )

        acronym_pile_hits = ACRONYM_PILEUP_RE.findall(full_body)
        if acronym_pile_hits:
            errors.append(
                f"Q{q_num}: 4+ stacked English acronyms in one list (영문 약어 과다 나열 금지): {acronym_pile_hits}"
            )

        pipeline_dump_hits = PIPELINE_DUMP_RE.findall(full_body)
        if pipeline_dump_hits:
            errors.append(
                f"Q{q_num}: Intra-sentence technique/process laundry-list ('~부터 A, B, C까지' 스펙·공정 나열 금지 — "
                f"이력서 명세 대신 핵심 판단·맥락 중심으로 서술): {pipeline_dump_hits}"
            )

        lab_tmi_hits = LAB_REPORT_TMI_RE.findall(full_body)
        if lab_tmi_hits:
            errors.append(
                f"Q{q_num}: Lab-paper minutiae in cover letter prose (플라스미드 코드·시약 모델명·다중 kDa 수치 등 "
                f"논문식 디테일은 경력기술서/포트폴리오로 넘기고 자소서는 맥락 중심으로 서술): {lab_tmi_hits}"
            )

        generic_jd_hit = GENERIC_JD_PARROT_RE.search(full_body)
        if generic_jd_hit:
            errors.append(
                f"Q{q_num}: Applicant-Swap violation — generic JD-parroting sentence anyone could write: "
                f"'{generic_jd_hit.group(0)}'"
            )

        # Paragraph cohesion & anti-laundry-list structural lints
        header = str(q.get("header", ""))
        is_motive_or_plan = bool(MOTIVE_OR_PLAN_HEADER_RE.search(header))
        q_company_endings = 0
        q_sent_lens: list[int] = []
        q_total_sents = 0
        q_reasoning = 0
        cited_in_q: set[str] = set()
        trace_all = q.get("trace")
        trace_ok = isinstance(trace_all, list) and len(trace_all) == len(paragraphs)
        if not trace_ok:
            errors.append(
                f"Q{q_num}: missing or misaligned 'trace' — give one list per paragraph with one ref per sentence "
                f"(EV-xx-yy#n, USER#n, CO-xx, or R for reasoning). Every sentence must name where it comes from."
            )
        for p_idx, para in enumerate(paragraphs, start=1):
            has_subhead = para.lstrip().startswith("[")
            sents = split_sentences(para)
            tag = f"Q{q_num}-P{p_idx}"
            doc_paragraphs += 1
            if len(sents) == 1 and len(para) > 90:
                errors.append(f"{tag}: Single giant run-on sentence paragraph ({len(para)} chars).")

            # --- Zero-Fabrication sentence trace: every sentence names its source ---
            ptrace = trace_all[p_idx - 1] if trace_ok else None
            if trace_ok and (not isinstance(ptrace, list) or len(ptrace) != len(sents)):
                numbered = " | ".join(f"{i}:{s[:18]}" for i, s in enumerate(sents, 1))
                errors.append(
                    f"{tag}: trace has {len(ptrace) if isinstance(ptrace, list) else 0} refs for {len(sents)} sentences "
                    f"(sentences split at '. '): {numbered}"
                )
                ptrace = None
            for i, s in enumerate(sents):
                ref = str(ptrace[i]).strip() if ptrace else ""
                q_total_sents += 1
                risks = [(label, kind, rx.search(s)) for label, kind, rx in CLAIM_RISK_PATTERNS]
                risks = [(label, kind, m) for label, kind, m in risks if m]
                all_sents.append((f"{tag}-S{i + 1}", q_num, s, _bigrams(s)))
                if not ptrace:
                    continue
                refs = parse_refs(ref)
                cited_in_q.update(refs)
                if handoff:
                    # numbers are where invented detail is most damaging: each must be in the cited line(s)
                    allowed = numbers(" ".join(ref_text.get(r, "") for r in refs)) if refs != ["R"] else known_numbers
                    plain = re.sub(r"(?:Annex|ISO|별표)\s*\d+", "", s)
                    for nm in (n for names in source_aliases.values() for n in names):  # '생산9팀' is a name, not a figure
                        plain = plain.replace(nm, "")
                    stray = numbers(plain) - allowed
                    if stray:
                        errors.append(f"{tag}-S{i + 1}: number(s) {sorted(stray)} are not in {ref}: '{s[:50]}...'")
                    outside = sorted({r.split("#")[0] for r in refs if r.startswith("EV-")} - set(blueprints.get(q_num, {}).get("assigned_ev_ids", [])))
                    if outside and q_num in blueprints:
                        errors.append(f"{tag}-S{i + 1}: cites {outside}, which the approved plan did not assign to Q{q_num}.")
                    if refs != ["R"] and not any(r.startswith("CO-") for r in refs):
                        g = _bigrams(s)
                        extra = 1 - len(g & _bigrams(" ".join(ref_text.get(r, "") for r in refs))) / max(1, len(g))
                        if extra > ADDED_SHARE:
                            trace_table.append(f"{tag}-S{i + 1} [{ref} + 덧붙인 표현 {extra:.0%}] {s[:90]}")
                if len(refs) > 1:
                    if len(refs) > 2 or any(not re.match(r"^(EV-|USER#|CO-)", r) for r in refs):
                        errors.append(f"{tag}-S{i + 1}: '{ref}' — join at most two of EV/USER/CO with '+'.")
                        continue
                    for r in refs:
                        if handoff and bigram_overlap(s, ref_text.get(r, "")) < 3:
                            errors.append(f"{tag}-S{i + 1}: sentence does not restate {r}: '{s[:50]}...'")
                    for label, kind, m in risks:
                        has_user = any(r.startswith("USER#") for r in refs)
                        said = any(m.group(0)[:2] in ref_text.get(r, "") for r in refs)
                        if (kind == "user_only" and not has_user) or (kind == "literal" and handoff and not said):
                            errors.append(f"{tag}-S{i + 1}: {label} ('{m.group(0)}') is not in {ref} — needs the user's own answer.")
                    continue
                me, mu, mc = BASIS_EV_RE.match(ref), BASIS_USER_RE.match(ref), BASIS_CO_RE.match(ref)
                if ref == "R":
                    q_reasoning += 1
                    trace_table.append(f"Q{q_num}-P{p_idx}-S{i + 1} [R 추론] {s[:80]}")
                    pa = R_PAST_ACTION_RE.search(s)
                    if pa:
                        errors.append(
                            f"{tag}-S{i + 1}: a reasoning sentence (R) reports a past action ('{pa.group(0)}') — "
                            f"cite the source line (EV/USER) or delete it: '{s[:50]}...'"
                        )
                    for label, kind, m in risks:
                        errors.append(
                            f"{tag}-S{i + 1}: a reasoning sentence (R) states a {label} ('{m.group(0)}') — that is a claim "
                            f"about the applicant, not reasoning. Back it with EV/USER or delete it: '{s[:50]}...'"
                        )
                elif me:
                    facts = ev_facts.get(me.group(1))
                    n = int(me.group(2))
                    if handoff and (facts is None or not (1 <= n <= len(facts))):
                        errors.append(f"{tag}-S{i + 1}: {ref} does not exist in the handoff evidence_registry.")
                        continue
                    if handoff:
                        shared = bigram_overlap(s, facts[n - 1])
                        if shared < 3:
                            errors.append(
                                f"{tag}-S{i + 1}: sentence does not restate {ref} (only {shared} shared word pieces) — "
                                f"cite the fact it actually says, or it is new content: '{s[:50]}...'"
                            )
                    for label, kind, m in risks:
                        if kind == "user_only":
                            errors.append(f"{tag}-S{i + 1}: {label} ('{m.group(0)}') needs the user's own answer (USER#n), not {ref}.")
                        elif kind == "literal" and handoff and m.group(0)[:2] not in facts[n - 1]:
                            errors.append(f"{tag}-S{i + 1}: {ref} does not say '{m.group(0)}' — {label} is not in the source.")
                elif mu:
                    k = int(mu.group(1))
                    if handoff and not (1 <= k <= len(user_facts)):
                        errors.append(f"{tag}-S{i + 1}: {ref} is not in user_confirmed_facts.")
                    elif handoff and bigram_overlap(s, ref_text[ref]) < 3:
                        errors.append(
                            f"{tag}-S{i + 1}: sentence does not restate {ref} ('{ref_text[ref][:40]}') — "
                            f"a USER tag is not a licence for new content: '{s[:50]}...'"
                        )
                    trace_table.append(f"Q{q_num}-P{p_idx}-S{i + 1} [{ref} 사용자 답변] {s[:80]}")
                elif mc:
                    if handoff and mc.group(1) not in co_claims:
                        errors.append(f"{tag}-S{i + 1}: {ref} is not in company_fact_registry.")
                    elif handoff and bigram_overlap(s, co_claims[mc.group(1)]) < 2:
                        errors.append(f"{tag}-S{i + 1}: sentence does not restate {ref}: '{s[:50]}...'")
                else:
                    errors.append(f"{tag}-S{i + 1}: invalid trace ref '{ref}' (use EV-xx-yy#n, USER#n, CO-xx or R).")

            # --- Flow Engine v3: one move per sentence ---
            lens = [len(s) for s in sents]
            q_sent_lens.extend(lens)
            for s in sents:
                if len(s) > SENT_HARD_MAX:
                    errors.append(
                        f"{tag}: sentence of {len(s)} chars (max {SENT_HARD_MAX}) packs several moves — split at the "
                        f"causal joint: '{s[:40]}...'"
                    )
                dots = s.count("·")
                if dots > MIDDOT_SENT_MAX:
                    errors.append(f"{tag}: {dots} '·' in one sentence (compressed bullet list) — keep one short list at most: '{s[:40]}...'")
            if lens and len(lens) >= 2:
                avg = sum(lens) / len(lens)
                if avg > PARA_AVG_FAIL:
                    errors.append(
                        f"{tag}: average sentence length {avg:.0f} chars over {len(lens)} sentences (max {PARA_AVG_FAIL}) — "
                        f"each sentence is carrying a whole mini-story; give one move per sentence (target 45–70)."
                    )
                elif avg > PARA_AVG_WARN:
                    warnings.append(f"{tag}: average sentence length {avg:.0f} chars (target 45–70).")
            body_no_head = re.sub(r"^\[[^\]]+\]\s*", "", para.strip())
            if body_no_head.count("·") > MIDDOT_PARA_WARN:
                warnings.append(f"{tag}: {body_no_head.count('·')} '·' in one paragraph — turn noun lists into verbs or cut items.")

            # --- label glue & settlement formulas ---
            glue_hits = [m.group(0).strip() for m in LABEL_GLUE_RE.finditer(body_no_head)]
            glue_hits += [s.split()[0] for s in sents if SENT_INITIAL_GLUE_RE.search(s)]
            doc_glue += len(glue_hits)
            if len(glue_hits) > GLUE_PARA_MAX:
                errors.append(
                    f"{tag}: demonstrative-label glue {glue_hits} (max {GLUE_PARA_MAX}/paragraph) — pick up the previous "
                    f"sentence by repeating its key noun or with zero subject, not '이 ~은/이처럼/이를 통해'."
                )
            for m in SETTLEMENT_RE.finditer(body_no_head):
                doc_settlements.append(f"{tag}:'{m.group(0)}'")

            # --- one paragraph = one experience (+ at most one supporting clause) ---
            found_sources = sorted(
                org for org, names in source_aliases.items() if any(nm and nm in body_no_head for nm in names)
            )
            if len(found_sources) >= 3:
                errors.append(
                    f"{tag}: {len(found_sources)} different experiences in one paragraph {found_sources} — "
                    f"one scene per paragraph; a second experience only as one supporting clause."
                )
            elif len(found_sources) == 2:
                warnings.append(
                    f"{tag}: 2 experiences {found_sources} — fine only if the second is one supporting clause "
                    f"(career stepping stone), not its own sentence chain."
                )

            # --- endings & openers ---
            for s in sents:
                head = s.split()[0].rstrip(",") if s.split() else ""
                if head in TRACKED_CONNECTORS:
                    doc_connectors[head] = doc_connectors.get(head, 0) + 1
            if sents:
                last = sents[-1]
                if LESSON_FORMULA_RE.search(last):
                    doc_lesson_formulas.append(f"Q{q_num}-P{p_idx}")
                names_company = bool(company_tokens) and any(tok in last for tok in company_tokens)
                promise_landing = (not is_motive_or_plan) and bool(LANDING_END_RE.search(last))
                if names_company or promise_landing:
                    q_company_endings += 1
                    doc_company_endings += 1
                first = sents[0]
                if has_subhead or p_idx == 1:
                    if len(first) > FIRST_SENT_WARN:
                        warnings.append(f"{tag}: opening claim is {len(first)} chars — say how you act in plain words (<= 70).")
                    lc = LABEL_CLAIM_RE.search(first)
                    if lc:
                        doc_label_claims += 1
                        if len(lc.group("label")) > 30:
                            warnings.append(
                                f"{tag}: label-style claim ('[{len(lc.group('label'))}-char noun phrase]이 저의 ~입니다') — "
                                f"state the behaviour instead: '저는 ~하면 ~합니다.'"
                            )

            if sents:
                first_sent = sents[0]
                if PRESS_RELEASE_OPENER_RE.search(first_sent):
                    errors.append(
                        f"Q{q_num}-P{p_idx}: Applicant-Swap violation — paragraph opens with standalone "
                        f"corporate revenue/press-release stats anyone could write: '{first_sent[:45]}...'"
                    )
                if (has_subhead or p_idx == 1) and not DEDUCTIVE_CLAIM_HINT_RE.search(first_sent):
                    if NON_DEDUCTIVE_STORY_RE.search(first_sent) or CHRONO_COMPANY_OPENER_RE.search(first_sent):
                        errors.append(
                            f"Q{q_num}-P{p_idx}: Non-deductive (미괄식) opener after subheading — state the "
                            f"core strength/claim in Sentence 1 before chronological background: '{first_sent[:48]}...'"
                        )

            conj_hits = [s.split()[0] for s in sents if INITIAL_CONJUNCTION_RE.search(s)]
            if len(conj_hits) >= 2:
                errors.append(
                    f"Q{q_num}-P{p_idx}: Conjunction crutch detected — {len(conj_hits)} sentences start with "
                    f"connective adverbs {conj_hits} (max 1 per paragraph; use Given-to-New hooks instead)."
                )

            purpose_hits = sum(1 for s in sents if PURPOSE_TEMPLATE_RE.search(s))
            if purpose_hits >= 3:
                errors.append(
                    f"Q{q_num}-P{p_idx}: Bullet-to-prose monotony — {purpose_hits} sentences repeat "
                    f"'~하려고/~하고자 ~했습니다.' template in one paragraph."
                )

            # Consecutive uniform '~했습니다.' ending streak check (4+ in a row)
            streak = 0
            for s in sents:
                if s.endswith("했습니다."):
                    streak += 1
                    if streak >= 4:
                        errors.append(
                            f"Q{q_num}-P{p_idx}: 4+ consecutive '~했습니다.' sentence endings — vary predicate "
                            f"(다른 동사, '~였습니다', 현재형 원칙) or fuse two clauses with a causal ending."
                        )
                        break
                else:
                    streak = 0

            dx_hits = sum(1 for mk in DX_TOOL_MARKERS if re.search(mk, para))
            if dx_hits >= 3:
                errors.append(
                    f"Q{q_num}-P{p_idx}: DX laundry-list violation — {dx_hits} distinct DX tools crammed into "
                    f"one paragraph (focus deeply on 1 representative tool)."
                )

        if trace_ok and q_total_sents and q_reasoning / q_total_sents > REASONING_MAX_RATIO:
            errors.append(
                f"Q{q_num}: {q_reasoning}/{q_total_sents} sentences are the writer's reasoning (R) — max "
                f"{int(REASONING_MAX_RATIO * 100)}%. The answer is being filled with interpretation; ask the user for "
                f"more facts or shorten it (length_waiver)."
            )
        for dm in blueprints.get(q_num, {}).get("demand_map", []) if trace_ok else []:
            basis = dm.get("basis")
            refs = basis if isinstance(basis, list) else [basis]
            if not any(str(r) in cited_in_q for r in refs):
                errors.append(f"Q{q_num}: the prompt asks for 「{dm.get('demand')}」 but no sentence cites its planned basis {refs} — answer it.")
        landing_cap = 2 if is_motive_or_plan else 1
        if q_company_endings > landing_cap:
            errors.append(
                f"Q{q_num}: {q_company_endings} paragraphs end on a company/site landing or a promise (max {landing_cap}) — "
                f"each such ending closes the paragraph and the next one has to start over; end episode "
                f"paragraphs on how you work now."
            )
        if q_sent_lens:
            summaries.append(
                f"   flow Q{q_num}: {len(q_sent_lens)} sentences, avg {sum(q_sent_lens) / len(q_sent_lens):.0f} chars, "
                f"longest {max(q_sent_lens)}"
            )

    # Same sentence in two answers, or carried over from an essay for another company
    for a in range(len(all_sents)):
        for b in range(a + 1, len(all_sents)):
            if all_sents[a][1] != all_sents[b][1] and dice(all_sents[a][3], all_sents[b][3]) >= DUP_FAIL:
                errors.append(f"{all_sents[a][0]} and {all_sents[b][0]} are nearly the same sentence — say it once: '{all_sents[a][2][:45]}...'")
    if not args.no_prior:
        company_name = str((handoff or {}).get("target_profile", {}).get("company") or title_head[0] if title_head else "")
        prior = [(f, s, _bigrams(s)) for f, s in prior_sentences(company_name)] if company_name else []
        reused = [(t, f, s) for t, _, s, g in all_sents if len(s) > 25 for f, _, pg in prior if dice(g, pg) >= DUP_FAIL]
        for t, f, s in reused[:5]:
            warnings.append(f"{t}: almost identical to the {f} essay — rephrase for this company: '{s[:45]}...'")

    # Whole-document flow checks
    if doc_glue > GLUE_DOC_MAX:
        errors.append(
            f"Document: {doc_glue} demonstrative-label glue phrases (max {GLUE_DOC_MAX}) — '이 습관은/이 역량은/이처럼/"
            f"이를 통해' is the cheapest link and a strong AI tell."
        )
    if len(doc_settlements) >= 2:
        errors.append(
            f"Document: settlement formulas {doc_settlements} ('~로 이어졌습니다/직결/맞닿아 있습니다/기반이 됩니다') — "
            f"write the actual path or a plain statement; max 1 per document."
        )
    elif doc_settlements:
        warnings.append(f"Document: settlement formula {doc_settlements} — prefer the concrete path.")
    # v3 over-correction guards: the fixes themselves must not become a new template
    if len(doc_lesson_formulas) >= 3:
        warnings.append(
            f"Document: {len(doc_lesson_formulas)} paragraphs close with the same lesson formula "
            f"('그 뒤로 저는/지금도/이 일을 하며…') {doc_lesson_formulas} — keep it in at most 2; end others on "
            f"the result or a concrete line."
        )
    for conn, n in sorted(doc_connectors.items(), key=lambda kv: -kv[1]):
        if n >= 6:
            warnings.append(f"Document: sentence-initial '{conn}' used {n} times — vary the link (ending, content hook).")
    if doc_label_claims >= 3:
        warnings.append(
            f"Document: {doc_label_claims} openers use '~이 저의 강점/역량입니다' — vary; lead with the behaviour."
        )
    if doc_paragraphs >= 4 and doc_company_endings / doc_paragraphs > 0.5:
        errors.append(
            f"Document: {doc_company_endings}/{doc_paragraphs} paragraphs end on a company/site landing or a promise — "
            f"keep company links to the paragraphs the plan marked company_link."
        )

    print("=== Character Count Summary ===")
    for line in summaries:
        print(" ", line)
    if not handoff:
        warnings.append("No --handoff given: trace references (EV/USER/CO) could not be checked against sources.")
    if trace_table:
        print("\n=== Sentences not taken from source files (show to the user for confirmation) ===")
        for line in trace_table:
            print(f"  {line}")
    if warnings:
        print("\n=== Flow Warnings (fix, or justify each one in the chat output) ===")
        for w in warnings:
            print(f"[WARN] {w}")

    # Whole-document Gate 9 cross-prompt contradiction checks
    q_bodies: dict[int, str] = {
        int(q.get("q_num", idx + 1)): "\n".join(p.strip() for p in q.get("paragraphs", []) if p.strip())
        for idx, q in enumerate(questions)
    }
    for phrase in contradiction_phrases:
        if phrase:
            hit_qs = [qn for qn, body in q_bodies.items() if phrase in body]
            if hit_qs:
                errors.append(
                    f"Gate 9 Persona Contradiction: banned contradiction phrase '{phrase}' found in Q{hit_qs}."
                )

    for pole_a_re, pole_b_re, label in CROSS_PROMPT_POLARITY_PAIRS:
        qs_a = [qn for qn, body in q_bodies.items() if pole_a_re.search(body)]
        qs_b = [qn for qn, body in q_bodies.items() if pole_b_re.search(body)]
        if qs_a and qs_b:
            errors.append(
                f"Gate 9 Cross-Prompt Contradiction ({label}): Q{qs_a} vs Q{qs_b}."
            )

    if errors:
        print("\n=== Validation & Cohesion Errors ===", file=sys.stderr)
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        print(f"\n{len(errors)} error(s). Edit only the named lines, then re-run.", file=sys.stderr)
        return 1

    if not args.out:
        print("\n[PASS] All checks passed (no --out: .docx not built).")
        return 0
    out = safe_out_path(args.out)
    if out != args.out:
        print(f"[INFO] {args.out.name} already exists and may be the submitted copy → saving as {out.name}")
    build_clean_docx(payload.get("document_title", "자기소개서"), questions, out)
    mark_built(out)
    print(f"\n[PASS] All checks passed. Generated clean .docx -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
