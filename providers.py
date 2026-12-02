"""AI 연결 관리: 설치 여부 · 본인 계정 로그인 · 요금제 감지 · 요금제에 맞는 모델/사고 수준 · Liner(API 키).

친구마다 자기 계정으로 로그인한다. NEO는 계정 비밀번호나 토큰을 보거나 저장하지 않고,
각 회사의 공식 도구가 띄우는 로그인 창(브라우저)을 열어 줄 뿐이다.
"""
import base64, json, os, re, shlex, subprocess, sys, threading, time, urllib.error, urllib.request
from pathlib import Path

import osutil

HOME = Path.home()
APP = Path(__file__).resolve().parent
SETTINGS = osutil.DATA / "settings.json"
WIN = osutil.WIN

AI = {
    "claude": {"name": "Claude", "maker": "Anthropic", "kind": "cli",
               "desc": "깊은 추론·글쓰기·코딩·문서(PPT/PDF) 작업에 강해요. Claude Pro 이상 구독 계정으로 로그인해요."},
    "codex": {"name": "ChatGPT", "maker": "OpenAI", "kind": "cli",
              "desc": "최신 웹 검색·코드 실행·이미지에 강해요. ChatGPT 계정으로 로그인해요."},
    "gemini": {"name": "Gemini", "maker": "Google", "kind": "cli",
               "desc": "Google 검색 기반 최신 정보와 긴 자료 요약에 강해요. Google 계정으로 로그인해요 (무료 계정도 가능)."},
    "liner": {"name": "Liner", "maker": "Liner", "kind": "api",
              "desc": "출처를 달아 주는 검색형 AI예요. platform.liner.com 에서 만든 API 키로 연결해요 (쓴 만큼 충전식)."},
}
ORDER = ["claude", "codex", "gemini", "liner"]

PLAN_LABEL = {"free": "무료", "pro": "Pro", "max": "Max", "plus": "Plus", "team": "Team", "business": "Business",
              "enterprise": "Enterprise", "edu": "Edu", "go": "Go", "api": "API 키", "google": "Google 계정", "": "확인 중"}

# Claude Code 요금제별로 쓸 수 있는 모델 (무료 요금제는 Claude Code를 쓸 수 없다)
CLAUDE_MODELS = [("claude-opus-5-5", "Opus 5.5 (가장 강함)"), ("claude-sonnet-5-5", "Sonnet 5.5 (빠름)"),
                 ("claude-fable-5-2", "Fable 5.2"), ("claude-haiku-5-5", "Haiku 5.5 (가장 빠름)")]
# 요금제마다 확실히 막힌 것만 적는다. 나머지는 실제로 거절되면 block_model()로 배워서 뺀다.
CLAUDE_PLAN = {}
CLAUDE_EFFORT_PLAN = {}

LINER_MODELS = [("liner-claude-router", "Liner · Claude 계열"), ("liner-gpt-router", "Liner · GPT 계열"),
                ("liner-gemini-router", "Liner · Gemini 계열")]
LINER_EFFORT = ["none", "low", "medium", "high", "max"]


def settings():
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(st):
    SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def chosen():
    """사용자가 고른 AI 목록. 처음 설정 전이면 설치·로그인된 것 전부."""
    st = settings()
    if isinstance(st.get("ais"), list):
        return [a for a in st["ais"] if a in AI]
    return [a for a in ORDER if status(a, quick=True)["ready"]]


def set_chosen(lst):
    st = settings()
    st["ais"] = [a for a in ORDER if a in lst]
    save_settings(st)
    return st["ais"]


# ------------------------------------------------------------------ 실행 파일
def bin_of(who):
    if who == "claude":
        return osutil.which("claude", str(HOME / ".local/bin/claude"), str(HOME / ".local/bin/claude.exe"))
    if who == "codex":
        return osutil.which("codex", "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex", "/opt/homebrew/bin/codex",
                            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "codex", "codex.exe"))
    if who == "gemini":
        # Google 이 개인 계정용 옛 Gemini CLI(npm @google/gemini-cli)를 막았다("no longer supported ... migrate to Antigravity").
        # → 맥·윈도우 모두 Antigravity CLI(agy)만 쓴다. 옛 CLI만 있으면 '설치 안 됨'으로 보여 [설치하기]로 agy 를 깔게 한다.
        return osutil.which("agy", "/opt/homebrew/bin/agy", str(HOME / ".local/bin/agy"),
                            os.path.join(os.environ.get("LOCALAPPDATA", ""), "agy", "bin", "agy.exe"),
                            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "agy", "agy.exe"),
                            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "antigravity-cli", "agy.exe"),
                            str(HOME / ".local" / "bin" / "agy.exe"), str(HOME / ".antigravity" / "bin" / "agy.exe"))
    return None


def launch(b):
    """실행 명령의 앞부분. 윈도우에서 npm 으로 깐 도구(.cmd)는 cmd.exe 를 거치면 질문 속 줄바꿈·따옴표·&·| 가 깨지므로
    node 로 그 패키지의 스크립트를 직접 실행한다."""
    if not (WIN and b and b.lower().endswith((".cmd", ".bat"))):
        return [b]
    try:
        root = Path(b).parent / "node_modules"
        name = Path(b).stem.lower()
        for pkg in ("@openai/codex", "@google/gemini-cli", "@anthropic-ai/claude-code"):
            pj = root / pkg / "package.json"
            if not pj.exists():
                continue
            binf = json.loads(pj.read_text(encoding="utf-8")).get("bin")
            rel = binf.get(name) if isinstance(binf, dict) else binf if isinstance(binf, str) else None
            if rel and (root / pkg / rel).exists():
                node = osutil.which("node", os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "nodejs", "node.exe"))
                if node:
                    return [node, str(root / pkg / rel)]
    except Exception:
        pass
    return [b]


def gemini_is_agy():
    b = bin_of("gemini") or ""
    return "agy" in os.path.basename(b).lower()


def _run(cmd, timeout=15):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=osutil.env_path(),
                           creationflags=0x08000000 if WIN else 0)   # 윈도우: 콘솔 창 안 띄움
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return -1, str(e)


# ------------------------------------------------------------------ 상태 (설치 · 로그인 · 요금제)
_ST = {}


def status(who, quick=False, fresh=False):
    """→ {installed, logged_in, plan, plan_label, ready, note}"""
    c = _ST.get(who)
    # 연결 안 된 AI 는 30초마다 다시 본다 (방금 로그인한 것이 바로 위쪽 탭에 나타나게)
    ttl = (600 if quick else 120) if (c and c[1].get("ready")) else 30
    if c and (time.time() - c[0] < (8 if fresh else ttl)):
        return c[1]      # '새로 확인'도 8초 안에 다시 묻는 건 같은 결과를 돌려준다 (화면이 4초마다 물어봐도 프로그램을 계속 띄우지 않게)
    lk = _LOCKS.setdefault(who, threading.Lock())
    if not lk.acquire(blocking=False):      # 이미 확인 중이면 기다렸다가 그 결과를 쓴다 (같은 프로그램을 여러 개 띄우지 않는다)
        with lk:
            pass
        return (_ST.get(who) or (0, {"installed": False, "logged_in": False, "plan": "", "plan_label": "", "ready": False, "note": ""}))[1]
    try:
        return _status(who, fresh)
    finally:
        lk.release()


_LOCKS = {}


def _status(who, fresh=False):
    s = {"installed": False, "logged_in": False, "plan": "", "note": ""}
    if who == "liner":
        key = ((settings().get("liner") or {}).get("key") or "").strip()
        lg = liner_login_status(fresh)
        s.update(installed=True, logged_in=bool(key), plan="api" if key else "", login=lg, login_any=any(lg.values()))
    else:
        b = bin_of(who)
        s["installed"] = bool(b)
        if b and installing(who):
            try:
                fresh_file = time.time() - os.path.getmtime(b) < 45
            except OSError:
                fresh_file = True
            if fresh_file:          # 설치 프로그램이 아직 파일을 쓰는 중 — 실행하면 잠겨서 설치가 막힌다
                s.update(installed=False, note="설치하는 중이에요")
                b = None
        if b and who == "claude":
            rc, out = _run([b, "auth", "status"])
            try:
                j = json.loads(out[out.index("{"):out.rindex("}") + 1])
                s["logged_in"] = bool(j.get("loggedIn"))
                s["plan"] = (j.get("subscriptionType") or ("api" if j.get("authMethod") == "api_key" else "")).lower()
            except Exception:
                pass
            if s["logged_in"] and s["plan"] == "free":
                s["note"] = "Claude 무료 요금제는 Claude Code를 쓸 수 없어요. Pro 이상으로 구독하거나 다른 AI를 써 주세요."
        elif b and who == "codex":
            try:
                a = json.loads((Path(os.environ.get("CODEX_HOME") or HOME / ".codex") / "auth.json").read_text(encoding="utf-8", errors="replace"))
                tok = (a.get("tokens") or {}).get("id_token", "")
                if tok:
                    p = json.loads(base64.urlsafe_b64decode(tok.split(".")[1] + "=="))
                    s["plan"] = ((p.get("https://api.openai.com/auth") or {}).get("chatgpt_plan_type") or "").lower()
                    s["logged_in"] = True
                elif a.get("OPENAI_API_KEY"):
                    s.update(logged_in=True, plan="api")
            except Exception:
                rc, out = _run([b, "login", "status"], timeout=20)
                s["logged_in"] = rc == 0 and "logged in" in out.lower() and "not logged in" not in out.lower()
        elif b and who == "gemini" and gemini_is_agy():
            # Antigravity CLI는 로그인 정보를 자체 보관한다 → 모델 목록을 받아 보면 로그인 여부를 안다
            # (로그인 안 돼 있으면 'Please sign in…'만 출력하고 끝나며, 브라우저를 열지 않는다)
            rc, out = _run([b, "models"], timeout=25)
            low = out.lower()
            if "sign in" in low or "log in" in low or "login" in low:
                s["logged_in"] = False
            elif rc == 0 and re.search(r"^gemini-", out, re.M):
                s["logged_in"] = True
            else:                                   # 오프라인 등으로 확인 못 하면 예전 방식(파일)으로 짐작
                g = HOME / ".gemini"
                s["logged_in"] = any((g / f).exists() for f in ("oauth_creds.json", "google_accounts.json"))
                s["note"] = "Gemini 로그인 상태를 확인하지 못했어요 (인터넷 연결 확인)"
            s["plan"] = "google" if s["logged_in"] else ""
        elif b and who == "gemini":
            g = HOME / ".gemini"
            s["logged_in"] = any((g / f).exists() for f in ("oauth_creds.json", "google_accounts.json", "mcp-oauth-tokens.json"))
            if not s["logged_in"]:      # 새 Gemini CLI 는 로그인 정보를 OS 암호 저장소에 두기도 한다 → 설정의 로그인 방식으로 판단
                try:
                    gs = json.loads((g / "settings.json").read_text(encoding="utf-8"))
                    t = gs.get("selectedAuthType") or ((gs.get("security") or {}).get("auth") or {}).get("selectedType") or ""
                    s["logged_in"] = bool(t)
                except Exception:
                    pass
            s["plan"] = "google" if s["logged_in"] else ""
    s["plan_label"] = PLAN_LABEL.get(s["plan"], s["plan"].title())
    s["ready"] = s["installed"] and s["logged_in"] and not (who == "claude" and s["plan"] == "free")
    _ST[who] = (time.time(), s)
    return s


def diag():
    """연결 문제 확인용: 각 AI 실행 파일 위치와 로그인 파일이 있는지 (내용·토큰은 보여 주지 않는다)."""
    g, cx = HOME / ".gemini", Path(os.environ.get("CODEX_HOME") or HOME / ".codex")
    return {"bins": {w: bin_of(w) for w in ("claude", "codex", "gemini")},
            "codex_auth": (cx / "auth.json").exists(),
            "gemini_files": sorted(p.name for p in g.iterdir()) if g.exists() else [],
            "chosen": chosen(), "status": {w: status(w, fresh=True) for w in ("claude", "codex", "gemini")}}


def all_status(fresh=False):
    out = {}
    ths = []
    for w in ORDER:
        t = threading.Thread(target=lambda w=w: out.__setitem__(w, status(w, fresh=fresh)))
        t.start()
        ths.append(t)
    for t in ths:
        t.join(30)
    for w in ORDER:            # 오래 걸리는 확인은 지난 결과로 채운다 (화면에서 빠지지 않게)
        if w not in out:
            out[w] = (_ST.get(w) or (0, {"installed": False, "logged_in": False, "plan": "", "plan_label": "", "ready": False, "note": "확인하는 중이에요"}))[1]
    return out


# ------------------------------------------------------------------ 요금제에 맞는 모델 · 사고 수준
_GEMS = {"t": 0, "v": None}


def _agy_models():
    if _GEMS["v"] is not None and time.time() - _GEMS["t"] < 3600:
        return _GEMS["v"]
    fam = {}
    b = bin_of("gemini")
    if b and gemini_is_agy():
        rc, out = _run([b, "models"], timeout=25)
        for line in out.splitlines():
            m = re.match(r"^(gemini-[\w.-]+?)-(low|medium|high|xhigh|max)\s+(.+?)\s*\(", line)
            if m:
                f = fam.setdefault(m.group(1), {"label": m.group(3), "levels": []})
                f["levels"].append(m.group(2))
    _GEMS.update(t=time.time(), v=fam)
    return fam


_CLM = {"key": None, "v": None}
FAMILY_NAME = {"opus": ("Opus", "가장 강함"), "sonnet": ("Sonnet", "빠름"), "fable": ("Fable", ""), "haiku": ("Haiku", "가장 빠름")}


def _claude_models():
    """Claude CLI(자동 업데이트됨)가 알고 있는 모델 중 계열(Opus·Sonnet·Fable·Haiku)별 최신을 고른다.
    새 모델이 나오면 CLI가 업데이트되는 순간 목록에 바로 나타난다."""
    b = bin_of("claude")
    real = os.path.realpath(b) if b else ""
    if _CLM["v"] is not None and _CLM["key"] == real:
        return _CLM["v"]
    best = {}
    for mid, _ in CLAUDE_MODELS:                       # 기본 목록 (CLI를 못 읽어도 쓸 수 있게)
        m = re.match(r"claude-(opus|sonnet|fable|haiku)-(\d+)(?:-(\d))?$", mid)
        best[m.group(1)] = max(best.get(m.group(1), (0, 0)), (int(m.group(2)), int(m.group(3) or 0)))
    try:
        if real and os.path.getsize(real) < 600_000_000:
            data = open(real, "rb").read()
            for m in re.finditer(rb"claude-(opus|sonnet|fable|haiku)-(\d{1,2})(?:-(\d))?(?![\d-])", data):
                fam, ver = m.group(1).decode(), (int(m.group(2)), int(m.group(3) or 0))
                if ver > best.get(fam, (0, 0)):
                    best[fam] = ver
    except Exception:
        pass
    out = []
    for fam in ("opus", "sonnet", "fable", "haiku"):
        if fam not in best:
            continue
        a, c = best[fam]
        mid = f"claude-{fam}-{a}" + (f"-{c}" if c else "")
        nm, tip = FAMILY_NAME[fam]
        out.append((mid, f"{nm} {a}" + (f".{c}" if c else "") + (f" ({tip})" if tip else "")))
    _CLM.update(key=real, v=out)
    return out


_CX6 = ["low", "medium", "high", "xhigh", "max", "ultra"]
CODEX_MODELS = [(m, n, _CX6 if "luna" not in m else _CX6[:-1]) for m, n in (
    ("gpt-6.2-sol", "GPT-6.2-Sol"), ("gpt-6.2-astra", "GPT-6.2-Astra"), ("gpt-6.1-sol", "GPT-6.1-Sol"),
    ("gpt-6.1-terra", "GPT-6.1 Terra"), ("gpt-6-astra", "GPT-6-Astra"), ("gpt-6-sol", "GPT-6-Sol"), ("gpt-6-luna", "GPT-6-Luna"),
    ("gpt-5.6-sol", "GPT-5.6-Sol"), ("gpt-5.6-terra", "GPT-5.6-Terra"), ("gpt-5.6-luna", "GPT-5.6-Luna"))]


def _codex_models():
    try:
        d = json.loads((Path(os.environ.get("CODEX_HOME") or HOME / ".codex") / "models_cache.json").read_text(encoding="utf-8", errors="replace"))
        out = []
        for m in sorted(d.get("models", []), key=lambda x: x.get("priority", 99)):
            if m.get("visibility") != "list":
                continue
            lv = [x.get("effort") if isinstance(x, dict) else x for x in m.get("supported_reasoning_levels") or []]
            out.append((m["slug"], m.get("display_name") or m["slug"], [x for x in lv if x]))
        return out
    except Exception:
        return []


def models_for(who):
    """요금제에서 쓸 수 있는 모델 [(id, 이름, [사고 수준...])]. 첫 번째가 기본."""
    st = status(who, quick=True)
    _unblock_if_plan_changed(who, st.get("plan", ""))
    blocked = set((settings().get("blocked_models") or {}).get(who, []))
    if who == "claude":
        allow = CLAUDE_PLAN.get(st["plan"])
        lv = CLAUDE_EFFORT_PLAN.get(st["plan"], ["low", "medium", "high", "xhigh", "max"])
        out = [(m, n, lv) for m, n in (_claude_models() or CLAUDE_MODELS) if (allow is None or m in allow)]
    elif who == "codex":
        out = _codex_models() or CODEX_MODELS     # 목록 파일은 GPT 를 한 번 실행한 뒤 생긴다
    elif who == "gemini":
        fam = _agy_models()
        out = [(f, v["label"], v["levels"]) for f, v in fam.items()] or \
              [("gemini-4-hydrogen", "Gemini 4 Hydrogen", ["low", "medium", "high", "xhigh"]),
               ("gemini-3.8-flash", "Gemini 3.8 Flash", ["low", "medium", "high"])]
    elif who == "liner":
        out = [(m, n, (["none", "low", "medium", "high", "max"] if "gemini" not in m else [])) for m, n in LINER_MODELS]
    else:
        out = []
    return [x for x in out if x[0] not in blocked] or out


def _unblock_if_plan_changed(who, plan):
    """요금제가 바뀌면(예: Pro → Max) 예전 요금제에서 빠졌던 모델을 다시 보여 준다."""
    if not plan:
        return
    st = settings()
    bp = st.setdefault("blocked_plan", {})
    if (st.get("blocked_models") or {}).get(who) and bp.get(who) and bp[who] != plan:
        st["blocked_models"].pop(who, None)
        bp[who] = plan
        save_settings(st)
    elif bp.get(who) != plan and (st.get("blocked_models") or {}).get(who):
        bp[who] = plan
        save_settings(st)


def blocked_list():
    return {w: list(v) for w, v in (settings().get("blocked_models") or {}).items() if v}


def unblock_model(who, model=None):
    """설정에서 '다시 보이기'를 누르면 빠진 모델을 목록에 되돌린다 (model 없으면 그 AI 전부)."""
    st = settings()
    b = (st.get("blocked_models") or {}).get(who) or []
    st.setdefault("blocked_models", {})[who] = [m for m in b if model and m != model]
    save_settings(st)


def block_model(who, model):
    """이 요금제에서 거절된 모델을 기억해 다음부터 목록에서 뺀다."""
    st = settings()
    try:
        st.setdefault("blocked_plan", {})[who] = status(who, quick=True).get("plan", "")
    except Exception:
        pass
    b = st.setdefault("blocked_models", {}).setdefault(who, [])
    if model not in b:
        b.append(model)
    if (st.get("models") or {}).get(who) == model:
        st["models"].pop(who, None)
    save_settings(st)


NOT_ALLOWED = re.compile(r"model.{0,40}(not (available|supported|found|allowed)|does not exist|no access|not have access|"
                         r"requires? (a )?(higher|paid|pro|max)|upgrade)|invalid model|unknown model|model_not_found|"
                         r"out of usage credits.{0,60}switch to another model", re.I)   # 요금제에 안 들어 있고 추가 크레딧으로만 쓰는 모델


# ------------------------------------------------------------------ 설치 · 로그인 (터미널 창을 띄워 사용자가 직접)
INSTALL = {
    "claude": {"mac": "curl -fsSL https://claude.ai/install.sh | bash",
               # 윈도우의 Claude Code 는 Git(Git Bash)이 있어야 돌아간다 → 없으면 먼저 설치
               "win": "if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Write-Host 'Claude 에 필요한 Git 을 먼저 설치할게요...'; "
                      "winget install -e --id Git.Git --silent --disable-interactivity --accept-source-agreements --accept-package-agreements; $env:Path += ';C:\\Program Files\\Git\\cmd' }; "
                      "Write-Host 'Claude 설치 파일을 받는 중이에요 (1~3분). 화면이 멈춘 것처럼 보여도 기다려 주세요...'; "
                      "irm https://claude.ai/install.ps1 | iex; Write-Host ''; Write-Host '끝났어요. 이 창을 닫고 NEO에서 [내 계정으로 로그인]을 눌러 주세요.'"},
    "codex": {"mac": "brew install --cask codex || echo 'Homebrew가 없으면 https://developers.openai.com/codex 에서 설치해 주세요'",
              # 윈도우: 공식 스크립트는 기본 PowerShell 5.1 에서 'OSArchitecture' 오류 → npm.cmd 로 설치 (ps1 실행 정책도 피함)
              "win": "$npm = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source; if (-not $npm -and (Test-Path \"$env:ProgramFiles\\nodejs\\npm.cmd\")) { $npm = \"$env:ProgramFiles\\nodejs\\npm.cmd\" }; if ($npm) { & $npm install -g @openai/codex; Write-Host ''; Write-Host '끝났어요. 이 창을 닫고 NEO에서 [내 계정으로 로그인]을 눌러 주세요.' } else { Write-Host 'Node.js 를 먼저 설치할게요. 끝나면 이 창을 닫고 NEO에서 다시 [설치하기]를 눌러 주세요.'; winget install -e --id OpenJS.NodeJS.LTS --silent --disable-interactivity --accept-source-agreements --accept-package-agreements }"},
    "gemini": {"mac": "brew install --cask antigravity-cli || curl -fsSL https://antigravity.google/cli/install.sh | bash",
               "win": "Write-Host 'Google Antigravity CLI(Gemini) 를 설치할게요...'; irm https://antigravity.google/cli/install.ps1 | iex; "
                      "Write-Host ''; Write-Host '끝났어요. 이 창을 닫고 NEO에서 [내 계정으로 로그인]을 눌러 주세요.'"},
}


def login_cmd(who):
    b = bin_of(who)
    if not b:
        return None
    q = f'& "{b}"' if WIN else json.dumps(b)    # PowerShell 은 따옴표만 있으면 실행하지 않고 글자로 출력한다 → & 필요
    if who == "claude":
        return f"{q} auth login"
    if who == "codex":
        return f"{q} login"
    if who == "gemini":
        return q   # 처음 실행하면 Google 로그인 창이 열린다. 로그인 후 창을 닫으면 된다.
    return None


# ------------------------------------------------------------------ Liner 계정 로그인 (Liner Scholar MCP, OAuth)
# 라이너 계정으로 로그인하면 Claude·GPT가 라이너 논문 검색(search_papers·fetch_paper 등)을 도구로 쓴다.
# 비용은 API 충전금이 아니라 본인 라이너 계정(요금제)으로 처리된다.
LINER_MCP = "https://api.liner.com/v1/mcp"
_LL = {"t": 0, "v": {"claude": False, "codex": False}}


def liner_login_status(fresh=False):
    if not fresh and time.time() - _LL["t"] < 300:
        return _LL["v"]
    v = {"claude": False, "codex": False}
    cb = bin_of("claude")
    if cb:
        rc, out = _run([cb, "mcp", "get", "liner"], timeout=40)
        v["claude"] = rc == 0 and LINER_MCP in out and "connected" in out.lower() and "needs auth" not in out.lower()
    xb = bin_of("codex")
    if xb:
        rc, out = _run([xb, "mcp", "list"], timeout=40)
        for line in out.splitlines():
            if line.split()[:1] == ["liner"]:
                low = line.lower()
                v["codex"] = LINER_MCP in line and "not logged in" not in low and "oauth" in low
    _LL.update(t=time.time(), v=v)
    return v


def liner_login(who):
    """터미널에서 라이너 서버를 등록하고 라이너 공식 로그인 창(브라우저)을 연다."""
    q = (lambda x: '& "' + x + '"') if WIN else shlex.quote
    if who == "codex":
        b = bin_of("codex")
        if not b:
            return {"error": "ChatGPT(Codex)가 설치돼 있지 않아요"}
        cmd = f"{q(b)} mcp add liner --url {LINER_MCP}; {q(b)} mcp login liner"
    elif who == "claude":
        b = bin_of("claude")
        if not b:
            return {"error": "Claude Code가 설치돼 있지 않아요"}
        msg = "이제 열리는 Claude 창에서 /mcp 를 입력 → liner 선택 → Authenticate 를 누르고, 브라우저에서 라이너에 로그인하세요. 끝나면 /exit"
        cmd = (f"{q(b)} mcp add --transport http -s user liner {LINER_MCP}; "
               + (f"Write-Host '{msg}'; " if WIN else f"echo {q(msg)}; ") + f"{q(b)}")
    else:
        return {"error": "Claude 또는 ChatGPT로만 로그인할 수 있어요"}
    _LL["t"] = 0
    _ST.pop("liner", None)
    open_terminal(cmd, "Liner 로그인")
    return {"ok": True}


def open_terminal(command, title="NEO"):
    """사용자가 보고 직접 진행하도록 터미널 창에서 명령을 실행한다."""
    if WIN:
        refresh = ("$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + "
                   "[Environment]::GetEnvironmentVariable('Path','User') + ';' + $env:APPDATA + '\\npm'; ")
        subprocess.Popen(["cmd", "/c", "start", title, "powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", refresh + command],
                         env=osutil.env_path())
    elif osutil.MAC:
        script = f'tell application "Terminal" to do script {json.dumps(command)}\ntell application "Terminal" to activate'
        subprocess.Popen(["osascript", "-e", script])
    else:
        subprocess.Popen(["x-terminal-emulator", "-e", "bash", "-lc", command + "; exec bash"])


# 윈도우 기본 PowerShell 5.1 은 내려받을 때 진행 막대를 그리느라 수십 배 느려진다 → 끄고, 오래된 TLS 기본값도 1.2로
WIN_FAST = "$ProgressPreference = 'SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; "
INSTALLING = {}   # 설치 창을 띄운 시각 — 설치 중에는 그 AI 프로그램을 실행해 보지 않는다 (윈도우에서 파일이 잠겨 설치가 느려지거나 실패)


def installing(who):
    return time.time() - INSTALLING.get(who, 0) < 900


def install(who):
    cmd = INSTALL.get(who, {}).get("win" if WIN else "mac")
    if not cmd:
        return {"error": "설치가 필요 없는 AI예요"}
    if WIN:
        ps1 = Path(__file__).resolve().parent / "win_install.ps1"
        if who in ("claude", "gemini") and ps1.exists():   # 진행률을 보여 주며 빠르게 받는 NEO 설치 (실패하면 안에서 공식 스크립트로)
            cmd = f'& "{ps1}" {who}'
        cmd = WIN_FAST + cmd
    INSTALLING[who] = time.time()
    open_terminal(cmd, f"{AI[who]['name']} 설치")
    _ST.pop(who, None)
    return {"ok": True, "command": cmd}


def login(who):
    cmd = login_cmd(who)
    if not cmd:
        return {"error": f"{AI[who]['name']} 도구가 아직 설치되지 않았어요"}
    open_terminal(cmd, f"{AI[who]['name']} 로그인")
    _ST.pop(who, None)
    _GEMS["v"] = None
    return {"ok": True, "command": cmd}


# ------------------------------------------------------------------ Liner (OpenAI 호환 API, 스트리밍)
LINER_URL = "https://platform.liner.com/api/v1/chat/completions"


def liner_key():
    return ((settings().get("liner") or {}).get("key") or "").strip()


def liner_run(prompt, model, effort, on_event=None, timeout=300, stop=None):
    key = liner_key()
    if not key:
        raise RuntimeError("Liner API 키가 없습니다 (설정에서 넣어 주세요)")
    body = {"model": model, "stream": True, "messages": [{"role": "user", "content": prompt}]}
    if effort and effort != "auto" and "gemini" not in model:
        body["reasoning_effort"] = effort
    req = urllib.request.Request(LINER_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "Accept": "text/event-stream"})
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        msg = e.read()[:300].decode(errors="replace")
        if e.code == 402:
            raise RuntimeError("Liner 충전 잔액이 부족해요 (platform.liner.com 에서 충전)")
        if e.code in (401, 403):
            raise RuntimeError("Liner API 키가 맞지 않아요 — 로그인 문제")
        if e.code == 429:
            raise RuntimeError("Liner rate limit 429")
        raise RuntimeError(f"Liner 오류 {e.code}: {msg}")
    out = []
    for raw in r:
        if stop and stop.is_set():
            break
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            ch = (json.loads(data).get("choices") or [{}])[0].get("delta") or {}
        except ValueError:
            continue
        t = ch.get("content") or ""
        if t:
            out.append(t)
            on_event and on_event("text", t)
    return "".join(out).strip()


# ------------------------------------------------------------------ 로컬 LLM 안내
LOCAL_CATALOG = [
    {"id": "qwen3:4b", "name": "Qwen3 4B", "size_gb": 2.6, "ram": 8, "use": "가벼운 대화·요약. 8GB 램 노트북도 OK"},
    {"id": "qwen3:14b", "name": "Qwen3 14B", "size_gb": 9.3, "ram": 16, "use": "일상 대화·글쓰기 대부분 (16GB 이상 추천)"},
    {"id": "qwen2.5-coder:14b", "name": "Qwen2.5 Coder 14B", "size_gb": 9.0, "ram": 16, "use": "코딩 전용 (Coder 엔진)"},
    {"id": "gpt-oss:20b", "name": "GPT-OSS 20B", "size_gb": 13, "ram": 24, "use": "깊은 추론 (Deep 엔진, 24GB 이상)"},
    {"id": "qwen3-vl:8b", "name": "Qwen3-VL 8B", "size_gb": 6.1, "ram": 16, "use": "사진·스크린샷 이해 (Vision 엔진)"},
]


def hardware():
    import platform
    ram = 0
    try:
        if osutil.MAC:
            ram = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2**30
        elif WIN:
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("m", ctypes.c_ulong), ("t", ctypes.c_ulonglong)] + \
                           [(f"x{i}", ctypes.c_ulonglong) for i in range(6)]
            m = M()
            m.l = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            ram = m.t / 2**30
        else:
            ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except Exception:
        pass
    import shutil as _sh
    free = _sh.disk_usage(str(HOME)).free / 2**30
    return {"os": platform.system(), "cpu": platform.machine(), "ram_gb": round(ram), "disk_free_gb": round(free),
            "apple_silicon": osutil.MAC and platform.machine() == "arm64"}


def local_recommend(hw=None):
    hw = hw or hardware()
    ok = [m for m in LOCAL_CATALOG if m["ram"] <= max(hw["ram_gb"], 8) and m["size_gb"] + 5 < hw["disk_free_gb"]]
    return [dict(m, fits=m in ok) for m in LOCAL_CATALOG]


# ------------------------------------------------------------------ 새 모델 감지 · 알림 · 자동 전환
def _family(who, mid):
    """같은 계열인지 비교하는 열쇠: 숫자를 뺀 이름 (claude-opus-5-5 → claude-opus, gpt-6.2-sol → gpt-sol)."""
    return re.sub(r"[-.]?\d+(\.\d+)?", "", mid).strip("-.")


def _ver(mid):
    return tuple(int(x) for x in re.findall(r"\d+", mid)[:3]) or (0,)


def check_new_models():
    """연결된(로그인·요금제 확인된) AI마다 지금 쓸 수 있는 모델을 예전 목록과 비교한다.
    새 모델은 알림에 넣고, 사용자가 그 계열의 이전 최신 모델을 쓰고 있었으면 새 모델로 바로 바꾼다."""
    st = settings()
    known = st.setdefault("known_models", {})
    news = st.setdefault("model_news", [])
    changed = False
    for who in chosen():
        try:
            if who == "liner" or not status(who, quick=True).get("ready"):
                continue
            ids = [m for m, *_ in models_for(who)]
            names = {m: n for m, n, *_ in models_for(who)}
        except Exception:
            continue
        if not ids:
            continue
        prev = known.get(who)
        known[who] = sorted(set(ids) | set(prev or []))
        if prev is None:                      # 처음 보는 AI: 기준만 기록
            changed = True
            continue
        fresh = [m for m in ids if m not in prev]
        if not fresh:
            continue
        changed = True
        cur = (st.get("models") or {}).get(who)
        for m in fresh:
            item = {"who": who, "id": m, "name": names.get(m, m), "t": int(time.time()), "switched": False, "seen": False}
            fam = _family(who, m)
            same = [x for x in prev if _family(who, x) == fam]
            # 자동 전환: 지금 고른 모델이 같은 계열의 (예전) 최신이었고, 새 모델이 더 높은 버전이면
            if cur and _family(who, cur) == fam and same and cur == max(same, key=_ver) and _ver(m) > _ver(cur):
                st.setdefault("models", {})[who] = m
                item["switched"] = True
                item["from"] = cur
                cur = m
            news.append(item)
    if changed:
        st["model_news"] = news[-30:]
        save_settings(st)
    return [n for n in st.get("model_news", []) if not n.get("seen")]


def mark_news_seen():
    st = settings()
    for n in st.get("model_news", []):
        n["seen"] = True
    save_settings(st)
