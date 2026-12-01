"""프로젝트(묶음)·섹션·채팅별 기억, 이 기기 정보, 리모트 컨트롤(같은 계정 + 페어링 코드 인증)."""
import hashlib, json, os, platform, secrets, socket, threading, time, uuid
from pathlib import Path

import osutil
import account

UD = osutil.DATA
PROJ = UD / "projects.json"
SECT = UD / "sections.json"
REMOTE = UD / "remote.json"
CONV = UD / "data" / "conversations"
_lock = threading.Lock()


def _rj(p, d):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return d


def _wj(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------- 프로젝트 ----------------
def projects():
    return _rj(PROJ, [])


def project(pid):
    return next((p for p in projects() if p.get("id") == pid), None)


def project_save(p):
    with _lock:
        ps = projects()
        p = dict(p)
        p["id"] = p.get("id") or "p" + uuid.uuid4().hex[:10]
        p["updated"] = time.time()
        p.setdefault("created", time.time())
        p.setdefault("device", device())
        for i, o in enumerate(ps):
            if o.get("id") == p["id"]:
                o.update(p)
                p = o
                break
        else:
            ps.insert(0, p)
        _wj(PROJ, ps)
    account.push_async("project", p["id"], p, updated=p["updated"])
    return p


def project_delete(pid):
    with _lock:
        _wj(PROJ, [p for p in projects() if p.get("id") != pid])
    for f in CONV.glob("*.json"):           # 그 안의 채팅은 지우지 않고 프로젝트에서만 뺀다
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if d.get("project") == pid:
                d.pop("project", None)
                f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    account.push_async("project", pid, {}, deleted=True)


def sync_projects():
    """다른 기기에서 만든·고친 프로젝트를 받아 온다 (나중에 바뀐 쪽이 이긴다)."""
    t = account.token()
    if not t:
        return 0
    rows = account._req("GET", "/rest/v1/sync_items?select=key,data,deleted,updated_at&kind=eq.project&limit=500", token=t)
    n = 0
    with _lock:
        ps = projects()
        idx = {p["id"]: p for p in ps}
        for r in rows:
            if r.get("deleted"):
                continue
            d = r.get("data") or {}
            loc = idx.get(r["key"])
            if not loc or float(d.get("updated") or 0) > float(loc.get("updated") or 0) + 1:
                d["id"] = r["key"]
                if loc:
                    loc.clear(); loc.update(d)
                else:
                    ps.append(d)
                n += 1
        if n:
            _wj(PROJ, ps)
    return n


def sections():
    return _rj(SECT, [])


def sections_save(v):
    _wj(SECT, v[:50])


# ---------------- 대화에 붙는 지침·기억 ----------------
def scope_text(conv_id, project_id=""):
    """프로젝트 지침·프로젝트 기억·이 채팅만의 기억을 프롬프트에 넣을 글로 만든다."""
    c = {}
    if conv_id:
        try:
            c = json.loads((CONV / f"{conv_id}.json").read_text(encoding="utf-8"))
        except Exception:
            c = {}
    out = []
    pid = c.get("project") or project_id
    p = project(pid) if pid else None
    if p:
        out.append(f"[이 대화가 속한 프로젝트: {p.get('name', '')}]" + (f"\n설명: {p['desc']}" if p.get("desc") else ""))
        if p.get("instructions"):
            out.append("[프로젝트 지침 — 반드시 따른다]\n" + p["instructions"][:6000])
        if p.get("memory"):
            out.append("[이 프로젝트에서 기억하고 있는 것]\n" + p["memory"][:4000])
        if p.get("share_memory"):
            notes = []
            for f in sorted(CONV.glob("*.json"), key=lambda x: -x.stat().st_mtime)[:40]:
                try:
                    d = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if d.get("project") == pid and d.get("id") != conv_id and d.get("memory"):
                    notes.append(f"- ({d.get('title', '')[:30]}) " + d["memory"][:400])
            if notes:
                out.append("[같은 프로젝트의 다른 채팅에서 기억한 것]\n" + "\n".join(notes[:10]))
    if c.get("memory"):
        out.append("[이 채팅에서만 기억할 것]\n" + c["memory"][:4000])
    return "\n\n".join(out)


# ---------------- 이 기기 ----------------
def device():
    st = _rj(UD / "settings.json", {})
    sysname = {"Darwin": "Mac", "Windows": "Windows", "Linux": "Linux"}.get(platform.system(), platform.system())
    name = st.get("device_name") or (socket.gethostname().split(".")[0] or sysname)
    return {"id": account.device_id(), "name": name, "os": sysname}


# ---------------- 리모트 컨트롤 ----------------
# 휴대폰 앱은 같은 NEO 계정으로 로그인한 뒤, 이 컴퓨터에 뜬 6자리 코드를 입력해야만 연결된다.
# 주고받는 내용은 계정별로 잠긴(RLS) sync_items 에만 오가므로 다른 계정은 읽을 수도 쓸 수도 없다.
RC = {"inbox": [], "code": None, "exp": 0, "seen": set(), "last": 0, "err": ""}


def rc_state():
    return _rj(REMOTE, {"on": False, "paired": []})


def _rc_save(s):
    _wj(REMOTE, s)


def _h(code):
    return hashlib.sha256((code + ":" + account.device_id()).encode()).hexdigest()


def rc_set(on):
    s = rc_state()
    s["on"] = bool(on)
    _rc_save(s)
    _beat()
    return s


def rc_pair_code():
    code = f"{secrets.randbelow(10 ** 6):06d}"
    RC["code"], RC["exp"] = code, time.time() + 600
    account.push_async("rc_pair", account.device_id(), {"hash": _h(code), "exp": RC["exp"], "device": device()})
    return {"code": code, "exp": RC["exp"]}


def rc_unpair(phone):
    s = rc_state()
    s["paired"] = [p for p in s.get("paired", []) if p.get("id") != phone]
    _rc_save(s)
    account.push_async("rc_paired", account.device_id() + ":" + phone, {}, deleted=True)
    return s


def _beat():
    s = rc_state()
    d = device()
    d.update(remote=bool(s.get("on")), seen=time.time(), version=(Path(__file__).parent / "VERSION").read_text().strip()
             if (Path(__file__).parent / "VERSION").exists() else "")
    account.push_async("device", d["id"], d)


def _rows(kind, since):
    t = account.token()
    if not t:
        return None
    iso = account._iso(since).replace("+", "%2B")
    return account._req("GET", f"/rest/v1/sync_items?select=key,data,deleted,updated_at&kind=eq.{kind}"
                               f"&deleted=eq.false&updated_at=gt.{iso}&order=updated_at.asc&limit=50", token=t)


def _poll():
    me = account.device_id()
    beat = 0
    while True:
        time.sleep(4)
        s = rc_state()
        if not s.get("on"):
            continue
        try:
            if time.time() - beat > 60:
                _beat()
                beat = time.time()
            since = RC["last"] or (time.time() - 120)
            claims = _rows("rc_claim", since) or []
            for r in claims:
                d = r.get("data") or {}
                if d.get("device") != me or not RC["code"] or time.time() > RC["exp"]:
                    continue
                if d.get("hash") == _h(RC["code"]):
                    ph = {"id": r["key"], "name": d.get("name") or "휴대폰", "platform": d.get("platform") or "", "at": time.time()}
                    s["paired"] = [p for p in s.get("paired", []) if p["id"] != ph["id"]] + [ph]
                    _rc_save(s)
                    RC["code"] = None
                    account.push_async("rc_paired", me + ":" + ph["id"], {"ok": True, "device": device()})
            ok = {p["id"] for p in s.get("paired", [])}
            cmds = _rows("rc_cmd", since) or []
            for r in cmds:
                d = r.get("data") or {}
                if r["key"] in RC["seen"] or d.get("device") != me:
                    continue
                RC["seen"].add(r["key"])
                if d.get("phone") not in ok:
                    continue            # 페어링하지 않은 기기의 명령은 무시
                RC["inbox"].append({"id": r["key"], "conv": d.get("conv") or "", "text": (d.get("text") or "")[:20000],
                                    "project": d.get("project") or "", "phone": d.get("phone")})
                account.push_async("rc_cmd", r["key"], dict(d, status="받음"), deleted=True)
            for r in claims + cmds:
                RC["last"] = max(RC["last"], account._ts(r["updated_at"]))
            RC["err"] = ""
        except Exception as e:
            RC["err"] = type(e).__name__


def rc_inbox():
    out, RC["inbox"] = RC["inbox"], []
    return out


threading.Thread(target=_poll, daemon=True).start()


# ---------------- GitHub 바로 연결 ----------------
_GIT = {}


def git_info(folder):
    """작업 폴더가 GitHub 저장소면 {"repo": "owner/name", "branch": "main"} (60초 캐시)."""
    if not folder or not os.path.isdir(folder):
        return {}
    c = _GIT.get(folder)
    if c and time.time() - c[0] < 60:
        return c[1]
    import publish, re
    out = {}
    try:
        url = publish._run(["git", "remote", "get-url", "origin"], cwd=folder, timeout=5)
        m = re.search(r"github\.com[:/]([^/]+/[^/.\s]+?)(?:\.git)?$", url.strip())
        if m:
            out["repo"] = m.group(1)
        out["branch"] = publish._run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=folder, timeout=5)
    except Exception:
        pass
    _GIT[folder] = (time.time(), out)
    return out


def github_repos():
    import publish
    gh = publish._gh()
    if not gh:
        return {"ok": False, "error": "GitHub CLI(gh)가 없어요. 설정 → 위치·지도·연결에서 GitHub를 먼저 연결해 주세요."}
    try:
        raw = publish._run([gh, "repo", "list", "--limit", "60", "--json", "nameWithOwner,description,isPrivate,updatedAt"], timeout=30)
        return {"ok": True, "repos": json.loads(raw or "[]")}
    except Exception as e:
        return {"ok": False, "error": "저장소 목록을 못 가져왔어요: " + str(e)[:200]}


def github_clone(repo):
    import publish, re
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or ""):
        return {"ok": False, "error": "저장소 이름은 owner/name 형식이어야 해요"}
    base = Path.home() / "NEO Projects"
    base.mkdir(exist_ok=True)
    dest = base / repo.split("/")[1]
    if (dest / ".git").is_dir():
        try:
            publish._run(["git", "pull", "--ff-only"], cwd=str(dest), timeout=120)
        except Exception:
            pass
        return {"ok": True, "folder": str(dest), "existed": True}
    gh = publish._gh()
    try:
        if gh:
            publish._run([gh, "repo", "clone", repo, str(dest)], timeout=300)
        else:
            publish._run(["git", "clone", f"https://github.com/{repo}.git", str(dest)], timeout=300)
        return {"ok": True, "folder": str(dest)}
    except Exception as e:
        return {"ok": False, "error": "가져오기 실패: " + str(e)[:300]}


def devices():
    """같은 계정으로 NEO를 쓰는 기기 목록."""
    t = account.token()
    me = device()
    if not t:
        return {"login": False, "me": me, "list": [me]}
    try:
        rows = account._req("GET", "/rest/v1/sync_items?select=key,data,updated_at&kind=eq.device&deleted=eq.false&limit=50", token=t)
    except Exception:
        rows = []
    out = []
    for r in rows:
        d = r.get("data") or {}
        d["id"] = r["key"]
        d["me"] = r["key"] == me["id"]
        out.append(d)
    if not any(d["me"] for d in out):
        out.insert(0, dict(me, me=True))
    return {"login": True, "me": me, "list": out}


def artifacts(limit=300):
    """대화에서 AI가 만든 파일(결과물)을 모은다."""
    out, seen = [], set()
    for f in sorted(CONV.glob("*.json"), key=lambda x: -x.stat().st_mtime)[:200]:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for m in d.get("messages", []):
            for p in m.get("parts") or []:
                for fe in p.get("files") or []:
                    k = fe.get("url") or fe.get("path")
                    if not k or k in seen:
                        continue
                    seen.add(k)
                    out.append({"name": fe.get("name") or Path(fe.get("path", "")).name, "url": fe.get("url", ""),
                                "path": fe.get("path", ""), "conv": d.get("id"), "title": d.get("title", ""),
                                "kind": d.get("kind", "chat"), "updated": d.get("updated", 0), "project": d.get("project", "")})
                    if len(out) >= limit:
                        return out
    return out
