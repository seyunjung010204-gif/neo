"""만든 앱에 DB 연결 (Replit·Bolt 방식) — SQLite(설정 없음) 또는 사용자 본인의 Supabase.

Supabase 관리 토큰(supabase.com → Account → Access Tokens)은 사용자가 NEO 설정에 직접 넣는다.
토큰은 이 컴퓨터 설정에만 있고 동기화·AI 프롬프트에는 들어가지 않는다.
"""
import json, re, secrets, time, urllib.error, urllib.request
from pathlib import Path

import cloud

API = "https://api.supabase.com/v1"


def token():
    return (cloud.settings().get("supabase") or {}).get("token") or ""


def _api(method, path, body=None, timeout=30):
    t = token()
    if not t:
        raise RuntimeError("설정에 Supabase 토큰을 먼저 넣어 주세요")
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {t}", "Content-Type": "application/json", "User-Agent": "NEO"})
    try:
        raw = urllib.request.urlopen(req, timeout=timeout).read()
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="ignore")[:300]
        if e.code == 401:
            raise RuntimeError("Supabase 토큰이 맞지 않아요 (설정에서 다시 넣어 주세요)")
        raise RuntimeError(f"Supabase 오류 ({e.code}) {msg}")
    except urllib.error.URLError:
        raise RuntimeError("Supabase 에 연결하지 못했어요 (인터넷 확인)")


def conf(work):
    try:
        return json.loads((Path(work) / ".neo" / "db.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_conf(work, c):
    d = Path(work) / ".neo"
    d.mkdir(parents=True, exist_ok=True)
    (d / "db.json").write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    gi = Path(work) / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    for need in (".env", ".env.*", ".neo/", "node_modules/", ".venv/"):
        if need not in lines:
            lines.append(need)
    gi.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _set_env(work, values):
    """.env 와 .env.local 의 해당 줄만 바꾸고 나머지는 그대로 둔다."""
    for name in (".env", ".env.local"):
        f = Path(work) / name
        lines = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
        keys = set(values)
        lines = [l for l in lines if l.split("=", 1)[0].strip() not in keys]
        lines += [f"{k}={v}" for k, v in values.items()]
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")


def connect_sqlite(work, path="data/app.db"):
    (Path(work) / Path(path).parent).mkdir(parents=True, exist_ok=True)
    c = {"type": "sqlite", "path": path, "t": int(time.time())}
    _write_conf(work, c)
    _set_env(work, {"DATABASE_PATH": path})
    return c


def projects():
    ps = _api("GET", "/projects")
    orgs = _api("GET", "/organizations")
    return {"projects": [{"ref": p["id"], "name": p.get("name"), "region": p.get("region"), "status": p.get("status"),
                          "org": p.get("organization_id")} for p in ps],
            "orgs": [{"id": o["id"], "name": o.get("name")} for o in orgs]}


def create_project(name, org, region="ap-northeast-2"):
    name = re.sub(r"[^\w-]", "-", name or "neo-app")[:40] or "neo-app"
    p = _api("POST", "/projects", {"name": name, "organization_id": org, "region": region, "db_pass": secrets.token_urlsafe(24)})
    return {"ref": p.get("id"), "status": p.get("status")}


def project_status(ref):
    return _api("GET", f"/projects/{ref}").get("status")


def connect_supabase(work, ref):
    st = project_status(ref)
    if st != "ACTIVE_HEALTHY":
        raise RuntimeError(f"프로젝트가 아직 준비 중이에요 ({st}) — 잠시 뒤 다시 눌러 주세요")
    keys = _api("GET", f"/projects/{ref}/api-keys")
    pub = next((k.get("api_key") for k in keys if k.get("type") == "publishable"), None) or \
        next((k.get("api_key") for k in keys if k.get("name") == "anon"), None)
    if not pub:
        raise RuntimeError("공개용 키(anon/publishable)를 찾지 못했어요")
    url = f"https://{ref}.supabase.co"
    c = {"type": "supabase", "ref": ref, "url": url, "t": int(time.time())}
    _write_conf(work, c)
    # 공개해도 되는 값만 (서버 전용 비밀 키는 넣지 않는다)
    _set_env(work, {"SUPABASE_URL": url, "SUPABASE_ANON_KEY": pub, "VITE_SUPABASE_URL": url, "VITE_SUPABASE_ANON_KEY": pub,
                    "NEXT_PUBLIC_SUPABASE_URL": url, "NEXT_PUBLIC_SUPABASE_ANON_KEY": pub})
    return c


def disconnect(work):
    f = Path(work) / ".neo" / "db.json"
    if f.exists():
        f.unlink()
    return {"ok": True}


def prompt_note(work):
    c = conf(work)
    if not c:
        return ""
    if c["type"] == "sqlite":
        return (f"[데이터베이스] 이 프로젝트는 SQLite 파일 `{c['path']}` 에 연결돼 있다. 표 만들기·데이터 확인은 db_info·db_sql 도구로 한다. "
                "앱 코드에서는 파이썬 sqlite3, Node 는 node:sqlite 로 이 파일(.env 의 DATABASE_PATH)을 연다. 표 구조를 바꾸면 schema.sql 에도 남긴다.")
    return (f"[데이터베이스] 이 프로젝트는 Supabase({c['url']})에 연결돼 있다. 표 만들기·확인은 db_info·db_sql 도구로 한다 "
            "(만든 SQL 은 supabase/migrations/ 에 파일로도 남긴다). 표마다 RLS 를 켜고 필요한 정책을 만든다. "
            "앱 코드는 @supabase/supabase-js 와 .env 의 SUPABASE_URL·SUPABASE_ANON_KEY(Vite: VITE_*, Next: NEXT_PUBLIC_*)를 쓴다. "
            "서버 전용 비밀 키는 코드에 넣지 않는다.")
