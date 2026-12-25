"""새 버전 알림과 받기를 가짜 GitHub로 확인한다(네트워크를 쓰지 않음): python -I tests/test_updates.py"""
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import tempfile
import time
import zipfile

SRC = pathlib.Path(__file__).resolve().parent.parent / "skills/jss-prep/scripts/updates.py"
spec = importlib.util.spec_from_file_location("updates", SRC)
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)
os.environ.pop("NO_UPDATE_NOTIFIER", None)

tmp = pathlib.Path(tempfile.mkdtemp())
u.HERE, u.CLONE, u.CHECKED = tmp / "code", tmp / "none", tmp / "code" / ".update_check"
u.PLACES = [("scripts/*.py", tmp / "code"), ("skill/*", tmp / "skill"), ("skill/*", tmp / "not-installed")]
u.VERSION = "1.0.0"
OLD = {"skill/same.md": b"k1\n", "scripts/a.py": b"a1\n", "scripts/updates.py": b"u1\n", "scripts/install.sh": b"x", "skill/SKILL.md": b"s1\n", "skill/ref/t.md": b"t1\n"}
NEW = {"skill/same.md": b"k1\n", "scripts/a.py": b"a2\n", "scripts/updates.py": b"u2\n", "scripts/install.sh": b"y", "scripts/b.py": b"b2\n", "skill/SKILL.md": b"s2\n", "skill/ref/t.md": b"t2\n"}
latest, asked = "v1.1.0", []


def fetch(url, timeout):
    asked.append(url)
    if url.startswith("https://api.github.com/"):
        return json.dumps({"tag_name": latest}).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in (NEW if url.endswith("v1.1.0.zip") else OLD).items():
            z.writestr("repo-1/" + name, data)
    return buf.getvalue()


def said(fn):
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)
    with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
        fn()
    return out.buffer.getvalue().decode()


def install(**changed):
    for name, data in OLD.items():
        if name != "scripts/install.sh":
            f = tmp / name.replace("scripts/", "code/")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(changed.get(f.stem, data.replace(b"\n", b"\r\n")))  # Windows에서 받은 파일은 줄바꿈이 다르다


def read(name):
    return (tmp / name).read_bytes().replace(b"\r\n", b"\n")


u.fetch = fetch
install()

# 새 버전이면 한 번 알리고, 하루 안에는 다시 묻지 않는다
assert "v1.1.0" in said(u.notice) and len(asked) == 1
assert said(u.notice) == "" and len(asked) == 1
os.utime(u.CHECKED, (time.time() - 90000,) * 2)
assert "v1.1.0" in said(u.notice) and len(asked) == 2

# 꺼 두면 묻지 않는다. 같은 버전, 옛 버전, 이상한 태그, 끊긴 인터넷에서는 조용하다
u.CHECKED.unlink()
os.environ["NO_UPDATE_NOTIFIER"] = "1"
assert said(u.notice) == "" and len(asked) == 2
del os.environ["NO_UPDATE_NOTIFIER"]
for latest in ("v1.0.0", "v0.9.9", "v7-final", "v1.1.0; rm"):
    u.CHECKED.unlink(missing_ok=True)
    assert said(u.notice) == "", latest
u.CHECKED.unlink()
u.fetch = lambda *a: (_ for _ in ()).throw(OSError("offline"))
assert said(u.notice) == ""
u.fetch, latest = fetch, "v1.1.0"

# 고친 코드가 있으면 아무것도 바꾸지 않는다
install(a=b"mine")
assert "a.py" in said(u.update) and read("code/a.py") == b"mine" and read("skill/SKILL.md") == b"s1\n"

# 고친 문서는 그대로 두고 새 내용을 옆에 둔다. 나머지는 새 버전이 된다. 설치하지 않은 곳은 만들지 않는다
install(t=b"mine", same=b"mine")
assert "t.md" in said(u.update)
assert read("skill/same.md") == b"mine" and not (tmp / "skill/same.md.new").exists()  # 새 버전에서 안 바뀐 문서
assert read("skill/ref/t.md") == b"mine" and read("skill/ref/t.md.new") == b"t2\n"
assert [read(f) for f in ("code/a.py", "code/b.py", "code/updates.py", "skill/SKILL.md")] == [b"a2\n", b"b2\n", b"u2\n", b"s2\n"]
assert not (tmp / "not-installed").exists() and not (tmp / "code/install.sh").exists()

print("OK")
