"""자동 업데이트 — GitHub 최신 릴리스의 코드 묶음(neo-update.zip)을 받아 사용자 폴더에 새 버전으로 풀어 둔다.
다음 실행(또는 '다시 시작')부터 실행기가 가장 새 버전 폴더의 코드를 쓴다. 파이썬 패키지가 바뀐 업데이트는 설치 파일로 안내한다."""
import hashlib, json, re, shutil, threading, time, urllib.request, zipfile
from pathlib import Path

import osutil

APP = osutil.APP
VERSIONS = osutil.DATA / "app_versions"
STATE = {"checking": False, "latest": None, "ready": None, "error": "", "need_installer": False, "url": "", "checked": 0}


def _file_version():
    try:
        return (APP / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except Exception:
        return "0.0.0"


_STARTED = _file_version()


def version():
    """지금 실행 중인 코드의 버전 (서버를 켤 때 읽은 값). 파일만 바뀌고 서버는 옛 코드인 경우를 실행기가 알아챌 수 있게."""
    return _STARTED


def _v(s):
    return tuple(int(x) for x in re.findall(r"\d+", s or "0")[:3]) or (0,)


def source():
    """CI가 배포판에 넣어 주는 저장소 이름 (예: owner/neo). 개발용 원본에는 없다 → 자동 업데이트 안 함."""
    try:
        return json.loads((APP / "update_source.json").read_text(encoding="utf-8")).get("repo") or ""
    except Exception:
        return ""


def enabled():
    return bool(source())


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "NEO-updater", "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def _reqs(d):
    """설치된 파이썬 패키지 목록 (줄바꿈·공백·순서·주석 무시). 목록 파일이 없으면 None."""
    for n in ("requirements.txt", "requirements.pkg.txt"):
        p = Path(d) / n
        if p.exists():
            try:
                return sorted(l.strip().lower() for l in p.read_text(encoding="utf-8", errors="replace").splitlines()
                              if l.strip() and not l.strip().startswith("#"))
            except Exception:
                return None
    return None


def check(download=True):
    """최신 릴리스 확인 → 새 버전이면 받아서 검증 후 app_versions/<ver> 에 풀어 둔다."""
    repo = source()
    if not repo or STATE["checking"]:
        return STATE
    STATE.update(checking=True, error="")
    try:
        rel = json.loads(_get(f"https://api.github.com/repos/{repo}/releases/latest"))
        tag = (rel.get("tag_name") or "").lstrip("v")
        STATE["latest"], STATE["url"] = tag, rel.get("html_url", "")
        if not tag or _v(tag) <= _v(version()):
            return STATE
        dst = VERSIONS / tag
        if (dst / "server.py").exists():
            STATE["ready"] = tag
            return STATE
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        if "neo-update.zip" not in assets or not download:
            return STATE
        data = _get(assets["neo-update.zip"], timeout=180)
        if "neo-update.zip.sha256" in assets:
            want = _get(assets["neo-update.zip.sha256"]).decode().split()[0].strip().lower()
            if hashlib.sha256(data).hexdigest() != want:
                raise RuntimeError("내려받은 파일 검증(sha256)에 실패했어요")
        tmp = VERSIONS / f".tmp-{tag}-{int(time.time())}"
        tmp.mkdir(parents=True, exist_ok=True)
        zp = tmp / "u.zip"
        zp.write_bytes(data)
        root = tmp / "app"
        with zipfile.ZipFile(zp) as z:
            for n in z.namelist():           # 폴더 밖으로 나가는 경로는 거부
                if n.startswith("/") or ".." in Path(n).parts:
                    raise RuntimeError("업데이트 파일 구조가 올바르지 않아요")
            z.extractall(root)
        zp.unlink()
        if not (root / "server.py").exists():
            raise RuntimeError("업데이트 파일에 server.py 가 없어요")
        compile((root / "server.py").read_text(encoding="utf-8"), "server.py", "exec")
        # 파이썬 패키지 목록이 바뀌었으면 코드만 바꿔서는 안 된다 → 설치 파일 안내
        new_r, old_r = _reqs(root), _reqs(APP)
        if new_r is not None and old_r is not None and new_r != old_r:
            STATE["need_installer"] = True
            shutil.rmtree(tmp, ignore_errors=True)
            return STATE
        # 글꼴처럼 큰 파일은 지금 버전 것을 그대로 쓴다
        fonts = APP / "toolkit" / "fonts"
        if fonts.exists() and not (root / "toolkit" / "fonts").exists():
            shutil.copytree(fonts, root / "toolkit" / "fonts")
        if dst.exists():
            shutil.rmtree(dst, ignore_errors=True)
        for i in range(10):      # 윈도우: 백신이 막 푼 파일을 검사하는 동안 폴더 이름 바꾸기가 거부될 수 있다
            try:
                root.rename(dst)
                break
            except OSError:
                time.sleep(1.5)
        else:
            shutil.copytree(root, dst, dirs_exist_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        (VERSIONS / "current").write_text(tag, encoding="utf-8")
        STATE["ready"] = tag
        _cleanup(keep=tag)
    except Exception as e:
        STATE["error"] = str(e)[:200]
    finally:
        STATE["checking"] = False
        STATE["checked"] = time.time()
    return STATE


def _cleanup(keep):
    """지금 실행 중인 것과 새 것만 남기고 예전 버전 폴더는 지운다 (사용자 데이터가 아닌 코드 사본)."""
    if not VERSIONS.exists():
        return
    running = APP.name if APP.parent == VERSIONS else None
    for p in VERSIONS.iterdir():
        if p.is_dir() and p.name not in (keep, running) and not p.name.startswith(".tmp"):
            shutil.rmtree(p, ignore_errors=True)


def start_background(every=6 * 3600):
    if not enabled():
        return

    def loop():
        time.sleep(4)
        while True:
            check()
            time.sleep(every)
    threading.Thread(target=loop, daemon=True).start()


def whats_new_local():
    """이 버전과 함께 배포된 업데이트 내용 (whatsnew.json)."""
    try:
        return json.loads((APP / "whatsnew.json").read_text(encoding="utf-8"))
    except Exception:
        return None
