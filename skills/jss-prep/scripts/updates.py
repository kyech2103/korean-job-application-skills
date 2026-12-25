"""새 정식 버전이 나왔는지 하루 한 번 GitHub에 묻는다. 버전 번호를 물을 뿐, 다른 내용은 보내지 않는다.

  python updates.py      새 버전 받기. 직접 고친 파일은 덮어쓰지 않는다

알림 끄기: 환경 변수 NO_UPDATE_NOTIFIER=1
"""
import io
import json
import os
import re
import sys
import time
import zipfile
from fnmatch import fnmatch
from pathlib import Path
from urllib.request import urlopen

REPO = "kyech2103/korean-job-application-skills"
VERSION = "1.0.0"  # 정식 버전을 낼 때 태그와 같은 숫자로 올린다
HERE = Path(__file__).resolve().parent
CLONE = HERE.parents[2]
# 저장소의 파일 → 설치된 폴더(세 스킬이 나란히 있는 곳). 개인 자료(~/.jss)는 건드리지 않는다
PLACES = [("skills/*", HERE.parents[1])]
CHECKED = HERE / ".update_check"  # 마지막으로 물어본 시각(파일 수정 시각)
CODE = (".py", ".mjs")


def fetch(url: str, timeout: float) -> bytes:
    with urlopen(url, timeout=timeout) as r:
        return r.read()


def number(tag: str) -> tuple:
    return tuple(map(int, tag.removeprefix("v").split(".")))


def newer(timeout: float) -> str:
    """지금보다 새 정식 버전의 태그. 없으면 빈 문자열."""
    tag = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/latest", timeout))["tag_name"]
    return tag if re.fullmatch(r"v\d{1,4}\.\d{1,4}\.\d{1,4}", tag) and number(tag) > number(VERSION) else ""


def notice() -> None:
    """할 일을 마친 뒤 부른다. 확인하지 못해도 원래 일에는 영향을 주지 않는다."""
    try:
        if os.environ.get("NO_UPDATE_NOTIFIER") or CHECKED.exists() and abs(time.time() - CHECKED.stat().st_mtime) < 86400:
            return
        CHECKED.touch()
        tag = newer(3)
        if tag:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
            python = "python" if os.name == "nt" else "python3"
            print(f"\n[UPDATE] 새 버전이 나왔습니다: {tag} (지금 v{VERSION}). 바뀐 점: https://github.com/{REPO}/releases/latest\n"
                  f'[UPDATE] 받는 명령: {python} "{HERE / "updates.py"}"', file=sys.stderr)
    except Exception:
        pass


def contents(tag: str) -> dict:
    """그 버전의 파일들. {저장소 안 경로: 내용}"""
    with zipfile.ZipFile(io.BytesIO(fetch(f"https://github.com/{REPO}/archive/refs/tags/{tag}.zip", 60))) as z:
        return {n.split("/", 1)[1]: z.read(n) for n in z.namelist() if not n.endswith("/")}


def same(a: bytes, b: bytes) -> bool:
    return a.replace(b"\r\n", b"\n") == b.replace(b"\r\n", b"\n")


def update() -> int:
    if (CLONE / "tests" / "test_updates.py").exists():
        print("저장소를 내려받은 폴더입니다. 여기서는 git pull로 받고, 설치한 폴더의 updates.py를 실행하세요.")
        return 1
    tag = newer(20)
    if not tag:
        print(f"지금 쓰는 v{VERSION}이 최신입니다.")
        return 0
    old, new = contents(f"v{VERSION}"), contents(tag)
    write, edited = [], []
    for pattern, folder in PLACES:
        for name, data in new.items():
            dest = folder / name[pattern.index("*"):]
            if not fnmatch(name, pattern) or not folder.is_dir() or dest.exists() and same(dest.read_bytes(), data):
                continue
            untouched = not dest.exists() or name in old and same(dest.read_bytes(), old[name])
            if untouched:
                write.append((dest, data))
            elif dest.suffix in CODE or not same(old.get(name, b""), data):  # 이번 버전에서 바뀌지 않은 문서는 알릴 것이 없다
                edited.append((dest, data))
    code = [str(d) for d, _ in edited if d.suffix in CODE]
    if code:  # 고친 코드와 새 코드를 섞으면 고장 날 수 있으므로 아무것도 바꾸지 않는다
        print("직접 고친 코드가 있어서 아무것도 바꾸지 않았습니다. 고친 내용을 따로 보관하고 설치를 다시 하세요:\n  " + "\n  ".join(code))
        return 1
    write += [(d.with_name(d.name + ".new"), data) for d, data in edited]
    write.sort(key=lambda x: x[0].name == "updates.py")  # 중간에 끊기면 다시 받을 수 있게 버전이 적힌 파일을 마지막에 쓴다
    for dest, data in write:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    print(f"v{VERSION} → {tag} 받았습니다. 바뀐 점: https://github.com/{REPO}/releases/tag/{tag}")
    if edited:
        print("직접 고친 문서는 그대로 두고, 새 내용을 옆에 .new 파일로 넣었습니다. 비교해서 합치세요:\n  " + "\n  ".join(str(d) for d, _ in edited))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(update())
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        sys.exit(f"새 버전을 받지 못했습니다: {e}")
