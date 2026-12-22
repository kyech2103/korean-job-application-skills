"""Applicant-specific settings. Everything personal lives in JSS_HOME (default ~/.jss), outside the skill folder."""
import json
import os
import sys
from pathlib import Path

HOME = Path(os.environ.get("JSS_HOME") or Path.home() / ".jss")
CACHE = HOME / "cache"
BANK = HOME / "evidence_bank.json"


def load() -> dict:
    f = HOME / "config.json"
    return json.loads(f.read_text(encoding="utf-8-sig")) if f.exists() else {}


def path(cfg: dict, key: str) -> Path | None:
    """A folder from config.json; relative paths are relative to JSS_HOME."""
    v = cfg.get(key)
    return HOME / Path(v).expanduser() if v else None


def redlines(cfg: dict) -> list[tuple[str, str]]:
    """[{"pattern": regex, "message": why}] -> claims the applicant has ruled out for good."""
    return [(r["pattern"], f"레드라인: {r['message']}") for r in cfg.get("redlines", [])]


def require_bank() -> Path:
    if not BANK.exists():
        sys.exit(f"[FAIL] {BANK} 없음 — examples/jss_home을 복사해 본인 내용으로 채우기 (README '설정')")
    return BANK
