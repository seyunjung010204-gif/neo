"""작업 체크포인트 (Cursor·Replit처럼 '이 시점으로 되돌리기').

작업 폴더마다 앱 안에 숨은 git 저장소(checkpoints/<id>.git)를 따로 두고, 요청 전·후로 스냅샷을 찍는다.
사용자 폴더 안의 .git 은 건드리지 않는다. 되돌릴 때 새로 생긴 파일은 지우지 않고 backups/ 로 옮긴다.
"""
import hashlib, json, os, shutil, subprocess, time
from pathlib import Path

APP = Path(__file__).resolve().parent
import osutil
CP = osutil.DATA / "checkpoints"
BACKUP = osutil.DATA / "backups"
REG = CP / "registry.json"
HOME = Path.home()

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next", ".cache", ".idea", ".mypy_cache",
             ".pytest_cache", "dist", "build", ".DS_Store"}
MAX_FILES, MAX_FILE_MB, MAX_TOTAL_MB = 4000, 20, 400


def wid(work):
    return hashlib.sha1(str(Path(work).resolve()).encode()).hexdigest()[:12]


def _reg():
    try:
        return json.loads(REG.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return {}


def work_of(w):
    """체크포인트 id → 작업 폴더 경로 (등록된 것만)."""
    p = _reg().get(w)
    return Path(p) if p and Path(p).is_dir() else None


def _git(work, *args, check=True):
    gd = CP / f"{wid(work)}.git"
    env = dict(os.environ, GIT_DIR=str(gd), GIT_WORK_TREE=str(work), GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(["git", "-c", "user.name=NEO", "-c", "user.email=neo@local", "-c", "core.quotepath=false",
                        "-c", "core.autocrlf=false", *args], cwd=str(work), env=env, capture_output=True, text=True, timeout=60, **osutil.no_window())
    if check and r.returncode:
        raise RuntimeError(r.stderr.strip()[:300])
    return r.stdout


def _eligible(work):
    work = Path(work).resolve()
    if not work.is_dir() or work in (HOME, Path("/")) or not str(work).startswith(str(HOME)):
        return False
    n, total, big = 0, 0, []
    for root, dirs, files in os.walk(work):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".studio")]
        for f in files:
            p = Path(root) / f
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            n += 1
            total += sz
            if sz > MAX_FILE_MB * 1e6:
                big.append(str(p.relative_to(work)))
            if n > MAX_FILES or total > MAX_TOTAL_MB * 1e6:
                return False
    return big


def create(work, msg):
    """스냅샷을 찍고 커밋 id 를 돌려준다. 폴더가 너무 크거나 홈 전체면 None."""
    try:
        work = Path(work).resolve()
        big = _eligible(work)
        if big is False:
            return None
        gd = CP / f"{wid(work)}.git"
        if not gd.exists():
            CP.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "-q", "--bare", str(gd)], check=True, capture_output=True, **osutil.no_window())
            r = _reg()
            r[wid(work)] = str(work)
            REG.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        ex = gd / "info" / "exclude"
        ex.parent.mkdir(exist_ok=True)
        ex.write_text("\n".join([f"{d}/" for d in SKIP_DIRS] + [".studio_*", ".DS_Store"] + ["/" + b for b in big]) + "\n", encoding="utf-8")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "--allow-empty", "--no-verify", "-m", msg[:200])
        return _git(work, "rev-parse", "HEAD").strip()
    except Exception:
        return None


def stats(work, a, b):
    """a→b 사이 바뀐 파일 [{path, add, del, status}]"""
    out = []
    try:
        st = dict(l.split("\t", 1)[::-1] for l in _git(work, "diff", "--name-status", "--no-renames", a, b).splitlines() if "\t" in l)
        for l in _git(work, "diff", "--numstat", "--no-renames", a, b).splitlines():
            ad, de, path = l.split("\t", 2)
            out.append({"path": path, "add": int(ad) if ad.isdigit() else None, "del": int(de) if de.isdigit() else None,
                        "status": {"A": "new", "D": "deleted"}.get(st.get(path, "M"), "modified")})
    except Exception:
        pass
    return out


def diff(work, a, b, path=None, limit=200_000):
    try:
        return _git(work, "diff", "--no-renames", "-U3", a, b, *(["--", path] if path else []))[:limit]
    except Exception as e:
        return f"(변경 내용을 읽지 못했습니다: {e})"


def restore(work, target):
    """target 시점으로 되돌린다. 지금 상태를 먼저 저장(되돌리기 취소용)하고, 그 뒤에 생긴 파일은 backups/로 옮긴다."""
    work = Path(work).resolve()
    _git(work, "cat-file", "-e", target + "^{commit}")
    cur = create(work, "되돌리기 직전 자동 저장")
    if not cur:
        raise RuntimeError("지금 상태를 저장하지 못해 되돌리지 않았습니다")
    added = [l for l in _git(work, "diff", "--name-only", "--no-renames", "--diff-filter=A", target, cur).splitlines() if l]
    moved_to = BACKUP / time.strftime("%Y-%m-%d") / time.strftime("되돌리기_%H%M%S")
    for rel in added:
        src = work / rel
        if src.exists():
            dst = moved_to / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
    if _git(work, "ls-tree", "-r", "--name-only", target).strip():
        _git(work, "checkout", target, "--", ".")
    return {"undo": cur, "moved": added, "moved_to": str(moved_to) if added else ""}
