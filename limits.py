"""계정에 할당된 AI 사용 한도(남은 양·초기화 시각)를 각 회사 계정에서 그대로 읽어 온다.
NEO 안에서 센 사용량이 아니라, Claude·ChatGPT(Codex)·Gemini 계정 자체의 한도다.
토큰은 이 컴퓨터의 각 CLI가 저장해 둔 것을 읽기만 하고, 그 토큰을 발급한 회사 서버에만 보낸다."""
import json, os, subprocess, sys, time, glob, urllib.request
from datetime import datetime
from pathlib import Path

HOME = Path.home()
_CACHE = {}
TTL = 60


def _ts(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if v > 1e9 else time.time() + float(v)
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def _get(url, token, headers=None, body=None, timeout=12):
    h = {"Authorization": "Bearer " + token, "Content-Type": "application/json", "User-Agent": "neo-app"}
    h.update(headers or {})
    r = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=h)
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return json.loads(f.read().decode() or "{}")


# ---------------- Claude ----------------
def _claude_token():
    f = HOME / ".claude" / ".credentials.json"
    raw = ""
    if f.exists():
        raw = f.read_text(encoding="utf-8")
    elif sys.platform == "darwin":
        try:
            raw = subprocess.run(["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                                 capture_output=True, text=True, timeout=8).stdout.strip()
        except Exception:
            raw = ""
    if not raw:
        return None
    try:
        o = json.loads(raw).get("claudeAiOauth") or {}
        return o.get("accessToken"), o.get("subscriptionType") or ""
    except Exception:
        return None


CLAUDE_NAMES = {"five_hour": "5시간 한도", "seven_day": "주간 한도 (모든 모델)", "seven_day_opus": "주간 한도 (Opus)",
                "seven_day_sonnet": "주간 한도 (Sonnet)", "seven_day_oauth_apps": "주간 한도 (연결 앱)"}


def claude():
    t = _claude_token()
    if not t:
        return {"ok": False, "why": "Claude에 로그인한 기록이 없어요. NEO에서 Claude를 한 번 쓰면 보여요."}
    tok, plan = t
    try:
        j = _get("https://api.anthropic.com/api/oauth/usage", tok, {"anthropic-beta": "oauth-2025-04-20"})
    except Exception as e:
        return {"ok": False, "why": "Claude 계정 사용량을 못 읽었어요 (" + str(getattr(e, "code", "") or type(e).__name__) + "). Claude를 한 번 쓰고 다시 열어 주세요."}
    rows = []
    for k, v in j.items():
        if isinstance(v, dict) and "utilization" in v and v.get("utilization") is not None:
            rows.append({"name": CLAUDE_NAMES.get(k, k), "used": round(float(v["utilization"]), 1), "reset": _ts(v.get("resets_at"))})
    extra = []
    x = j.get("extra_usage") or {}
    if isinstance(x, dict) and x.get("is_enabled"):
        extra.append("추가 사용량 켜짐" + (f" · {x.get('used_credits', 0)}/{x.get('monthly_limit')} 크레딧 사용" if x.get("monthly_limit") else ""))
    return {"ok": True, "plan": plan, "rows": rows, "extra": extra}


# ---------------- ChatGPT (Codex) ----------------
def codex():
    files = sorted(glob.glob(str(HOME / ".codex" / "sessions" / "*" / "*" / "*" / "*.jsonl")), key=os.path.getmtime, reverse=True)[:15]
    rl = None
    for f in files:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError:
            continue
        for ln in reversed(lines):
            if '"rate_limits"' not in ln:
                continue
            try:
                o = json.loads(ln)
            except ValueError:
                continue
            p = o.get("payload") or o
            rl = p.get("rate_limits") or (p.get("info") or {}).get("rate_limits")
            if rl:
                break
        if rl:
            break
    plan = ""
    try:
        a = json.loads((HOME / ".codex" / "auth.json").read_text(encoding="utf-8"))
        plan = (a.get("tokens") or {}).get("plan_type") or a.get("plan_type") or ""
    except Exception:
        pass
    if not rl:
        return {"ok": False, "why": "아직 기록이 없어요. NEO에서 ChatGPT를 한 번 쓰면 계정 한도가 보여요."}
    rows = []
    for k, label in (("primary", "단기 한도"), ("secondary", "주간 한도")):
        v = rl.get(k)
        if not v:
            continue
        reset = _ts(v.get("resets_at")) or (time.time() + v["resets_in_seconds"] if v.get("resets_in_seconds") else None)
        used = float(v.get("used_percent") or 0)
        if reset and reset < time.time():
            used = 0.0          # 이미 초기화된 창
        wm = v.get("window_minutes")
        if wm:
            label = (f"{wm // 60}시간 한도" if wm < 1440 else ("주간 한도" if wm >= 10080 else f"{wm // 1440}일 한도"))
        rows.append({"name": label, "used": round(used, 1), "reset": reset})
    extra = []
    c = rl.get("credits") or {}
    if c.get("unlimited"):
        extra.append("크레딧 무제한")
    elif c.get("has_credits"):
        extra.append(f"남은 크레딧 {c.get('balance')}")
    return {"ok": True, "plan": plan, "rows": rows, "extra": extra, "note": "마지막으로 ChatGPT를 쓴 시점 기준"}


# ---------------- Gemini ----------------
def gemini():
    f = HOME / ".gemini" / "oauth_creds.json"
    if not f.exists():
        return {"ok": False, "why": "Gemini에 Google 계정으로 로그인한 기록이 없어요."}
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {"ok": False, "why": "Gemini 로그인 정보를 읽지 못했어요."}
    if c.get("expiry_date") and c["expiry_date"] / 1000 < time.time():
        return {"ok": False, "why": "Gemini 로그인이 잠시 만료됐어요. NEO에서 Gemini를 한 번 쓰면 다시 보여요."}
    tok = c.get("access_token")
    base = "https://cloudcode-pa.googleapis.com/v1internal:"
    try:
        a = _get(base + "loadCodeAssist", tok, body={"metadata": {"ideType": "IDE_UNSPECIFIED", "platform": "PLATFORM_UNSPECIFIED", "pluginType": "GEMINI"}})
        proj = a.get("cloudaicompanionProject")
        tier = (a.get("currentTier") or {}).get("name") or ""
        q = _get(base + "retrieveUserQuota", tok, body={"project": proj} if proj else {})
    except Exception as e:
        return {"ok": False, "why": "Gemini 계정 한도를 못 읽었어요 (" + str(getattr(e, "code", "") or type(e).__name__) + ")."}
    rows = []
    for b in q.get("buckets") or []:
        frac = b.get("remainingFraction")
        if frac is None:
            continue
        rows.append({"name": (b.get("modelId") or "모델") + (" · " + b["tokenType"].lower() if b.get("tokenType") else ""),
                     "used": round((1 - float(frac)) * 100, 1), "reset": _ts(b.get("resetTime"))})
    rows.sort(key=lambda r: -r["used"])
    return {"ok": True, "plan": tier, "rows": rows[:6], "extra": []}


def all_limits(force=False):
    if os.environ.get("NEO_LIMITS_DEMO"):        # 개발용 화면 확인 (실제 계정에 접속하지 않음)
        t = time.time()
        return {"claude": {"ok": True, "plan": "pro", "rows": [{"name": "5시간 한도", "used": 34.0, "reset": t + 7600}, {"name": "주간 한도 (모든 모델)", "used": 12.0, "reset": t + 400000}], "extra": []},
                "codex": codex(), "gemini": {"ok": False, "why": "데모: Gemini 정보 없음"}}
    out = {}
    for k, fn in (("claude", claude), ("codex", codex), ("gemini", gemini)):
        c = _CACHE.get(k)
        if c and not force and time.time() - c[0] < TTL:
            out[k] = c[1]
            continue
        try:
            r = fn()
        except Exception as e:
            r = {"ok": False, "why": "읽는 중 오류: " + type(e).__name__}
        _CACHE[k] = (time.time(), r)
        out[k] = r
    return out
