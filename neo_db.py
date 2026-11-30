"""NEO 데이터베이스 도구 — Claude·GPT가 만든 앱의 DB(표 만들기·데이터 확인)를 다루는 MCP stdio 서버.

연결 정보는 작업 폴더의 .neo/db.json:
  {"type": "sqlite", "path": "data/app.db"}
  {"type": "supabase", "ref": "<프로젝트 ref>", "url": "https://<ref>.supabase.co"}
Supabase 관리 토큰은 NEO 설정 파일에서 직접 읽는다 — AI(프롬프트·명령줄)에는 절대 넘기지 않는다.
실행: python neo_db.py <NEO 데이터 폴더>   (작업 폴더에서)
"""
import json, re, sqlite3, sys, urllib.error, urllib.request
from pathlib import Path

DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / ".neo"
WORK = Path.cwd()


def conf():
    try:
        return json.loads((WORK / ".neo" / "db.json").read_text(encoding="utf-8"))
    except Exception:
        raise RuntimeError("이 폴더는 아직 DB에 연결되지 않았어요 (NEO에서 'DB 연결'을 먼저 해 주세요)")


def token():
    try:
        return (json.loads((DATA / "settings.json").read_text(encoding="utf-8")).get("supabase") or {}).get("token") or ""
    except Exception:
        return ""


DANGER = re.compile(r"\b(drop\s+(database|schema)|alter\s+(role|user)|create\s+(role|user)|grant\s+.*\bto\s+(postgres|service_role|supabase_admin)"
                    r"|(delete\s+from|truncate|drop\s+table|alter\s+table|update)\s+(auth|storage|realtime|vault|supabase_\w+)\.)", re.I | re.S)


def table_text(rows, limit=100):
    if not rows:
        return "(결과 없음)"
    cols = list(rows[0].keys())
    out = [" | ".join(cols), " | ".join("---" for _ in cols)]
    for r in rows[:limit]:
        out.append(" | ".join(str(r.get(c, ""))[:80].replace("\n", " ") for c in cols))
    if len(rows) > limit:
        out.append(f"… 외 {len(rows) - limit}줄")
    return "\n".join(out)


def run_sql(q):
    q = (q or "").strip()
    if not q:
        raise RuntimeError("SQL 이 비어 있어요")
    if DANGER.search(q):
        raise RuntimeError("데이터베이스·스키마 삭제, 권한 변경, 시스템(auth·storage) 표 변경은 할 수 없어요")
    c = conf()
    if c.get("type") == "sqlite":
        p = (WORK / c.get("path", "data/app.db")).resolve()
        p.relative_to(WORK.resolve())
        p.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(p))
        con.row_factory = sqlite3.Row
        try:
            if q.count(";") > 1 or (q.count(";") == 1 and not q.rstrip().endswith(";")):
                con.executescript(q)
                con.commit()
                return "실행했어요 (여러 문장)."
            cur = con.execute(q)
            con.commit()
            if cur.description:
                return table_text([dict(r) for r in cur.fetchall()])
            return f"실행했어요. 바뀐 줄: {cur.rowcount}"
        finally:
            con.close()
    if c.get("type") == "supabase":
        t = token()
        if not t:
            raise RuntimeError("NEO 설정에 Supabase 토큰이 없어요")
        req = urllib.request.Request(f"https://api.supabase.com/v1/projects/{c['ref']}/database/query", method="POST",
                                     data=json.dumps({"query": q}).encode(),
                                     headers={"Authorization": f"Bearer {t}", "Content-Type": "application/json", "User-Agent": "NEO"})
        try:
            r = json.loads(urllib.request.urlopen(req, timeout=60).read() or b"[]")
        except urllib.error.HTTPError as e:
            raise RuntimeError("DB 오류: " + e.read().decode(errors="ignore")[:500])
        return table_text(r) if isinstance(r, list) else json.dumps(r, ensure_ascii=False)[:3000]
    raise RuntimeError("알 수 없는 DB 종류")


def info():
    c = conf()
    if c.get("type") == "sqlite":
        tables = run_sql("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")
        cols = []
        for line in tables.splitlines()[2:]:
            name = line.strip()
            if name and not name.startswith("("):
                cols.append(f"\n[{name}]\n" + run_sql(f"pragma table_info('{name}')"))
        return (f"종류: SQLite (이 컴퓨터의 파일 {c.get('path', 'data/app.db')})\n"
                "앱 코드: 파이썬은 sqlite3, Node 는 node:sqlite(또는 better-sqlite3)로 이 파일을 연다.\n\n표 목록:\n" + tables + "".join(cols))
    q = ("select table_name, string_agg(column_name || ' ' || data_type, ', ' order by ordinal_position) as columns "
         "from information_schema.columns where table_schema='public' group by table_name order by table_name")
    return (f"종류: Supabase (인터넷 Postgres) · {c.get('url')}\n"
            "앱 코드: @supabase/supabase-js 로 연결하고 주소·키는 .env 의 SUPABASE_URL / SUPABASE_ANON_KEY "
            "(Vite 는 VITE_SUPABASE_*, Next 는 NEXT_PUBLIC_SUPABASE_*) 를 쓴다. 표를 만들면 반드시 RLS 를 켜고 정책을 만든다.\n\n"
            "public 표 목록:\n" + run_sql(q))


TOOLS = [
    {"name": "db_info", "description": "이 프로젝트에 연결된 데이터베이스 종류, 앱 코드에서 연결하는 방법, 표와 열 목록을 보여 준다.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "db_sql", "description": "연결된 데이터베이스에 SQL 을 실행한다 (표 만들기·데이터 넣기·조회·확인). SQLite 또는 Supabase(Postgres) 문법. "
                                      "Supabase 에서 표를 만들면 RLS 를 켜고 필요한 정책을 함께 만든다. 데이터베이스·스키마 삭제와 권한 변경은 못 한다.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
]


def reply(mid, result=None, error=None):
    m = {"jsonrpc": "2.0", "id": mid}
    if error:
        m["error"] = {"code": -32000, "message": error}
    else:
        m["result"] = result
    sys.stdout.write(json.dumps(m, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except Exception:
            continue
        mid, method = msg.get("id"), msg.get("method", "")
        if mid is None:
            continue
        if method == "initialize":
            reply(mid, {"protocolVersion": (msg.get("params") or {}).get("protocolVersion") or "2024-11-05",
                        "capabilities": {"tools": {}}, "serverInfo": {"name": "neo_db", "version": "1.0"}})
        elif method == "tools/list":
            reply(mid, {"tools": TOOLS})
        elif method == "tools/call":
            p = msg.get("params") or {}
            try:
                n = p.get("name")
                text = info() if n == "db_info" else run_sql((p.get("arguments") or {}).get("query")) if n == "db_sql" else None
                if text is None:
                    raise RuntimeError(f"모르는 도구: {n}")
                reply(mid, {"content": [{"type": "text", "text": text}]})
            except Exception as e:
                reply(mid, {"content": [{"type": "text", "text": f"[실패] {e}"}], "isError": True})
        elif method == "ping":
            reply(mid, {})
        else:
            reply(mid, error=f"지원하지 않는 요청: {method}")


if __name__ == "__main__":
    main()
