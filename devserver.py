"""만든 앱 실행·미리보기 (Replit·Bolt 방식).

작업 폴더를 보고 종류를 알아내 개발 서버를 띄운다:
  - Node (package.json: Vite·Next·React·Express 등) → npm install(처음 한 번) → npm run dev / start
  - 파이썬 (Streamlit·Flask·FastAPI) → 폴더 안 .venv 에 requirements.txt 설치(처음 한 번) → 실행
  - 일반 웹페이지 (index.html) → 간단한 파일 서버
폴더마다 하나씩, 빈 포트를 골라 띄우고 로그에서 주소를 찾는다.
"""
import json, os, re, shutil, socket, subprocess, sys, threading, time
from pathlib import Path

import osutil

RUNS = {}          # 폴더 → 실행 정보
LOCK = threading.Lock()
URL_RE = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\]):(\d{2,5})[^\s\"'\x1b]*")


def node_bin(name="npm"):
    extra = []
    if osutil.WIN:
        extra = [os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "nodejs", name + ".cmd")]
    else:
        extra = [f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}"]
    return osutil.which(name, *extra)


def free_port(start=5173):
    for p in list(range(start, start + 40)) + [0]:
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            port = s.getsockname()[1]
            s.close()
            return port
        except OSError:
            s.close()
    return 0


def detect(work):
    """→ dict(kind, label, needs) 또는 None"""
    w = Path(work)
    pkg = w / "package.json"
    if pkg.exists():
        try:
            j = json.loads(pkg.read_text(encoding="utf-8"))
        except Exception:
            j = {}
        sc = j.get("scripts") or {}
        deps = {**(j.get("dependencies") or {}), **(j.get("devDependencies") or {})}
        fw = "Next.js" if "next" in deps else "Vite" if "vite" in deps else "React" if "react-scripts" in deps else \
             "Astro" if "astro" in deps else "SvelteKit" if "@sveltejs/kit" in deps else "Express" if "express" in deps else "Node"
        script = "dev" if "dev" in sc else "start" if "start" in sc else None
        if script:
            return {"kind": "node", "label": fw, "script": script, "needs": "node"}
    req = (w / "requirements.txt").read_text(encoding="utf-8", errors="ignore").lower() if (w / "requirements.txt").exists() else ""
    for entry in ("app.py", "main.py", "streamlit_app.py", "server.py"):
        f = w / entry
        if not f.exists():
            continue
        src = f.read_text(encoding="utf-8", errors="ignore")
        if "streamlit" in src or "streamlit" in req:
            return {"kind": "streamlit", "label": "Streamlit", "entry": entry, "needs": "python"}
        if re.search(r"FastAPI\(", src):
            mod = entry[:-3]
            var = (re.search(r"^(\w+)\s*=\s*FastAPI\(", src, re.M) or [None, "app"])[1]
            return {"kind": "fastapi", "label": "FastAPI", "entry": entry, "app": f"{mod}:{var}", "needs": "python"}
        if re.search(r"Flask\(", src):
            return {"kind": "flask", "label": "Flask", "entry": entry, "needs": "python"}
    if (w / "index.html").exists():
        return {"kind": "static", "label": "웹페이지", "needs": None}
    return None


def _py(work):
    """프로젝트 전용 .venv 파이썬 (없으면 만든다). NEO 내장 파이썬을 바탕으로."""
    w = Path(work)
    vpy = w / ".venv" / ("Scripts/python.exe" if osutil.WIN else "bin/python")
    if not vpy.exists():
        subprocess.run([sys.executable, "-m", "venv", str(w / ".venv")], cwd=str(w), capture_output=True, timeout=180)
    return str(vpy) if vpy.exists() else sys.executable


def _log(r, line):
    r["log"].append(line.rstrip()[:500])
    del r["log"][:-300]
    if not r.get("url"):
        m = URL_RE.search(line)
        if m:
            r["url"] = f"http://localhost:{m.group(1)}"


def _spawn(r, cmd, env, cwd):
    _log(r, "$ " + " ".join(cmd))
    kw = {"creationflags": 0x00000200 | 0x08000000} if osutil.WIN else {"start_new_session": True}
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace", bufsize=1, **kw)
    r["proc"] = p
    return p


def _pump(r, p):
    for line in p.stdout:
        _log(r, line)
    p.wait()


def _run_step(r, cmd, env, cwd, timeout=900):
    p = _spawn(r, cmd, env, cwd)
    t = threading.Thread(target=_pump, args=(r, p), daemon=True)
    t.start()
    t.join(timeout)
    if p.poll() is None:
        _kill(p)
        raise RuntimeError("설치가 너무 오래 걸려 멈췄어요")
    if p.returncode != 0:
        raise RuntimeError("설치 중 오류가 났어요 (로그 확인)")


def _kill(p):
    try:
        if osutil.WIN:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(p.pid, 15)
            time.sleep(0.8)
            if p.poll() is None:
                os.killpg(p.pid, 9)
    except Exception:
        pass


def _worker(r, work, info):
    w = str(work)
    env = osutil.env_path(dict(os.environ))
    env.pop("NEO_DATA", None)
    port = free_port(5173 if info["kind"] == "node" else 8501 if info["kind"] == "streamlit" else 8000)
    env.update(PORT=str(port), BROWSER="none", FORCE_COLOR="0", NO_COLOR="1")
    try:
        if info["kind"] == "node":
            npm = node_bin("npm")
            if not npm:
                raise RuntimeError("NODE_MISSING")
            if not (Path(w) / "node_modules").exists():
                r["phase"] = "필요한 패키지 설치 중 (npm install, 처음 한 번)"
                _run_step(r, [npm, "install", "--no-fund", "--no-audit"], env, w)
            r["phase"] = "실행 중"
            cmd = [npm, "run", info["script"]]
            if info["label"] == "Vite":
                cmd += ["--", "--port", str(port), "--strictPort", "--host", "127.0.0.1"]
            elif info["label"] == "Next.js":
                cmd += ["--", "-p", str(port)]
            p = _spawn(r, cmd, env, w)
        elif info["kind"] == "static":
            r["phase"] = "실행 중"
            p = _spawn(r, [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], env, w)
            r["url"] = f"http://localhost:{port}"
        else:
            py = _py(w)
            if (Path(w) / "requirements.txt").exists() and not (Path(w) / ".venv" / ".neo_installed").exists():
                r["phase"] = "필요한 패키지 설치 중 (pip, 처음 한 번)"
                _run_step(r, [py, "-m", "pip", "install", "-q", "-r", "requirements.txt"], env, w)
                (Path(w) / ".venv" / ".neo_installed").write_text("ok", encoding="utf-8")
            r["phase"] = "실행 중"
            if info["kind"] == "streamlit":
                cmd = [py, "-m", "streamlit", "run", info["entry"], "--server.port", str(port), "--server.headless", "true",
                       "--server.address", "127.0.0.1"]
            elif info["kind"] == "fastapi":
                cmd = [py, "-m", "uvicorn", info["app"], "--port", str(port), "--host", "127.0.0.1", "--reload"]
            else:
                env["FLASK_RUN_PORT"] = str(port)
                cmd = [py, "-m", "flask", "--app", info["entry"][:-3], "run", "--port", str(port), "--debug"]
            p = _spawn(r, cmd, env, w)
            r["url"] = f"http://localhost:{port}"
        r["port"] = port
        _pump(r, p)
        if r.get("state") != "stopped":
            r["state"] = "exited"
            r["phase"] = f"앱이 멈췄어요 (종료 코드 {p.returncode}) — 로그를 확인하세요"
    except RuntimeError as e:
        r["state"] = "error"
        r["error"] = str(e)
        r["phase"] = "Node.js 가 필요해요" if str(e) == "NODE_MISSING" else str(e)


def start(work):
    work = Path(work).resolve()
    info = detect(work)
    if not info:
        return {"ok": False, "error": "실행할 수 있는 앱을 찾지 못했어요 (package.json, app.py, index.html 등)"}
    with LOCK:
        cur = RUNS.get(str(work))
        if cur and cur.get("state") == "running" and cur.get("proc") and cur["proc"].poll() is None:
            return {"ok": True, **public(cur)}
        r = {"work": str(work), "info": info, "state": "running", "phase": "준비 중", "log": [], "url": None, "t": time.time()}
        RUNS[str(work)] = r
    threading.Thread(target=_worker, args=(r, work, info), daemon=True).start()
    return {"ok": True, **public(r)}


def stop(work):
    r = RUNS.get(str(Path(work).resolve()))
    if r:
        r["state"] = "stopped"
        r["phase"] = "멈춤"
        if r.get("proc") and r["proc"].poll() is None:
            _kill(r["proc"])
    return {"ok": True}


def stop_all():
    for k in list(RUNS):
        stop(k)


def _alive(url):
    import urllib.request
    try:
        urllib.request.urlopen(url, timeout=1.5)
        return True
    except Exception as e:
        return hasattr(e, "code")          # 404 등 HTTP 응답이 오면 서버는 살아 있다


def public(r):
    ready = bool(r.get("url")) and r.get("state") == "running" and _alive(r["url"])
    return {"state": r.get("state"), "phase": r.get("phase"), "url": r.get("url"), "ready": ready, "label": r["info"]["label"],
            "kind": r["info"]["kind"], "error": r.get("error", ""), "log": r.get("log", [])[-80:]}


def status(work):
    r = RUNS.get(str(Path(work).resolve()))
    if not r:
        info = detect(work)
        return {"state": "idle", "runnable": bool(info), "label": (info or {}).get("label"), "kind": (info or {}).get("kind"),
                "node": bool(node_bin()), "needs": (info or {}).get("needs")}
    return {**public(r), "runnable": True, "node": bool(node_bin())}


NODE_INSTALL = {"mac": "brew install node || open https://nodejs.org/ko/download",
                "win": "winget install -e --id OpenJS.NodeJS.LTS"}
