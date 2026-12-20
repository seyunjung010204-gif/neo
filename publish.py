"""GitHub 올리기 · 웹사이트 배포 (Bind AI·Replit·Bolt 방식).

- GitHub: 공식 gh CLI(사용자가 직접 로그인)로 저장소를 만들고 올린다. 기본은 비공개.
- GitHub Pages: 정적 사이트(html)를 github.io 주소로 공개 (무료 플랜은 공개 저장소만 가능).
- Vercel: Node 없이 Vercel 공식 REST API로 파일을 올려 배포 (사용자가 만든 토큰 필요).
누가 무엇을 공개할지는 항상 사용자가 화면에서 직접 누른다. 이 모듈은 버튼을 누른 뒤에만 불린다.
"""
import base64, hashlib, json, os, re, shutil, subprocess, time, urllib.error, urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
import osutil
STATE = osutil.DATA / "publish.json"
SETTINGS = osutil.DATA / "settings.json"
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next", ".cache", ".DS_Store", ".studio_inbox"}
GITIGNORE = "node_modules/\n.venv/\nvenv/\n__pycache__/\n.DS_Store\n.env\n.env.*\n.studio_*\n.studio_inbox/\n_run_*\n"


def _gh():
    # 윈도우: winget/설치 프로그램은 Program Files 나 사용자 폴더에 넣고, NEO 가 켜진 뒤 설치하면 PATH 에 아직 없다
    la = os.environ.get("LOCALAPPDATA", "")
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    return osutil.which("gh", "/opt/homebrew/bin/gh", "/usr/local/bin/gh",
                        os.path.join(pf, "GitHub CLI", "gh.exe"), os.path.join(la, "Programs", "GitHub CLI", "gh.exe"),
                        os.path.join(la, "Microsoft", "WinGet", "Links", "gh.exe"))


def _env():
    return osutil.env_path(dict(os.environ, GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0"))


def connect_command():
    """GitHub 연결용 터미널 명령. 설치 동의와 로그인은 사용자가 터미널·브라우저에서 직접 한다."""
    gh = _gh()
    login = "auth login --web --git-protocol https --hostname github.com"
    if gh:
        return (f'& "{gh}" {login}' if osutil.WIN else f'"{gh}" {login}'), False
    if osutil.WIN:
        refresh = ("$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + "
                   "[Environment]::GetEnvironmentVariable('Path','User'); ")
        return "winget install --id GitHub.cli -e --source winget; " + refresh + "gh " + login, True
    brew = osutil.which("brew", "/opt/homebrew/bin/brew", "/usr/local/bin/brew")
    if brew:
        return f'"{brew}" install gh && gh {login}', True
    return None, True


def _run(cmd, cwd=None, timeout=120):
    # gh·git은 UTF-8로 출력한다. 인코딩을 정하지 않으면 한국어 Windows는 cp949로 읽다가
    # 한글·이모지에서 디코딩이 실패하고 stdout이 None이 된다.
    r = subprocess.run(cmd, cwd=cwd, env=_env(), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout or "").strip()[:400])
    return (r.stdout or "").strip()


def _state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return {}


def _save_state(key, **kw):
    s = _state()
    s.setdefault(key, {}).update(kw)
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")


def record(work):
    return _state().get(str(Path(work).resolve()), {})


def vercel_token():
    try:
        return ((json.loads(SETTINGS.read_text(encoding="utf-8", errors="replace")).get("vercel") or {}).get("token") or "").strip()
    except Exception:
        return ""


def status():
    gh = _gh()
    user = ""
    if gh:
        try:
            user = _run([gh, "api", "user", "--jq", ".login"], timeout=15)
        except Exception:
            user = ""
    return {"gh_installed": bool(gh), "github_user": user, "vercel": bool(vercel_token())}


def slug(name):
    s = re.sub(r"[^a-z0-9-]+", "-", (name or "").lower()).strip("-")
    return s[:60] or "neo-project-" + time.strftime("%m%d%H%M")


def _files(work, limit=300, max_mb=40):
    work = Path(work)
    out, total = [], 0
    for root, dirs, files in os.walk(work):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        for f in files:
            if f.startswith((".env", ".studio_", "_run_")) or f == ".DS_Store":
                continue
            p = Path(root) / f
            total += p.stat().st_size
            out.append(p)
            if len(out) > limit or total > max_mb * 1e6:
                raise RuntimeError(f"파일이 너무 많거나 큽니다 (최대 {limit}개 · {max_mb}MB)")
    if not out:
        raise RuntimeError("올릴 파일이 없습니다")
    return out


# ------------------------------------------------------------------ GitHub
def github_push(work, name, private=True, message=None):
    """저장소가 없으면 만들고, 있으면 새 커밋을 올린다. → {"repo": url}"""
    gh = _gh()
    if not gh:
        raise RuntimeError("GitHub 도구(gh)가 없습니다")
    if not status()["github_user"]:
        raise RuntimeError("GitHub에 로그인되어 있지 않습니다. 터미널에서 gh auth login 을 한 번 실행해 주세요")
    work = Path(work).resolve()
    message = message or time.strftime("NEO에서 올림 · %Y-%m-%d %H:%M")
    _files(work)
    if not (work / ".git").exists():
        _run(["git", "init", "-q", "-b", "main"], cwd=work)
    if not (work / ".gitignore").exists():
        (work / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    _run(["git", "add", "-A"], cwd=work)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=work, env=_env()).returncode:
        _run(["git", "commit", "-q", "-m", message], cwd=work)
    elif not subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=work, env=_env(), capture_output=True).returncode == 0:
        raise RuntimeError("올릴 변경 사항이 없습니다")
    remote = subprocess.run(["git", "remote", "get-url", "origin"], cwd=work, env=_env(), capture_output=True, text=True,
                            encoding="utf-8", errors="replace").stdout.strip()
    if remote:
        branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=work)
        _run(["git", "push", "-u", "origin", branch], cwd=work, timeout=180)
        url = re.sub(r"\.git$", "", re.sub(r"^git@github\.com:", "https://github.com/", remote))
    else:
        _run([gh, "repo", "create", slug(name), "--private" if private else "--public", "--source", str(work), "--push"],
             cwd=work, timeout=180)
        url = _run([gh, "repo", "view", "--json", "url", "--jq", ".url"], cwd=work)
    _save_state(str(work), repo=url)
    return {"repo": url}


class NeedPublic(RuntimeError):
    pass


def github_pages(work, name, make_public=False):
    """GitHub Pages로 공개 (무료 플랜은 공개 저장소만). make_public=True 면 비공개 저장소를 공개로 바꾼다. → {"url", "repo"}"""
    gh = _gh()
    r = github_push(work, name, private=False)
    full = re.sub(r"^https://github\.com/", "", r["repo"])
    vis = _run([gh, "repo", "view", full, "--json", "visibility", "--jq", ".visibility"])
    if vis.upper() != "PUBLIC":
        if not make_public:
            raise NeedPublic(f"{full} 저장소가 비공개라서 GitHub Pages로 공개하려면 저장소를 공개로 바꿔야 합니다")
        _run([gh, "repo", "edit", full, "--visibility", "public", "--accept-visibility-change-consequences"])
    work = Path(work).resolve()
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=work)
    try:
        _run([gh, "api", "-X", "POST", f"repos/{full}/pages", "-f", f"source[branch]={branch}", "-f", "source[path]=/"])
    except RuntimeError as e:
        if "409" not in str(e) and "already" not in str(e).lower():
            raise
    url = _run([gh, "api", f"repos/{full}/pages", "--jq", ".html_url"])
    _save_state(str(work), pages=url)
    return {"url": url, "repo": r["repo"], "note": "처음 공개하면 주소가 열리기까지 1~2분 걸릴 수 있어요"}


# ------------------------------------------------------------------ Vercel (REST API)
def _vreq(method, path, body=None, token=None):
    req = urllib.request.Request("https://api.vercel.com" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=60).read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        if e.code in (401, 403):
            raise RuntimeError("Vercel 토큰이 맞지 않거나 권한이 없습니다 (설정에서 토큰을 확인해 주세요)")
        raise RuntimeError(f"Vercel 오류 {e.code}: {msg}")


def _framework(work):
    """package.json 을 보고 Vercel 빌드 방식을 정한다 (일반 웹페이지면 빌드 없이)."""
    try:
        j = json.loads((Path(work) / "package.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    deps = {**(j.get("dependencies") or {}), **(j.get("devDependencies") or {})}
    for k, fw in (("next", "nextjs"), ("vite", "vite"), ("react-scripts", "create-react-app"), ("astro", "astro"),
                  ("@sveltejs/kit", "sveltekit"), ("nuxt", "nuxtjs")):
        if k in deps:
            return fw
    return None


PUBLIC_ENV = re.compile(r"^(VITE_|NEXT_PUBLIC_|PUBLIC_|REACT_APP_|NUXT_PUBLIC_)|^SUPABASE_(URL|ANON_KEY)$")


def public_env(work):
    out = {}
    for name in (".env", ".env.local", ".env.production"):
        f = Path(work) / name
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                k = k.strip()
                if PUBLIC_ENV.match(k):
                    out[k] = v.strip().strip('"').strip("'")
    return out


def vercel_deploy(work, name, wait=240):
    token = vercel_token()
    if not token:
        raise RuntimeError("설정에 Vercel 토큰이 없습니다")
    work = Path(work).resolve()
    files = []
    for p in _files(work, limit=300, max_mb=40):
        files.append({"file": str(p.relative_to(work)), "data": base64.b64encode(p.read_bytes()).decode(), "encoding": "base64"})
    rec = record(work)
    proj = rec.get("vercel_project") or slug(name)
    body = {"name": proj, "files": files, "target": "production", "projectSettings": {"framework": _framework(work)}}
    env = public_env(work)
    if env:                 # 공개해도 되는 값만 (VITE_·NEXT_PUBLIC_·SUPABASE_URL/ANON_KEY 등)
        body["env"] = env
        body["build"] = {"env": env}
    d = _vreq("POST", "/v13/deployments?skipAutoDetectionConfirmation=1", body, token)
    did, url = d.get("id"), "https://" + d.get("url", "")
    t0 = time.time()
    while did and time.time() - t0 < wait:
        st = _vreq("GET", f"/v13/deployments/{did}", token=token)
        rs = st.get("readyState") or st.get("status")
        if rs == "READY":
            al = [a for a in (st.get("alias") or []) if a.endswith(".vercel.app")]
            if al:
                url = "https://" + sorted(al, key=len)[0]
            break
        if rs in ("ERROR", "CANCELED"):
            raise RuntimeError("Vercel 빌드가 실패했습니다: " + str(st.get("errorMessage") or rs))
        time.sleep(3)
    _save_state(str(work), vercel_project=proj, vercel=url)
    return {"url": url}
