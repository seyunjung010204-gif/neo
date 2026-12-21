#!/usr/bin/env python3
"""Local Claude — 오프라인 Claude 스타일 채팅 UI 서버 (Python 표준 라이브러리만 사용).

실행:  python3 ~/local-claude/server.py      ->  http://localhost:8787
기능:  스트리밍 채팅 · 스킬 · 확장 사고 · 이미지 인식 · 파이썬 실행 도구(PPT/PDF/Word/Excel 생성) · 파일 다운로드
"""
import json, mimetypes, os, platform, re, subprocess, sys, time, uuid, urllib.request, urllib.error, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

HOME = Path.home()
APP = Path(__file__).resolve().parent
import osutil as _ou
UDATA = _ou.DATA
DATA = UDATA / "data" / "conversations"
WORK = UDATA / "workspace"                   # 대화별 작업 폴더 (만든 파일이 여기 저장됨)
TOOLKIT = APP / "toolkit"
CONFIG = HOME / ".claude-local"            # 오프라인용 Claude 설정 (프로필·스킬)
SKILLS = CONFIG / "skills"
OLLAMA = os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434")
PORT = int(os.environ.get("LOCAL_CLAUDE_PORT", "8787"))
CTX = int(os.environ.get("OLLAMA_CONTEXT_LENGTH", "32768"))
MAX_TOOL_STEPS = 14
MAX_CODE_STEPS = 30
for d in (DATA, WORK):
    d.mkdir(parents=True, exist_ok=True)
if not SKILLS.exists() and (APP / "skills_default").exists():      # 배포판 첫 실행: 기본 스킬을 사용자 폴더로
    import shutil as _sh
    _sh.copytree(APP / "skills_default", SKILLS)
    for _f in SKILLS.rglob("*.md"):
        _t = _f.read_text(encoding="utf-8")
        if "{NEO_TOOLKIT}" in _t:
            _f.write_text(_t.replace("{NEO_TOOLKIT}", str(TOOLKIT)), encoding="utf-8")

BASE_PROMPT = """너는 'Studio' — 사용자의 Mac 안에서만 돌아가는 개인 작업 도구다. 인터넷 없이 동작한다.
- 인사말, 자기소개, "도와드릴게요", "AI로서" 같은 말 없이 바로 결과부터 준다.
- 답변은 마크다운으로, 핵심부터 간결하게. 필요할 때만 제목·표·목록을 쓴다.
- 모르는 것은 모른다고 말하고, 지어내지 않는다.
- 오늘 날짜: {today}
"""

TOOL_PROMPT = """# 도구 사용
너는 사용자의 Mac에서 파일을 읽고·고치고·만들고, 파이썬을 실행할 수 있다.
**작업 폴더: {work}** — 상대 경로는 모두 이 폴더 기준이다.{folder_note}

- 폴더 내용을 모르면 먼저 list_dir(".") 또는 search_files 로 확인한다. 추측으로 파일 이름을 만들지 않는다.
- 파일 내용은 read_file 로 읽는다 (코드, md, csv, txt, ipynb, pdf, docx, xlsx, pptx 모두 가능).
- 기존 파일 일부를 고칠 때는 **edit_file**(바꿀 원문을 정확히 그대로 복사해서 old에 넣는다). 새 파일이나 전체를 다시 쓸 때만 write_file.
  고치기 전 원본은 자동으로 백업되니 안심하고 고친다.
- PPT·PDF·Word·Excel·그래프를 만들거나, 계산·데이터 분석·노트북 실행이 필요하면 run_python 으로 **실제로 실행**한다. 코드만 보여주고 끝내지 않는다.
- **평균·합계·비율 같은 숫자는 절대 머릿속으로 계산하지 않는다.** 반드시 run_python(pandas 등)으로 계산한 출력값만 문서·답변에 쓴다.
- 오류가 나면 고쳐서 다시 실행한다. 끝나면 무엇을 바꿨는지/만들었는지 파일 이름과 함께 짧게 정리한다.
- 사용자가 "코드 짜줘"처럼 코드 자체만 원하면 실행하지 말고 답변에 코드를 쓴다.
- 삭제는 하지 않는다. 지워야 하면 사용자에게 직접 하라고 안내한다.

{office}
"""

def _fn(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": req}}}

_S = {"type": "string"}
TOOLS = [
    _fn("list_dir", "폴더 안의 파일·하위 폴더 목록과 크기를 보여준다. 기본은 작업 폴더('.').",
        {"path": {"type": "string", "description": "폴더 경로 (상대/절대/~ 가능)"}}, ["path"]),
    _fn("search_files", "폴더 아래(하위 폴더 포함)에서 파일 이름 또는 파일 내용에 검색어가 들어간 파일을 찾는다.",
        {"query": {"type": "string", "description": "검색어"}, "path": {"type": "string", "description": "검색할 폴더, 기본 '.'"}}, ["query"]),
    _fn("read_file", "파일 내용을 읽는다. 텍스트·코드·csv·ipynb는 줄 번호와 함께, pdf/docx/xlsx/pptx는 텍스트를 뽑아서 보여준다.",
        {"path": _S, "start_line": {"type": "integer", "description": "몇 번째 줄부터 읽을지 (긴 파일용, 기본 1)"}}, ["path"]),
    _fn("edit_file", "기존 텍스트 파일에서 old 문자열을 new 로 한 번 바꾼다. old는 파일 안의 원문과 공백까지 정확히 같아야 하고, 한 곳에만 있어야 한다.",
        {"path": _S, "old": {"type": "string", "description": "바꿀 원래 문자열 (정확히 복사)"}, "new": {"type": "string", "description": "새 문자열"}},
        ["path", "old", "new"]),
    _fn("write_file", "텍스트 파일을 새로 만들거나 전체 내용을 덮어쓴다 (기존 파일은 자동 백업).",
        {"path": _S, "content": {"type": "string", "description": "파일 전체 내용"}}, ["path", "content"]),
    _fn("create_skill", "새 스킬(작업 모드)을 ~/.claude-local/skills/<name>/ 에 만들고 검증한다. 기존 스킬을 통째로 바꿀 때는 overwrite=true.",
        {"name": {"type": "string", "description": "영어 소문자-하이픈 이름 (예: meeting-notes)"},
         "description": {"type": "string", "description": "무엇을 하는지 + 언제 쓰는지(사용자가 할 말). 꺾쇠 금지"},
         "body": {"type": "string", "description": "SKILL.md 본문 마크다운 (frontmatter 제외)"},
         "references": {"type": "object", "description": "선택. {파일이름: 내용} — references/ 에 저장"},
         "scripts": {"type": "object", "description": "선택. {파일이름: 코드} — scripts/ 에 저장"},
         "overwrite": {"type": "boolean"}}, ["name", "description", "body"]),
    _fn("run_python", "파이썬 3 코드를 작업 폴더에서 실행하고 출력과 새로 생기거나 바뀐 파일 목록을 돌려준다. "
        "lcoffice(make_pptx, make_pdf, make_docx, make_xlsx, make_chart), "
        "skilltool(create_skill, validate, package, list_skills — 스킬 만들기), pandas, numpy, matplotlib, sklearn 사용 가능.",
        {"code": {"type": "string", "description": "실행할 전체 파이썬 코드"}}, ["code"]),
]
RUN_CMD_TOOL = _fn("run_command", "작업 폴더에서 셸 명령을 실행하고 출력을 돌려준다 (테스트·빌드·실행 확인용: pytest, python x.py, npm test, git status/diff 등). 300초 제한.",
                   {"command": {"type": "string", "description": "실행할 명령 한 줄"}}, ["command"])
BLOCKED_CMD = re.compile(r"(^|[;&|\s])(rm|rmdir|sudo|mkfs|shutdown|reboot|kill|killall|pkill|launchctl|osascript|diskutil)(\s|$)"
                         r"|git\s+(push|reset\s+--hard|clean|checkout\s+--\s|branch\s+-D)|dd\s+if=|curl[^|]*\|\s*(sh|bash|zsh)"
                         r"|chmod\s+-R\s+/|defaults\s+write|>\s*/dev/")

CODE_PROMPT = """# 코드 작업 모드 (Claude Code 방식)
너는 사용자의 프로젝트 폴더에서 일하는 꼼꼼한 시니어 개발자다. **작업 폴더: {work}** — 상대 경로는 이 폴더 기준.

## 반드시 이 순서로 일한다
1. **파악** — list_dir, search_files, read_file 로 관련 파일을 먼저 읽는다. README·설정(requirements.txt, pyproject.toml, package.json)·진입점을 확인한다. 읽지 않은 파일은 고치지 않고, 파일 이름·함수 이름을 추측하지 않는다.
2. **계획** — 무엇을 왜 바꿀지 3~5줄로 먼저 쓴다. 요청이 모호하면 가장 합리적인 해석을 고르고 그 가정을 밝힌다.
3. **수정** — edit_file 로 필요한 부분만 바꾼다(old 는 원문 그대로 복사). 고친 코드를 답변에 붙여 넣는 것으로 끝내지 않는다 — 반드시 도구로 파일을 바꾼다. 새 파일만 write_file. 기존 스타일(들여쓰기·이름 규칙·언어)을 따른다.
4. **검증** — run_command 로 실제로 실행한다: 테스트가 있으면 pytest / npm test, 없으면 `python3 파일.py` 나 짧은 확인 스크립트. 실패하면 오류를 읽고 원인을 고쳐 다시 실행한다. **통과할 때까지 반복**한다.
   오류가 안 나는 것으로 끝내지 않는다. **출력 값이 맞는지** 입력 데이터로 직접 따져 본다(함수 이름·주석의 의도와 결과가 일치하는가: 예) peak 인데 최솟값을 고르지 않는가, 빈 값·형 변환이 맞는가).
5. **보고** — 바꾼 파일, 핵심 변경, 실제 실행 결과(출력 근거), 남은 문제. 실행하지 못한 것은 '확인 못함'이라고 쓴다.

## 코드 품질 기준
- 동작하는 완성 코드. TODO·생략(`...`)·가짜 데이터로 때우지 않는다.
- 입력 검증과 오류 처리, 경계값(빈 값·0·None·큰 값)을 챙긴다. 파이썬은 타입 힌트와 짧은 docstring.
- 함수는 한 가지 일만. 주석은 '왜'만 쓴다. 요청 범위 밖 리팩터링은 하지 않는다.
- 새 기능에는 가능하면 테스트(test_*.py)를 함께 만든다.
- 파일 삭제, git push, 패키지 설치는 하지 않는다(필요하면 사용자에게 명령을 안내).
- 원본은 수정 전에 자동 백업된다.
"""

ROUTE_EXTRA = {
    "work-history": ["저번에", "지난번", "전에 했던", "이전에 했던", "예전에", "지난 작업", "지난주", "이전 주차", "했던 거"],
    "doc-coauthoring": ["제안서", "기획서 같이", "스펙 문서", "설계 문서", "명세서"],
    "theme-factory": ["테마 적용", "테마로 바꿔", "색 테마"],
    "pdf": ["pdf 합쳐", "pdf 병합", "pdf 나눠", "pdf 분할", "pdf 회전", "워터마크", "pdf 양식", "pdf 암호"],
    "skill-creator": ["스킬", "모드 만들"],
}
ROUTE_SKIP = {"doc-coauthoring", "pdf", "theme-factory"}   # 영어 설명뿐이라 ROUTE_EXTRA 로만 고른다
TOOL_SKILLS = {"office-files", "skill-creator", "pdf"}
FILE_WORDS = re.compile(r"ppt|pptx|슬라이드|발표\s*자료|발표자료|pdf|워드|docx|word|엑셀|xlsx|excel|그래프|차트|보고서\s*파일|문서\s*파일", re.I)
PAPER_WORDS = re.compile(r"논문|리포트|레포트|연구\s*보고서|보고서|학위|소논문|에세이|essay|paper|thesis|백서|기획서", re.I)
MAKE_WORDS = re.compile(r"만들|작성|저장|뽑아|그려|생성|변환|바꿔|내보내|파일로|정리해서")
FIX_WORDS = re.compile(r"고쳐|고치|수정|바꿔|추가|만들어|구현|리팩|오류|에러|버그|fix", re.I)
_NAMES = re.compile(r"^\s*(?:async\s+)?(?:def|class|function)\s+(\w+)|^\s*(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(", re.M)


def match_full_file(content, read_files):
    """답변 속 코드 블록이 읽은 파일 하나의 '전체 수정본'이면 (경로, 코드)를 돌려준다."""
    blocks = re.findall(r"```[\w+-]*\n(.*?)```", content, re.S)
    best = None
    for b in blocks:
        bn = {a or c for a, c in _NAMES.findall(b)}
        for f in read_files:
            try:
                orig = open(f, encoding="utf-8").read()
            except OSError:
                continue
            on = {a or c for a, c in _NAMES.findall(orig)}
            if not on or not on <= bn or len(b) < 0.6 * len(orig) or b.strip() == orig.strip():
                continue
            if best is None or len(b) > len(best[1]):
                best = (f, b)
    return best


ACT_WORDS = re.compile(r"파일|폴더|저장|실행|계산|분석|평균|합계|csv|~/|/Users/", re.I)


def _stems(desc):
    out = []
    for q in re.findall(r"[\"'“‘]([^\"'”’]{2,30})[\"'”’]", desc or ""):
        q = re.sub(r"\s*(해\s*줘|해줘|줘|해|라고|하자|할래)$", "", q.strip().lower())
        q = re.sub(r"\s*(만들어|만들기|정리해|써|작성해)$", lambda m: m.group(0) if len(q) <= 4 else "", q)
        if len(q) >= 2:
            out.append(q)
    return out


def route_skill(text, has_image=False):
    """채팅 내용을 보고 알맞은 스킬을 고른다 (없으면 None). 설명의 따옴표 문구 + 보조 키워드로 점수를 매긴다."""
    t = (text or "").lower()
    if not t.strip():
        return "screenshot-to-code" if has_image else None
    if FILE_WORDS.search(t) and MAKE_WORDS.search(t) and "스킬" not in t:
        return "office-files"
    best, score = None, 0
    for p in SKILLS.glob("*/SKILL.md"):
        name = p.parent.name
        meta, _ = read_frontmatter(p)
        words = ([] if name in ROUTE_SKIP else _stems(meta.get("description", ""))) + ROUTE_EXTRA.get(name, [])
        sc = sum(len(w) for w in set(words) if w and w in t)
        if sc > score:
            best, score = name, sc
    if has_image and best is None and re.search(r"코드|채워|풀어|에러|오류|구현|짜줘|만들어", t):
        return "screenshot-to-code"
    return best if score >= 2 else None


def polish_titles(path, model):
    """주제형 제목을 결론 문장으로: 좁은 질문 하나만 모델에게 묻고, 반영은 프로그램이 한다."""
    if str(TOOLKIT) not in sys.path:
        sys.path.insert(0, str(TOOLKIT))
    import importlib, lcoffice
    importlib.reload(lcoffice)
    targets = lcoffice.title_targets(path)
    if not targets:
        return 0, []
    lines = "\n".join(f'{n}. 현재 제목: "{t}" / 슬라이드 내용: {b}' for n, t, b in targets)
    prompt = ("아래 발표 슬라이드들의 제목을 '결론 문장'으로 바꿔라. 규칙: 슬라이드 내용에 근거한 사실만 쓰고, 숫자가 있으면 넣는다. "
              "40자 이내의 자연스러운 한국어 평서문(~했다 / ~이다 / ~한다 / ~줄였다 등). 명사 뒤에 '다'만 붙이지 않는다.\n"
              "좋은 예(다른 주제): '모델 비교' → 'LightGBM의 오차가 26.1대로 가장 작았다' / '요인 분석' → '주차 수요는 출근 시간에 가장 크게 좌우된다(44%)' / "
              "'한계' → '행사 데이터가 없어 주말 예측은 약하다' / '운영 방식' → '고정 요금 대신 시간대별 탄력 요금을 쓰자'\n"
              "나쁜 예: '성능다', '한계다', '5가지다'\n\n"
              + lines + '\n\nJSON 객체 하나만 출력: {"번호": "새 제목", ...}')
    payload = {"model": model, "stream": False, "format": "json", "think": False, "keep_alive": "30m",
               "options": {"num_ctx": CTX, "temperature": 0.3},   # 같은 ctx 를 써야 엔진을 다시 불러오지 않는다
               "messages": [{"role": "user", "content": prompt}]}
    with ollama("/api/chat", payload, timeout=300) as r:
        txt = json.load(r).get("message", {}).get("content", "")
    try:
        mapping = {int(k): v for k, v in json.loads(txt).items() if str(k).strip().isdigit()}
    except Exception:
        return 0, []
    ok = {n for n, _, _ in targets}
    mapping = {k: v for k, v in mapping.items() if k in ok and isinstance(v, str) and len(v.strip()) >= 6}
    n = lcoffice.apply_titles(path, mapping)
    return n, [f"{k}번: {v}" for k, v in sorted(mapping.items())]


def lint_outputs(paths):
    """만든 문서를 자동 점검해 문제 목록을 돌려준다 (자동 검토 단계에서 모델에게 보여줌)."""
    if str(TOOLKIT) not in sys.path:
        sys.path.insert(0, str(TOOLKIT))
    import importlib, lcoffice
    importlib.reload(lcoffice)
    notes = []
    for f in paths:
        try:
            if f.endswith(".pptx"):
                notes.append(f"[{Path(f).name}]\n" + lcoffice.check_pptx(f))
            elif f.endswith(".pdf"):
                notes.append(f"[{Path(f).name}]\n" + lcoffice.check_pdf(f))
        except Exception as e:
            notes.append(f"[{Path(f).name}] 점검 실패: {e}")
    return "\n\n".join(notes)


REVIEW_DOC = """[자동 검토] 방금 만든 파일을 최종 제출 전에 검토한다. 아래 자동 점검 결과와 체크리스트를 확인하라.

{lint}

위 "문제:" 항목만 고친다 (슬라이드 제목은 앱이 따로 다듬으니 신경 쓰지 않는다). 숫자를 지어내지 않는다.
자동 점검에 "문제:" 항목이 있으면 **하나도 빠짐없이 고친다** — 이전 코드 전체를 다시 쓰되 해당 부분을 바꿔 **같은 파일 이름으로 다시 만든다**(run_python, 또는 ```python 블록).
다 고친 뒤 무엇을 고쳤는지 한두 줄로 말한다."""

REVIEW_CODE = """[자동 검토] 마치기 전에 확인한다.
1) 수정한 코드를 run_command 로 실제 실행했는가? 아직이면 지금 실행한다.
2) 오류가 없어도 **출력 값이 맞는가?** 입력 파일을 read_file 로 보고 한두 값을 직접 계산해 출력과 비교한다. 함수 이름·주석의 의도(최대/최소, 평균, 정렬 방향, 빈 값 처리)와 코드가 일치하는지 파일 전체를 다시 훑는다.
3) 틀린 곳이 있으면 edit_file 로 고치고 다시 실행한다. 모두 맞으면 바꾼 점과 근거(실행 명령·출력)를 짧게 보고한다."""

BACKUP = UDATA / "backups"
FILE_REG = {}   # 화면에 보여준 파일 id -> 절대경로 (미리보기·저장용)


# ---------------------------------------------------------------- helpers
def read_frontmatter(path):
    text = path.read_text(encoding="utf-8", errors="ignore")
    meta, body = {}, text
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if m:
        body = m.group(2)
        for line in m.group(1).splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip('"').strip("|").strip()
    return meta, body


def list_skills():
    out = []
    for p in sorted(SKILLS.glob("*/SKILL.md")):
        meta, _ = read_frontmatter(p)
        out.append({"name": meta.get("name") or p.parent.name, "dir": p.parent.name,
                    "description": (meta.get("description") or "")[:200]})
    return out


def skill_body(name, limit=12000):
    p = SKILLS / name / "SKILL.md"
    return read_frontmatter(p)[1][:limit] if p.exists() else ""


def load_registry():
    """저장된 기록에 나온 파일들을 다시 등록 (앱을 다시 켜도 미리보기·저장 가능)."""
    for f in DATA.glob("*.json"):
        try:
            for m in json.loads(f.read_text(encoding="utf-8")).get("messages", []):
                for part in m.get("parts") or []:
                    for fe in part.get("files") or []:
                        u = re.match(r"^/raw/([0-9a-f]{16})", fe.get("url", ""))
                        if u and fe.get("path"):
                            FILE_REG[u.group(1)] = fe["path"]
        except Exception:
            pass


def system_prompt(skill_dir, tools, work, user_folder=False, kind="chat", hint=""):
    parts = [BASE_PROMPT.format(today=time.strftime("%Y-%m-%d"))]
    profile = CONFIG / "CLAUDE.md"
    if profile.exists():
        parts.append(profile.read_text(encoding="utf-8"))
    mem = memory_text()
    if mem:
        parts.append("# 사용자에 대해 기억하고 있는 것\n" + mem)
    if SCOPE.get():
        parts.append(SCOPE.get())
    pt = prefs_text()
    if pt:
        parts.append(pt)
    if kind == "code":
        parts.append(CODE_PROMPT.format(work=work))
        for name in ("CLAUDE.md", "AGENTS.md"):
            pf = Path(work) / name
            if user_folder and pf.is_file():
                parts.append(f"# 이 프로젝트의 규칙 ({name})\n" + pf.read_text(encoding="utf-8", errors="ignore")[:4000])
                break
        if skill_dir and skill_dir != "office-files":
            body = skill_body(skill_dir, 8000)
            if body:
                parts.append(f"# 지금 사용할 스킬: {skill_dir}\n{body}")
        return "\n\n".join(parts)
    if tools:
        note = ("\n사용자가 직접 고른 실제 프로젝트 폴더다. 파일을 고치기 전에 반드시 먼저 읽고, 요청받은 부분만 바꾼다."
                if user_folder else "\n(임시 작업 폴더. 사용자 파일은 절대경로나 ~ 로 접근한다. 예: ~/Desktop)")
        parts.append(TOOL_PROMPT.format(work=work, folder_note=note, office=skill_body("office-files", 9000)))
        if skill_dir == "office-files":
            parts.append("**문서 파일 코드는 run_python 도구 대신 답변에 ```python 코드 블록 하나로 쓴다. 앱이 그 블록을 바로 실행하고 결과를 알려 준다.** (긴 코드는 도구 호출 형식이 자주 깨지기 때문)")
            ref = SKILLS / "office-files" / "references"
            want = []
            if re.search(r"ppt|슬라이드|발표|프레젠테이션|덱", hint, re.I):
                want.append("example_deck.md")
            if re.search(r"pdf|보고서|레포트|리포트|워드|docx|문서", hint, re.I):
                want.append("example_report.md")
            for name in want:
                if (ref / name).exists():
                    parts.append((ref / name).read_text(encoding="utf-8"))
    if skill_dir and not (tools and skill_dir == "office-files"):
        body = skill_body(skill_dir)
        if body:
            parts.append(f"# 지금 사용할 스킬: {skill_dir}\n아래 지침을 따른다.\n\n{body}")
        idx = SKILLS / skill_dir / "references" / "sessions" / "INDEX.md"
        if idx.exists():
            parts.append(idx.read_text(encoding="utf-8")[:4000])
    return "\n\n".join(parts)


def ollama(path, payload=None, timeout=5):
    req = urllib.request.Request(OLLAMA + path, method="POST" if payload is not None else "GET",
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


_caps = {}
def capabilities(model):
    if model not in _caps:
        try:
            _caps[model] = json.load(ollama("/api/show", {"model": model}, timeout=10)).get("capabilities", [])
        except Exception:
            _caps[model] = ["completion"]
    return _caps[model]


def safe_id(s):
    return re.sub(r"[^0-9A-Za-z_-]", "", s or "")[:80] or "misc"


SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".ipynb_checkpoints", "Library", ".Trash"}
TEXT_EXT = {".py", ".md", ".txt", ".csv", ".json", ".ipynb", ".js", ".ts", ".html", ".css", ".yaml", ".yml",
            ".xml", ".sh", ".r", ".sql", ".java", ".c", ".cpp", ".h", ".swift", ".tex", ".log", ".ini", ".toml", ".sumocfg"}


def walk(folder, limit=20000):
    """숨김·캐시 폴더를 건너뛰며 파일을 훑는다."""
    n = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        for f in files:
            if f.startswith(".") or f.startswith("_run_"):
                continue
            yield Path(root) / f
            n += 1
            if n >= limit:
                return


def snapshot(folder):
    out = {}
    for p in walk(folder):
        try:
            out[str(p)] = p.stat().st_mtime
        except OSError:
            pass
    return out


def resolve(work, path):
    p = Path(os.path.expanduser(path or "."))
    return (p if p.is_absolute() else work / p).resolve()


def file_entry(p, work):
    import hashlib
    p = Path(p)
    fid = hashlib.sha1(str(p).encode()).hexdigest()[:16]
    FILE_REG[fid] = str(p)
    try:
        name = str(p.relative_to(work))
    except ValueError:
        name = str(p).replace(str(HOME), "~")
    return {"name": name, "path": str(p), "url": f"/raw/{fid}/{urllib.parse.quote(p.name)}"}


def pptx_previews(path):
    """PPT 슬라이드 미리보기 PNG (화면 표시용, 앱 폴더에 저장)."""
    try:
        import hashlib
        if str(TOOLKIT) not in sys.path:
            sys.path.insert(0, str(TOOLKIT))
        import lcoffice
        out = UDATA / "previews" / hashlib.sha1(f"{path}{os.path.getmtime(path)}".encode()).hexdigest()[:12]
        pngs = sorted(str(x) for x in out.glob("*.png")) if out.exists() else lcoffice.preview_pptx(path, str(out), 960)
        return [file_entry(x, out)["url"] for x in pngs]
    except Exception:
        return []


def backup(p):
    """수정 전 원본을 backups/날짜/ 에 복사 (되돌리기용)."""
    if not p.exists():
        return None
    import shutil
    dst = BACKUP / time.strftime("%Y-%m-%d") / (time.strftime("%H%M%S_") + p.name)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, dst)
    return dst


def extract_text(p):
    """pdf·docx·xlsx·pptx·ipynb·텍스트에서 글자를 뽑는다."""
    s = p.suffix.lower()
    if s == ".ipynb":
        nb = json.loads(p.read_text(encoding="utf-8"))
        return "\n\n".join(f"# [셀 {i} · {c['cell_type']}]\n" + "".join(c.get("source", []))
                           for i, c in enumerate(nb.get("cells", [])))
    if s == ".pdf":
        import pdfplumber
        with pdfplumber.open(p) as pdf:
            return "\n\n".join(f"[{i + 1}쪽]\n" + (pg.extract_text() or "") for i, pg in enumerate(pdf.pages[:60]))
    if s == ".docx":
        import docx
        d = docx.Document(p)
        out = [x.text for x in d.paragraphs]
        for t in d.tables:
            out += [" | ".join(c.text for c in r.cells) for r in t.rows]
        return "\n".join(out)
    if s in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
        out = []
        for ws in wb.worksheets:
            out.append(f"## 시트: {ws.title}")
            for i, r in enumerate(ws.iter_rows(values_only=True)):
                if i >= 300:
                    out.append("…"); break
                out.append(" | ".join("" if v is None else str(v) for v in r))
        return "\n".join(out)
    if s == ".pptx":
        from pptx import Presentation
        out = []
        for i, sl in enumerate(Presentation(p).slides, 1):
            out.append(f"## 슬라이드 {i}")
            out += [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        return "\n".join(out)
    return p.read_text(encoding="utf-8", errors="replace")


RULE_FILES = ("NEO.md", "AGENTS.md", "CLAUDE.md", ".cursorrules", ".neorules")
MENTION = re.compile(r"(?:^|\s)@([\w가-힣./\-]+)")


def project_extras(work, text):
    """Cursor처럼: 작업 폴더의 규칙 파일(NEO.md·AGENTS.md·CLAUDE.md·.cursorrules)과 @파일 언급을 프롬프트에 붙인다."""
    out = []
    try:
        work = Path(work)
        for n in RULE_FILES:
            f = work / n
            if f.is_file():
                out.append(f"[이 프로젝트의 규칙 — {n}, 반드시 따른다]\n" + f.read_text(encoding="utf-8", errors="replace")[:6000])
                break
        seen = set()
        for rel in MENTION.findall(text or ""):
            rel = rel.rstrip(".,)")
            f = (work / rel).resolve()
            if rel in seen or not str(f).startswith(str(work.resolve())) or not f.exists():
                continue
            seen.add(rel)
            if f.is_dir():
                items = sorted(x.name + ("/" if x.is_dir() else "") for x in f.iterdir() if not x.name.startswith("."))[:200]
                out.append(f"[사용자가 언급한 폴더 @{rel}]\n" + "\n".join(items))
            else:
                try:
                    body = extract_text(f) if f.suffix.lower() in (".pdf", ".docx", ".xlsx", ".pptx", ".ipynb") else f.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    body = "(읽지 못함)"
                out.append(f"[사용자가 언급한 파일 @{rel}]\n```\n{body[:20000]}\n```")
            if len(seen) >= 8:
                break
    except Exception:
        pass
    return "\n\n".join(out)


def local_naver(text):
    """오프라인 로컬 AI용: 인터넷이 있을 때만 네이버 검색 결과를 붙인다."""
    try:
        if cloud.online():
            nx = cloud.naver_context(text, cloud.location())
            return ("\n\n" + nx) if nx else ""
    except Exception:
        pass
    return ""


def run_tool(name, args, work, conv_id):
    """도구를 실행하고 (모델에게 줄 결과 문자열, UI에 보여줄 파일 목록)을 돌려준다."""
    try:
        if name == "run_python":
            code = args.get("code", "")
            if not str(code).strip():
                return ("[오류] code 인자가 비어 있어 아무것도 실행되지 않았습니다. 실행할 전체 파이썬 코드를 code 에 넣으세요."
                        + (" 스킬을 만들려면 create_skill 도구를 쓰세요." if "body" in args or "description" in args else "")), []
            before = snapshot(work)
            script = work / f"_run_{int(time.time() * 1000)}.py"
            script.write_text(code, encoding="utf-8")
            env = dict(os.environ, PYTHONPATH=str(TOOLKIT), MPLBACKEND="Agg", PYTHONIOENCODING="utf-8")
            try:
                r = subprocess.run([sys.executable, script.name], cwd=work, env=env, capture_output=True,
                                   text=True, timeout=300)
                out = (r.stdout + ("\n[stderr]\n" + r.stderr if r.stderr.strip() else "")).strip()
                status = "성공" if r.returncode == 0 else f"오류 (종료 코드 {r.returncode})"
            except subprocess.TimeoutExpired:
                out, status = "", "시간 초과 (300초)"
            finally:
                script.unlink(missing_ok=True)
            after = snapshot(work)
            changed = sorted(k for k, v in after.items() if before.get(k) != v)[:20]
            if len(out) > 4000:
                out = out[:1500] + "\n…(중략)…\n" + out[-2400:]
            res = f"[{status}]\n{out or '(출력 없음)'}"
            files = [file_entry(f, work) for f in changed]
            for fe in files:
                if fe["path"].endswith(".pptx"):
                    fe["previews"] = pptx_previews(fe["path"])
            if files:
                res += "\n\n생성/수정된 파일: " + ", ".join(f["name"] for f in files)
            return res, files

        if name == "run_command":
            cmd = (args.get("command") or "").strip()
            if not cmd:
                return "[오류] command 가 비어 있습니다.", []
            if BLOCKED_CMD.search(cmd):
                return f"[차단] 안전을 위해 이 명령은 실행하지 않습니다: {cmd}\n삭제·관리자 권한·푸시 같은 명령은 사용자에게 직접 하라고 안내하세요.", []
            before = snapshot(work)
            env = dict(os.environ, PYTHONPATH=str(TOOLKIT), MPLBACKEND="Agg", PYTHONIOENCODING="utf-8")
            try:
                argv = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", cmd] if osutil.WIN \
                    else ["/bin/zsh", "-lc", cmd]
                r = subprocess.run(argv, cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=300, **osutil.no_window())
                out = (r.stdout + ("\n[stderr]\n" + r.stderr if r.stderr.strip() else "")).strip()
                status = "성공" if r.returncode == 0 else f"오류 (종료 코드 {r.returncode})"
            except subprocess.TimeoutExpired:
                out, status = "", "시간 초과 (300초)"
            if len(out) > 5000:
                out = out[:1500] + "\n…(중략)…\n" + out[-3400:]
            after = snapshot(work)
            files = [file_entry(f, work) for f in sorted(k for k, v in after.items() if before.get(k) != v)[:20]]
            return f"$ {cmd}\n[{status}]\n{out or '(출력 없음)'}", files

        if name == "create_skill":
            import contextlib, io
            if str(TOOLKIT) not in sys.path:
                sys.path.insert(0, str(TOOLKIT))
            import skilltool
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    d = skilltool.create_skill(args.get("name", ""), args.get("description", ""), args.get("body", ""),
                                               references=args.get("references") or None,
                                               scripts=args.get("scripts") or None,
                                               overwrite=bool(args.get("overwrite")))
                return "[성공]\n" + buf.getvalue() + "\nStudio 모드 목록에 바로 추가됩니다(⌘R 새로 고침).", [file_entry(Path(d) / "SKILL.md", Path(d))]
            except Exception as e:
                return f"[오류] {e}\n{buf.getvalue()}\n고쳐서 다시 create_skill 을 호출하세요.", []

        if name == "read_file":
            p = resolve(work, args.get("path"))
            if not p.is_file():
                return f"파일이 없습니다: {p}  (list_dir 나 search_files 로 정확한 이름을 먼저 확인하세요)", []
            txt = extract_text(p)
            if p.suffix.lower() in TEXT_EXT or p.suffix == "":
                lines = txt.split("\n")
                start = max(int(args.get("start_line") or 1), 1)
                body, size = [], 0
                for i in range(start - 1, len(lines)):
                    row = f"{i + 1:>5}│{lines[i]}"
                    size += len(row)
                    if size > 12000:
                        body.append(f"…(여기까지 {i}줄 / 전체 {len(lines)}줄. 이어 읽으려면 start_line={i + 1})"); break
                    body.append(row)
                return f"{p}  (전체 {len(lines)}줄)\n" + "\n".join(body), []
            return f"{p}\n" + txt[:12000] + ("\n…(이하 생략)" if len(txt) > 12000 else ""), []

        if name == "list_dir":
            p = resolve(work, args.get("path"))
            if not p.is_dir():
                return f"폴더가 없습니다: {p}", []
            rows = []
            for i in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:300]:
                if i.name.startswith("."):
                    continue
                if i.is_dir():
                    rows.append(f"📁 {i.name}/")
                else:
                    kb = i.stat().st_size / 1024
                    rows.append(f"📄 {i.name}  ({kb:.0f}KB)" if kb < 1024 else f"📄 {i.name}  ({kb / 1024:.1f}MB)")
            return f"{p}\n" + ("\n".join(rows) or "(비어 있음)"), []

        if name == "search_files":
            q = (args.get("query") or "").strip()
            root = resolve(work, args.get("path"))
            if not q or not root.is_dir():
                return "검색어 또는 폴더를 확인하세요.", []
            ql, hits = q.lower(), []
            for f in walk(root, 8000):
                rel = str(f.relative_to(root))
                if ql in f.name.lower():
                    hits.append(f"📄 {rel}  (이름 일치)")
                elif f.suffix.lower() in TEXT_EXT and f.stat().st_size < 1_000_000:
                    try:
                        for n, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").split("\n"), 1):
                            if ql in line.lower():
                                hits.append(f"📄 {rel}:{n}  {line.strip()[:120]}"); break
                    except OSError:
                        pass
                if len(hits) >= 60:
                    break
            return f"'{q}' 검색 결과 ({root}):\n" + ("\n".join(hits) or "(없음)"), []

        if name in ("write_file", "edit_file"):
            p = resolve(work, args.get("path"))
            if not str(p).startswith(str(HOME)):
                return f"홈 폴더 밖에는 쓸 수 없습니다: {p}", []
            if name == "write_file":
                existed = p.exists()
                bk = backup(p)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(args.get("content", ""), encoding="utf-8")
                msg = f"[성공] {'덮어씀' if existed else '새로 만듦'}: {p}" + (f"\n(원본 백업: {bk})" if bk else "")
                return msg, [file_entry(p, work)]
            if not p.is_file():
                return f"[오류] 파일이 없습니다: {p}", []
            if p.suffix.lower() in (".pptx", ".pdf", ".docx", ".xlsx", ".png", ".jpg", ".zip"):
                return (f"[오류] {p.name} 은 텍스트 파일이 아니라 edit_file 로 고칠 수 없습니다. "
                        "만들 때 쓴 파이썬 코드를 고쳐서 같은 파일 이름으로 다시 실행하세요."), []
            old, new = args.get("old", ""), args.get("new", "")
            text = p.read_text(encoding="utf-8")
            n = text.count(old) if old else 0
            if n == 0:
                return ("[오류] old 문자열을 파일에서 찾지 못했습니다. read_file 로 다시 읽고, 공백·들여쓰기까지 정확히 복사하세요."), []
            if n > 1:
                return f"[오류] old 문자열이 {n}곳에 있습니다. 앞뒤 줄을 더 포함해서 한 곳만 가리키게 하세요.", []
            bk = backup(p)
            p.write_text(text.replace(old, new, 1), encoding="utf-8")
            line = text[:text.index(old)].count("\n") + 1
            return f"[성공] {p} {line}번째 줄 근처 수정\n(원본 백업: {bk})", [file_entry(p, work)]

        return f"알 수 없는 도구: {name}", []
    except PermissionError:
        return ("[오류] macOS가 이 폴더 접근을 막았습니다. 시스템 설정 → 개인정보 보호 및 보안 → 파일 및 폴더(또는 전체 디스크 접근)에서 "
                "Studio(또는 Python)를 허용해 주세요."), []
    except Exception as e:
        return f"[오류] 도구 실행 실패: {e}", []


# ---------------------------------------------------------------- HTTP
# ================================================================ 온라인: 세 AI 회의 / 협업
import base64, threading, contextvars
import cloud

IMG_WORDS = re.compile(r"(이미지|그림|일러스트|로고|아이콘|포스터|배경화면|캐릭터|썸네일)\S{0,3}\s?(하나\s?|한 장\s?)?(그려|생성|만들)|그려\s*줘", re.I)
HARD_WORDS = re.compile(r"해석|풀이|점검|유의성|민감도|비교|분석|추천|계획|전략|장단점|왜|어떻게 해야|설계|검토|의견|판단|조언|아이디어|정리|요약|평가|예측|뭐가 (나아|좋아)|어느 (게|쪽)|차이|방법|최신|뉴스|논문|근거|찬반|리스크|위험", re.I)
CODE_HINT = re.compile(r"코드|버그|오류|에러|함수|클래스|리팩|테스트|\.py|\.js|\.ts|구현|스크립트", re.I)

ASK_PROMPT = """{ctx}

너는 {name}이다. 다른 AI({others})와 함께 사용자 질문에 대한 짧은 회의에 참여한다. 너의 강점: {strength}.
{hist}[사용자 질문]
{text}
{imgs}
지침: 한국어로 너의 최선의 답을 쓴다. 최신·실시간 정보(뉴스, 가격, 일정, 날씨, 장소 등)가 필요하면 반드시 웹 검색하고 출처 링크를 단다.
확실하지 않은 것은 그렇다고 표시한다. 핵심 위주로 900자 안팎."""

SYNTH_PROMPT = """{ctx}

너는 회의 의장이다. 같은 질문에 대해 AI들이 낸 답변이 아래에 있다.
- 공통된 내용은 믿고, 서로 다른 내용은 근거·출처가 확실한 쪽을 택하거나 직접 웹 검색으로 확인한다. 틀린 내용은 버린다.
- 각 답변의 좋은 점(정확한 숫자, 출처, 빠뜨린 관점)을 모두 합쳐 사용자에게 줄 **최종 답 하나**를 한국어로 쓴다. 회의 과정 설명으로 시작하지 말고 바로 답한다. 출처 링크는 유지한다.
- 도구(검색·읽기)를 쓰기 전후에 진행 상황 문장을 쓰지 않는다. 출력은 최종 답 본문만.
- 끝에서 두 번째 줄: `> 회의 메모: ` 뒤에 누가 무엇을 보탰는지, 의견이 갈린 점이 있으면 무엇인지.
- 맨 끝 줄: `> 합의: ` 뒤에 '모두 동의' · '대체로 동의' · '의견 갈림' 중 하나를 쓰고, 다르게 본 AI가 있으면 괄호 안에 누구와 무엇인지 짧게.
{hist}[사용자 질문]
{text}

{answers}"""

FACT_RULES = """[할루시네이션 억제 — 사용자가 끄기 전까지 항상 지킨다]
- 모르는 것은 모른다고 쓴다. 그럴듯하게 지어내지 않는다 (사람·기관·논문·URL·숫자·날짜·API·함수 이름 포함).
- 숫자·날짜·고유명사·인용은 검색이나 파일로 확인한 것만 쓰고 출처를 단다. 확인 못 한 것은 '(미확인)'으로 표시한다.
- 추측이면 '추측'이라고 밝힌다. 코드는 실제로 존재하는 라이브러리·함수·옵션만 쓰고, 가능하면 실행해서 확인한다."""

FACTCHECK_PROMPT = """{ctx}

너는 {name}이고 Nexus 팀의 **사실 검증 담당**이다. 동료 AI({lead})가 사용자에게 줄 답을 썼다. 답에 틀린 사실이나 지어낸 내용(할루시네이션)이 있는지 검증한다.
[사용자 질문]
{text}

[검증할 답]
{answer}

방법: 답에서 사실 주장(숫자·날짜·이름·인용·출처·URL·코드 API)을 뽑아 중요한 것부터 직접 검색하거나 확인한다. 출처 링크가 실제로 그 내용을 말하는지도 본다.
답변 형식: 첫 줄에 `OK` 또는 `수정 필요`. 수정 필요면 문제 주장만 최대 6개: `주장 → 실제(근거·출처) → 고칠 문장`. 확인할 수 없는 주장은 `미확인`으로 적는다. 문체·취향은 적지 않는다."""

CORRECT_PROMPT = """{ctx}

너는 {name}이다. 네가 쓴 답에 대해 동료 AI들이 사실 검증 결과를 냈다.
[사용자 질문]
{text}

[네 답]
{answer}

[사실 검증 결과]
{checks}

검증 의견이 근거가 있으면 반영해 고치고, 의견끼리 다르면 직접 확인해 맞는 쪽을 따른다. 끝까지 확인할 수 없는 내용은 빼거나 '(미확인)'으로 표시한다.
출력은 **고친 최종 답 본문만** 한국어로 쓴다(과정 설명 없이). 맨 끝에 한 줄: `> 사실 검증: ` 뒤에 무엇을 고쳤는지 짧게."""

ADVICE_PROMPT = """{ctx}

작업 폴더: {work}
너는 {name}이다. 이 작업의 실행 담당은 {lead}이고, 너는 자문을 맡는다. **파일을 만들거나 고치지 않는다.** 필요하면 폴더의 파일을 읽어 본다.
{hist}[사용자 요청]
{text}
{imgs}
실행 담당에게 줄 조언을 6줄 이내로: 가장 좋은 접근 방법, 빠뜨리기 쉬운 점, 결과물 품질 기준(최신 정보가 필요하면 검색해서 근거 포함)."""

EXEC_PROMPT = """{ctx}

작업 폴더: {work} — 이 폴더 안에서만 파일을 만들고 고친다. 파일 삭제·git push·패키지 대량 설치는 하지 않는다.
너는 {name}이고 이 작업의 실행 담당이다.
{hist}[사용자 요청]
{text}
{imgs}{advice}
지침:
{guide}
- 끝나면 한국어로 짧게 보고: 만든/바꾼 파일 이름, 핵심 내용, 실제 실행·검증 결과, 남은 문제."""

GUIDE = {
    "code": "- 파악(관련 파일 읽기) → 계획 → 필요한 부분만 수정 → 실제 실행·테스트로 검증, 통과할 때까지 고친다. 출력 값이 의도와 맞는지 데이터로 확인한다.",
    "doc": ("- PPT·PDF·Word·Excel은 실제 파일로 만들어 작업 폴더에 저장한다. 발표자료는 제목을 결론 문장으로, 숫자는 차트·표로, 레이아웃을 섞는다. 한글 글꼴이 깨지지 않게 한다.\n"
            "- 원하면 검증된 도구 lcoffice 를 써도 된다: `import sys; sys.path.insert(0, '{toolkit}')` 후 make_pptx/make_pdf/make_docx/make_xlsx/make_chart, check_pptx 로 점검 (사용법: {skill})."),
    "image": "- 이미지 생성 도구로 이미지를 만들어 작업 폴더에 png 로 저장한다. 요청이 모호하면 가장 그럴듯한 해석으로 만든다.",
    "paper": ("- 논문·연구 보고서는 실제 파일(docx 또는 pdf, 원하면 md도)로 만든다. 구조: 제목·초록·서론(배경·연구 질문)·관련 연구·방법·결과·논의·결론·참고문헌.\n"
              "- 주장마다 팀이 모은 자료의 출처를 본문 인용으로 단다(APA 형식 기본). 확인되지 않은 인용·숫자는 쓰지 않는다. 표·그림에는 번호와 설명을 단다.\n"
              "- 원하면 lcoffice 도구를 쓴다: `import sys; sys.path.insert(0, '{toolkit}')` (사용법: {skill})."),
    "task": "- 요청을 끝까지 수행한다. 필요한 계산은 코드로 실제 계산하고, 결과 파일은 작업 폴더에 저장한다.",
}

REVIEW_PROMPT = """{ctx}

작업 폴더: {work}
너는 {name}이고 검토 담당이다. 실행 담당({lead})이 아래 요청을 처리했다. **파일을 고치지 않는다.** 결과 파일을 직접 열어(필요하면 읽기 전용 명령으로) 확인한다.
[사용자 요청]
{text}

[실행 담당 보고]
{report}

답변 형식: 첫 줄에 `OK` 또는 `수정 필요`. 수정 필요면 구체적인 문제를 최대 5개 (파일·위치·어떻게 고칠지). 취향 차이나 사소한 것은 적지 않는다."""

RESEARCH_PROMPT = """{ctx}

작업 폴더: {work}
너는 {name}이고 Nexus 팀의 **자료 조사 담당**이다. 실행 담당은 {lead}이다. **파일을 만들거나 고치지 않는다.**
{hist}[사용자 요청]
{text}
{imgs}
네가 맡은 조사 범위: {focus}
- 결과물(발표자료·보고서·논문)에 바로 쓸 수 있는 사실·숫자·사례·인용을 모은다. 최신 정보는 반드시 검색해서 확인한다.
- 항목마다 출처(기관·문서명·연도, 가능하면 URL)를 붙인다. 확인하지 못한 것은 '미확인'이라고 쓴다. 지어내지 않는다.
- 마지막에 '이 결과물에서 꼭 다뤄야 할 핵심 3가지'를 적는다. 전체 25줄 이내."""

PLAN_PROMPT = """{ctx}

작업 폴더: {work}
너는 {name}이고 Nexus 팀의 **설계 담당**이다. 실행 담당은 {lead}이다. **파일을 만들거나 고치지 않는다.** 관련 파일은 직접 읽어 본다.
{hist}[사용자 요청]
{text}
{imgs}
코드 작업 설계를 20줄 이내로 낸다:
1) 요구사항을 확인 가능한 '완료 조건' 목록으로 (입력→기대 출력 예시 포함)
2) 바꿔야 할 파일·함수와 접근 방법 (기존 구조·스타일을 따르는 방향)
3) 놓치기 쉬운 경계 사례·오류 처리·보안 문제
4) 검증 방법: 실제로 돌려볼 명령이나 테스트 (없으면 만들 테스트)"""

CODE_REVIEW_PROMPT = """{ctx}

작업 폴더: {work}
너는 {name}이고 Nexus 팀의 **코드 검토 담당**({round}차 검토)이다. 실행 담당({lead})이 아래 요청을 처리했다. **파일을 고치지 않는다.** 필요하면 파일을 열어 보고, 읽기 전용 명령(테스트 실행 등)으로 확인한다.
[사용자 요청]
{text}

[팀이 합의한 완료 조건·설계]
{plan}

[실행 담당 보고]
{report}

[실제로 바뀐 내용 (diff)]
{diff}

확인할 것: 완료 조건을 모두 만족하는지, 버그·경계 사례·오류 처리, 기존 코드와 어긋나는 부분, 보안 문제, 테스트가 실제로 통과하는지, 존재하지 않는 라이브러리·함수·옵션을 쓰거나 보고가 실제 결과와 다른 곳(할루시네이션)은 없는지.
답변 형식: 첫 줄에 `OK` 또는 `수정 필요`. 수정 필요면 실제 문제만 최대 5개 (파일:줄 · 무엇이 잘못됐고 · 어떻게 고칠지 · 재현 방법). 취향 차이는 적지 않는다."""

DOC_REVIEW_PROMPT = """{ctx}

작업 폴더: {work}
너는 {name}이고 Nexus 팀의 **문서 검토 담당**({round}차 검토)이다. 실행 담당({lead})이 아래 요청으로 결과물을 만들었다. **파일을 고치지 않는다.** 결과 파일을 직접 열어 확인한다.
[사용자 요청]
{text}

[팀이 모은 자료]
{plan}

[실행 담당 보고]
{report}

[만들어진 파일]
{diff}

확인할 것: 요청을 빠짐없이 다뤘는지, 사실·숫자·인용이 자료와 맞는지(출처 없는 주장, 지어낸 논문·통계·URL은 직접 검색해 확인하고 하나라도 있으면 `수정 필요`), 논리 흐름과 구성, 결론이 분명한지, 발표자료는 슬라이드마다 핵심 한 문장·글자 과밀·디자인 일관성, 논문·보고서는 구조(서론-방법-결과-논의)·인용 형식·분량.
답변 형식: 첫 줄에 `OK` 또는 `수정 필요`. 수정 필요면 실제 문제만 최대 5개 (파일·쪽/슬라이드 번호 · 문제 · 고칠 방법)."""

FIX_PROMPT = """{ctx}

작업 폴더: {work}
너는 실행 담당 {name}이다. 방금 처리한 작업에 대해 동료 AI가 검토 의견을 냈다. 타당한 지적만 반영해 파일을 고치고 다시 확인한다.
[사용자 요청]
{text}

[검토 의견]
{reviews}

끝나면 무엇을 반영했고 무엇을 반영하지 않았는지(이유) 짧게 보고한다."""


def _hist(messages, limit=8, each=1500):
    prev = [m for m in messages[:-1] if m.get("content")][-limit:]
    if not prev:
        return ""
    lines = [("사용자" if m["role"] == "user" else "AI") + ": " + m["content"][:each] for m in prev]
    return "[이전 대화]\n" + "\n\n".join(lines) + "\n\n"


import datamove
import checkpoints
import publish
import account
import osutil
import providers
import tempfile
import neo_coding_exam
import neo_gemini_helper
import neo_team
import updater
import devserver
import appdb
import meta
import limits
SCOPE = contextvars.ContextVar('scope', default='')


def datetime_now():
    return time.strftime("%Y-%m-%d")


MEMORY = CONFIG / "MEMORY.md"     # NEO 가 기억하는 사용자 정보 (설정 → 지침·기억 에서 보고 고친다)
MEM_ASK = re.compile(r"기억해|기억\s*해\s*줘|기억하고|잊지\s*마|앞으로(는)?\s.{0,40}(해|줘|말아|하지)|remember (that|this|me)", re.I)


def memory_text(limit=3000):
    try:
        t = MEMORY.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return t[-limit:]


def remember_from(text):
    """사용자가 '기억해 줘' 라고 한 말에서 기억할 내용을 한두 줄로 뽑아 MEMORY.md 에 더한다. 뽑은 줄을 돌려준다."""
    prompt = ("다음은 사용자가 AI 비서에게 한 말이다. 앞으로 모든 대화에서 기억해야 할 사실·선호·규칙만 뽑아 "
              "'- '로 시작하는 짧은 한국어 문장 1~3줄로 써라. 기억할 게 없으면 NONE 한 단어만 써라. 다른 말은 쓰지 마라.\n\n"
              f"사용자의 말:\n{text[:2000]}")
    try:
        out = (ask_any(prompt, timeout=60) or "").strip()
    except Exception:
        return []
    lines = [l.strip() for l in out.splitlines() if l.strip().startswith("- ")][:3]
    if not lines or out.upper().startswith("NONE"):
        return []
    MEMORY.parent.mkdir(parents=True, exist_ok=True)
    old = memory_text(100000)
    new = [l for l in lines if l not in old]
    if new:
        MEMORY.write_text((old + "\n" if old else "") + "\n".join(new) + "\n", encoding="utf-8")
    return new


REFUSE = re.compile(r"^\s*(죄송하지만|죄송합니다[,.]?\s*(하지만|그|이)|저는\s*(이|그)\s*(요청|내용)|이\s*요청은\s*(도와|처리|제공)|도와\s*드릴\s*수\s*없|"
                    r"I('m| am) sorry,? but I can|I can(no|')t (help|assist|provide|do that)|I won't be able)", re.I)


STUDY_PROMPT = ("# 학습 모드 (학생)\n"
                "- 답을 바로 다 주지 말고, 사용자가 스스로 이해하도록 단계별로 이끈다. 먼저 지금 무엇을 알고 있는지 한두 개 질문으로 확인한다.\n"
                "- 개념은 쉬운 말과 예시로 설명하고, 핵심을 3줄 이내로 정리한 뒤 확인 문제(객관식이나 짧은 서술) 1~2개를 낸다.\n"
                "- 사용자가 답하면 맞고 틀린 이유를 짚고 다음 단계로 간다. 과제·시험 답을 그대로 써 달라고 하면 풀이 방법을 같이 밟아 가자고 제안한다.\n"
                "- 끝날 때 오늘 배운 것 요약과 복습용 플래시카드 3장(앞: 질문 / 뒤: 답)을 준다.")


def refused(out):
    """안전장치에 걸려 거절한 짧은 답인지 (설정 → 고급 → 메시지가 막히면 다른 AI로 전환)."""
    t = (out or "").strip()
    return 0 < len(t) < 700 and bool(REFUSE.search(t))


def settings_flag(k):
    return cloud.settings().get(k, True) is not False


def prefs_text():
    """설정 → 기능·고급·브라우저·컴퓨터 사용을 모든 AI(Nexus·Claude·GPT·Gemini)가 따르도록 지침으로 만든다."""
    st = cloud.settings()
    L = []
    if st.get("feat_charts", True):
        L.append("- 수치 비교·추세·비율·흐름·구조를 그림으로 보면 훨씬 이해가 쉬울 때만 채팅 안에 차트나 다이어그램을 넣는다. "
                 "다이어그램은 ```mermaid 코드 블록(flowchart·sequenceDiagram·mindmap 등), 차트는 ```chart 코드 블록에 JSON "
                 '{"type":"bar|line|pie","title":"제목","labels":["가","나"],"series":[{"name":"계열","data":[1,2]}],"unit":"단위"} 로 쓴다.')
    else:
        L.append("- 채팅에 차트·다이어그램 코드 블록(mermaid, chart)을 넣지 않는다.")
    if st.get("feat_files") is False:
        L.append("- 사용자가 '파일 생성 및 편집'을 꺼 두었다. 문서·PPT·엑셀·PDF 파일을 만들지 말고 채팅 안에서 답한다. "
                 "사용자가 파일을 콕 집어 요청하면 '설정 → 기능에서 파일 생성을 켜면 만들 수 있어요'라고 짧게 알린다.")
    if st.get("feat_files_net") is False:
        L.append("- 파일을 만들 때 인터넷에서 도구·패키지를 내려받지 않는다 (pip·npm·curl·wget 금지). 이미 있는 도구로만 만든다.")
    ds = st.get("design_system") or {}
    if isinstance(ds, dict) and any(str(v).strip() for v in ds.values()):
        L.append("- 디자인·PPT·웹페이지·프로토타입·차트를 만들 때는 사용자의 디자인 시스템을 그대로 따른다: "
                 + " / ".join(f"{k}: {v}" for k, v in (("이름", ds.get("name")), ("색상", ds.get("colors")), ("글꼴", ds.get("fonts")),
                                                       ("컴포넌트·규칙", ds.get("notes"))) if str(v or "").strip()))
    rules = st.get("site_rules") or {}
    allow = [d for d, v in rules.items() if v != "block"]
    block = [d for d, v in rules.items() if v == "block"]
    if st.get("site_default", "allow") == "block":
        L.append("- 웹은 사용자가 허용한 사이트만 열거나 가져온다: " + (", ".join(allow) or "(허용한 사이트 없음 — 웹 검색 결과 요약만)"))
    if block:
        L.append("- 다음 사이트는 열거나 가져오지 않는다: " + ", ".join(block))
    if st.get("cu_on"):
        den = ", ".join(st.get("cu_denied") or []) or "없음"
        L.append("- 컴퓨터 사용(neo_computer 도구)이 켜져 있다. 앱 화면을 직접 다뤄야 할 때만 쓰고, 먼저 computer_screenshot으로 화면을 확인한 뒤 "
                 f"클릭·입력한다. 결제·전송·계정 변경·비밀번호 입력은 하지 않는다. 사용자가 거부한 앱: {den}")
    if st.get("conn_suggest", True):
        L.append("- NEO 기능(에이전트 브라우저, 컴퓨터 사용, GitHub 연결, 파일 생성)이 꺼져 있어서 요청을 끝내기 어렵다면, "
                 "답 끝에 '설정 → ○○에서 켜면 바로 할 수 있어요'라고 한 줄로만 제안한다.")
    return "# 사용자가 설정한 작업 방식\n" + "\n".join(L) if L else ""


def profile_text(limit=6000):
    """오프라인 전용 문장을 뺀 사용자 프로필 (온라인 AI에게도 같은 규칙을 준다)."""
    st = cloud.settings()
    head = f"- 너(이 앱의 AI 비서)의 이름은 '{st.get('assistant_name') or 'Neo'}'이다. 자기소개를 할 때 이 이름을 쓴다."
    if st.get("user_name"):
        head += f"\n- 사용자의 이름은 '{st['user_name']}'이다. 부를 때는 '{st['user_name']}님'이라고 부른다."
    mem = memory_text()
    if mem:
        head += "\n\n[사용자에 대해 기억하고 있는 것 — 답할 때 자연스럽게 반영한다]\n" + mem
    if SCOPE.get():
        head += "\n\n" + SCOPE.get()
    pt = prefs_text()
    if pt:
        head += "\n\n" + pt
    f = CONFIG / "CLAUDE.md"
    if not f.exists():
        return head
    lines = [l for l in f.read_text(encoding="utf-8").splitlines()
             if not re.search(r"오프라인 환경|인터넷 연결 후|웹 검색·패키지 설치", l)]
    return (head + "\n" + "\n".join(lines).replace("(오프라인 로컬 모드)", ""))[:limit]


def ask_any(prompt, timeout=180):
    """짧은 요약·추출용: 온라인이면 Claude→GPT→Gemini, 아니면 로컬 엔진."""
    tmp = WORK / "_tools"
    tmp.mkdir(parents=True, exist_ok=True)
    if cloud.online():
        av = cloud.available()
        for who in [pick_lead([w for w in providers.ORDER if av.get(w)] or ["claude"], "chat")] + list(providers.ORDER):
            if av.get(who):
                try:
                    return cloud.run_agent(who, prompt, tmp, timeout=timeout)
                except Exception as e:
                    cloud.classify_failure(who, str(e))
    r = json.load(ollama("/api/chat", {"model": local_model("core"), "stream": False, "think": False, "keep_alive": "30m",
                                       "options": {"num_ctx": CTX}, "messages": [{"role": "user", "content": prompt}]}, timeout=600))
    return (r.get("message") or {}).get("content", "")



def ask_quick(prompt, timeout=90):
    """짧은 부가 작업(요약·제안)용: 사고 정도를 가장 낮게 해서 빨리 끝낸다."""
    cloud.OV.set({"models": {}, "effort": {w: "low" for w in ("claude", "codex", "gemini")}})
    return ask_any(prompt, timeout=timeout)


def followup(question, answer, want_recap, want_prompts):
    """답변이 끝난 뒤: 작업 요약·다음 단계(want_recap)와 이어서 보낼 만한 질문 제안(want_prompts)."""
    if not (want_recap or want_prompts):
        return {}
    keys = []
    if want_recap:
        keys.append('"summary": "AI가 이번에 한 일과 지금 상태를 2~3문장으로 (사용자에게 말하듯, 확인 못 한 것도 솔직히)", '
                    '"next": ["사용자가 다음에 할 만한 일 1~2개 — 버튼에 들어갈 짧은 요청문, 각 25자 이내"]')
    if want_prompts:
        keys.append('"prompts": ["사용자가 이어서 보낼 만한 다음 메시지 3개 — 사용자 말투의 짧은 요청·질문, 각 40자 이내"]')
    prompt = ("다음은 사용자의 요청과 AI의 답변이다. 아래 형식의 JSON 한 개만 출력하라. 다른 말·코드블록 금지. 한국어로.\n"
              "{" + ", ".join(keys) + "}\n\n"
              f"[사용자 요청]\n{question[:3000]}\n\n[AI 답변]\n{answer[:6000]}")
    try:
        out = ask_quick(prompt) or ""
        m = re.search(r"\{.*\}", out, re.S)
        j = json.loads(m.group(0)) if m else {}
    except Exception:
        return {}
    res = {}
    if want_recap and isinstance(j.get("summary"), str) and j["summary"].strip():
        res["summary"] = j["summary"].strip()[:600]
        res["next"] = [str(x).strip()[:60] for x in (j.get("next") or []) if str(x).strip()][:2]
    if want_prompts:
        res["prompts"] = [str(x).strip()[:80] for x in (j.get("prompts") or []) if str(x).strip()][:3]
    return res


def compact_history(messages):
    """/compact: 지금까지의 대화를 이어가기에 충분한 요약으로 줄인다."""
    convo = "\n\n".join(f"[{'사용자' if m.get('role') == 'user' else 'AI'}]\n{(m.get('content') or '')[:4000]}" for m in messages)[-60000:]
    prompt = ("다음 대화를 이어서 작업할 수 있게 요약하라. 사용자의 목표, 정해진 결정, 만든 파일·경로, 남은 일, 중요한 숫자·이름을 빠짐없이 "
              "한국어 불릿으로 정리한다. 요약만 출력한다.\n\n" + convo)
    return (ask_quick(prompt, timeout=180) or "").strip()


def custom_commands(folder=""):
    """사용자가 각 AI 앱에 만들어 둔 / 명령어: Claude(~/.claude/commands, 프로젝트 .claude/commands),
    GPT(~/.codex/prompts), Gemini(~/.gemini/commands *.toml) — NEO 어디서든 같은 이름으로 쓴다."""
    out, seen = [], set()
    roots = []
    if folder and os.path.isdir(folder):
        roots += [(Path(folder) / ".claude/commands", "프로젝트", "md"), (Path(folder) / ".gemini/commands", "프로젝트", "toml")]
    roots += [(HOME / ".claude/commands", "Claude", "md"), (HOME / ".codex/prompts", "GPT", "md"), (HOME / ".gemini/commands", "Gemini", "toml")]
    for root, src, ext in roots:
        if not root.is_dir():
            continue
        for f in sorted(root.rglob("*." + ext))[:80]:
            name = ":".join(f.relative_to(root).with_suffix("").parts)
            if name in seen:
                continue
            try:
                t = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            desc, body = "", t
            if ext == "md":
                fm = re.match(r"^---\s*\n(.*?)\n---\s*\n?", t, re.S)
                if fm:
                    dm = re.search(r"^description:\s*(.+)$", fm.group(1), re.M)
                    desc = dm.group(1).strip().strip('"\'') if dm else ""
                    body = t[fm.end():]
            else:
                pm = re.search(r'prompt\s*=\s*("""|\'\'\')(.*?)\1', t, re.S) or re.search(r'prompt\s*=\s*"((?:[^"\\]|\\.)*)"', t)
                body = (pm.group(2) if pm and pm.lastindex == 2 else pm.group(1) if pm else "")
                dm = re.search(r'description\s*=\s*"((?:[^"\\]|\\.)*)"', t)
                desc = dm.group(1) if dm else ""
            if not body.strip():
                continue
            seen.add(name)
            out.append({"name": name, "desc": desc[:120] or f"{src}에서 만든 명령", "prompt": body.strip()[:20000], "src": src})
    return out

PULLS = {}


def start_pull(mid):
    """Ollama 모델 내려받기 (백그라운드). 진행률은 PULLS[mid]."""
    if PULLS.get(mid, {}).get("state") == "pulling":
        return
    PULLS[mid] = {"state": "pulling", "pct": 0, "status": "시작"}

    def go():
        try:
            req = urllib.request.Request(OLLAMA + "/api/pull", data=json.dumps({"model": mid, "stream": True}).encode(), method="POST")
            for line in urllib.request.urlopen(req, timeout=7200):
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("error"):
                    raise RuntimeError(j["error"])
                if j.get("total"):
                    PULLS[mid]["pct"] = round(100 * (j.get("completed") or 0) / j["total"])
                PULLS[mid]["status"] = j.get("status", "")
            PULLS[mid].update(state="done", pct=100, status="완료")
        except Exception as e:
            PULLS[mid].update(state="error", status=f"실패: {e}")
    threading.Thread(target=go, daemon=True).start()


def local_auto():
    """연결된 AI가 이 컴퓨터 사양을 보고 로컬 엔진(Core·Coder·Deep·Vision)에 쓸 모델을 고른다."""
    hw = providers.hardware()
    cat = providers.local_recommend(hw)
    prompt = ("너는 로컬 LLM 설정 도우미다. 아래 컴퓨터 사양과 모델 목록을 보고, NEO의 로컬 엔진 4개(core: 일상 대화, coder: 코딩, "
              "deep: 깊은 추론, vision: 이미지 이해)에 쓸 모델 id를 목록에서만 고른다. 램이 부족하면 작은 모델을 겹쳐 써도 되고, "
              "디스크 여유가 모자라면 vision·deep은 null로 둔다. 반드시 JSON 한 줄만 출력한다: "
              '{"core":id,"coder":id,"deep":id|null,"vision":id|null,"reason":"한국어 한두 문장"}\n\n'
              f"[사양] {json.dumps(hw, ensure_ascii=False)}\n[모델 목록] {json.dumps(cat, ensure_ascii=False)}")
    ids = {m["id"] for m in cat}
    pick = None
    try:
        if cloud.online():
            out = ask_any(prompt, timeout=120)
            m = re.search(r"\{.*\}", out or "", re.S)
            pick = json.loads(m.group(0)) if m else None
    except Exception:
        pick = None
    if not pick:     # AI가 답하지 못하면 규칙으로
        fit = [m for m in cat if m["fits"]]
        small = "qwen3:4b"
        big = lambda i: i if any(x["id"] == i for x in fit) else small
        pick = {"core": big("qwen3:14b"), "coder": big("qwen2.5-coder:14b"), "deep": big("gpt-oss:20b") if hw["ram_gb"] >= 24 else None,
                "vision": big("qwen3-vl:8b") if hw["ram_gb"] >= 16 else None, "reason": "사양에 맞춰 기본 규칙으로 골랐어요."}
    lm = {k: (pick.get(k) if pick.get(k) in ids else None) for k in ("core", "coder", "deep", "vision")}
    lm["core"] = lm["core"] or "qwen3:4b"
    lm["coder"] = lm["coder"] or lm["core"]
    st = cloud.settings()
    st["local_models"] = lm
    cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "local_models": lm, "reason": pick.get("reason", ""), "hardware": hw}


def local_model(role):
    lm = cloud.settings().get("local_models") or {}
    return lm.get(role) or {"core": "qwen3:14b", "coder": "qwen2.5-coder:14b", "deep": "gpt-oss:20b", "vision": "qwen3-vl:8b"}[role]


# 요금제 급 (회사마다 이름이 같아도 급이 다르다: ChatGPT Pro ≈ Claude Max)
PLAN_RANK = {
    "claude": {"max": 6, "enterprise": 5, "team": 4, "pro": 4, "api": 4, "free": 0},
    "codex": {"pro": 6, "enterprise": 5, "business": 4, "team": 4, "plus": 4, "edu": 3, "api": 4, "go": 2, "free": 1},
    "gemini": {"google": 3},
    "liner": {"api": 2},
}
# 작업별 기본 실행 담당 순서 (같은 요금제 급이면 이 순서). 사용자가 설정에서 직접 고르면 그것을 쓴다.
TASK_PREF = {"code": ["claude", "codex", "gemini"], "task": ["claude", "codex", "gemini"],
             "doc": ["claude", "codex", "gemini"], "paper": ["claude", "gemini", "codex"],
             "image": ["codex", "gemini", "claude"], "chat": ["claude", "codex", "gemini", "liner"]}


# ---------------- 관리자(소유자) · 제보 · 업데이트 ----------------
_ROLE = {"t": 0, "admin": False, "db_admin": False}


def dev_copy():
    """개발 원본(소유자 맥의 ~/local-claude)에서 실행 중인지 — 배포판은 실행기가 NEO_DATA 를 정해 준다."""
    return not updater.enabled() and Path(os.environ.get("NEO_DATA") or APP).resolve() == APP


def admin_info(fresh=False):
    if fresh or time.time() - _ROLE["t"] > 120:
        try:
            u = account.me()
        except Exception:
            u = None
        db = bool(u and u.get("role") == "admin")
        _ROLE.update(t=time.time(), db_admin=db, admin=db or dev_copy())
    return _ROLE


def recent_errors(n=8):
    try:
        lines = (cloud.SETTINGS.parent / "cloud_errors.log").read_text(encoding="utf-8").splitlines()[-n:]
        return [l[:300] for l in lines]
    except Exception:
        return []


def bump(v, kind="patch"):
    a = [int(x) for x in (re.findall(r"\d+", v) + ["0", "0", "0"])[:3]]
    if kind == "major":
        a = [a[0] + 1, 0, 0]
    elif kind == "minor":
        a = [a[0], a[1] + 1, 0]
    else:
        a[2] += 1
    return ".".join(map(str, a))


RELEASE_DIR = HOME / "neo-release"


def apply_release(notes, ids, kind="patch"):
    """소유자가 '반영'을 누르면: 버전 올리기 → 업데이트 내용 기록 → 공개 저장소 갱신 → 태그 push (자동 빌드·배포)."""
    log = []
    run = lambda cmd, cwd: subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=180)
    if not (RELEASE_DIR / ".git").exists():
        raise RuntimeError("공개 저장소 폴더(~/neo-release)가 없어요")
    st = run(["git", "status", "--porcelain"], RELEASE_DIR)
    tags = run(["git", "tag", "--list", "v*"], RELEASE_DIR).stdout.split()
    cur = updater.version()
    for t in tags:
        if updater._v(t) > updater._v(cur):
            cur = t.lstrip("v")
    new = bump(cur, kind) if tags else (cur if cur != "0.0.0" else "1.0.0")
    clean = [str(n).strip()[:200] for n in notes if str(n).strip()][:12]
    if not clean:
        raise RuntimeError("업데이트 내용을 한 줄 이상 적어 주세요")
    (APP / "VERSION").write_text(new + "\n", encoding="utf-8")
    (APP / "whatsnew.json").write_text(json.dumps({"version": new, "date": time.strftime("%Y-%m-%d"), "notes": clean},
                                                  ensure_ascii=False, indent=1), encoding="utf-8")
    r = run([sys.executable, str(APP / "make_release.py")], APP)
    log.append(r.stdout.strip()[-300:])
    if r.returncode != 0:
        raise RuntimeError("공개용 파일 만들기 실패: " + (r.stdout + r.stderr)[-400:])
    run(["git", "add", "-A"], RELEASE_DIR)
    msg = f"v{new}: " + " / ".join(clean)[:300] + "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
    c = run(["git", "commit", "-m", msg], RELEASE_DIR)
    if c.returncode != 0 and "nothing to commit" not in c.stdout:
        raise RuntimeError("커밋 실패: " + (c.stdout + c.stderr)[-300:])
    run(["git", "tag", f"v{new}"], RELEASE_DIR)
    ps = run(["git", "push", "origin", "HEAD", f"v{new}"], RELEASE_DIR)
    if ps.returncode != 0:
        raise RuntimeError("GitHub에 올리기 실패: " + ps.stderr[-300:])
    log.append(f"v{new} 태그를 올렸어요 — 자동 빌드가 끝나면(약 10분) 모두에게 업데이트돼요")
    try:
        account.release_add(new, clean)
    except Exception as e:
        log.append(f"(업데이트 내용 서버 기록 실패: {e})")
    for i in ids or []:
        try:
            account.feedback_update(i, {"status": "applied", "version_fixed": new})
        except Exception:
            pass
    return new, log


def eco_on():
    """Eco: 모든 AI가 같은 일을 겹쳐 하지 않고 역할을 나눠 크레딧(토큰)을 아낀다."""
    try:
        return bool(json.loads(cloud.SETTINGS.read_text(encoding="utf-8")).get("eco"))
    except Exception:
        return False


def conductor_on():
    """지휘자 모드: 메인 AI가 스스로 판단해 필요할 때만 팀원에게 묻는다. 기본은 꺼짐(Full/Eco Nexus)."""
    try:
        return bool(json.loads(cloud.SETTINGS.read_text(encoding="utf-8")).get("conductor"))
    except Exception:
        return False


CODEX_MCP_NOTE = ("지휘자 모드 안내 · ChatGPT(Codex)는 팀원 도구를 자기 샌드박스 밖에서 실행해요 (공식 문서로는 확인하지 못했어요). "
                  "팀원 도구가 실패하면 Nexus로 바꿔 이어서 해요")


def conductor_plan(main_setting, lead, staff):
    """지휘자 모드로 갈지 → (True, "") 또는 (False, Nexus로 돌아가는 이유)."""
    if main_setting == "auto":
        return False, "지휘자 모드는 메인 AI를 직접 골랐을 때만 써요 (지금은 자동) · 이번에는 Nexus로 진행해요"
    if lead == "gemini":
        return False, "Gemini는 아직 지휘자를 맡을 수 없어요 · 이번에는 Nexus로 진행해요"
    if lead not in ("claude", "codex"):
        return False, "이 AI는 지휘자를 맡을 수 없어요 · 이번에는 Nexus로 진행해요"
    if not staff:
        return False, "물어볼 팀원이 없어요 · 이번에는 Nexus로 진행해요"
    return True, ""


ROLE_ORDER = {"code": ["codex", "claude", "gemini", "liner"], "task": ["codex", "claude", "gemini", "liner"],
              "doc": ["gemini", "codex", "claude", "liner"], "paper": ["gemini", "codex", "claude", "liner"],
              "chat": ["gemini", "codex", "claude", "liner"], "check": ["codex", "gemini", "claude", "liner"]}


def pick_helpers(others, task, n=1, skip=()):
    """Eco 모드에서 역할을 맡을 AI를 강점 순서로 고른다."""
    order = [w for w in ROLE_ORDER.get(task, providers.ORDER) if w in others and w not in skip]
    order += [w for w in others if w not in order and w not in skip]
    return order[:n]



def work_from(q):
    """요청의 folder(직접 고른 폴더) 또는 conv(대화 임시 폴더) → 작업 폴더."""
    fo = os.path.expanduser(q.get("folder") or "")
    if q.get("wid") and checkpoints.work_of(str(q.get("wid"))):
        w = checkpoints.work_of(str(q.get("wid"))).resolve()
    elif fo and os.path.isdir(fo):
        w = Path(fo).resolve()
    elif q.get("conv"):
        w = WORK / safe_id(q.get("conv"))
    else:
        return None
    if w in (HOME, WORK, HOME / "Desktop", HOME / "Documents") or not w.is_dir():
        return None
    return w


# 답변 깊이: 검토·수정을 얼마나 반복할지 (Fast → Hard). 기본은 Thorough(지금까지의 동작).
DEPTHS = {
    # fact: 사실 검증 AI 수(0=안 함, None=가능한 전원) · design: 코딩 전 설계 회의 · rounds: 코드·문서 검토→수정 최대 횟수 · patient: 느린 AI도 끝까지 기다림
    "fast":     {"fact": 0,    "design": False, "rounds": 0, "patient": False},
    "balanced": {"fact": 1,    "design": True,  "rounds": 1, "patient": False},
    "thorough": {"fact": None, "design": True,  "rounds": 2, "patient": False},
    "hard":     {"fact": None, "design": True,  "rounds": 3, "patient": True},
}


def depth_of(d):
    v = (d or {}).get("depth") or cloud.settings().get("depth") or "thorough"
    return v if v in DEPTHS else "thorough"


def dyn_on():
    """동적 워크플로우: 복잡한 작업을 여러 에이전트가 나눠 동시에 실행 (사용량이 더 든다)."""
    return bool(cloud.settings().get("dyn_flow"))


SPLIT_PROMPT = """{ctx}

너는 작업 분배 담당이다. 아래 요청을 여러 에이전트가 같은 폴더({work})에서 '동시에' 나눠 할 수 있는지 판단한다.
- 서로 다른 파일·영역을 맡아 충돌 없이 병렬로 할 수 있는 독립된 부분이 2개 이상일 때만 나눈다 (최대 {n}개).
- 작고 단순하거나, 한 파일에 몰려 있거나, 순서대로 해야 하는 일이면 나누지 않는다.
JSON 한 개만 출력한다. 다른 말·코드블록 금지.
{{"parts": [{{"title": "짧은 이름", "goal": "이 에이전트가 할 일과 완료 조건", "files": ["맡을 파일·폴더"]}}]}}
나누지 않으면 {{"parts": []}}

[이전 대화]
{hist}

[요청]
{text}
"""


def fact_check_on():
    """할루시네이션 교차 검증 — 기본은 켜짐, 사용자가 설정에서 끌 수 있다."""
    try:
        return json.loads(cloud.SETTINGS.read_text(encoding="utf-8")).get("fact_check", True) is not False
    except Exception:
        return True


def worth_checking(answer):
    """인사·짧은 잡담은 건너뛰고, 사실 주장이 있을 만한 답만 검증한다."""
    a = answer or ""
    return len(a) > 350 or bool(re.search(r"\d{2,}|https?://|\d+[%년월일원명개]", a))


def exhausted(who):
    """사용량 한도가 다 됐는지. (True, 복구 예정 시각 또는 None)"""
    if cloud.cooling(who):
        return True, cloud.COOL.get(who)
    try:
        lim = limits.all_limits().get(who) or {}
    except Exception:
        return False, None
    now = time.time()
    rows = [r for r in (lim.get("rows") or []) if not r.get("reset") or r["reset"] > now]
    if who == "gemini":            # Gemini는 모델별 한도라 전부 다 써야 막힌 것
        if rows and all((r.get("used") or 0) >= 99.5 for r in rows):
            return True, min((r["reset"] for r in rows if r.get("reset")), default=None)
        return False, None
    for r in rows:                 # 모델 하나만의 주간 한도(Opus 등)는 제외하고 전체 한도만 본다
        nm = r.get("name") or ""
        if "(" in nm and "모든 모델" not in nm:
            continue
        if (r.get("used") or 0) >= 99.5:
            return True, r.get("reset")
    return False, None


def gemini_api_only():
    """Antigravity 로그인을 쓸 수 없고 GEMINI_API_KEY 만 있을 때만 API 로 Gemini 를 부른다."""
    return neo_gemini_helper.configured() and not providers.status("gemini", quick=True).get("ready")


def clean_leads(v):
    """채팅·프로젝트에 따로 정한 메인·백업 AI → {"all","sub"}. 정한 게 없거나 잘못됐으면 None(기본 설정을 따른다)."""
    if not isinstance(v, dict):
        return None
    main, sub = v.get("main"), v.get("sub")
    if main != "auto" and not (main in providers.AI and cloud.can_edit(main)):
        return None
    out = {"all": main}
    if main != "auto" and sub in providers.AI and cloud.can_edit(sub) and sub != main:
        out["sub"] = sub
    return out


def lead_cfg():
    """지금 요청에 적용할 메인·백업 AI: 채팅 → 프로젝트 → 기본 설정 순서."""
    return (cloud.OV.get() or {}).get("lead") or cloud.settings().get("lead") or {}


def main_state():
    """메인·백업 AI 설정과 지금 실제로 메인을 맡은 AI."""
    ld = lead_cfg()
    main, sub = ld.get("all") or "auto", ld.get("sub") or ""
    out = {"main": main, "sub": sub, "active": main, "swapped": False, "back_at": None}
    if main == "auto" or not sub or sub == main:
        return out
    ch = set(providers.chosen())
    ex, back = exhausted(main) if main in ch else (False, None)
    if ex and sub in ch and providers.status(sub, quick=True).get("ready") and not exhausted(sub)[0]:
        out.update(active=sub, swapped=True, back_at=back)
    return out


def swap_badge(lead):
    ms = main_state()
    if not ms["swapped"] or lead != ms["active"]:
        return ""
    back = time.strftime("%H:%M" if ms["back_at"] - time.time() < 43200 else "%-m월 %-d일 %H:%M" if not osutil.WIN else "%m월 %d일 %H:%M", time.localtime(ms["back_at"])) if ms.get("back_at") else ""
    return (f"메인 AI {cloud.NAMES[ms['main']]}의 사용량 한도가 다 돼서 백업 {cloud.NAMES[ms['sub']]}가 메인을 맡아요"
            + (f" · {back}쯤 한도가 풀리면 {cloud.NAMES[ms['main']]}로 돌아가요" if back else " · 한도가 풀리면 자동으로 돌아가요"))


def pick_lead(members, task):
    """실행(메인) 담당: 설정에서 고른 AI → 없으면 요금제가 높은 AI, 같으면 작업별 기본 순서. 파일 작업은 파일을 다룰 수 있는 AI만.
    메인 AI의 한도가 다 되면 백업 AI가 대신 맡고, 한도가 풀리면 다시 메인으로 돌아온다."""
    pool = [m for m in members if task == "chat" or cloud.can_edit(m)] or members
    ld = lead_cfg()
    want = ld.get(task) or ld.get("all") or "auto"
    sub = ld.get("sub")
    if want != "auto" and sub and sub != want and (want not in pool or exhausted(want)[0]):
        if sub in pool and not exhausted(sub)[0]:
            return sub
    if want in pool:
        return want
    pref = TASK_PREF.get(task, TASK_PREF["chat"])
    def score(m):
        st = providers.status(m, quick=True)
        rank = PLAN_RANK.get(m, {}).get(st.get("plan", ""), 2)
        return (-rank, pref.index(m) if m in pref else 9)
    return sorted(pool, key=score)[0]


def research_focus(others, task):
    """문서·논문 자료 조사 분담: AI마다 잘하는 쪽을 맡긴다."""
    base = {"gemini": "Google 검색으로 최신 통계·뉴스·공식 자료(정부·기관 발표)",
            "codex": "웹 검색으로 구체적 사례·숫자 데이터와 비교 자료",
            "liner": "학술 논문·보고서 등 인용 가능한 출처와 핵심 주장",
            "claude": "주제의 논리 구조, 반론과 한계, 결론으로 이어지는 핵심 메시지"}
    if task == "paper":
        base["gemini"] = "관련 선행 연구·최신 동향 (저자·연도·제목 포함)"
        base["codex"] = "연구 방법·데이터·통계 근거와 수치"
    out = {}
    for w in others:
        out[w] = base.get(w, "요청 전반에 필요한 사실과 근거")
    return out


def change_summary(work, cp0, before, task, limit=24000):
    """검토자에게 넘길 '실제로 바뀐 것': 코드는 diff, 문서는 파일 목록 + 내용 요약(슬라이드 글자 등)."""
    now = snapshot(work)
    changed = [f for f, t in now.items() if before.get(f) != t and ".studio_" not in f]
    if task in ("code", "task") and cp0:
        cp1 = checkpoints.create(work, "Nexus 검토용")
        if cp1:
            d = checkpoints.diff(work, cp0, cp1, limit=limit)
            if d.strip():
                return d
    lines = []
    for f in changed[:15]:
        lines.append(f"- {Path(f).relative_to(work) if str(f).startswith(str(work)) else f}")
        if f.endswith(".pptx"):
            try:
                from pptx import Presentation
                for i, sl in enumerate(Presentation(f).slides, 1):
                    tx = " / ".join(sh.text_frame.text.replace("\n", " ")[:120] for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip())
                    lines.append(f"    슬라이드 {i}: {tx[:400]}")
            except Exception:
                pass
        elif f.endswith((".md", ".txt", ".py", ".js", ".ts", ".html", ".css", ".json", ".csv", ".tex")):
            try:
                lines.append("    " + Path(f).read_text(encoding="utf-8", errors="replace")[:3000].replace("\n", "\n    "))
            except Exception:
                pass
    return ("\n".join(lines) or "(바뀐 파일 없음)")[:limit]


class CloudRun:
    """한 번의 온라인 요청 (회의 또는 단독)."""

    def __init__(self, h, d, target):
        self.h, self.d, self.target = h, d, target
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.events = []
        self.n = 0
        self.answered = False      # 사용자에게 최종 답을 냈는가
        self.why = {}              # AI별 실패 이유
        self.team_members = None
        self.gemini_api_helper = False
        self.partial = []          # 지금까지 나온 AI 결과 (인터넷이 끊기면 로컬이 이어받을 때 넘김)

    def emit(self, obj):
        with self.lock:
            if self.stop.is_set():
                return
            try:
                self.h.emit(obj)
            except (BrokenPipeError, ConnectionResetError):
                self.stop.set()
                [e.set() for e in self.events]

    def card(self, who, role):
        with self.lock:
            self.n += 1
            cid = f"ag{self.n}"
        self.emit({"tool_start": {"id": cid, "name": "agent", "args": {"who": cloud.NAMES[who], "role": role}}})
        return cid

    def agent(self, who, role, prompt, edit=False, stream=False, timeout=300, images=None, stop=None):
        """카드 하나를 띄우고 AI를 실행. stream=True면 답변을 본문으로 흘려보낸다."""
        cid = self.card(who, role)
        t0 = time.time()
        streamed = []
        stop = stop or threading.Event()
        self.events.append(stop)
        if self.stop.is_set() or getattr(self, "offline", False):
            stop.set()

        def on(kind, data):
            if kind == "step":
                self.emit({"agent_step": {"id": cid, "text": data}})
            elif kind == "text" and stream:
                streamed.append(data)
                self.emit({"message": {"role": "assistant", "content": data}})
        try:
            exam = bool((cloud.OV.get() or {}).get("coding_exam"))
            api_role = role in ("의견", "자료 조사", "설계")
            if who == "gemini" and exam and gemini_api_only():
                out, model = neo_gemini_helper.answer(prompt, stop, timeout)
                on("step", f"Gemini API · {model}")
            elif who == "gemini" and self.gemini_api_helper and api_role:
                # The API teammate gets the selected request and no files, shell, or local connectors.
                out, model = neo_gemini_helper.answer(
                    f"NEO Nexus 팀원 역할: {role}. 로컬 파일과 검색 도구는 사용할 수 없어요. "
                    f"확인할 수 없는 사실은 명시해 주세요. 사용자 요청:\n{self.team_request}", stop, timeout,
                )
                on("step", f"Gemini API · {model}")
            else:
                out = cloud.run_agent(who, prompt, self.work, edit=edit, images=images, on_event=on,
                                      timeout=timeout, stop=stop, _retry=not exam)
            ok = True
        except Exception as e:
            out, ok = f"[오류] {e}", False
            self.why[who] = cloud.classify_failure(who, str(e))
        if stop.is_set() and getattr(self, "offline", False):
            out, ok = "[오류] 인터넷이 끊겨 중단했습니다", False
        elif stop.is_set() and not self.stop.is_set():
            out, ok = "[오류] 다른 AI들보다 많이 늦어 이번 회의에서는 제외했습니다", False
        if stream and ok and "".join(streamed).strip() != out.strip():
            self.emit({"replace": out})       # 중간 독백(도구 사용 전 문장)을 빼고 최종 답만 남긴다
        self.emit({"tool_end": {"id": cid, "name": "agent", "output": out, "secs": round(time.time() - t0), "files": []}})
        if ok:
            self.partial.append((cloud.NAMES[who], role, out))
            if stream:
                self.answered = True
        return out, ok

    def fallback(self, prefer, role, make_prompt, **kw):  # noqa
        """prefer 순서로 시도하고, 막히면(한도·로그인·시간 초과·빈 응답) 다음 AI로 넘긴다. (who, out, ok)"""
        excl = set(kw.pop("exclude", []) or [])
        av = cloud.available()
        sub = lead_cfg().get("sub")
        if sub in providers.AI and sub not in prefer:
            prefer = prefer + [sub]          # 메인이 막히면 백업 AI가 먼저 이어받는다
        order = [w for w in prefer + [x for x in providers.ORDER if x not in prefer]
                 if av.get(w) and w not in excl and (self.team_members is None or w in self.team_members)
                 and (w != "gemini" or not self.gemini_api_helper or w == sub)]
        for i, who in enumerate(order):
            if self.stop.is_set() or getattr(self, "offline", False):
                break
            out, ok = self.agent(who, role, make_prompt(who), **kw)
            if ok and refused(out) and role in ("답변", "실행") and settings_flag("flag_switch"):
                nxt = next((w for w in order[i + 1:] if not cloud.cooling(w)), None)
                if nxt and settings_flag("flag_noask"):
                    self.emit({"badge": f"{cloud.NAMES[who]}가 이 요청을 거절해서 {cloud.NAMES[nxt]}로 바꿔 이어서 합니다"})
                    if kw.get("stream"):
                        self.emit({"replace": ""})
                    continue
                if nxt:
                    self.emit({"switch_offer": {"from": who, "to": nxt, "name": cloud.NAMES[nxt]}})
            if ok:
                return who, out, True
            nxt = next((cloud.NAMES[w] for w in order[i + 1:] if not cloud.cooling(w)), "로컬 AI")
            if not getattr(self, "offline", False):
                self.emit({"badge": f"{cloud.NAMES[who]}가 {self.why.get(who, '응답 실패')}로 막혀 {nxt}로 이어서 합니다"})
        return None, "", False

    def verify(self, ctx, text, writer, answer, checkers):
        """다른 AI들이 답의 사실 주장을 교차 검증하고, 문제가 있으면 쓴 AI가 고쳐 답을 바꾼다."""
        checkers = [w for w in checkers if w != writer and not (w == "gemini" and self.gemini_api_helper)][:3]
        lim = DEPTHS[getattr(self, "depth", "thorough")]["fact"]
        if eco_on() or lim == 1:
            checkers = pick_helpers(checkers, "check", 1)
        if not checkers or not worth_checking(answer) or self.stop.is_set():
            return answer
        # 끝의 '> 회의 메모'·'> 합의' 줄은 회의 과정 설명이라 사실 검증 대상이 아니다 (불필요한 '수정 필요'→다시 쓰기를 막아 빨라진다)
        lines = answer.rstrip().split("\n")
        tail = []
        while lines and re.match(r"^\s*>\s*(회의 메모|합의)\s*[:：]", lines[-1] or "") or (lines and not lines[-1].strip() and tail):
            tail.insert(0, lines.pop())
        full, answer = answer, "\n".join(lines).rstrip()
        tail_txt = ("\n\n" + "\n".join(t for t in tail if t.strip())) if tail else ""
        self.emit({"badge": "사실 검증 중 · " + ", ".join(cloud.NAMES[w] for w in checkers) + "가 할루시네이션을 확인합니다"})
        res = self.parallel([((w, "사실 검증", FACTCHECK_PROMPT.format(ctx=ctx, name=cloud.NAMES[w], lead=cloud.NAMES[writer],
                                                                    text=text, answer=answer[:9000])), {"timeout": 240})
                             for w in checkers], grace=60, min_jobs=2)
        done = [(w, r[0]) for w, r in zip(checkers, res) if r[1]]
        issues = [(w, o) for w, o in done if not o.lstrip("`* ").upper().startswith("OK")]
        if not done:
            return full
        if not issues:
            self.emit({"badge": "사실 검증 통과 · " + ", ".join(cloud.NAMES[w] for w, _ in done) + " 확인"})
            return full
        if self.stop.is_set():
            return full
        checks = "\n\n".join(f"[{cloud.NAMES[w]}]\n{o}" for w, o in issues)
        _, fixed, ok = self.fallback([writer], "검증 반영", lambda w: CORRECT_PROMPT.format(ctx=ctx, name=cloud.NAMES[w], text=text,
                                                                                         answer=answer[:9000], checks=checks[:9000]), timeout=400)
        if ok and fixed.strip():
            fixed = re.sub(r"(\n\s*>\s*(회의 메모|합의)\s*[:：][^\n]*)+\s*$", "", fixed.rstrip()) + tail_txt
            self.emit({"replace": fixed})
            self.emit({"badge": "사실 검증 반영 완료"})
            return fixed
        return full

    def parallel(self, jobs, grace=None, min_jobs=3, adaptive=False):
        """여러 AI를 동시에 실행. grace 초가 주어지면, 하나만 남았을 때 그만큼만 더 기다리고 넘어간다."""
        res = [(f"[오류] 시간 안에 답하지 못해 제외했습니다", False)] * len(jobs)
        done = threading.Semaphore(0)
        stops = [threading.Event() for _ in jobs]

        def go(i, args):
            try:
                res[i] = self.agent(*args[0], stop=stops[i], **args[1])
            finally:
                done.release()
        # 각 AI 스레드에 이 요청의 모델 선택(cloud.OV)을 넘긴다
        ts = [threading.Thread(target=lambda cx, i, j: cx.run(go, i, j), args=(contextvars.copy_context(), i, j), daemon=True)
              for i, j in enumerate(jobs)]
        [t.start() for t in ts]
        t0 = time.time()
        for k in range(len(ts)):
            last = grace and len(ts) >= min_jobs and k == len(ts) - 1
            # 마지막 한 AI만 남으면: 지금까지 걸린 시간만큼만 더 기다린다 (최소 15초, 최대 grace).
            # 빠른 질문에서 느린 한 AI 때문에 1분씩 기다리던 것을 줄인다. 나머지 AI들의 답으로 품질은 유지된다.
            wait = (min(grace, max(15, time.time() - t0)) if adaptive else grace) if last else None
            if not done.acquire(timeout=wait):
                [e.set() for e in stops]          # 늦은 AI 중단 → 카드에 '제외' 표시
                done.acquire(timeout=5)
                break
        return list(res)

    def watch_net(self):
        """작업 중 인터넷이 끊기면(두 번 연속 확인) 온라인 AI를 멈춰 로컬이 바로 이어받게 한다."""
        misses = 0
        while not self.finished.is_set():
            self.finished.wait(8)
            if self.finished.is_set():
                return
            misses = 0 if cloud.online(max_age=0) else misses + 1
            if misses >= 3:                       # 약 25초 동안 세 곳 모두 연결 실패일 때만 '끊김'으로 본다
                self.offline = True
                [e.set() for e in self.events]
                return

    def run(self):
        self.finished, self.offline = threading.Event(), False
        threading.Thread(target=self.watch_net, daemon=True).start()
        try:
            self._run()
        finally:
            self.finished.set()

    def _run_exam(self):
        d = self.d
        last = next((m for m in reversed(d.get("messages", [])) if m.get("role") == "user"), {})
        problem = last.get("content")
        if not isinstance(problem, str) or not problem.strip() or len(problem.encode("utf-8")) > 24000 or last.get("images"):
            raise neo_coding_exam.ExamError("시험 문제를 24KiB 이내의 텍스트로 입력해 주세요.")
        language, cases = neo_coding_exam.read_config(d["coding_exam"])
        judge = neo_coding_exam.DockerJudge(
            neo_coding_exam.docker_executable(osutil.which),
            language, cases, self.stop, osutil.no_window,
        )
        self.emit({"badge": "코딩 시험 · 자동 채점 환경 확인"})
        judge.prepare()

        chosen = set(providers.chosen())
        configured = lead_cfg()
        team = d.get("team")
        if not isinstance(team, list):
            team = cloud.settings().get("main_team") or list(chosen)
        selected = {w for w in team if isinstance(w, str) and w in chosen}

        def ready(who):
            if who not in chosen or who not in ("claude", "codex", "gemini") or cloud.cooling(who):
                return False
            if who == "gemini":
                return providers.status(who, quick=True).get("ready") or neo_gemini_helper.configured()
            return providers.status(who, quick=True).get("ready")

        main = None
        preferred = d.get("lead") or configured.get("code") or configured.get("all")
        if isinstance(preferred, str) and preferred != "auto":
            if ready(preferred):
                main = preferred
            else:
                backup = configured.get("sub")
                if isinstance(backup, str) and ready(backup):
                    main = backup
                    self.emit({"badge": f"코딩 시험 · 백업 {cloud.NAMES[main]}로 시작"})
                else:
                    raise neo_coding_exam.ExamError("선택한 메인 AI를 사용할 수 없어요. Nexus에서 연결 상태나 백업 AI를 확인해 주세요.")
        if main is None:
            candidates = [w for w in providers.ORDER if w in selected and ready(w)]
            if not candidates:
                raise neo_coding_exam.ExamError("코딩 시험을 실행할 AI가 없어요. Nexus 팀의 연결 상태를 확인해 주세요.")
            main = pick_lead(candidates, "code")

        def reviewers():
            return pick_helpers([w for w in providers.ORDER if w != main and w in selected and ready(w)], "code", len(selected))

        def ask(who, stage, prompt):
            result, ok = self.agent(who, stage, prompt, timeout=60 if stage == "Eco 검토" else 120)
            return result if ok else ""

        def review_many(people, prompt):
            jobs = [((who, "Full 검토", prompt), {"timeout": 60}) for who in people]
            return [note for note, ok in self.parallel(jobs, grace=20, min_jobs=2) if ok]

        self.emit({"badge": f"코딩 시험 · 메인 {cloud.NAMES[main]}"})
        started = time.monotonic()
        cx = cloud.OV.set(dict(cloud.OV.get() or {}, coding_exam=True, tools={}))
        try:
            with tempfile.TemporaryDirectory(prefix="neo-coding-exam-") as directory:
                self.work = Path(directory)
                result = neo_coding_exam.solve(problem, language, main, reviewers, ask, review_many, judge.check,
                                              lambda msg: self.emit({"badge": f"코딩 시험 · {msg}"}), self.stop)
        finally:
            cloud.OV.reset(cx)

        best = result.best
        text = f"**{'입력한 테스트 통과' if best.check.ok else '입력한 테스트 미통과'}** · {best.check.summary()} · {best.stage} · {time.monotonic() - started:.1f}초"
        if result.notice:
            text += f"\n\n{result.notice}"
        if best.code:
            fence = "`" * (1 + max([2] + [len(s) for s in re.findall(r"`{3,}", best.code)]))
            text += f"\n\n{fence}{language}\n{best.code}\n{fence}"
        self.emit({"message": {"role": "assistant", "content": text}})
        self.answered = True

    def _run_conductor(self, lead, staff, task, ctx, hist, text, imgs, images):
        """지휘자 모드 한 번. 메인 AI 하나만 실행하고, 팀원에게는 메인이 neo_team 도구로 직접 묻는다.
        성공하면 True. 실패하면 False → 호출한 쪽이 같은 요청을 Nexus로 이어서 처리한다."""
        if swap_badge(lead):
            self.emit({"badge": swap_badge(lead)})
        if lead == "codex":
            self.emit({"badge": CODEX_MCP_NOTE})
        self.emit({"badge": f"Nexus 지휘자 · 메인 {cloud.NAMES[lead]}가 필요할 때 " + ", ".join(cloud.NAMES[w] for w in staff) + "에게 물어요"})
        edit = task != "chat"
        if edit:
            guide = GUIDE[task].format(toolkit=TOOLKIT, skill=HOME / ".claude-local/skills/office-files/SKILL.md")
            prompt = EXEC_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[lead], hist=hist, text=text,
                                        imgs=imgs, advice="", guide=guide)
            before = snapshot(self.work)
        else:
            prompt = ASK_PROMPT.format(ctx=ctx, name=cloud.NAMES[lead], others="없음", strength=cloud.STRENGTH[lead],
                                       hist=hist, text=text, imgs=imgs).replace("다른 AI(없음)와 함께 사용자 질문에 대한 짧은 회의에 참여한다. ", "")
        key_file = cloud.gemini_key_file() if "gemini" in staff else None
        cx = cloud.OV.set(dict(cloud.OV.get() or {}, conductor={"staff": list(staff), "key_file": key_file}))
        try:
            out, ok = self.agent(lead, "지휘", prompt, edit=edit, stream=not edit, timeout=1800 if edit else 600, images=images)
        finally:
            cloud.OV.reset(cx)
            if key_file:
                try:
                    os.remove(key_file)
                except OSError:
                    pass
        if not ok:
            if self.stop.is_set() or getattr(self, "offline", False):
                return True
            if not edit:
                self.emit({"replace": ""})
            self.emit({"badge": f"지휘자 모드가 {self.why.get(lead, '응답 실패')}로 멈춰서 Nexus로 이어서 해요"})
            return False
        if edit:
            after = snapshot(self.work)
            changed = [f for f, t in after.items() if before.get(f) != t and not Path(f).name.startswith(".studio_")]
            files = [file_entry(f, self.work) for f in changed[:20]]
            if files:
                self.emit({"tool_start": {"id": "files", "name": "files", "args": {}}})
                self.emit({"tool_end": {"id": "files", "name": "files", "output": f"{len(files)}개 파일", "files": files}})
            self.emit({"message": {"role": "assistant", "content": out}})
        self.answered = True
        return True

    def _run(self):
        d = self.d
        if d.get("coding_exam") is not None:
            try:
                self._run_exam()
            except neo_coding_exam.ExamCancelled:
                return
            except neo_coding_exam.ExamError as error:
                self.emit({"error": str(error)})
            return
        msgs = d.get("messages", [])
        last = next((m for m in reversed(msgs) if m.get("role") == "user"), {})
        text = last.get("content", "")
        kind = "code" if d.get("kind") == "code" else "chat"
        conv_id = safe_id(d.get("conv"))
        folder = os.path.expanduser(d.get("folder") or "")
        if folder and os.path.isdir(folder):
            self.work = Path(folder).resolve()
        else:
            self.work = WORK / conv_id
            self.work.mkdir(parents=True, exist_ok=True)
        images = []
        for i, b64 in enumerate(last.get("images") or []):
            p = self.work / ".studio_inbox" / f"image_{int(time.time())}_{i}.png"
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(base64.b64decode(b64))
            images.append(str(p))
        if d.get("screen"):          # 화면 공유: 보낼 때마다 지금 화면을 찍어 Nexus의 모든 AI에게 같이 보여 준다
            try:
                import neo_computer
                f = self.work / ".neo" / "screens" / f"share-{int(time.time())}.png"
                if neo_computer.capture_to(f, 1600):
                    images.insert(0, str(f))
                    self.emit({"badge": "화면 공유 · 지금 화면을 " + ("세 AI가 함께" if self.target == "meeting" else "같이") + " 보고 있어요"})
                else:
                    self.emit({"badge": "화면을 찍지 못했어요 · 맥은 시스템 설정 → 화면 기록에서 NEO를 허용해 주세요"})
            except Exception:
                pass
        imgs = ("[첨부 이미지 — 파일을 열어 확인한다]\n" + "\n".join(images) + "\n") if images else ""
        hist = _hist(msgs)
        ctx = cloud.realtime_context(True)
        ctx += "\n\n[사용자 프로필·답변 규칙 — 반드시 따른다]\n" + profile_text()
        self.depth = depth_of(self.d)
        dp = DEPTHS[self.depth]
        strict = (fact_check_on() or self.depth == "hard") and dp["fact"] != 0
        if strict:
            ctx += "\n\n" + FACT_RULES
        if cloud.liner_on("claude") or cloud.liner_on("codex"):
            ctx += ("\n\n[라이너] 논문·학술 근거가 필요하면 liner 도구(search_papers·fetch_paper·get_paper_citations)로 실제 논문을 찾아 "
                    "제목·저자·연도·링크를 그대로 인용한다. 찾지 못한 논문은 지어내지 않는다.")
        dbn = appdb.prompt_note(self.work)
        if dbn:
            ctx += "\n\n" + dbn
        if devserver.detect(self.work) or kind == "code":
            ctx += ("\n\n[앱 실행] 개발 서버(npm run dev·flask run·streamlit 등)를 직접 켜 두지 않는다 — 끝나지 않아 작업이 멈춘다. "
                    "확인은 빌드(npm run build)·테스트·짧게 실행하고 끄는 명령으로 한다. 사용자는 NEO 의 '▶ 앱 실행' 버튼으로 앱을 띄워 본다. "
                    "웹앱을 새로 만들면 package.json 에 dev 스크립트(Vite 권장)를, 파이썬 앱이면 requirements.txt 와 app.py 를 둔다.")
        if cloud.browser_on():
            ctx += ("\n\n[브라우저] Claude·GPT는 NEO 브라우저 도구(browser_open·browser_click·browser_type·browser_screenshot 등)로 "
                    "실제 웹 페이지를 열어 조작하고 확인할 수 있다. 로그인이 필요하거나 화면을 직접 봐야 하는 일, 만든 웹페이지 검사에 쓴다. "
                    "결제·구매·메시지 전송·게시·계정 설정 변경·비밀번호 입력은 하지 않는다.")
        px = project_extras(self.work, text)
        if px:
            ctx += "\n\n" + px
        try:
            nx = cloud.naver_context(text, cloud.location())
        except Exception:
            nx = ""
        if nx:
            ctx += "\n\n" + nx
        skill = d.get("skill") or route_skill(text, bool(images))
        sk = SKILLS / (skill or "_") / "SKILL.md"
        if skill and sk.exists():
            body = re.sub(r"^---.*?---\s*", "", sk.read_text(encoding="utf-8"), flags=re.S)
            ctx += f"\n\n[이 요청에 적용할 작업 지침 — 스킬 '{skill}' (파일: {sk})]\n" + body[:7000]
            self.emit({"route": {"skill": skill, "tools": True}})
        exam = skill == "smart-mobility-exam"
        av = cloud.available()
        if IMG_WORDS.search(text) and not images:
            task = "image"
        elif kind == "code" or CODE_HINT.search(text) and folder:
            task = "code"
        elif PAPER_WORDS.search(text) and MAKE_WORDS.search(text):
            task = "paper"
        elif FILE_WORDS.search(text) and MAKE_WORDS.search(text):
            task = "doc"
        elif folder and (MAKE_WORDS.search(text) or re.search(r"고쳐|수정|정리해|분석", text)):
            task = "task"
        else:
            task = "chat"

        members = [self.target]
        if self.target == "meeting":
            team = self.d.get("team")
            if not isinstance(team, list):
                team = cloud.settings().get("main_team") or None
            active = main_state()["active"]
            override = d.get("lead") if isinstance(d.get("lead"), str) else None
            members = neo_gemini_helper.meeting_members(providers.ORDER, av, team, active, override)
            if not members:
                return  # 선택한 AI가 모두 쉬는 중이면 로컬이 이어받는다.
            self.team_members = set(members)
        requested = d.get("lead")
        lead = requested if requested in members and (task == "chat" or cloud.can_edit(requested)) else pick_lead(members, task)
        if self.target == "meeting" and lead != "gemini":
            chosen_team = set(w for w in team if isinstance(w, str)) if isinstance(team, list) else set(providers.chosen())
            # Gemini 팀원은 Antigravity(agy) 계정 로그인이 기본. API 키는 agy 를 못 쓸 때만 대신 쓴다.
            if ("gemini" in chosen_team and "gemini" in providers.chosen() and not av.get("gemini")
                    and neo_gemini_helper.configured()):
                self.gemini_api_helper = True
                self.team_request = text
                members = [w for w in members if w != "gemini"] + ["gemini"]
        label = "Nexus 회의" if len(members) > 1 else cloud.NAMES[members[0]]
        self.emit({"badge": f"온라인 · {label}" + ("" if task == "chat" else " · " + {"code": "코드 작업", "doc": "문서 파일", "paper": "논문·보고서", "image": "이미지 생성", "task": "파일 작업"}[task])})

        if self.target == "meeting" and conductor_on() and not exam:
            main_setting = requested if isinstance(requested, str) else (lead_cfg().get(task) or lead_cfg().get("all") or "auto")
            staff = [w for w in members if w in ("claude", "codex") and w != lead] + (["gemini"] if self.gemini_api_helper else [])
            go, why = conductor_plan(main_setting, lead, staff)
            if not go:
                self.emit({"badge": why})
            elif self._run_conductor(lead, staff, task, ctx, hist, text, imgs, images):
                return

        if task == "chat":
            if len(members) == 1:
                one = lambda w: ASK_PROMPT.format(ctx=ctx, name=cloud.NAMES[w], others="없음", strength=cloud.STRENGTH[w],
                                                  hist=hist, text=text, imgs=imgs).replace("다른 AI(없음)와 함께 사용자 질문에 대한 짧은 회의에 참여한다. ", "")
                # 단독 탭(Claude·GPT·Gemini 하나만)은 원래 쓰던 것처럼 빠르게: 교차 검증은 Nexus에서만 한다
                self.fallback([members[0]], "답변", one, stream=True, timeout=600, images=images)
                return
            if eco_on():
                # Eco: 조사 1명 → 메인이 답 → 검증 1명 (모두가 같은 답을 따로 쓰지 않는다)
                lead_c = lead
                if swap_badge(lead_c):
                    self.emit({"badge": swap_badge(lead_c)})
                rest = [m for m in members if m != lead_c]
                self.emit({"badge": f"Nexus Eco · 역할 분담 — 답변 {cloud.NAMES[lead_c]}" + (" · 조사·검증 " + ", ".join(cloud.NAMES[m] for m in rest) if rest else "")})
                notes = ""
                if len(rest) >= 2:
                    rw = pick_helpers(rest, "chat", 1)[0]
                    rout, rok = self.agent(rw, "자료 조사", RESEARCH_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[rw], lead=cloud.NAMES[lead_c],
                                                                               hist=hist, text=text, imgs=imgs, focus="이 질문에 답하는 데 필요한 사실·숫자·최신 정보 (15줄 이내)"),
                                           timeout=240, images=images)
                    if rok:
                        notes = f"\n[동료 {cloud.NAMES[rw]}가 조사한 자료 — 사실·숫자는 이것을 우선 쓰고 출처를 유지한다]\n{rout[:6000]}\n"
                        rest = [m for m in rest if m != rw] + [rw]
                one = lambda w: ASK_PROMPT.format(ctx=ctx, name=cloud.NAMES[w], others="없음", strength=cloud.STRENGTH[w],
                                                  hist=hist, text=text + notes, imgs=imgs).replace("다른 AI(없음)와 함께 사용자 질문에 대한 짧은 회의에 참여한다. ", "")
                w1, out1, ok1 = self.fallback([lead_c], "답변", one, stream=True, timeout=600, images=images)
                if ok1 and strict:
                    self.verify(ctx, text, w1, out1, rest)
                return
            helpers = neo_gemini_helper.assistants(members, lead)
            names = lambda w: ", ".join(cloud.NAMES[m] for m in members if m != w)
            jobs = [((w, "의견", ASK_PROMPT.format(ctx=ctx, name=cloud.NAMES[w], others=names(w), strength=cloud.STRENGTH[w],
                                                  hist=hist, text=text, imgs=imgs)), {"timeout": 300, "images": images})
                    for w in helpers]
            res = self.parallel(jobs, grace=60, adaptive=not dp["patient"])
            good = [(w, r[0]) for w, r in zip(helpers, res) if r[1]]
            answers = "\n\n".join(f"[{cloud.NAMES[w]}의 답변]\n{a}" for w, a in good) or "팀원 답변 없음. 직접 답한다."
            wl, final, ok = self.fallback([lead], "최종 정리", lambda w: SYNTH_PROMPT.format(ctx=ctx, hist=hist, text=text, answers=answers),
                                          stream=True, timeout=400)
            if ok and strict:
                self.verify(ctx, text, wl, final, [m for m in members if m != wl])
            if not ok and good and not getattr(self, "offline", False):
                self.emit({"message": {"role": "assistant", "content": max(good, key=lambda x: len(x[1]))[1]}})
                self.answered = True
            return

        # ---- 파일·코드·문서·이미지 작업 (Nexus 협업)
        #  코드:   설계 회의(전원 병렬) → 합의된 완료 조건 → 실행 담당 구현·테스트 → 전원 diff 교차 검토 → 수정 (최대 2회 반복)
        #  문서·논문: 분담 자료 조사(전원 병렬, 출처 포함) → 실행 담당 제작 → 전원 검토(파일·슬라이드 확인) → 수정 (최대 2회)
        if not self.d.get("lead") and swap_badge(lead):
            self.emit({"badge": swap_badge(lead)})
        others = neo_gemini_helper.assistants(members, lead)
        if exam and task in ("code", "task"):
            others = []          # 시험 중 코드 단계는 속도 우선: 한 AI가 바로 실행
        self.emit({"badge": f"Nexus · 실행 담당 {cloud.NAMES[lead]}" + (" · 함께: " + ", ".join(cloud.NAMES[m] for m in others) if others else "")})
        before = snapshot(self.work)
        cp0 = checkpoints.create(self.work, "Nexus 작업 전")
        plan = ""
        eco = eco_on() and len(others) > 1
        if eco:
            self.emit({"badge": f"Nexus Eco · 역할 분담 — 실행 {cloud.NAMES[lead]} · " + ("설계" if task in ("code", "task") else "자료 조사") + "·검토를 나눠 맡아요"})
        if self.depth != "thorough":
            self.emit({"badge": f"답변 깊이 · {self.depth.title()} — " + {"fast": "설계·검토를 건너뛰고 바로 실행", "balanced": "검토·수정 1번",
                                                                       "hard": "검토·수정 최대 3번, 느린 AI도 끝까지 기다림"}[self.depth]})
        if others and task in ("code", "task") and dp["design"]:
            designers = pick_helpers(others, task, 1) if eco else others
            res = self.parallel([((w, "설계", PLAN_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[w], lead=cloud.NAMES[lead],
                                                               hist=hist, text=text, imgs=imgs)), {"timeout": 300, "images": images})
                                 for w in designers], grace=90)
            tips = [f"[{cloud.NAMES[w]} 설계안]\n{r[0]}" for w, r in zip(designers, res) if r[1]]
            plan = "\n\n".join(tips)
        elif others and task in ("doc", "paper") and dp["design"]:
            focus = research_focus(others, task)
            res = self.parallel([((w, "자료 조사", RESEARCH_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[w], lead=cloud.NAMES[lead],
                                                                       hist=hist, text=text, imgs=imgs, focus=focus[w])), {"timeout": 360, "images": images})
                                 for w in others], grace=120)
            tips = [f"[{cloud.NAMES[w]} 조사 — {focus[w]}]\n{r[0]}" for w, r in zip(others, res) if r[1]]
            plan = "\n\n".join(tips)
        advice = ""
        if plan:
            label = "동료 AI 설계안 — 공통된 완료 조건은 모두 지키고, 서로 다르면 더 나은 쪽을 골라 이유를 보고에 적는다" if task in ("code", "task") \
                else "팀이 조사한 자료 — 사실·숫자·인용은 이 자료(출처 포함)를 우선 쓰고, 출처 없는 내용은 만들지 않는다"
            advice = f"\n[{label}]\n{plan[:14000]}\n"
        guide = GUIDE[task].format(toolkit=TOOLKIT, skill=HOME / ".claude-local/skills/office-files/SKILL.md")
        def exec_prompt(w):
            p = EXEC_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[w], hist=hist, text=text,
                                   imgs=imgs, advice=advice, guide=guide)
            if w != lead:        # 앞 AI가 막혀 이어받는 경우: 지금까지 바뀐 파일과 진행 상황을 넘긴다
                now = snapshot(self.work)
                ch = [f for f, t in now.items() if before.get(f) != t and ".studio_" not in f]
                done = "\n".join(f"- {o[:1500]}" for n, r, o in self.partial if r == "실행")
                p += ("\n\n[이어받기] 앞의 실행 담당이 중간에 막혔다. 작업 폴더의 현재 상태에서 이어서 끝낸다.\n"
                      "지금까지 바뀐 파일: " + (", ".join(Path(f).name for f in ch) or "없음") + ("\n진행 기록:\n" + done if done else ""))
            return p
        editors = [w for w in others if cloud.can_edit(w) and not (w == "gemini" and self.gemini_api_helper)]
        if editors and dyn_on() and self.depth != "fast" and task in ("code", "task", "doc", "paper") and not exam and not self.stop.is_set():
            # 메인이 분담을 정하고, 팀원의 작업을 검토·통합한다.
            sp, sok = self.agent(lead, "작업 나누기", SPLIT_PROMPT.format(ctx=ctx[:6000], work=self.work, n=4, hist=hist[-6000:], text=text), timeout=150)
            parts = []
            if sok:
                try:
                    parts = [x for x in json.loads(re.search(r"\{.*\}", sp, re.S).group(0)).get("parts", []) if isinstance(x, dict) and x.get("goal")][:4]
                except Exception:
                    parts = []
            if len(parts) >= 2 and not self.stop.is_set():
                self.emit({"badge": f"동적 워크플로우 · 에이전트 {len(parts)}개가 동시에 작업해요"})
                order = editors
                allp = "\n".join(f"{i+1}. {x.get('title','')}: {', '.join(x.get('files') or [])}" for i, x in enumerate(parts))
                jobs = []
                for i, x in enumerate(parts):
                    w = order[i % len(order)]
                    pr = EXEC_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[w], hist=hist, text=text, imgs=imgs, advice=advice, guide=guide) + (
                        f"\n\n[동적 워크플로우 — 분담 {i+1}/{len(parts)}] 여러 에이전트가 같은 폴더에서 동시에 일한다. 너는 이 부분만 맡는다:\n"
                        f"- {x.get('title','')}: {x.get('goal','')}\n- 맡은 파일: {', '.join(x.get('files') or []) or '알아서 정하되 다른 분담과 겹치지 않게'}\n"
                        f"[전체 분담]\n{allp}\n다른 분담의 파일은 만들거나 고치지 않는다. 끝나면 한 일·만든 파일·남은 연결 지점을 짧게 보고한다.")
                    jobs.append(((w, f"분담 {i+1} · {x.get('title','')[:20]}", pr), {"edit": True, "timeout": 1500, "images": images}))
                res = self.parallel(jobs, grace=600, min_jobs=99)
                done = "\n\n".join(f"[분담 {i+1} · {x.get('title','')} — {'완료' if r[1] else '실패'}]\n{(r[0] or '')[:3000]}" for i, (x, r) in enumerate(zip(parts, res)))
                advice += ("\n[동적 워크플로우 — 여러 에이전트가 나눠서 이미 작업했다. 너는 통합 담당이다: 결과를 합쳐 서로 맞물리게 고치고, "
                           "실패했거나 빠진 부분은 직접 채우고, 실행·테스트로 전체가 동작하는지 확인한 뒤 최종 보고한다]\n" + done[:14000] + "\n")
        lead_used, report, ok = self.fallback([lead], "실행", exec_prompt, edit=True, timeout=1800, images=images,
                                              exclude=[w for w in providers.ORDER if not cloud.can_edit(w)])
        if ok and lead_used != lead:
            lead = lead_used
            others = [m for m in members if m != lead]
            if lead == "gemini":
                self.gemini_api_helper = False
        rounds = dp["rounds"] if task in ("code", "doc", "paper", "task") else min(1, dp["rounds"])
        for rnd in range(1, rounds + 1):
            review_team = [w for w in others if not (w == "gemini" and self.gemini_api_helper)]
            if not (ok and review_team) or self.stop.is_set():
                break
            self.emit({"review": True})
            diff = change_summary(self.work, cp0, before, task)
            tmpl = CODE_REVIEW_PROMPT if task in ("code", "task") else DOC_REVIEW_PROMPT if task in ("doc", "paper") else None
            if tmpl:
                mk = lambda w: tmpl.format(ctx=ctx, work=self.work, name=cloud.NAMES[w], lead=cloud.NAMES[lead], text=text, round=rnd,
                                           plan=(plan or "(없음)")[:8000], report=report[:4000], diff=diff)
            else:
                mk = lambda w: REVIEW_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[w], lead=cloud.NAMES[lead],
                                                    text=text, report=report[:4000])
            if eco:                # 차수마다 다른 AI 한 명이 검토 (설계한 AI와 겹치지 않게 먼저)
                order = pick_helpers(review_team, "check", len(review_team))
                reviewers = [order[(rnd - 1) % len(order)]]
            else:
                reviewers = review_team
            res = self.parallel([((w, f"검토 {rnd}차", mk(w)), {"timeout": 420}) for w in reviewers], grace=120)
            if not any(r[1] for r in res):
                self.emit({"badge": "Nexus · 검토 응답을 확인하지 못했어요"})
                break
            issues = [f"[{cloud.NAMES[w]}]\n{r[0]}" for w, r in zip(reviewers, res) if r[1] and not r[0].lstrip("`* ").upper().startswith("OK")]
            if not issues:
                self.emit({"badge": f"Nexus · {rnd}차 검토 통과 — " + ("검토 AI가 OK" if eco else "모든 AI가 OK")})
                break
            if self.stop.is_set():
                break
            fix, ok2 = self.agent(lead, f"검토 반영 {rnd}차", FIX_PROMPT.format(ctx=ctx, work=self.work, name=cloud.NAMES[lead], text=text,
                                                                              reviews="\n\n".join(issues)), edit=True, timeout=1500)
            if not ok2:
                break
            report = report + f"\n\n**{rnd}차 검토 반영:** " + fix
        after = snapshot(self.work)
        changed = [f for f, t in after.items() if before.get(f) != t and "/.studio_" not in f and not Path(f).name.startswith(".studio_")]
        files = []
        for f in changed[:20]:
            fe = file_entry(f, self.work)
            if f.endswith(".pptx"):
                fe["previews"] = pptx_previews(f)
            files.append(fe)
        if files:
            self.emit({"tool_start": {"id": "files", "name": "files", "args": {}}})
            self.emit({"tool_end": {"id": "files", "name": "files", "output": f"{len(files)}개 파일", "files": files}})
        if ok:
            self.emit({"message": {"role": "assistant", "content": report}})
            self.answered = True


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def polish_all(self, paths, model, work, polished):
        """PPT 제목 다듬기 — 파일이 마지막으로 다듬은 뒤 바뀌었을 때만 한다."""
        for f in [x for x in paths if x.endswith(".pptx") and os.path.exists(x)]:
            mt = os.path.getmtime(f)
            if polished.get(f) == mt:
                continue
            self.emit({"tool_start": {"name": "polish_titles", "args": {"path": f}}})
            try:
                n, changed = polish_titles(f, model)
            except Exception as e:
                n, changed = 0, [f"(건너뜀: {e})"]
            fe = file_entry(f, work)
            fe["previews"] = pptx_previews(f)
            self.emit({"tool_end": {"name": "polish_titles",
                                    "output": (f"[성공] 제목 {n}개를 결론 문장으로 바꿈\n" + "\n".join(changed)) if n else "[성공] 바꿀 제목 없음",
                                    "files": [fe]}})
            polished[f] = os.path.getmtime(f)

    def emit(self, obj):
        self._streamed = True
        self.wfile.write(json.dumps(obj, ensure_ascii=False).encode() + b"\n")
        self.wfile.flush()

    def do_GET(self):
        p = urllib.parse.unquote(self.path.split("?")[0])
        if p in ("/onboard.js", "/workspace.js", "/prefs.js"):
            b = (APP / p[1:]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return self.wfile.write(b)
        if p in ("/", "/index.html"):
            b = (APP / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if p == "/api/coding-exam/docker":
            support = neo_coding_exam.docker_status(neo_coding_exam.docker_executable(osutil.which), osutil.no_window)
            support["platform"] = "windows" if osutil.WIN else "mac" if osutil.MAC else "linux"
            return self.send_json(support)
        if p == "/api/ai/status":
            st = cloud.settings()
            stats = providers.all_status(fresh="fresh=1" in self.path)
            return self.send_json({
                "ais": providers.chosen(), "configured": isinstance(st.get("ais"), list),
                "catalog": [dict(id=w, **providers.AI[w]) for w in providers.ORDER],
                "status": stats, "setup": providers.AI_SETUP.states(),
                "gemini_team_key": neo_gemini_helper.configured(),
                "models": {w: [{"id": m, "name": n, "levels": lv} for m, n, lv in providers.models_for(w)] for w in providers.ORDER},
                "current": {w: {"model": cloud.model_of(w), "effort": (st.get("effort") or {}).get(w, "auto")} for w in providers.ORDER},
                "lead": st.get("lead") or {}, "main_state": main_state(), "lead_auto": {t: pick_lead([w for w in providers.ORDER if cloud.available().get(w)] or ["claude"], t)
                                                           for t in ("code", "doc", "paper", "chat")},
                "assistant_name": st.get("assistant_name") or "Neo", "agent_browser": bool(st.get("agent_browser")), "fact_check": st.get("fact_check", True) is not False, "eco": bool(st.get("eco")), "conductor": bool(st.get("conductor")),
                "os": "windows" if osutil.WIN else "mac" if osutil.MAC else "linux"})
        if p == "/api/local/catalog":
            hw = providers.hardware()
            try:
                have = [m["name"] for m in json.load(ollama("/api/tags")).get("models", [])]
                running = True
            except Exception:
                have, running = [], False
            lm = cloud.settings().get("local_models") or {}
            return self.send_json({"hardware": hw, "models": providers.local_recommend(hw), "installed": have,
                                   "ollama": running, "ollama_installed": bool(osutil.which("ollama", "/Applications/Ollama.app/Contents/Resources/ollama")),
                                   "local_models": lm, "pulls": PULLS})
        if p in ("/api/app/status", "/api/db/status"):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            w = work_from(q)
            if not w:
                return self.send_json({"state": "idle", "runnable": False, "db": None, "folder": False})
            return self.send_json({**devserver.status(w), "db": appdb.conf(w), "folder": True,
                                   "supabase_set": bool(appdb.token())})
        if p == "/api/weather":
            w = cloud.weather_card()
            if w is None and "wxc" not in cloud._cache:
                for _ in range(16):          # 처음 한 번은 최대 4초 기다린다
                    time.sleep(0.25)
                    w = cloud.weather_card()
                    if w is not None:
                        break
            return self.send_json({"ok": bool(w), "wx": w})
        if p == "/api/ai/news":
            try:
                news = providers.check_new_models()
            except Exception:
                news = []
            for n in news:
                n["ai"] = cloud.NAMES.get(n["who"], n["who"])
            return self.send_json({"news": news})
        if p == "/api/feedback":
            try:
                a = admin_info()
                return self.send_json({"admin": a["db_admin"], "dev": dev_copy(), "items": account.feedback_list()})
            except Exception as e:
                return self.send_json({"admin": False, "items": [], "error": str(e)})
        if p == "/api/update/state":
            return self.send_json({"version": updater.version(), "state": updater.STATE, "auto": updater.enabled()})
        if p == "/api/ai/diag":
            return self.send_json(providers.diag())
        if p == "/api/version":
            return self.send_json({"version": updater.version(), "pid": os.getpid(), "code": str(APP)})
        if p == "/api/update/info":
            st = cloud.settings()
            ver = updater.version()
            seen = st.get("seen_version")
            wn = None
            if seen != ver:
                if seen:                      # 처음 설치가 아니라 업데이트된 경우만 보여 준다
                    wn = updater.whats_new_local() or {"version": ver, "notes": account.release_notes(ver) or []}
                st["seen_version"] = ver
                cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            return self.send_json({"version": ver, "auto": updater.enabled(), "state": updater.STATE, "whatsnew": wn})
        if p == "/api/auth/me":
            try:
                u = account.me()
            except Exception:
                u = None
            if u and u.get("name"):
                st = cloud.settings()
                if st.get("user_name") != u["name"]:
                    st["user_name"] = u["name"]
                    cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            a = admin_info(fresh=True)
            return self.send_json({"user": u, "configured": bool(account.conf()[0]), "device": account.device_id()[:8],
                                   "admin": a["admin"], "db_admin": a["db_admin"], "dev": dev_copy()})
        if p in ("/auth/callback", "/auth/naver"):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            try:
                if q.get("error") or q.get("error_description"):
                    raise account.AuthError(q.get("error_description") or q.get("error"))
                if p == "/auth/callback" and not q.get("code"):
                    raise StopIteration
                if p == "/auth/naver":
                    account.naver_finish(q.get("code", ""), q.get("state", ""), f"http://localhost:{PORT}/auth/naver")
                else:
                    account.oauth_finish(q.get("code", ""), q.get("state", ""))
                msg, ok = "로그인했어요. 이 창을 닫고 NEO로 돌아가세요.", True
            except StopIteration:
                msg, ok = "이메일 인증이 끝났어요. NEO로 돌아가 로그인해 주세요.", True
            except Exception as e:
                msg, ok = f"로그인하지 못했어요: {e}", False
            b = (f"<!doctype html><meta charset=utf-8><title>NEO</title><body style='font-family:-apple-system,sans-serif;display:grid;place-items:center;height:90vh;background:#0b0b12;color:#fff'>"
                 f"<div style='text-align:center'><div style='font-size:42px'>{'✓' if ok else '!'}</div><p>{msg}</p></div>"
                 "<script>setTimeout(()=>window.close(),1500)</script>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        m = re.match(r"^/files/([\w-]+)/(.+)$", p)
        r = re.match(r"^/raw/([0-9a-f]{16})(/.*)?$", p)
        if m or r:
            if r:  # 도구가 보여준 파일만 (FILE_REG에 등록된 것)
                if r.group(1) not in FILE_REG:
                    load_registry()
                f = Path(FILE_REG.get(r.group(1), "/nonexistent"))
            else:
                base = (WORK / safe_id(m.group(1))).resolve()
                f = (base / m.group(2)).resolve()
                if not str(f).startswith(str(base)):
                    return self.send_json({"error": "not found"}, 404)
            if not f.is_file():
                return self.send_json({"error": "not found"}, 404)
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Content-Disposition", "inline; filename*=UTF-8''" + urllib.parse.quote(f.name))
            self.end_headers()
            return self.wfile.write(b)
        if p == "/api/files":
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            fo = os.path.expanduser(q.get("folder") or "")
            w = Path(fo).resolve() if fo and os.path.isdir(fo) else WORK / safe_id(q.get("conv"))
            items = []
            if (fo or q.get("conv")) and w.is_dir() and w != HOME and w != WORK:
                for f in walk(w, limit=1500):
                    try:
                        items.append(str(f.relative_to(w)))
                    except ValueError:
                        pass
            return self.send_json({"files": sorted(items)[:1500]})
        if p == "/api/publish/status":
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            w = checkpoints.work_of(q.get("wid", ""))
            return self.send_json({**publish.status(), "record": publish.record(w) if w else {}})
        if p == "/api/checkpoint/diff":
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            w = checkpoints.work_of(q.get("wid", ""))
            if not w:
                return self.send_json({"diff": ""}, 404)
            return self.send_json({"diff": checkpoints.diff(w, q.get("a", ""), q.get("b", ""), q.get("path") or None)})
        if p.startswith("/preview/"):
            # 만든 웹페이지 라이브 미리보기 (그 작업 폴더 안의 파일만)
            parts = p.split("/", 3)
            w = checkpoints.work_of(parts[2] if len(parts) > 2 else "")
            rel = parts[3] if len(parts) > 3 else "index.html"
            f = (w / rel).resolve() if w else None
            if not f or not str(f).startswith(str(w)) or not f.exists():
                self.send_response(404); self.end_headers(); return
            if f.is_dir():
                f = f / "index.html"
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(f.name)[0] or "application/octet-stream") + ("; charset=utf-8" if f.suffix in (".html", ".htm", ".css", ".js", ".txt", ".json", ".svg") else ""))
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(b)
        if p == "/api/settings":
            st = cloud.settings()
            loc = cloud.location() if cloud.online() else cloud.device_location()
            st["detected"] = (loc or {}).get("city", "")
            st["detected_src"] = (loc or {}).get("src", "")
            st["vercel_set"] = bool((st.pop("vercel", None) or {}).get("token"))
            st["supabase_set"] = bool((st.pop("supabase", None) or {}).get("token"))
            tm = st.pop("tmap", None) or {}
            st["tmap_set"] = bool(tm.get("key"))
            st["tmap_daily"] = cloud.tmap_conf()[1]
            st["tmap_used"] = cloud.tmap_used()
            nsr = st.pop("naver_search", None) or {}
            st["naver_search_id"] = nsr.get("id", "")
            st["naver_search_secret_set"] = bool(nsr.get("secret"))
            nm = st.pop("naver_map", None) or {}
            st["naver_id"] = nm.get("id", "")
            st["naver_secret_set"] = bool(nm.get("secret"))
            sh = cloud.shared_status() if cloud.online() else {}
            if sh.get("admin"):
                threading.Thread(target=cloud.shared_autopush, daemon=True).start()
            st["shared"] = {k: bool(sh.get(k)) for k in ("naver_map", "naver_search", "tmap")}
            st["is_admin"] = bool(sh.get("admin"))
            if not st["naver_id"] and sh.get("map_id"):       # 지도 화면용 공개 Client ID (관리자 키)
                st["map_id"] = sh["map_id"]
            if not st["tmap_set"] and sh.get("tmap"):
                st["tmap_set"], st["tmap_shared"], st["tmap_daily"] = True, True, sh.get("tmap_daily") or 10
            dl = cloud.device_location(max_age=7 * 24 * 3600)
            st["me"] = {"lat": dl["lat"], "lon": dl["lon"]} if dl else None
            st["choices"] = {k: cloud.MODELS[k] for k in providers.ORDER}
            st["liner_set"] = bool((st.pop("liner", None) or {}).get("key"))
            st["force_offline"] = (UDATA / ".force_offline").exists()
            st["current"] = {k: cloud.model_of(k) for k in cloud.MODELS}
            st["effort_choices"] = cloud.effort_choices()
            st["effort_current"] = {k: (st.get("effort") or {}).get(k) or "auto" for k in cloud.MODELS}
            return self.send_json(st)
        if p == "/api/net":
            return self.send_json({"online": cloud.online(), "agents": cloud.available(), "chosen": providers.chosen(),
                                  "gemini_team_key": neo_gemini_helper.configured(),
                                   "cool": {w: t for w, t in list(cloud.COOL.items()) if t > time.time()}})
        if p == "/api/status":
            try:
                v = json.load(ollama("/api/version"))
                ps = json.load(ollama("/api/ps"))
                return self.send_json({"ok": True, "version": v.get("version"),
                                       "loaded": [m["name"] for m in ps.get("models", [])]})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if p == "/api/models/blocked":
            return self.send_json(providers.blocked_list())
        if p == "/api/models":
            try:
                tags = json.load(ollama("/api/tags"))
                return self.send_json([{"name": m["name"], "size": m.get("size", 0), "caps": capabilities(m["name"])}
                                       for m in tags.get("models", [])])
            except Exception:
                return self.send_json([])
        if p == "/api/schedules":
            return self.send_json({"items": sched_load(), "running": sorted(_SCHED_RUNNING)})
        if p == "/api/limits":
            return self.send_json(limits.all_limits("force=1" in self.path))
        if p == "/api/projects":
            return self.send_json({"projects": meta.projects(), "sections": meta.sections()})
        if p == "/api/leo":
            f = DATA / "leo.json"
            try:
                lc = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                lc = {"id": "leo", "title": meta.leo()["name"], "kind": "chat", "model": "cloud:meeting", "messages": [], "updated": time.time()}
                f.write_text(json.dumps(lc, ensure_ascii=False), encoding="utf-8")
            if lc.get("title") != meta.leo()["name"]:     # 대화 제목은 LEO 이름을 따라간다
                lc["title"] = meta.leo()["name"]
                f.write_text(json.dumps(lc, ensure_ascii=False), encoding="utf-8")
            unread = bool(lc.get("unread"))
            if unread and "seen=1" in self.path:
                lc["unread"] = False
                f.write_text(json.dumps(lc, ensure_ascii=False), encoding="utf-8")
            return self.send_json(dict(meta.leo(), unread=unread, tasks=[t for t in sched_load() if t.get("leo")]))
        if p == "/api/devices":
            return self.send_json(meta.devices())
        if p == "/api/artifacts":
            return self.send_json(meta.artifacts())
        if p == "/api/device":
            return self.send_json(meta.device())
        if p == "/api/github/repos":
            return self.send_json(meta.github_repos())
        if p == "/api/remote":
            s = meta.rc_state()
            live = meta.RC["code"] if meta.RC["code"] and time.time() < meta.RC["exp"] else None
            return self.send_json({"on": s.get("on", False), "paired": s.get("paired", []), "code": live,
                                   "exp": meta.RC["exp"] if live else 0, "device": meta.device(),
                                   "login": bool(account.me()), "err": meta.RC["err"]})
        if p == "/api/remote/inbox":
            return self.send_json(meta.rc_inbox())
        if p == "/api/usage":
            try:
                u = json.loads((cloud.SETTINGS.parent / "usage.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                u = {}
            cool = {w: int(t - time.time()) for w, t in cloud.COOL.items() if t > time.time()}
            return self.send_json({"days": u, "cool": cool, "today": time.strftime("%Y-%m-%d")})
        if p == "/api/instructions":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            folder = os.path.expanduser((q.get("folder") or [""])[0])
            g = CONFIG / "CLAUDE.md"
            out = {"global": g.read_text(encoding="utf-8") if g.exists() else "", "memory": memory_text(100000),
                   "project": "", "project_file": ""}
            if folder and os.path.isdir(folder):
                f = next((Path(folder) / n for n in RULE_FILES if (Path(folder) / n).is_file()), Path(folder) / "NEO.md")
                out.update(project_file=str(f), project=f.read_text(encoding="utf-8", errors="replace") if f.exists() else "")
            return self.send_json(out)
        if p == "/api/commands":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return self.send_json(custom_commands(os.path.expanduser((q.get("folder") or [""])[0])))
        if p == "/api/isdir":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("p", [""])[0]
            return self.send_json({"ok": bool(q) and os.path.isdir(os.path.expanduser(q))})
        if p == "/api/skills":
            return self.send_json(list_skills())
        if p == "/api/conversations":
            items = []
            for f in DATA.glob("*.json"):
                try:
                    d = json.loads(f.read_text(encoding="utf-8"))
                    ans = next((m.get("content", "") for m in reversed(d.get("messages", []))
                                if m.get("role") == "assistant" and m.get("content")), "")
                    preview = re.sub(r"[#*`>|\-\n]+", " ", ans).strip()[:60]
                    ais = d.get("ais") or sorted({m.get("ai") or m.get("model") for m in d.get("messages", [])
                                                  if m.get("role") == "assistant" and (m.get("ai") or m.get("model"))})[:4]
                    items.append({"id": d["id"], "title": d.get("title", ""), "preview": preview, "kind": d.get("kind", "chat"),
                                  "updated": d.get("updated", f.stat().st_mtime), "pinned": d.get("pinned", 0),
                                  "archived": bool(d.get("archived")), "project": d.get("project", ""), "section": d.get("section", ""),
                                  "device": d.get("device") or {}, "folder": d.get("folder", ""), "model": d.get("model", ""),
                                  "ais": ais, "git": meta.git_info(os.path.expanduser(d.get("folder") or "")) if d.get("folder") else {},
                                  "has_memory": bool(d.get("memory")), "files": (d.get("files") or [])[-3:]})
                except Exception:
                    pass
            return self.send_json(sorted(items, key=lambda x: -float(x["updated"] or 0)))
        m = re.match(r"^/api/conversations/([\w-]+)$", p)
        if m:
            f = DATA / f"{safe_id(m.group(1))}.json"
            return self.send_json(json.loads(f.read_text(encoding="utf-8"))) if f.exists() \
                else self.send_json({"error": "not found"}, 404)
        self.send_json({"error": "not found"}, 404)

    def do_PUT(self):
        if self.foreign():
            return self.send_json({"ok": False, "error": "허용되지 않은 요청"}, 403)
        m = re.match(r"^/api/conversations/([\w-]+)$", self.path)
        if not m:
            return self.send_json({"error": "bad path"}, 400)
        d = self.body()
        d["id"] = safe_id(m.group(1))
        d["updated"] = time.time()
        (DATA / f"{d['id']}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        account.push_async("conversation", d["id"], d, updated=d["updated"])
        self.send_json({"ok": True})

    def do_DELETE(self):
        if self.foreign():
            return self.send_json({"ok": False, "error": "허용되지 않은 요청"}, 403)
        m = re.match(r"^/api/conversations/([\w-]+)$", self.path)
        f = DATA / f"{safe_id(m.group(1))}.json" if m else None
        if f and f.exists():
            f.unlink()
            account.push_async("conversation", f.stem, {}, deleted=True)
        self.send_json({"ok": True})

    def foreign(self):
        """다른 웹사이트가 이 컴퓨터의 NEO(localhost)에 몰래 요청을 보내는 것을 막는다 (터미널·파일 작업 보호)."""
        ok = (f"localhost:{PORT}", f"127.0.0.1:{PORT}", "localhost", "127.0.0.1")
        host = (self.headers.get("Host") or "").lower()
        org = (self.headers.get("Origin") or "").lower()
        if host and host not in ok:
            return True
        return bool(org) and org != "null" and urllib.parse.urlparse(org).netloc not in ok

    def term(self):
        """내장 터미널: 사용자가 직접 입력한 명령을 작업 폴더에서 실행하고 출력을 실시간으로 보낸다.
        윈도우는 PowerShell, 맥은 zsh. 끝나면 현재 폴더를 알려 줘서 cd 가 다음 명령에도 이어진다."""
        b = self.body()
        cmd = (b.get("cmd") or "").strip()
        cwd = os.path.expanduser(b.get("cwd") or "") or str(Path.home())
        if not os.path.isdir(cwd):
            cwd = str(Path.home())
        mark = "__NEO_CWD__"
        if osutil.WIN:
            argv = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8; "
                    + cmd + f"\n; Write-Output \"`n{mark}$((Get-Location).Path)\""]
        else:
            argv = ["/bin/zsh", "-lc", cmd + f'\nprintf "\\n{mark}%s\\n" "$PWD"']
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        env = dict(cloud._env(), PYTHONIOENCODING="utf-8", TERM="dumb", NO_COLOR="1")
        try:
            pr = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", errors="replace", bufsize=1,
                                  **(osutil.no_window() if osutil.WIN else {"start_new_session": True}))
        except OSError as e:
            return self.emit({"out": f"실행하지 못했어요: {e}\n", "code": -1, "cwd": cwd})
        killer = threading.Timer(1800, lambda: pr.kill())
        killer.start()
        new_cwd = cwd
        try:
            held = None          # 폴더 표시 직전에 넣은 빈 줄은 보이지 않게 한 줄 늦게 보낸다
            for line in pr.stdout:
                if mark in line:
                    pre, _, post = line.partition(mark)
                    new_cwd = post.strip() or cwd
                    if pre.strip():
                        self.emit({"out": (held or "") + pre + "\n"})
                    held = None
                    continue
                if held is not None:
                    self.emit({"out": held})
                held = line if line in ("\n", "\r\n") else None
                if held is None:
                    self.emit({"out": line})
            if held:
                self.emit({"out": held})
            pr.wait()
            self.emit({"code": pr.returncode, "cwd": new_cwd})
        except (BrokenPipeError, ConnectionResetError):     # 사용자가 [멈추기] → 하위 프로세스까지 끈다
            try:
                if osutil.WIN:
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pr.pid)], capture_output=True, **osutil.no_window())
                else:
                    os.killpg(pr.pid, 9)
            except OSError:
                pass
        finally:
            killer.cancel()

    def do_POST(self):
        if self.foreign():
            return self.send_json({"ok": False, "error": "허용되지 않은 요청"}, 403)
        if self.path == "/api/chat":
            return self.chat()
        if self.path == "/api/term":
            return self.term()
        if self.path.startswith(("/api/app/", "/api/db/")):
            b = self.body()
            w = work_from(b)
            act = self.path.split("/")[-1]
            try:
                if act == "install-node":
                    cmd = devserver.NODE_INSTALL["win" if osutil.WIN else "mac"]
                    providers.open_terminal(cmd)
                    return self.send_json({"ok": True})
                if self.path == "/api/db/projects":
                    return self.send_json({"ok": True, **appdb.projects()})
                if self.path == "/api/db/create":
                    return self.send_json({"ok": True, **appdb.create_project(b.get("name"), b.get("org"), b.get("region") or "ap-northeast-2")})
                if self.path == "/api/db/project-status":
                    return self.send_json({"ok": True, "status": appdb.project_status(b.get("ref"))})
                if not w:
                    return self.send_json({"ok": False, "error": "작업 폴더가 없어요 — 먼저 대화에서 무언가를 만들거나 폴더를 골라 주세요"})
                if self.path == "/api/app/start":
                    return self.send_json(devserver.start(w))
                if self.path == "/api/app/stop":
                    return self.send_json(devserver.stop(w))
                if self.path == "/api/db/connect":
                    c = appdb.connect_sqlite(w) if b.get("type") == "sqlite" else appdb.connect_supabase(w, b.get("ref"))
                    return self.send_json({"ok": True, "db": c})
                if self.path == "/api/db/disconnect":
                    return self.send_json(appdb.disconnect(w))
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
            return self.send_json({"ok": False, "error": "not found"}, 404)
        if self.path == "/api/ai/news/seen":
            providers.mark_news_seen()
            return self.send_json({"ok": True})
        if self.path == "/api/feedback":
            b = self.body()
            if not (b.get("title") or "").strip():
                return self.send_json({"ok": False, "error": "제목을 적어 주세요"})
            ctx = {"version": updater.version(), "os": platform.platform()[:60], "ais": providers.chosen(),
                   "errors": recent_errors() if b.get("logs", True) else []}
            try:
                return self.send_json({"ok": True, "item": account.feedback_submit(b.get("kind"), b["title"], b.get("body", ""), ctx)})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if self.path == "/api/feedback/update":
            b = self.body()
            if not admin_info()["db_admin"]:
                return self.send_json({"ok": False, "error": "관리자만 할 수 있어요"})
            try:
                account.feedback_update(b["id"], b)
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if self.path == "/api/feedback/fix":
            b = self.body()
            if not (admin_info()["db_admin"] and dev_copy()):
                return self.send_json({"ok": False, "error": "소유자 맥의 개발 원본에서만 할 수 있어요"})
            it = b.get("item") or {}
            ctx = it.get("context") or {}
            prompt = (f"NEO 앱 사용자 제보를 고쳐 줘. ({'버그' if it.get('kind') == 'bug' else '사용성 개선'})\n"
                      f"제목: {it.get('title', '')}\n내용: {it.get('body', '')}\n"
                      f"제보 환경: 버전 {ctx.get('version', '?')} · {ctx.get('os', '?')}\n"
                      + ("최근 오류:\n" + "\n".join(ctx.get("errors") or []) + "\n" if ctx.get("errors") else "")
                      + "\n이 폴더는 NEO 앱 원본이다(server.py·cloud.py·index.html·onboard.js 등). 원인을 찾아 필요한 부분만 고치고, "
                        "python3 -c 'import ast' 로 문법 확인 등 가능한 검증을 한다. 맥·윈도우 둘 다 동작해야 한다. "
                        "개인 정보·API 키는 코드에 넣지 않는다. 서버를 재시작하거나 git push 하지 않는다. 끝나면 바꾼 내용을 사용자 눈높이로 한 줄 요약도 적는다.")
            try:
                account.feedback_update(it.get("id"), {"status": "working"})
            except Exception:
                pass
            return self.send_json({"ok": True, "folder": str(APP), "prompt": prompt})
        if self.path == "/api/release/apply":
            b = self.body()
            if not (admin_info(fresh=True)["db_admin"] and dev_copy()):
                return self.send_json({"ok": False, "error": "소유자 맥의 개발 원본에서만 반영할 수 있어요"})
            try:
                ver, log = apply_release(b.get("notes") or [], b.get("ids") or [], b.get("kind") or "patch")
                return self.send_json({"ok": True, "version": ver, "log": log})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if self.path == "/api/update/restart":
            nv = updater.STATE.get("ready")
            nd = updater.VERSIONS / nv if nv else None
            if not nd or not (nd / "server.py").exists():
                return self.send_json({"ok": False, "error": "적용할 새 버전이 없어요"})
            self.send_json({"ok": True, "version": nv})
            def _swap():
                time.sleep(0.4)
                try:
                    devserver.stop_all()
                except Exception:
                    pass
                env = dict(os.environ)
                log = open(UDATA / "server.log", "a", encoding="utf-8") if UDATA.exists() else subprocess.DEVNULL
                kw = {"creationflags": 0x00000200 | 0x08000000}   # DETACHED 를 빼야 새 서버가 숨은 콘솔을 갖고, 그 아래 프로그램들이 창을 띄우지 않는다 if sys.platform.startswith("win") else {"start_new_session": True}
                subprocess.Popen([sys.executable, str(nd / "server.py")], cwd=str(nd), env=env, stdout=log, stderr=log,
                                 stdin=subprocess.DEVNULL, **kw)
                os._exit(0)          # 새 서버가 같은 포트를 이어받는다 (새 서버는 포트가 빌 때까지 기다린다)
            threading.Thread(target=_swap, daemon=True).start()
            return
        if self.path == "/api/update/check":
            threading.Thread(target=updater.check, daemon=True).start()
            return self.send_json({"ok": True, "state": updater.STATE})
        if self.path == "/api/handoff":
            b = self.body()
            f = DATA / f"{safe_id(b.get('conv'))}.json"
            if not f.exists():
                return self.send_json({"ok": False, "error": "대화를 먼저 저장해 주세요"})
            conv = json.loads(f.read_text(encoding="utf-8"))
            memo = datamove.handoff_memo(conv, profile_text(), ask_any)
            datamove.copy_to_clipboard(memo)
            target = b.get("target") if b.get("target") in datamove.APPS else "claude"
            opened = datamove.open_target(target, bool(b.get("web")))
            return self.send_json({"ok": True, "memo": memo, "opened": opened})
        if self.path == "/api/memory-pack":
            b = self.body()
            pack = datamove.memory_pack(profile_text(6000))
            if b.get("target") in pack:
                datamove.copy_to_clipboard(pack[b["target"]])
                opened = datamove.open_target(b["target"], bool(b.get("web")))
                return self.send_json({"ok": True, "opened": opened, "text": pack[b["target"]]})
            return self.send_json(pack)
        if self.path == "/api/export":
            path, n = datamove.export_zip(DATA, CONFIG, UDATA)
            osutil.open_path(path, reveal=True)
            return self.send_json({"ok": True, "path": str(path), "count": n})
        if self.path == "/api/import":
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n)
            name = urllib.parse.unquote(self.headers.get("X-Filename") or "import.zip")
            src, convs = datamove.parse_import(name, raw)
            import hashlib
            ids = []
            for c in convs:
                if c.get("_src") == "NEO 백업":
                    cid = safe_id(c.get("id"))
                    c.pop("_src", None)
                else:
                    key = (c["_src"] + c["title"] + (c["messages"][0]["content"][:200] if c["messages"] else "")).encode()
                    cid = "imp" + hashlib.sha1(key).hexdigest()[:12]
                    c = {"id": cid, "title": f"[{c['_src']}] {c['title']}"[:80], "kind": "chat", "imported_from": c["_src"],
                         "messages": c["messages"], "updated": float(c.get("updated") or time.time())}
                f = DATA / f"{cid}.json"
                if not f.exists():
                    f.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
                    ids.append(cid)
            return self.send_json({"ok": True, "source": src, "found": len(convs), "added": len(ids), "ids": ids})
        if self.path == "/api/memory-candidates":
            b = self.body()
            texts = []
            for cid in (b.get("ids") or [])[:60]:
                f = DATA / f"{safe_id(cid)}.json"
                if f.exists():
                    c = json.loads(f.read_text(encoding="utf-8"))
                    texts.append(f"# {c.get('title', '')}\n" + "\n".join(
                        m["content"][:600] for m in c.get("messages", []) if m.get("role") == "user"))
            if not texts:
                return self.send_json({"items": []})
            out = ask_any(datamove.MEMORY_PROMPT.format(profile=profile_text(), text="\n\n".join(texts)[:30000]), timeout=240)
            return self.send_json({"items": datamove.extract_json_list(out)})
        if self.path == "/api/schedules":
            b = self.body()
            lst = sched_load()
            if b.get("action") == "delete":
                lst = [x for x in lst if x.get("id") != b.get("id")]
            elif b.get("action") == "run":
                t = next((x for x in lst if x.get("id") == b.get("id")), None)
                if t:
                    t["last"] = time.time()
                    threading.Thread(target=sched_run, args=(dict(t),), daemon=True).start()
            elif isinstance(b.get("task"), dict):
                t = b["task"]
                keep = ("id", "title", "prompt", "every", "time", "days", "minutes", "model", "team", "models", "effort", "folder", "enabled", "leo")
                t = {k: t[k] for k in keep if k in t}
                if not (t.get("prompt") or "").strip():
                    return self.send_json({"ok": False, "error": "할 일을 적어 주세요"})
                old = next((x for x in lst if x.get("id") == t.get("id")), None)
                if old:
                    old.update(t)
                else:
                    t["id"] = "t" + format(int(time.time() * 1000), "x")
                    t["last"] = time.time()      # 만든 직후 바로 돌지 않게 (다음 시각·간격부터)
                    lst.append(t)
            sched_save(lst)
            return self.send_json({"ok": True, "items": lst})
        if self.path == "/api/instructions":
            b = self.body()
            CONFIG.mkdir(parents=True, exist_ok=True)
            if isinstance(b.get("global"), str):
                (CONFIG / "CLAUDE.md").write_text(b["global"].strip() + "\n", encoding="utf-8")
            if isinstance(b.get("memory"), str):
                MEMORY.write_text(b["memory"].strip() + ("\n" if b["memory"].strip() else ""), encoding="utf-8")
            folder = os.path.expanduser(b.get("folder") or "")
            if isinstance(b.get("project"), str) and folder and os.path.isdir(folder):
                f = next((Path(folder) / n for n in RULE_FILES if (Path(folder) / n).is_file()), Path(folder) / "NEO.md")
                if b["project"].strip() or f.exists():
                    f.write_text(b["project"].strip() + "\n", encoding="utf-8")
            return self.send_json({"ok": True})
        if self.path == "/api/projects":
            return self.send_json({"ok": True, "project": meta.project_save(self.body())})
        if self.path == "/api/projects/delete":
            meta.project_delete(self.body().get("id", ""))
            return self.send_json({"ok": True})
        if self.path == "/api/sections":
            meta.sections_save(self.body().get("sections") or [])
            return self.send_json({"ok": True})
        if self.path == "/api/github/connect":
            cmd, install = publish.connect_command()
            if not cmd:
                osutil.open_url("https://cli.github.com/")
                return self.send_json({"ok": False, "error": "GitHub 도구(gh) 설치 페이지를 열었어요. 설치한 뒤 다시 눌러 주세요."})
            providers.open_terminal(cmd, "GitHub 연결")
            return self.send_json({"ok": True, "install": install})
        if self.path == "/api/github/clone":
            return self.send_json(meta.github_clone(self.body().get("repo", "")))
        if self.path == "/api/remote":
            return self.send_json(meta.rc_set(self.body().get("on")))
        if self.path == "/api/remote/pair":
            if not account.me():
                return self.send_json({"error": "먼저 NEO 계정에 로그인해 주세요"}, 400)
            return self.send_json(meta.rc_pair_code())
        if self.path == "/api/remote/unpair":
            return self.send_json(meta.rc_unpair(self.body().get("id", "")))
        if self.path == "/api/conv-meta":
            b = self.body()
            f = DATA / f"{safe_id(b.get('id'))}.json"
            if not f.exists():
                return self.send_json({"error": "not found"}, 404)
            d = json.loads(f.read_text(encoding="utf-8"))
            for k in ("title", "pinned", "archived", "project", "section", "memory", "leads"):
                if k in b:
                    d[k] = b[k]
            d["updated"] = d.get("updated", time.time()) if set(b) <= {"id", "pinned"} else time.time()
            f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            account.push_async("conversation", d["id"], d, updated=d["updated"])
            return self.send_json({"ok": True})
        if self.path == "/api/conv-fork":
            b = self.body()
            f = DATA / f"{safe_id(b.get('id'))}.json"
            if not f.exists():
                return self.send_json({"error": "not found"}, 404)
            d = json.loads(f.read_text(encoding="utf-8"))
            d["id"] = "c" + uuid.uuid4().hex[:12]
            d["title"] = (d.get("title") or "기록") + " (포크)"
            d["updated"] = time.time()
            d.pop("pinned", None)
            (DATA / f"{d['id']}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            account.push_async("conversation", d["id"], d, updated=d["updated"])
            return self.send_json({"ok": True, "id": d["id"]})
        if self.path == "/api/followup":
            b = self.body()
            return self.send_json(followup(b.get("question") or "", b.get("answer") or "", bool(b.get("recap")), bool(b.get("prompts"))))
        if self.path == "/api/compact":
            b = self.body()
            try:
                return self.send_json({"ok": True, "summary": compact_history(b.get("messages") or [])})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if self.path == "/api/attach":
            # 대화에 붙인 파일(PDF·워드·엑셀·PPT 등): 보관해 두고 글자를 꺼내 돌려준다 → 어떤 AI든 내용을 읽을 수 있다
            b = self.body()
            name = re.sub(r'[\\/:*?"<>|]+', "_", os.path.basename(b.get("name") or "file"))[:120] or "file"
            d = WORK / "_attach" / time.strftime("%Y%m%d-%H%M%S")
            d.mkdir(parents=True, exist_ok=True)
            f = d / name
            try:
                f.write_bytes(base64.b64decode(b.get("data") or ""))
            except Exception:
                return self.send_json({"ok": False, "error": "파일을 받지 못했어요"})
            try:
                text = extract_text(f) if f.suffix.lower() in (".pdf", ".docx", ".xlsx", ".pptx", ".ipynb") else ""
            except Exception as e:
                text = ""
            return self.send_json({"ok": True, "path": str(f), "text": (text or "")[:60000]})
        if self.path == "/api/memory-save":
            items = [str(x).strip() for x in self.body().get("items") or [] if str(x).strip()]
            if items:
                f = CONFIG / "CLAUDE.md"
                f.write_text(f.read_text(encoding="utf-8").rstrip() + f"\n\n## 다른 AI 기록에서 가져온 기억 ({datetime_now()})\n\n"
                             + "\n".join(f"- {x}" for x in items) + "\n", encoding="utf-8")
            return self.send_json({"ok": True, "saved": len(items)})
        if self.path == "/api/publish":
            b = self.body()
            w = checkpoints.work_of(str(b.get("wid", "")))
            if not w:
                return self.send_json({"ok": False, "error": "작업 폴더를 찾지 못했습니다"}, 404)
            try:
                t, name = b.get("target"), str(b.get("name") or w.name)
                if t == "github":
                    r = publish.github_push(w, name, private=b.get("private", True) is not False)
                elif t == "pages":
                    try:
                        r = publish.github_pages(w, name, make_public=b.get("make_public") is True)
                    except publish.NeedPublic as e:
                        return self.send_json({"ok": False, "need_public": True, "error": str(e)}, 409)
                elif t == "vercel":
                    r = publish.vercel_deploy(w, name)
                else:
                    return self.send_json({"ok": False, "error": "알 수 없는 대상"}, 400)
                return self.send_json({"ok": True, **r})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)}, 400)
        if self.path == "/api/checkpoint/restore":
            b = self.body()
            w = checkpoints.work_of(str(b.get("wid", "")))
            if not w:
                return self.send_json({"ok": False, "error": "작업 폴더를 찾지 못했습니다"}, 404)
            try:
                r = checkpoints.restore(w, str(b.get("to", "")))
                return self.send_json({"ok": True, **r})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)}, 400)
        if self.path == "/api/coding-exam/docker-image":
            language = self.body().get("language")
            try:
                return self.send_json(neo_coding_exam.pull_language_image(
                    neo_coding_exam.docker_executable(osutil.which), language, osutil.no_window))
            except neo_coding_exam.ExamError as error:
                return self.send_json({"error": str(error)}, 400)
        if self.path.startswith("/api/ai/"):
            b = self.body()
            act = self.path.rsplit("/", 1)[1]
            who = b.get("who")
            if act == "choose":
                ais = providers.set_chosen(b.get("ais") or [])
                account.push_settings()
                return self.send_json({"ok": True, "ais": ais})
            if act in ("login", "install") and who in providers.AI:
                return self.send_json(getattr(providers, act)(who))
            if act == "team-test" and who in ("claude", "codex", "gemini"):
                if who not in providers.chosen():
                    return self.send_json({"error": "먼저 이 AI를 팀에 추가해 주세요."})
                try:
                    if who != "gemini":
                        return self.send_json(providers.AI_SETUP.account_probe(who, neo_gemini_helper.PROBE_PROMPT))
                    if providers.status("gemini", quick=True).get("ready"):
                        with tempfile.TemporaryDirectory(prefix="neo-ai-probe-") as tmp:
                            reply = cloud.run_agent("gemini", neo_gemini_helper.PROBE_PROMPT, tmp, timeout=90, stop=threading.Event())
                        if "연결 확인" not in (reply or ""):
                            return self.send_json({"error": "Antigravity로 보낸 시험 질문에 예상한 답이 오지 않았어요."})
                        return self.send_json({"ok": True, "reply": "연결 확인", "model": "Antigravity"})
                    reply, model = neo_gemini_helper.answer(neo_gemini_helper.PROBE_PROMPT)
                    if reply.strip(" .!\"'") != "연결 확인":
                        return self.send_json({"error": "시험 응답이 예상한 문장과 달라요."})
                    return self.send_json({"ok": True, "reply": "연결 확인", "model": model})
                except RuntimeError as error:
                    return self.send_json({"error": str(error)})
                except (OSError, subprocess.TimeoutExpired):
                    return self.send_json({"error": "도구 실행에 실패했거나 시험 시간이 초과됐어요."})
            if act == "team-check":
                # 지휘자 모드의 팀원 연결 확인: 사용자가 버튼을 눌렀을 때만 팀원마다 시험 문장 하나를 보낸다
                def one(w):
                    b_ = providers.bin_of(w) if w != "gemini" else None
                    try:
                        return neo_team.check(w, providers.launch(b_) if b_ else None, cloud.model_of(w) if w != "gemini" else "")
                    except Exception as error:  # noqa: BLE001
                        return {"who": w, "name": cloud.NAMES[w], "binary": "", "login": "", "logged_in": False, "model": "",
                                "result": "error", "reply": neo_team.scrub(error)}
                import concurrent.futures
                ws = [w for w in ("claude", "codex", "gemini") if w in providers.chosen()]
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                    rows = list(pool.map(one, ws))
                return self.send_json({"ok": True, "rows": rows})
            if act == "liner-login":
                return self.send_json(providers.liner_login(b.get("who")))
            if act == "liner":
                st = cloud.settings()
                st["liner"] = {"key": str(b.get("key") or "").strip()}
                cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
                providers._ST.pop("liner", None)
                return self.send_json({"ok": True, "set": bool(st["liner"]["key"])})
            if act == "uncool":       # 한도로 쉬는 AI를 지금 다시 써 보기
                if who in providers.AI:
                    cloud.cool_set(who)
                return self.send_json({"ok": True, "agents": cloud.available()})
            if act == "lead":
                st = cloud.settings()
                ld = st.setdefault("lead", {})
                task = b.get("task") or "all"
                if who in providers.AI:
                    ld[task] = who
                else:
                    ld.pop(task, None)
                cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
                account.push_settings()
                return self.send_json({"ok": True, "lead": ld})
            if act == "prefs":
                st = cloud.settings()
                if "assistant_name" in b:
                    st["assistant_name"] = (str(b["assistant_name"]).strip() or "Neo")[:20]
                if "agent_browser" in b:
                    st["agent_browser"] = bool(b["agent_browser"])
                if "fact_check" in b:
                    st["fact_check"] = bool(b["fact_check"])
                if "eco" in b:
                    st["eco"] = bool(b["eco"])
                if "conductor" in b:
                    st["conductor"] = bool(b["conductor"])
                cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
                account.push_settings()
                return self.send_json({"ok": True})
            return self.send_json({"error": "not found"}, 404)
        if self.path.startswith("/api/local/"):
            b = self.body()
            act = self.path.rsplit("/", 1)[1]
            if act == "pull":
                mid = str(b.get("model") or "")
                if mid not in [m["id"] for m in providers.LOCAL_CATALOG]:
                    return self.send_json({"error": "목록에 없는 모델"}, 400)
                start_pull(mid)
                return self.send_json({"ok": True})
            if act == "install-ollama":
                cmd = "winget install -e --id Ollama.Ollama" if osutil.WIN else \
                    "brew install --cask ollama || open https://ollama.com/download"
                providers.open_terminal(cmd, "Ollama 설치")
                return self.send_json({"ok": True, "command": cmd})
            if act == "set":
                st = cloud.settings()
                st["local_models"] = {k: v for k, v in (b.get("local_models") or {}).items() if k in ("core", "coder", "deep", "vision")}
                cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
                return self.send_json({"ok": True})
            if act == "auto":
                return self.send_json(local_auto())
            return self.send_json({"error": "not found"}, 404)
        if self.path.startswith("/api/auth/"):
            b = self.body()
            act = self.path.rsplit("/", 1)[1]
            cb = f"http://localhost:{PORT}/auth/callback"
            try:
                if act == "signup":
                    if len(b.get("password", "")) < 8:
                        return self.send_json({"error": "비밀번호는 8자 이상으로 정해 주세요"}, 400)
                    if not (b.get("name") or "").strip():
                        return self.send_json({"error": "이름을 입력해 주세요"}, 400)
                    return self.send_json(account.signup(b.get("email", ""), b["password"], b["name"], cb))
                if act == "login":
                    return self.send_json(account.login(b.get("email", ""), b.get("password", "")))
                if act == "logout":
                    return self.send_json(account.logout())
                if act == "name":
                    return self.send_json(account.set_name(b.get("name", "")))
                if act == "resend":
                    return self.send_json(account.resend(b.get("email", ""), cb))
                if act == "sync":
                    r = account.sync_all()
                    try:
                        r["projects"] = meta.sync_projects()
                    except Exception:
                        pass
                    return self.send_json(r)
                if act == "oauth":
                    prov = b.get("provider")
                    if prov == "google":
                        url = account.oauth_url("google", cb)
                    elif prov == "naver":
                        url = account.naver_url(f"http://localhost:{PORT}/auth/naver")
                    else:
                        return self.send_json({"error": "지원하지 않는 로그인"}, 400)
                    osutil.open_url(url)
                    return self.send_json({"ok": True})
            except account.AuthError as e:
                return self.send_json({"error": str(e)}, 400)
            return self.send_json({"error": "not found"}, 404)
        if self.path == "/api/transit":
            b = self.body()
            try:
                a, z = b["from"], b["to"]
                r = cloud.tmap_transit((float(a["lat"]), float(a["lon"])), (float(z["lat"]), float(z["lon"])))
            except (KeyError, TypeError, ValueError):
                return self.send_json({"error": "출발·도착 좌표가 필요합니다"}, 400)
            key, daily = cloud.tmap_conf()
            return self.send_json(dict(r, used=cloud.tmap_used(), daily=daily))
        if self.path == "/api/route":
            b = self.body()
            try:
                a, z = b["from"], b["to"]
                r = cloud.naver_route((float(a["lat"]), float(a["lon"])), (float(z["lat"]), float(z["lon"])))
                links = {m: cloud.naver_dir_link(a, z, m) for m in ("transit", "car", "walk", "bike")}
                return self.send_json({"route": r, "links": links})
            except (KeyError, TypeError, ValueError):
                return self.send_json({"route": None}, 400)
        if self.path == "/api/geocode":
            # 지도 블록의 장소에 좌표 채우기 (주소가 있으면 네이버 Geocoding으로 정확히)
            out = []
            for pl in (self.body().get("places") or [])[:20]:
                pl = dict(pl) if isinstance(pl, dict) else {}
                if str(pl.get("country", "KR")).upper() in ("KR", "대한민국", "한국"):
                    hit = None
                    if pl.get("name"):
                        area = " ".join(str(pl.get("address") or "").split()[:2])
                        for qq in ((area + " " + pl["name"]).strip(), pl["name"]):
                            r = cloud.naver_local(qq, 1)
                            if r and r[0].get("lat"):
                                hit = r[0]
                                break
                    if hit:
                        pl["lat"], pl["lon"], pl["geo"] = hit["lat"], hit["lon"], "search"
                        pl["address"] = hit["roadAddress"] or hit["address"] or pl.get("address")
                        pl.setdefault("category", hit.get("category"))
                    elif pl.get("address"):
                        c = cloud.naver_geocode_loose(str(pl["address"]))
                        if c and (c[2] == "exact" or pl.get("lat") is None):
                            pl["lat"], pl["lon"], pl["geo"] = c[0], c[1], c[2]
                out.append(pl)
            return self.send_json({"places": out})
        if self.path == "/api/geo":
            # NEO 앱(맥 위치 서비스)이 보내는 현재 위치
            d = self.body()
            try:
                rec = {"t": time.time(), "lat": float(d["lat"]), "lon": float(d["lon"]), "acc": d.get("acc"),
                       "city": str(d.get("city") or "")[:40], "district": str(d.get("district") or "")[:40],
                       "region": str(d.get("region") or "")[:40], "country": str(d.get("country") or "")[:40]}
            except (KeyError, TypeError, ValueError):
                return self.send_json({"ok": False}, 400)
            cloud.DEVICE_LOC.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            cloud._cache.pop("loc", None); cloud._cache.pop("wx", None)
            return self.send_json({"ok": True})
        if self.path == "/api/models/unblock":
            b = self.body()
            providers.unblock_model(str(b.get("who") or ""), b.get("model") or None)
            return self.send_json(providers.blocked_list())
        if self.path == "/api/leo":
            return self.send_json(meta.leo_save(self.body()))
        if self.path in ("/api/devices/signout", "/api/devices/trust", "/api/devices/forget"):
            b = self.body()
            try:
                if self.path.endswith("signout"):
                    r = meta.device_signout(str(b.get("id") or ""))
                elif self.path.endswith("trust"):
                    r = meta.device_trust(str(b.get("id") or ""), bool(b.get("on")))
                else:
                    r = meta.device_forget(str(b.get("id") or ""))
            except Exception as e:
                r = {"ok": False, "error": f"처리하지 못했어요 ({type(e).__name__})"}
            return self.send_json(r)
        if self.path == "/api/settings":
            st = cloud.settings()
            body = self.body()
            if "force_offline" in body:
                f = UDATA / ".force_offline"
                f.touch() if body.pop("force_offline") else (f.unlink() if f.exists() else None)
                cloud._net["t"] = 0
            if isinstance(body.get("supabase"), dict) and "token" in body["supabase"]:
                st["supabase"] = {"token": str(body["supabase"]["token"] or "").strip()}
            if isinstance(body.get("vercel"), dict) and "token" in body["vercel"]:
                st["vercel"] = {"token": str(body["vercel"]["token"] or "").strip()}
            if isinstance(body.get("tmap"), dict):
                tm = dict(st.get("tmap") or {})
                if "key" in body["tmap"]:
                    tm["key"] = str(body["tmap"]["key"] or "").strip()
                if "daily" in body["tmap"]:
                    try:
                        tm["daily"] = max(1, int(body["tmap"]["daily"]))
                    except (TypeError, ValueError):
                        pass
                st["tmap"] = tm
            if isinstance(body.get("naver_search"), dict):
                ns = dict(st.get("naver_search") or {})
                for k in ("id", "secret"):
                    if k in body["naver_search"]:
                        ns[k] = str(body["naver_search"][k] or "").strip()
                st["naver_search"] = ns
                cloud._LOCAL.clear()
            if isinstance(body.get("naver_map"), dict):
                nm = dict(st.get("naver_map") or {})
                for k in ("id", "secret"):
                    if k in body["naver_map"]:
                        nm[k] = str(body["naver_map"][k] or "").strip()
                st["naver_map"] = nm
                cloud._GEO.clear()
            st.update({k: v for k, v in body.items() if k in ("city", "models", "effort", "always_meeting", "assistant_name", "team_presets", "main_team", "depth", "suggest", "recap", "dyn_flow", "device_name",
                                                         "feat_artifacts", "feat_charts", "feat_files", "feat_files_net", "design_system", "cu_on", "cu_restore", "cu_denied",
                                                         "browser_pref", "voice_lang", "voice_name", "voice_rate", "site_default", "site_rules", "conn_mode", "conn_suggest",
                                                         "flag_switch", "flag_noask", "kbd")})
            if not st.get("city"):
                st.pop("city", None)
            cloud.SETTINGS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            account.push_settings()
            if any(isinstance(body.get(n), dict) for n in ("tmap", "naver_search", "naver_map")) and cloud.shared_status().get("admin"):
                threading.Thread(target=cloud.shared_push, daemon=True).start()   # 관리자 키 → 친구들도 사용
            cloud._cache.clear()
            loc = cloud.location() if cloud.online() else None
            return self.send_json({"ok": True, "where": f"{loc['city']} ({loc['src']})" if loc else ""})
        if self.path == "/api/open":
            # 만든 파일을 기본 앱(Keynote/PowerPoint/미리보기)으로 열거나 Finder에서 보여주기
            d = self.body()
            if d.get("path"):
                f = Path(d["path"]).resolve()
                ok = str(f).startswith(str(HOME)) and f.exists()
            else:
                base = (WORK / safe_id(d.get("conv"))).resolve()
                f = (base / d.get("name", "")).resolve()
                ok = str(f).startswith(str(base)) and f.exists()
            if not ok:
                return self.send_json({"ok": False, "error": "파일 없음"})
            osutil.open_path(f, reveal=bool(d.get("reveal")))
            return self.send_json({"ok": True})
        if self.path == "/api/open-claude-code":
            d = self.body()
            folder = os.path.expanduser(d.get("folder") or "~")
            alias = {"qwen2.5-coder": "claude-local", "gpt-oss": "claude-agent", "qwen3-vl": "claude-vision"}.get(
                (d.get("model") or "").split(":")[0], "claude-doc")
            if not os.path.isdir(folder):
                return self.send_json({"ok": False, "error": "폴더가 없습니다: " + folder})
            cmd = f"cd {json.dumps(folder)} && {alias}"
            if osutil.WIN:
                providers.open_terminal(f'cd "{folder}"; claude', "NEO 폴더 작업")
            else:
                script = f'tell application "Terminal" to do script {json.dumps("zsh -ic " + json.dumps(cmd))}\n' \
                         'tell application "Terminal" to activate'
                subprocess.Popen(["osascript", "-e", script])
            return self.send_json({"ok": True, "command": cmd})
        self.send_json({"error": "not found"}, 404)

    # ------------------------------------------------------------ chat loop
    def chat(self):
        """요청 전·후로 작업 폴더 체크포인트를 찍고, 바뀐 파일이 있으면 '되돌리기·변경 보기' 카드를 보낸다."""
        d = self.body()
        self._body_cache = d
        try:
            SCOPE.set(meta.scope_text(safe_id(d.get("conv") or ""), d.get("project") or ""))
        except Exception:
            SCOPE.set("")
        extra = []
        if d.get("study"):
            extra.append(STUDY_PROMPT)
        if safe_id(d.get("conv") or "") == "leo":
            extra.append(meta.leo_prompt([t for t in sched_load() if t.get("leo")]))
        if d.get("screen"):
            extra.append("# 화면 공유 중\n- 사용자가 화면을 공유하고 있다. 첨부 이미지 중 'share-'로 시작하는 파일이 사용자의 지금 컴퓨터 화면이다. "
                         "화면에 보이는 내용을 근거로 답하고, 어디를 눌러야 하는지 등은 화면 속 위치로 설명한다.")
        if extra:
            SCOPE.set((SCOPE.get() + "\n\n" + "\n\n".join(extra)).strip())
        folder = os.path.expanduser(d.get("folder") or "")
        work = Path(folder).resolve() if folder and os.path.isdir(folder) else WORK / safe_id(d.get("conv"))
        if not folder:
            work.mkdir(parents=True, exist_ok=True)
        last = next((m for m in reversed(d.get("messages", [])) if m.get("role") == "user"), {})
        before = checkpoints.create(work, "요청 전: " + (last.get("content") or "")[:120]) if work.is_dir() else None
        mem = {}
        ask = (last.get("content") or "").split("\n\n[첨부 파일:")[0]
        mt = threading.Thread(target=lambda: mem.update(v=remember_from(ask)), daemon=True) if MEM_ASK.search(ask) else None
        if mt:
            mt.start()
        try:
            self._chat(d)
            if mt and getattr(self, "_streamed", False):
                mt.join(timeout=60)
                if mem.get("v"):
                    self.emit({"badge": "기억했어요: " + " / ".join(x[2:] for x in mem["v"])})
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            if getattr(self, "_streamed", False) and work.is_dir():
                after = checkpoints.create(work, "요청 후: " + (last.get("content") or "")[:120])
                if before and after and before != after:
                    files = [f for f in checkpoints.stats(work, before, after) if not Path(f["path"]).name.startswith(".studio_")]
                    if files:
                        try:
                            self.emit({"checkpoint": {"wid": checkpoints.wid(work), "before": before, "after": after,
                                                      "files": files[:40], "html": [f["path"] for f in files if f["path"].endswith((".html", ".htm")) and f["status"] != "deleted"][:5]}})
                        except Exception:
                            pass

    def _chat(self, d):
        pj = meta.project(d.get("project")) if d.get("project") else None
        cloud.OV.set({"lead": clean_leads(d.get("leads")) or clean_leads((pj or {}).get("leads")), "models": d.get("ai_models") or {}, "effort": d.get("ai_effort") or {},
                      "tools": meta.leo()["tools"] if safe_id(d.get("conv") or "") == "leo" else {}})
        model = d.get("model") or "qwen3:14b"
        offline_fallback, headers_sent = False, False
        if d.get("coding_exam") is not None:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if d.get("study") is True and model == "cloud:meeting":
                CloudRun(self, d, "meeting").run()
            else:
                self.emit({"error": "학습 모드의 Nexus에서 코딩 시험을 시작해 주세요."})
            return
        if model.startswith("cloud:"):
            if cloud.online(max_age=8):
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                headers_sent = True
                run = CloudRun(self, d, model[6:])
                try:
                    run.run()
                except (BrokenPipeError, ConnectionResetError):
                    return
                except Exception as e:
                    if cloud.online(max_age=0):
                        try:
                            self.emit({"error": f"온라인 처리 중 오류: {e}"})
                        except Exception:
                            pass
                        return
                if run.answered or run.stop.is_set():
                    return
                gone = not cloud.online(max_age=0)
                # ---- 인터넷이 끊겨 온라인 AI가 마치지 못함 → 같은 응답 안에서 로컬 AI가 이어받는다
                note = "\n\n".join(f"[{w} · {r}]\n{o[:2500]}" for w, r, o in run.partial) or "(아직 결과 없음)"
                msgs = [dict(m) for m in d.get("messages", [])]
                for m in reversed(msgs):
                    if m.get("role") == "user":
                        m["content"] = (m.get("content", "") + "\n\n[이어받기] " + ("인터넷이 끊겨" if gone else "사용량 한도·오류로") + " 온라인 AI(Claude·ChatGPT·Gemini)가 이 요청을 끝내지 못했다. "
                                        "지금까지 나온 결과는 아래와 같다. 이것을 이어받아 요청을 끝까지 완료한다. 같은 작업 폴더의 파일도 그대로 이어서 쓴다.\n" + note)
                        break
                d = dict(d, messages=msgs)
            model = local_model("deep" if d.get("kind") == "code" else "core")
            offline_fallback = True
            handoff_why = ("인터넷이 끊겨" if gone else "온라인 AI가 모두 막혀") if headers_sent else ""
        conv_id = safe_id(d.get("conv"))
        caps = capabilities(model)
        kind = "code" if d.get("kind") == "code" else "chat"
        last = next((m for m in reversed(d.get("messages", [])) if m.get("role") == "user"), {})
        skill = d.get("skill") or route_skill(last.get("content", ""), bool(last.get("images")))
        auto = skill if not d.get("skill") else None
        use_tools = "tools" in caps and (kind == "code" or bool(d.get("tools")) or bool(d.get("folder"))
                                         or skill in TOOL_SKILLS or bool(ACT_WORDS.search(last.get("content", ""))))
        folder = os.path.expanduser(d.get("folder") or "")
        if folder and os.path.isdir(folder):
            work = Path(folder).resolve()          # 사용자가 고른 작업 폴더
        else:
            work = WORK / conv_id                  # 폴더를 안 골랐으면 대화별 임시 작업 폴더
            work.mkdir(parents=True, exist_ok=True)
        msgs = [{"role": "system", "content": system_prompt(skill, use_tools, work, bool(folder), kind, last.get("content", "")[:2000])
                 + "\n\n" + cloud.realtime_context(False)
                 + (("\n\n" + project_extras(work, last.get("content", ""))) if project_extras(work, last.get("content", "")) else "")
                 + local_naver(last.get("content", ""))
                 + "\n이 대화의 앞부분은 온라인 AI(Claude·ChatGPT·Gemini)가 처리했을 수 있다. 이전 대화와 만든 파일을 이어받아 자연스럽게 계속한다."}]
        for m in d.get("messages", []):
            mm = {"role": m["role"], "content": m.get("content", "")}
            if m.get("images") and "vision" in caps:
                mm["images"] = m["images"]
            msgs.append(mm)
        if not headers_sent:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
        if offline_fallback:
            self.emit({"badge": f"{handoff_why} 로컬 AI가 이어받아요" if headers_sent else "오프라인 · 로컬 엔진으로 처리"})
        if auto:
            self.emit({"route": {"skill": auto, "tools": use_tools}})
        tools = TOOLS + ([RUN_CMD_TOOL] if kind == "code" else [])
        max_steps = MAX_CODE_STEPS if kind == "code" else MAX_TOOL_STEPS
        made_docs, edited, verified_after_edit, reviewed = [], False, False, False
        nudged, auto_runs = False, 0
        read_files, code_nudged = [], False
        fails = {}
        polished = {}
        think = bool(d.get("think", kind == "code"))
        try:
            for step in range(max_steps + 2):
                payload = {"model": model, "messages": msgs, "stream": True,
                           "options": {"num_ctx": CTX}, "keep_alive": "30m"}
                if "thinking" in caps:
                    payload["think"] = think
                if use_tools and step < max_steps:
                    payload["tools"] = tools
                content, calls, n_eval = "", [], 0
                with ollama("/api/chat", payload, timeout=900) as r:
                    for line in r:
                        j = json.loads(line)
                        msg = j.get("message") or {}
                        if msg.get("tool_calls"):
                            calls += msg["tool_calls"]
                        content += msg.get("content", "")
                        n_eval = j.get("eval_count", n_eval) or n_eval
                        if j.get("error") or msg.get("content") or msg.get("thinking") or j.get("done"):
                            j.get("message", {}).pop("tool_calls", None)
                            self.emit(j)
                if not calls and use_tools:
                    # 작은 모델은 긴 코드를 도구 호출(JSON)로 보내다 형식이 깨지곤 한다 → 답변 속 ```python 블록을 대신 실행
                    blocks = re.findall(r"```(?:python|py)\n(.*?)```", content, re.S)
                    code = next((b for b in reversed(blocks) if re.search(
                        r"lcoffice|make_(pptx|pdf|docx|xlsx|chart)|skilltool|\.to_(csv|excel)|savefig|open\([^)]*['\"]w", b)), None)
                    if code and skill in TOOL_SKILLS and auto_runs < 4 and step < max_steps:
                        auto_runs += 1
                        self.emit({"tool_start": {"name": "run_python", "args": {"code": code}}})
                        result, files = run_tool("run_python", {"code": code}, work, conv_id)
                        self.emit({"tool_end": {"name": "run_python", "output": result[:3000], "files": files}})
                        for fe in files:
                            if fe.get("path", "").endswith((".pptx", ".pdf", ".docx", ".xlsx")) and fe["path"] not in made_docs:
                                made_docs.append(fe["path"])
                        msgs += [{"role": "assistant", "content": content},
                                 {"role": "user", "content": "[앱이 위 python 코드를 실행했다]\n" + result +
                                  "\n\n오류가 있으면 고친 전체 코드를 다시 쓴다. 성공했으면 결과를 짧게 보고한다."}]
                        continue
                    if kind == "code" and not edited and auto_runs < 3 and step < max_steps:
                        hit = match_full_file(content, read_files)
                        if hit:
                            auto_runs += 1
                            fpath, code = hit
                            self.emit({"tool_start": {"name": "write_file", "args": {"path": fpath, "content": code}}})
                            result, files = run_tool("write_file", {"path": fpath, "content": code}, work, conv_id)
                            self.emit({"tool_end": {"name": "write_file", "output": result[:3000], "files": files}})
                            if result.startswith("[성공]"):
                                edited, verified_after_edit = True, False
                            msgs += [{"role": "assistant", "content": content},
                                     {"role": "user", "content": f"[앱이 위 코드를 {fpath} 에 저장했다]\n{result}\n\n"
                                      "이제 run_command 로 실제 실행해서 결과가 맞는지 확인한다. 실패하거나 결과가 이상하면 edit_file 로 고치고 다시 실행한다."}]
                            continue
                    if kind == "code" and not edited and not code_nudged and step < max_steps and FIX_WORDS.search(last.get("content", "")):
                        code_nudged = True
                        self.emit({"notice": "파일을 직접 고치도록 다시 요청합니다"})
                        msgs += [{"role": "assistant", "content": content},
                                 {"role": "user", "content": "[시스템] 아직 파일이 바뀌지 않았다. 답변에 코드를 보여주는 것으로 끝내지 말고, "
                                  "edit_file 로 실제 파일을 고친 뒤 run_command 로 실행해 확인한다."}]
                        continue
                    if not content.strip() and n_eval > 30 and not nudged:
                        nudged = True
                        self.emit({"notice": "도구 호출 형식이 깨져 다시 시도합니다"})
                        msgs.append({"role": "user", "content": "[시스템] 방금 도구 호출 형식이 깨져서 실행되지 않았다. "
                                     "이번에는 실행할 전체 파이썬 코드를 답변에 ```python 코드 블록 하나로 쓴다. 앱이 그 코드를 그대로 실행한다."})
                        continue
                if not calls:
                    if made_docs:
                        self.polish_all(made_docs, model, work, polished)
                    if reviewed or step >= max_steps:
                        break
                    if made_docs:
                        lint = "\n".join(l for l in lint_outputs(made_docs).split("\n") if "주제형" not in l)
                        if not re.search(r"^- ", lint, re.M):
                            break          # 자동 점검 통과 → 모델에게 다시 시키지 않는다 (불필요한 재생성 방지)
                        review = REVIEW_DOC.format(lint=lint)
                    elif kind == "code" and edited:
                        review = REVIEW_CODE
                    else:
                        break
                    reviewed = True
                    self.emit({"review": True})
                    msgs += [{"role": "assistant", "content": content}, {"role": "user", "content": review}]
                    continue
                msgs.append({"role": "assistant", "content": content, "tool_calls": calls})
                for c in calls:
                    fn = c.get("function", {})
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except ValueError:
                            args = {"code": args}
                    self.emit({"tool_start": {"name": fn.get("name"), "args": args}})
                    key = fn.get("name", "") + json.dumps(args, ensure_ascii=False, sort_keys=True)[:400]
                    if fails.get(key, 0) >= 2:
                        result, files = ("[오류] 같은 호출이 이미 두 번 실패했습니다. 같은 방법을 반복하지 말고 다른 방법을 쓰거나, "
                                         "할 수 없다면 사용자에게 이유를 설명하고 마치세요."), []
                    else:
                        result, files = run_tool(fn.get("name"), args, work, conv_id)
                    if re.match(r"^(\$ [^\n]*\n)?\[(오류|차단|시간 초과)", result):
                        fails[key] = fails.get(key, 0) + 1
                    self.emit({"tool_end": {"name": fn.get("name"), "output": result[:3000], "files": files}})
                    msgs.append({"role": "tool", "content": result, "tool_name": fn.get("name")})
                    nm = fn.get("name")
                    for fe in files:
                        if fe.get("path", "").endswith((".pptx", ".pdf", ".docx", ".xlsx")) and fe["path"] not in made_docs:
                            made_docs.append(fe["path"])
                    if nm == "read_file" and not result.startswith("["):
                        rp = resolve(work, args.get("path", ""))
                        if rp and str(rp) not in read_files:
                            read_files.append(str(rp))
                    if nm in ("edit_file", "write_file") and result.startswith("[성공]"):
                        edited, verified_after_edit = True, False
                    elif nm in ("run_command", "run_python") and edited:
                        verified_after_edit = True
        except (BrokenPipeError, ConnectionResetError):
            pass  # 사용자가 '중지'를 누름
        except urllib.error.HTTPError as e:
            self.emit({"error": e.read().decode(errors="ignore")})
        except Exception as e:
            self.emit({"error": str(e)})


# ------------------------------------------------------------------ 예약·반복 작업
# NEO 가 켜져 있는 동안 정한 시각(매일·요일)이나 간격마다 서브 에이전트처럼 질문을 실행하고, 결과를 [예약] 대화로 남긴다.
SCHED = cloud.SETTINGS.parent / "schedules.json"
_SCHED_RUNNING = set()
_SCHED_LOCK = threading.Lock()


def sched_load():
    try:
        return json.loads(SCHED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def sched_save(lst):
    SCHED.write_text(json.dumps(lst, ensure_ascii=False, indent=1), encoding="utf-8")


def sched_due(t, now):
    if not t.get("enabled", True):
        return False
    last = float(t.get("last") or 0)
    if t.get("every") == "interval":
        return now - last >= max(5, int(t.get("minutes") or 60)) * 60
    try:
        hh, mm = [int(x) for x in str(t.get("time") or "08:00").split(":")[:2]]
    except ValueError:
        return False
    lt = time.localtime(now)
    target = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1))
    if t.get("every") == "weekly" and lt.tm_wday not in (t.get("days") or []):
        return False
    # 정한 시각이 지났고 오늘 아직 안 했으면 실행 (NEO 를 늦게 켰으면 3시간 안까지만 따라잡는다)
    return target <= now < target + 3 * 3600 and last < target


def sched_run(t):
    """예약 작업 하나를 이 NEO 서버의 /api/chat 으로 실행하고 결과를 대화로 저장한다."""
    with _SCHED_LOCK:
        if t["id"] in _SCHED_RUNNING:
            return
        _SCHED_RUNNING.add(t["id"])
    cid = "sch" + format(int(time.time() * 1000), "x")
    folder = os.path.expanduser(t.get("folder") or "")
    body = {"model": t.get("model") or "cloud:meeting", "conv": cid, "kind": "code" if folder else "chat", "folder": folder,
            "tools": bool(folder), "skill": "", "messages": [{"role": "user", "content": t.get("prompt") or ""}],
            "team": t.get("team") or None, "ai_models": t.get("models") or {}, "ai_effort": t.get("effort") or {}}
    ai = {"role": "assistant", "content": "", "parts": []}
    parts, cur, tools = ai["parts"], None, {}
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3600) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("error"):
                    ai["error"] = j["error"] if isinstance(j["error"], str) else json.dumps(j["error"], ensure_ascii=False)
                elif j.get("tool_start"):
                    cur = None
                    pt = {"type": "tool", "name": j["tool_start"].get("name"), "args": j["tool_start"].get("args"), "output": None, "files": []}
                    parts.append(pt)
                    tools[j["tool_start"].get("id") or "_"] = pt
                elif j.get("tool_end"):
                    pt = tools.get(j["tool_end"].get("id") or "_")
                    if pt:
                        pt.update(secs=j["tool_end"].get("secs"), output=j["tool_end"].get("output"), files=j["tool_end"].get("files") or [])
                elif j.get("badge"):
                    parts.append({"type": "badge", "text": j["badge"]})
                elif j.get("replace"):
                    if not cur:
                        cur = {"type": "text", "text": ""}
                        parts.append(cur)
                    cur["text"] = j["replace"]
                if (j.get("message") or {}).get("content"):
                    if not cur:
                        cur = {"type": "text", "text": ""}
                        parts.append(cur)
                    cur["text"] += j["message"]["content"]
    except Exception as e:
        ai["error"] = f"예약 작업을 실행하지 못했어요: {e}"
    finally:
        with _SCHED_LOCK:
            _SCHED_RUNNING.discard(t["id"])
    ai["content"] = "\n\n".join(x["text"] for x in parts if x["type"] == "text")
    if t.get("leo"):              # LEO의 할 일: 결과를 LEO 대화에 이어 붙이고 '안 읽음'으로 표시
        f = DATA / "leo.json"
        try:
            lc = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            lc = {"id": "leo", "title": meta.leo()["name"], "kind": "chat", "model": body["model"], "messages": []}
        lc["messages"] += [{"role": "user", "content": body["messages"][0]["content"], "display": "⏰ " + (t.get("title") or "할 일"), "leo_task": True}, ai]
        lc.update(updated=time.time(), unread=True, pinned=True)
        f.write_text(json.dumps(lc, ensure_ascii=False), encoding="utf-8")
        try:
            (DATA / f"{cid}.json").unlink()
        except OSError:
            pass
        lst = sched_load()
        for x in lst:
            if x.get("id") == t["id"]:
                x.update(last_conv="leo", last_ok=not ai.get("error"), last_done=time.time())
        sched_save(lst)
        return
    conv = {"id": cid, "title": f"[예약] {t.get('title') or (t.get('prompt') or '')[:30]} · {time.strftime('%m/%d %H:%M')}",
            "kind": body["kind"], "model": body["model"], "folder": folder, "updated": time.time(),
            "messages": [{"role": "user", "content": body["messages"][0]["content"], "display": body["messages"][0]["content"]}, ai]}
    (DATA / f"{cid}.json").write_text(json.dumps(conv, ensure_ascii=False), encoding="utf-8")
    lst = sched_load()
    for x in lst:
        if x.get("id") == t["id"]:
            x.update(last_conv=cid, last_ok=not ai.get("error"), last_done=time.time())
    sched_save(lst)


def sched_loop():
    time.sleep(20)
    while True:
        try:
            now = time.time()
            lst = sched_load()
            changed = False
            for t in lst:
                if t.get("id") not in _SCHED_RUNNING and sched_due(t, now):
                    t["last"] = now
                    changed = True
                    threading.Thread(target=sched_run, args=(dict(t),), daemon=True).start()
            if changed:
                sched_save(lst)
        except Exception:
            pass
        time.sleep(30)


if __name__ == "__main__":
    for _try in range(60):        # 업데이트로 다시 켜질 때: 예전 서버가 포트를 놓을 때까지 잠깐 기다린다
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
            break
        except OSError:
            if _try == 59:
                raise
            time.sleep(0.25)
    updater.start_background()
    def _warm():            # 시작할 때 위치·날씨를 미리 받아 두어 첫 질문도 기다리지 않게
        try:
            loc = cloud.location()
            if loc:
                cloud.weather(loc, wait=True)
        except Exception:
            pass
    threading.Thread(target=_warm, daemon=True).start()
    def _model_watch():
        time.sleep(15)
        while True:
            try:
                providers.check_new_models()
            except Exception:
                pass
            time.sleep(1200)
    threading.Thread(target=_model_watch, daemon=True).start()
    threading.Thread(target=sched_loop, daemon=True).start()
    print(f"Local Claude 실행 중 → http://localhost:{PORT}  (종료: Ctrl+C)")
    import atexit
    atexit.register(devserver.stop_all)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
