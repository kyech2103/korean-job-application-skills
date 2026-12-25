#!/usr/bin/env python3
"""jss-prep step 1 in one command: sources, prompts, posting images, evidence menu.

    python jss_collect.py <기업명> --out <작업폴더> [--prompts <file>] [--source <name>=<export.md>]
    python jss_collect.py --sources-only          # just refresh + verify the source cache

Writes <out>/collect.json (question skeleton for build_handoff.py) and prints everything the
planner needs in one compact block. Source texts are cached in JSS_HOME/cache as plain text; the
evidence bank's quotes are re-checked against them on every run.
"""
import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import zipfile
from html import unescape
from pathlib import Path

import jss_config

CONFIG = jss_config.load()
CACHE, BANK = jss_config.CACHE, jss_config.BANK
POSTINGS = jss_config.path(CONFIG, "postings_dir")
SOURCES = jss_config.path(CONFIG, "sources_dir")
CONFIRMED = CONFIG.get("confirmed_facts", "경험_사용자확인_사실.md")
FILES = CONFIG.get("sources", [])       # .docx / .md / .txt names inside sources_dir
GDOCS = CONFIG.get("gdocs", {})         # optional: {"<cache name>.md": "<Google Doc id>"}, needs the gdocs CLI
GDOCS_CMD = CONFIG.get("gdocs_cmd", "gdocs")


def squash(s: str) -> str:
    """Whitespace/markdown/punctuation-insensitive form used for quote matching."""
    return re.sub(r"[\s\\*`_\-→➔>|:~]+", "", s).lower()


def docx_text(p: Path) -> str:
    xml = zipfile.ZipFile(p).read("word/document.xml").decode("utf-8")
    paras = ("".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", x)) for x in xml.split("</w:p>"))
    return "\n".join(unescape(x) for x in paras if x.strip())


def refresh_sources(given: dict[str, Path], notes: list[str]) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        src, dst = SOURCES / name, CACHE / (name + ".txt" if name.endswith(".docx") else name)
        try:
            if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime:
                dst.write_text(docx_text(src) if name.endswith(".docx") else src.read_text(encoding="utf-8-sig"), encoding="utf-8")
        except OSError as e:
            notes.append(f"{name}: 읽기 실패({e.__class__.__name__}) — " + ("캐시 사용" if dst.exists() else "캐시도 없음"))
    for name, doc_id in GDOCS.items():
        dst = CACHE / name
        if given.get(name):
            if given[name].resolve() != dst.resolve():
                shutil.copyfile(given[name], dst)
            continue
        if dst.exists() and dt.datetime.now().timestamp() - dst.stat().st_mtime < 12 * 3600:
            continue
        tmp = CACHE / (name + ".new")
        tmp.unlink(missing_ok=True)
        err = ""
        try:
            r = subprocess.run([str(GDOCS_CMD), "readonly", "export", doc_id, "--format", "md", "-o", str(tmp)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            err = (r.stderr or r.stdout).strip().splitlines()[-1:] or [""]
            err = err[0][:120]
        except (OSError, subprocess.TimeoutExpired) as e:
            err = e.__class__.__name__
        if tmp.exists() and tmp.stat().st_size > 500:
            tmp.replace(dst)
        else:
            tmp.unlink(missing_ok=True)
            age = f"{dt.date.fromtimestamp(dst.stat().st_mtime)} 사본 사용" if dst.exists() else "사본 없음 — 진행 금지"
            notes.append(f"{name}: 내보내기 실패({err}) → {age}. 최신본이 필요하면 문서를 md로 받아 --source {name}=<파일>로 재실행")
    src = SOURCES / CONFIRMED
    try:
        if src.exists():
            shutil.copyfile(src, CACHE / CONFIRMED)
    except OSError:
        notes.append(f"{CONFIRMED}: 읽기 실패")


def load_corpus() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8-sig") for p in sorted(CACHE.glob("*")) if p.suffix in (".md", ".txt")}


def check_bank(corpus: dict[str, str]) -> list[str]:
    blob = {k: squash(v) for k, v in corpus.items()}
    bad = []
    for ev in json.loads(jss_config.require_bank().read_text(encoding="utf-8"))["evidence"]:
        for i, f in enumerate(ev["facts"], 1):
            quotes = f["quote"] if isinstance(f["quote"], list) else [f["quote"]]
            if not all(any(squash(q) in t for t in blob.values()) for q in quotes):
                bad.append(f"{ev['ev_id']}#{i}")
    return bad


def said_lines(text: str) -> list[dict]:
    """'- [2026-12-23] 경험 | 항목 | "말 그대로"' -> what the applicant has said, in file order (USER#n)."""
    rows = re.findall(r'^- \[([\d-]+)\]\s*([^|]+)\|([^|]+)\|\s*"(.+)"\s*$', text, re.M)
    return [{"date": d, "about": a.strip(), "item": i.strip(), "words": w.strip()} for d, a, i, w in rows]


def norm_company(s: str) -> str:
    return re.sub(r"\(주\)|㈜|주식회사|[\s._-]", "", s).lower()


def find_company(name: str) -> Path | None:
    want = norm_company(name)
    dirs = [d for d in POSTINGS.iterdir() if d.is_dir()] if POSTINGS else []
    exact = [d for d in dirs if norm_company(d.name) == want]
    part = [d for d in dirs if want in norm_company(d.name) or norm_company(d.name) in want]
    return (exact or part or [None])[0]


def parse_prompts(text: str) -> tuple[dict, list[dict]]:
    head = dict(re.findall(r"^(기업/공고|지원직무|접수마감|수집일):\s*(.+)$", text, re.M))
    qs = []
    for m in re.finditer(r"^(\d+)\.[ \t]+([\s\S]+?)\n((?:[ \t]+-.*(?:\n|$))+)", text, re.M):
        n, prompt, meta = int(m.group(1)), re.sub(r"\s+", " ", m.group(2)).strip(), m.group(3)
        limit = re.search(r"분량 제한:\s*(.+)", meta)
        limit = limit.group(1) if limit else ""
        nums = lambda pat: (int(x.group(1).replace(",", "")) if (x := re.search(pat, limit)) else 0)
        cmax, cmin = nums(r"최대\s*([\d,]+)"), nums(r"최소\s*([\d,]+)")
        if re.search(r"바이트|byte", limit, re.I):
            mode = "bytes_utf8" if re.search(r"utf", limit, re.I) else "bytes_euckr"
        else:
            mode = "chars_no_spaces" if re.search(r"공백\s*(?:제외|미포함)", limit) else "chars_with_spaces"
        free = not cmax or "제한 표기 없음" in limit
        qs.append({"n": n, "prompt": prompt, "required": "필수 여부: 필수" in meta, "limit_text": limit.strip(),
                   "min": cmin, "max": 800 if free else cmax, "mode": mode, "free_length": free})
    return head, qs


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("company", nargs="?")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--prompts", type=Path, help="자소서_문항.txt when it is not in the company folder")
    ap.add_argument("--source", action="append", default=[], metavar="NAME=FILE", help="use this local export for a gdocs source")
    ap.add_argument("--sources-only", action="store_true")
    a = ap.parse_args()
    notes: list[str] = []
    refresh_sources({k: Path(v) for k, v in (x.split("=", 1) for x in a.source)}, notes)
    corpus = load_corpus()
    stale = check_bank(corpus)
    if not corpus:
        print("[FAIL] 소스 문서가 하나도 없음 — config.json의 sources_dir/sources 확인. " + " / ".join(notes))
        return 1
    if stale:
        notes.append(f"근거 은행의 원문이 소스에서 사라짐/변경됨 {stale} — 이 줄은 쓰지 말고 소스를 확인해 evidence_bank.json 갱신")
    if a.sources_only:
        print(f"[{'WARN' if stale else 'PASS'}] 소스 {len(corpus)}개 · 근거 은행 원문 대조 {'실패 ' + str(stale) if stale else '전부 일치'}")
        for n in notes:
            print("  !", n)
        return 1 if stale else 0
    if not a.company or not a.out:
        ap.error("company and --out are required")

    folder = None
    try:
        folder = find_company(a.company)
    except OSError as e:
        notes.append(f"공고 폴더 접근 실패({e.__class__.__name__})")
    pfile = a.prompts or (folder / "자소서_문항.txt" if folder else None)
    head, qs = parse_prompts(pfile.read_text(encoding="utf-8-sig")) if pfile and pfile.exists() else ({}, [])
    images = sorted(str(p) for p in folder.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".pdf")) if folder else []
    for i in [i for i in images if not Path(i).read_bytes()[:4].startswith((b"\x89PNG", b"\xff\xd8", b"%PDF"))]:
        images.remove(i)
        notes.append(f"{Path(i).name}: 이름만 이미지이고 내용은 이미지가 아님 → 공고를 다시 받는다. 담당업무를 짐작하지 않는다")
    a.out.mkdir(parents=True, exist_ok=True)
    said = said_lines(corpus.get(CONFIRMED, ""))
    out = a.out / "collect.json"
    out.write_text(json.dumps({"company": folder.name if folder else a.company, "folder": str(folder or ""), "head": head,
                               "questions": qs, "said": said, "images": images}, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"# {folder.name if folder else a.company} — {head.get('지원직무', '직무 미확인')} / 마감 {head.get('접수마감', '?')}")
    if not folder:
        notes.append("일치하는 공고 폴더 없음 — 공고는 채팅/웹에서 확보")
    if not qs:
        notes.append("자소서_문항.txt 없음 또는 형식 불일치 → 문항·분량을 사용자에게 확인")
    print("\n## 문항")
    for q in qs:
        lim = f"제한 없음 → 기준 {q['max']}자(plan의 max로 조정)" if q["free_length"] else f"max {q['max']} {q['mode']}"
        print(f"Q{q['n']} [{'필수' if q['required'] else '선택'} · {lim}] {q['prompt']}")
    print("\n## 공고 이미지 (직접 열어 직무·사업장·우대사항 확인)")
    for p in images or ["없음"]:
        print("-", p)
    print("\n## 근거 은행 (plan에는 EV-ID#번호만 쓴다)")
    for ev in json.loads(jss_config.require_bank().read_text(encoding="utf-8"))["evidence"]:
        print(f"{ev['ev_id']} [{ev['exp_category']}/{ev['role_scope']}] {ev['title_ko']}" + (f" ※{ev['gmp_translation_note']}" if ev["gmp_translation_note"] else ""))
        for i, f in enumerate(ev["facts"], 1):
            print(f"  #{i} {f['fact']}" + (" [STALE]" if f"{ev['ev_id']}#{i}" in stale else ""))
    print("\n## 본인이 전에 한 말 (이유, 하고 싶은 일, 느낀 점은 여기서 먼저 찾는다. 다시 묻지 않는다)")
    for i, s in enumerate(said, 1):
        print(f"USER#{i} [{s['about']} / {s['item']}] {s['words']}")
    if not said:
        print("없음")
    if notes:
        print("\n## 주의")
        for n in notes:
            print("!", n)
    print(f"\n저장: {out}")
    return 0


if __name__ == "__main__":
    import updates
    try:
        sys.exit(main())
    finally:
        updates.notice()
