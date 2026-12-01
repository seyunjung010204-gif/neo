"""NEO 회원 · 동기화 (Supabase).

- 회원가입/로그인: 이메일+비밀번호(NEO 회원), Google(Supabase OAuth, PKCE), 네이버(Edge Function).
- 로그인 정보(refresh token)는 이 컴퓨터의 .session.json 에만 둔다.
- 서버로는 대화·설정(비밀 키 제외)·고른 AI 목록만 올린다. API 키·AI 계정 로그인은 컴퓨터마다 따로.
- 같은 계정으로 다른 컴퓨터에서 로그인하면 대화와 설정을 내려받아 이어서 작업한다.
"""
import base64, hashlib, json, os, platform, secrets, threading, time, urllib.error, urllib.parse, urllib.request, uuid
from pathlib import Path

APP = Path(__file__).resolve().parent
import osutil
DATA = osutil.DATA
SESSION = DATA / ".session.json"
DEVICE = DATA / ".device_id"
CONF = APP / "neo_config.json"          # 공개해도 되는 값만 (Supabase 주소·publishable key)
CONV = DATA / "data" / "conversations"
SETTINGS = DATA / "settings.json"

# 서버로 올리지 않는 설정 (비밀 키 · 이 컴퓨터 전용 값)
SECRET_KEYS = {"naver_map", "naver_search", "tmap", "vercel", "liner", "api_keys", "supabase"}
LOCAL_ONLY = {"city", "work_dir", "user_name", "blocked_models", "local_models"}

_PKCE = {}
_lock = threading.Lock()


def conf():
    try:
        c = json.loads(CONF.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        c = {}
    return c.get("supabase_url", "").rstrip("/"), c.get("supabase_key", "")


def device_id():
    if not DEVICE.exists():
        DEVICE.write_text(uuid.uuid4().hex, encoding="utf-8")
    return DEVICE.read_text(encoding="utf-8", errors="replace").strip()


# ------------------------------------------------------------------ HTTP
class AuthError(RuntimeError):
    pass


def _req(method, path, body=None, token=None, headers=None, timeout=15):
    url, key = conf()
    if not url:
        raise AuthError("회원 서버 설정이 없습니다")
    h = {"apikey": key, "Content-Type": "application/json", "Authorization": f"Bearer {token or key}"}
    h.update(headers or {})
    req = urllib.request.Request(url + path, method=method, headers=h,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        raw = urllib.request.urlopen(req, timeout=timeout).read()
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read())
            msg = j.get("msg") or j.get("error_description") or j.get("message") or j.get("error") or ""
            code = j.get("error_code") or j.get("code") or ""
        except Exception:
            msg, code = "", ""
        raise AuthError(_ko(code, msg, e.code))
    except urllib.error.URLError:
        raise AuthError("회원 서버에 연결하지 못했습니다 (인터넷 연결을 확인해 주세요)")


def _ko(code, msg, status):
    m = (msg or "").lower()
    table = [("invalid login", "이메일 또는 비밀번호가 맞지 않습니다"),
             ("email not confirmed", "이메일 인증을 아직 하지 않았어요. 받은 메일의 링크를 눌러 주세요"),
             ("already registered", "이미 가입된 이메일이에요. 로그인해 주세요"),
             ("password should be", "비밀번호는 8자 이상으로 정해 주세요"),
             ("rate limit", "잠시 후 다시 시도해 주세요 (요청이 너무 많아요)"),
             ("unable to validate email", "이메일 주소 형식이 맞지 않아요"),
             ("refresh token", "로그인이 만료되었어요. 다시 로그인해 주세요")]
    for k, v in table:
        if k in m or k.replace(" ", "_") in (code or ""):
            return v
    return f"회원 서버 오류 ({status}) {msg}".strip()


# ------------------------------------------------------------------ 세션
def _save(s):
    s = {k: s.get(k) for k in ("access_token", "refresh_token", "expires_at", "user")}
    if not s.get("expires_at"):
        s["expires_at"] = time.time() + 3000
    SESSION.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(SESSION, 0o600)
    except OSError:
        pass
    return s


def _load():
    try:
        return json.loads(SESSION.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


def token():
    """유효한 access token (필요하면 갱신). 로그인 안 했으면 None."""
    with _lock:
        s = _load()
        if not s:
            return None
        if s.get("expires_at", 0) - time.time() > 60:
            return s["access_token"]
        try:
            n = _req("POST", "/auth/v1/token?grant_type=refresh_token", {"refresh_token": s["refresh_token"]})
            n["user"] = n.get("user") or s.get("user")
            return _save(n)["access_token"]
        except AuthError as e:
            if "만료" in str(e) or "400" in str(e) or "401" in str(e):
                SESSION.unlink(missing_ok=True)
            return None


def me():
    """→ {"id","email","name","provider"} 또는 None"""
    s = _load()
    t = token() if s else None
    if not t:
        return None
    u = (_load() or {}).get("user") or {}
    name, role = "", "user"
    try:
        p = _req("GET", f"/rest/v1/profiles?id=eq.{u.get('id')}&select=name,provider,role", token=t)
        if p:
            name = p[0].get("name") or ""
            role = p[0].get("role") or "user"
    except AuthError:
        pass
    meta = u.get("user_metadata") or {}
    return {"id": u.get("id"), "email": u.get("email", ""), "provider": (u.get("app_metadata") or {}).get("provider", "email"),
            "name": name or meta.get("name") or meta.get("full_name") or (u.get("email") or "").split("@")[0], "role": role}


def signup(email, password, name, redirect):
    r = _req("POST", "/auth/v1/signup?redirect_to=" + urllib.parse.quote(redirect),
             {"email": email.strip(), "password": password, "data": {"name": name.strip()}})
    if r.get("access_token"):
        _save(r)
        after_login()
        return {"ok": True, "logged_in": True}
    return {"ok": True, "confirm": True}   # 이메일 인증 필요


def login(email, password):
    r = _req("POST", "/auth/v1/token?grant_type=password", {"email": email.strip(), "password": password})
    _save(r)
    after_login()
    return {"ok": True}


def logout():
    t = token()
    if t:
        try:
            _req("POST", "/auth/v1/logout?scope=local", {}, token=t)     # 이 기기만 (다른 기기는 그대로)
        except AuthError:
            pass
    SESSION.unlink(missing_ok=True)
    return {"ok": True}


def set_name(name):
    t = token()
    u = (_load() or {}).get("user") or {}
    if not t:
        raise AuthError("로그인이 필요합니다")
    _req("PATCH", f"/rest/v1/profiles?id=eq.{u['id']}", {"name": name.strip()[:40], "updated_at": "now()"}, token=t)
    return {"ok": True}


def resend(email, redirect):
    _req("POST", "/auth/v1/resend?redirect_to=" + urllib.parse.quote(redirect), {"type": "signup", "email": email.strip()})
    return {"ok": True}


# ------------------------------------------------------------------ Google (PKCE)
def oauth_url(provider, redirect):
    url, _ = conf()
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    _PKCE[state] = (verifier, time.time())
    q = urllib.parse.urlencode({"provider": provider, "redirect_to": redirect + "?state=" + state,
                                "code_challenge": challenge, "code_challenge_method": "s256"})
    return f"{url}/auth/v1/authorize?{q}"


def oauth_finish(code, state):
    v = _PKCE.pop(state, None)
    if not v:
        raise AuthError("로그인 요청이 만료되었어요. 다시 시도해 주세요")
    r = _req("POST", "/auth/v1/token?grant_type=pkce", {"auth_code": code, "code_verifier": v[0]})
    _save(r)
    after_login()
    return {"ok": True}


# ------------------------------------------------------------------ 네이버 (Edge Function이 네이버 코드를 Supabase 로그인으로 바꿔 준다)
def naver_url(redirect):
    state = secrets.token_urlsafe(16)
    _PKCE["naver:" + state] = ("", time.time())
    r = _req("POST", "/functions/v1/naver-auth", {"action": "url", "redirect": redirect, "state": state})
    return r["url"]


def naver_finish(code, state, redirect):
    if not _PKCE.pop("naver:" + state, None):
        raise AuthError("로그인 요청이 만료되었어요. 다시 시도해 주세요")
    r = _req("POST", "/functions/v1/naver-auth", {"action": "login", "code": code, "state": state, "redirect": redirect})
    s = _req("POST", "/auth/v1/verify", {"type": "magiclink", "token_hash": r["token_hash"]})
    _save(s)
    after_login()
    return {"ok": True}


# ------------------------------------------------------------------ 동기화
def _settings_public():
    try:
        st = json.loads(SETTINGS.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        st = {}
    return {k: v for k, v in st.items() if k not in SECRET_KEYS and k not in LOCAL_ONLY}


def _iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ts)) + "+00:00"


def _ts(iso):
    try:
        from datetime import datetime
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


def push(kind, key, data, deleted=False, updated=None):
    t = token()
    if not t:
        return False
    try:
        _req("POST", "/rest/v1/sync_items?on_conflict=user_id,kind,key",
             [{"kind": kind, "key": key, "data": data, "deleted": deleted, "updated_at": _iso(updated or time.time())}],
             token=t, headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
        return True
    except AuthError:
        return False


def push_async(*a, **k):
    threading.Thread(target=push, args=a, kwargs=k, daemon=True).start()


def push_settings():
    push_async("settings", "main", _settings_public())


def sync_all():
    """서버와 대화·설정을 맞춘다 (나중에 바뀐 쪽이 이긴다). → {"down": n, "up": n}"""
    t = token()
    if not t:
        return {"error": "로그인이 필요합니다"}
    CONV.mkdir(parents=True, exist_ok=True)
    remote = {}
    off = 0
    while True:
        rows = _req("GET", f"/rest/v1/sync_items?select=kind,key,data,deleted,updated_at&order=updated_at.asc&limit=500&offset={off}", token=t)
        for r in rows:
            remote[(r["kind"], r["key"])] = r
        if len(rows) < 500:
            break
        off += 500
    down = up = 0
    # 대화
    local = {f.stem: f for f in CONV.glob("*.json")}
    for (kind, key), r in remote.items():
        if kind != "conversation":
            continue
        f = local.get(key)
        rts = _ts(r["updated_at"])
        lts = 0
        if f:
            try:
                lts = float(json.loads(f.read_text(encoding="utf-8")).get("updated") or f.stat().st_mtime)
            except Exception:
                lts = f.stat().st_mtime
        if r["deleted"]:
            continue    # 다른 컴퓨터에서 지운 대화는 이 컴퓨터에서는 지우지 않고 그대로 둔다
        if rts > lts + 1:
            d = r["data"]
            d["updated"] = rts
            (CONV / f"{key}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            down += 1
    for key, f in local.items():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        lts = float(d.get("updated") or f.stat().st_mtime)
        r = remote.get(("conversation", key))
        if not r or lts > _ts(r["updated_at"]) + 1:
            if push("conversation", key, d, updated=lts):
                up += 1
    # 설정 (비밀 키 제외) — 서버 쪽이 더 새로우면 덮되, 이 컴퓨터의 키는 그대로
    r = remote.get(("settings", "main"))
    lst = SETTINGS.stat().st_mtime if SETTINGS.exists() else 0
    uid = ((_load() or {}).get("user") or {}).get("id") or "x"
    first = DATA / "data" / f".synced_{uid}"
    # 이 컴퓨터에서 이 계정으로 처음 동기화하면, 방금 설치하며 만든 설정보다 계정에 저장된 설정을 따른다
    rdata = (r or {}).get("data") or {}
    useful = bool(rdata.get("ais") or rdata.get("assistant_name") or len(rdata) >= 3)   # 빈 설정으로는 덮지 않는다
    if r and useful and (not first.exists() or _ts(r["updated_at"]) > lst + 1):
        try:
            st = json.loads(SETTINGS.read_text(encoding="utf-8", errors="replace")) if SETTINGS.exists() else {}
        except Exception:
            st = {}
        keep = {k: v for k, v in st.items() if k in SECRET_KEYS or k in LOCAL_ONLY}
        st = dict(r["data"], **keep)
        SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        down += 1
    elif _settings_public() and (first.exists() or not useful):     # 새 컴퓨터의 빈 기본값으로 계정 설정을 덮지 않는다
        push("settings", "main", _settings_public(), updated=lst or time.time())
    try:
        first.parent.mkdir(parents=True, exist_ok=True)
        first.write_text("1", encoding="utf-8")
    except Exception:
        pass
    try:
        _req("POST", "/rest/v1/devices?on_conflict=user_id,device_id",
             [{"device_id": device_id(), "name": platform.node()[:60], "os": platform.system(), "last_seen": _iso(time.time())}],
             token=t, headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
    except AuthError:
        pass
    return {"down": down, "up": up}


def _switch_owner():
    """한 컴퓨터를 여러 사람이 쓸 때: 대화 폴더를 계정별로 바꿔 끼운다 (지우지 않고 옮긴다)."""
    u = (_load() or {}).get("user") or {}
    uid = u.get("id")
    if not uid:
        return
    own = DATA / "data" / ".owner"
    cur = own.read_text(encoding="utf-8", errors="replace").strip() if own.exists() else ""
    if cur == uid:
        return
    import shutil
    store = DATA / "data" / "accounts"
    if cur and CONV.exists():
        dst = store / cur / "conversations"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst = dst.with_name("conversations_" + time.strftime("%Y%m%d%H%M%S"))
        shutil.move(str(CONV), str(dst))
    mine = store / uid / "conversations"
    if mine.exists() and not CONV.exists():
        shutil.move(str(mine), str(CONV))
    CONV.mkdir(parents=True, exist_ok=True)
    own.write_text(uid, encoding="utf-8")


def after_login():
    try:
        (SESSION.parent / "login_at").write_text(str(time.time()))
    except Exception:
        pass
    _switch_owner()
    threading.Thread(target=lambda: _safe(sync_all), daemon=True).start()


def _safe(fn):
    try:
        fn()
    except Exception:
        pass


# ---------------- 버그·개선 제보 · 릴리스 노트 ----------------
def _tok():
    t = token()
    if not t:
        raise AuthError("로그인이 필요해요")
    return t


def feedback_submit(kind, title, body, context):
    r = _req("POST", "/rest/v1/feedback", {"kind": "bug" if kind == "bug" else "idea", "title": title.strip()[:200],
                                           "body": (body or "").strip()[:8000], "context": context or {}},
             token=_tok(), headers={"Prefer": "return=representation"})
    return r[0] if isinstance(r, list) and r else r


def feedback_list(status=None):
    q = "/rest/v1/feedback?select=*&order=created_at.desc&limit=200"
    if status:
        q += "&status=eq." + urllib.parse.quote(status)
    return _req("GET", q, token=_tok())


def feedback_update(fid, fields):
    allowed = {k: v for k, v in fields.items() if k in ("status", "admin_note", "version_fixed")}
    allowed["updated_at"] = "now()"
    return _req("PATCH", f"/rest/v1/feedback?id=eq.{int(fid)}", allowed, token=_tok(), headers={"Prefer": "return=representation"})


def release_add(version, notes):
    return _req("POST", "/rest/v1/releases", {"version": version, "notes": notes}, token=_tok(),
                headers={"Prefer": "resolution=merge-duplicates"})


def release_notes(version):
    try:
        r = _req("GET", "/rest/v1/releases?select=version,notes&version=eq." + urllib.parse.quote(version), timeout=6)
        return r[0]["notes"] if r else None
    except Exception:
        return None
