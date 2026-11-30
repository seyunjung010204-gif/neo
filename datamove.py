"""NEO 데이터 이동: 원래 앱에서 이어가기 · 백업 내보내기 · 인수인계 패키지 · 다른 AI 기록 가져오기.

대화 내용을 외부로 '보내지' 않는다. 클립보드에 복사하고 앱/웹을 열어 줄 뿐, 붙여넣기·전송은 사용자가 한다.
"""
import html, io, json, os, re, subprocess, time, zipfile
from datetime import datetime
from pathlib import Path

HOME = Path.home()
APPS = {
    "claude": ("Claude", "/Applications/Claude.app", "https://claude.ai/new"),
    "chatgpt": ("ChatGPT", "/Applications/ChatGPT.app", "https://chatgpt.com/"),
    "gemini": ("Gemini", "/Applications/Gemini.app", "https://gemini.google.com/app"),
}


def copy_to_clipboard(text):
    import osutil
    osutil.copy_clipboard(text)


def open_target(target, prefer_web=False):
    name, app, url = APPS[target]
    import osutil
    if not prefer_web and osutil.MAC and os.path.exists(app):
        subprocess.Popen(["open", "-a", app])
        return f"{name} 앱"
    osutil.open_url(url)
    return url


# ------------------------------------------------------------------ 대화 → 글
def conv_text(conv, limit=None):
    out = []
    for m in conv.get("messages", []):
        role = "나" if m.get("role") == "user" else "AI"
        txt = m.get("display") or m.get("content") or ""
        if m.get("role") == "assistant" and m.get("parts"):
            seg = []
            for p in m["parts"]:
                if p.get("type") == "text":
                    seg.append(p.get("text", ""))
                elif p.get("type") == "tool" and p.get("name") == "files":
                    seg.append("[만든 파일] " + ", ".join(f.get("name", "") for f in p.get("files", [])))
            txt = "\n".join(s for s in seg if s) or txt
        if txt.strip():
            out.append(f"**{role}:** {txt.strip()}")
    s = "\n\n".join(out)
    return s[-limit:] if limit else s


def conv_markdown(conv):
    when = datetime.fromtimestamp(float(conv.get("updated") or time.time())).strftime("%Y-%m-%d %H:%M")
    src = conv.get("imported_from")
    head = f"# {conv.get('title') or '(제목 없음)'}\n\n- 마지막 수정: {when}\n- 종류: {'코드' if conv.get('kind') == 'code' else '채팅'}" + \
           (f"\n- 출처: {src}" if src else "") + (f"\n- 작업 폴더: {conv['folder']}" if conv.get("folder") else "") + "\n\n---\n\n"
    return head + conv_text(conv)


HANDOFF_PROMPT = """아래 대화를 다른 AI가 바로 이어받을 수 있도록 인수인계 메모로 정리한다.
형식(마크다운):
첫 줄: "다음은 다른 AI와 하던 작업의 인수인계 메모입니다. 이 내용을 바탕으로 이어서 도와주세요."
## 목표
## 결정된 것
## 진행 상황
## 남은 일
## 핵심 자료 (숫자·파일 이름·코드 핵심·출처)
## 답변 방식 (사용자 선호)
한국어, 1800자 이내. 대화에 없는 내용은 지어내지 않는다. 메모 본문만 출력한다.

[사용자 프로필]
{profile}

[대화]
{text}"""


def handoff_memo(conv, profile, ask):
    """ask(prompt) → 요약 텍스트 (온라인 AI 또는 로컬). 실패하면 대화 끝부분을 그대로 쓴다."""
    text = conv_text(conv, limit=24000)
    try:
        memo = (ask(HANDOFF_PROMPT.format(profile=profile[:2500], text=text)) or "").strip()
        if len(memo) > 80:
            return memo
    except Exception:
        pass
    return ("다음은 다른 AI와 하던 작업의 기록입니다. 이어서 도와주세요.\n\n"
            f"## 제목\n{conv.get('title', '')}\n\n## 최근 대화\n" + conv_text(conv, limit=6000))


# ------------------------------------------------------------------ 프로필·메모리 → AI별 붙여넣기 형식
def parse_profile(md):
    facts, rules = [], []
    sec = ""
    for line in md.splitlines():
        if line.startswith("#"):
            sec = line
            continue
        t = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line).strip()
        if not t or re.match(r"^\s*$", line) or "오프라인 환경" in t or "인터넷 연결 후" in t:
            continue
        if not re.match(r"^\s*(?:[-*]|\d+\.)\s+", line):
            continue
        t = re.sub(r"\*\*|`", "", t)
        (rules if "규칙" in sec or re.match(r"^\s*\d+\.", line) else facts).append(t)
    return facts, rules


def memory_pack(profile_md, extra_memories=()):
    facts, rules = parse_profile(profile_md)
    facts += list(extra_memories)
    fl = "\n".join(f"- {f}" for f in facts)
    rl = "\n".join(f"- {r}" for r in rules)
    return {
        "claude": ("[Claude — 프로젝트 지침(Project instructions) 또는 설정 → 개인 맞춤 설정에 붙여넣기]\n\n"
                   f"## 나에 대해\n{fl}\n\n## 답변 방식\n{rl}\n"),
        "chatgpt": ("[ChatGPT — 설정 → 개인 맞춤 설정 → 맞춤형 지침]\n\n"
                    f"▶ 'ChatGPT가 당신에 대해 알아야 할 내용' 칸:\n{fl}\n\n▶ '응답 방식' 칸:\n{rl}\n\n"
                    "▶ 메모리에 저장하려면 아래 문장을 채팅에 붙여넣기:\n" +
                    "\n".join(f"기억해줘: {f}" for f in facts) + "\n"),
        "gemini": ("[Gemini — 설정 → 저장된 정보(Saved info)에 한 줄씩 추가, 또는 Gem 만들기 → 지침에 붙여넣기]\n\n"
                   "▶ 저장된 정보:\n" + "\n".join(f"{f}" for f in facts) +
                   f"\n\n▶ Gem 지침:\n너는 나의 개인 비서다.\n## 나에 대해\n{fl}\n## 답변 방식\n{rl}\n"),
    }


# ------------------------------------------------------------------ 백업 내보내기
def export_zip(data_dir, config_dir, app_dir, out_dir=None):
    out_dir = Path(out_dir or HOME / "Downloads")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"NEO-백업-{datetime.now():%Y%m%d-%H%M}.zip"
    profile = (config_dir / "CLAUDE.md").read_text(encoding="utf-8") if (config_dir / "CLAUDE.md").exists() else ""
    n = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(Path(data_dir).glob("*.json")):
            try:
                conv = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            z.write(f, f"대화/json/{f.name}")
            safe = re.sub(r'[\\/:*?"<>|\n]+', " ", conv.get("title") or f.stem)[:60].strip() or f.stem
            z.writestr(f"대화/읽기용/{datetime.fromtimestamp(float(conv.get('updated') or 0)):%Y%m%d} {safe} ({f.stem}).md", conv_markdown(conv))
            n += 1
        if profile:
            z.writestr("메모리·프로필/CLAUDE.md", profile)
        for mem in Path(config_dir).glob("projects/*/memory/*.md"):
            z.write(mem, f"메모리·프로필/memory/{mem.parent.parent.name}/{mem.name}")
        for f in Path(config_dir / "skills").rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, "스킬/" + str(f.relative_to(config_dir / "skills")))
        if (app_dir / "settings.json").exists():   # API 비밀 키는 백업에 넣지 않는다
            try:
                st = json.loads((app_dir / "settings.json").read_text(encoding="utf-8"))
                if isinstance(st.get("naver_map"), dict):
                    st["naver_map"] = {"id": st["naver_map"].get("id", ""), "secret": ""}
                st.pop("vercel", None)
                st.pop("liner", None)
                if isinstance(st.get("tmap"), dict):
                    st["tmap"] = {"daily": st["tmap"].get("daily"), "key": ""}
                if isinstance(st.get("naver_search"), dict):
                    st["naver_search"] = {"id": st["naver_search"].get("id", ""), "secret": ""}
                z.writestr("설정/settings.json", json.dumps(st, ensure_ascii=False, indent=1))
            except Exception:
                pass
        for k, v in memory_pack(profile).items():
            z.writestr(f"인수인계/{k}.txt", v)
        idx = []
        for f in Path(app_dir / "workspace").rglob("*"):
            if f.is_file() and not f.name.startswith((".", "_run_")):
                idx.append(f"{f.stat().st_size:>10}  {f.relative_to(app_dir / 'workspace')}")
        z.writestr("작업물-목록.txt", "NEO가 만든 파일 (~/local-claude/workspace/)\n\n" + "\n".join(idx))
        z.writestr("README.md", README.format(n=n, when=datetime.now().strftime("%Y-%m-%d %H:%M")))
    return path, n


README = """# NEO 백업 ({when})

- `대화/json/` — NEO 대화 원본 {n}개 (NEO의 ⚙ 설정 → 데이터 이동 → 가져오기로 다시 불러올 수 있음)
- `대화/읽기용/` — 사람과 어떤 AI든 읽을 수 있는 마크다운. 다른 AI에 파일로 첨부해도 됨
- `메모리·프로필/` — 사용자 프로필과 답변 규칙 (CLAUDE.md), 메모리 파일
- `스킬/` — 작업 모드(스킬) 전체. 다른 Mac의 `~/.claude-local/skills/`에 복사하면 그대로 동작
- `인수인계/` — Claude·ChatGPT·Gemini 각각의 설정 칸에 붙여넣을 형식
- `작업물-목록.txt` — 만든 파일 목록 (파일 자체는 ~/local-claude/workspace/)

참고: AI 모델 자체는 대화로 학습되지 않습니다. 옮길 것은 위의 기록·메모리·스킬·작업물입니다.
"""


# ------------------------------------------------------------------ 다른 AI 기록 가져오기
def _strip_html(s):
    s = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", s or "", flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def _chatgpt(convs):
    out = []
    for c in convs:
        mp, node, msgs = c.get("mapping") or {}, c.get("current_node"), []
        while node and node in mp:
            m = (mp[node] or {}).get("message") or {}
            role = (m.get("author") or {}).get("role")
            parts = (m.get("content") or {}).get("parts") or []
            txt = "\n".join(p for p in parts if isinstance(p, str)).strip()
            if role in ("user", "assistant") and txt:
                msgs.append({"role": role, "content": txt})
            node = mp[node].get("parent")
        msgs.reverse()
        if msgs:
            out.append({"title": c.get("title") or "ChatGPT 대화", "messages": msgs, "updated": c.get("update_time") or c.get("create_time")})
    return out


def _claude(convs):
    out = []
    for c in convs:
        msgs = []
        for m in c.get("chat_messages") or []:
            txt = m.get("text") or "\n".join(x.get("text", "") for x in m.get("content") or [] if isinstance(x, dict))
            if txt.strip():
                msgs.append({"role": "user" if m.get("sender") == "human" else "assistant", "content": txt.strip()})
        if msgs:
            ts = c.get("updated_at") or c.get("created_at")
            try:
                ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
            except Exception:
                ts = time.time()
            out.append({"title": c.get("name") or "Claude 대화", "messages": msgs, "updated": ts})
    return out


def _gemini(items):
    out = []
    for it in items:
        if "Gemini" not in (it.get("header") or "") and "Gemini" not in json.dumps(it.get("products") or ""):
            continue
        q = re.sub(r"^(Prompted|프롬프트(를)? 입력함|입력한 프롬프트)\s*[:：]?\s*", "", it.get("title") or "").strip()
        a = _strip_html(" ".join(h.get("html", "") for h in it.get("safeHtmlItem") or []))
        if not q:
            continue
        ts = it.get("time")
        try:
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except Exception:
            ts = time.time()
        msgs = [{"role": "user", "content": q}] + ([{"role": "assistant", "content": a}] if a else [])
        out.append({"title": q[:40], "messages": msgs, "updated": ts})
    return out


def parse_import(name, raw):
    """공식 내보내기 파일(zip 또는 json)을 읽어 (출처, [대화])를 돌려준다."""
    files = {}
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for n in z.namelist():
                low = n.lower()
                if low.endswith("conversations.json") or (low.endswith(".json") and ("gemini" in low or "myactivity" in low)) \
                        or (low.startswith(("대화/json/", "conversations/")) and low.endswith(".json")):
                    files[n] = z.read(n)
    else:
        files[name] = raw
    found = []
    for n, b in files.items():
        try:
            j = json.loads(b.decode("utf-8-sig"))
        except Exception:
            continue
        if isinstance(j, dict) and j.get("messages") is not None and "id" in j:          # NEO 백업
            found.append(("NEO 백업", [dict(j)]))
        elif isinstance(j, list) and j and isinstance(j[0], dict):
            if "mapping" in j[0]:
                found.append(("ChatGPT", _chatgpt(j)))
            elif "chat_messages" in j[0]:
                found.append(("Claude", _claude(j)))
            elif "header" in j[0] or "safeHtmlItem" in j[0] or "products" in j[0]:
                found.append(("Gemini", _gemini(j)))
    src = ", ".join(sorted({s for s, _ in found})) or "알 수 없음"
    convs = [dict(c, _src=s) for s, cs in found for c in cs]
    return src, convs


MEMORY_PROMPT = """아래는 사용자가 여러 AI와 나눈 대화 일부다. 사용자에 대해 앞으로도 기억해 두면 좋을 **사실과 선호**만 뽑는다.
(예: 전공·직업, 진행 중인 프로젝트, 쓰는 기기·도구, 답변 형식 선호, 자주 하는 작업). 일회성 질문·민감한 개인정보(주소·전화·건강·금융)는 제외.
이미 아는 프로필과 겹치는 것도 제외. 최대 15개. 출력은 JSON 배열 하나만: ["...", "..."] (각 항목은 한국어 한 문장).

[이미 아는 프로필]
{profile}

[대화]
{text}"""


def extract_json_list(s):
    m = re.search(r"\[[\s\S]*\]", s or "")
    if not m:
        return []
    try:
        v = json.loads(m.group(0))
        return [str(x).strip() for x in v if str(x).strip()][:20]
    except Exception:
        return []
