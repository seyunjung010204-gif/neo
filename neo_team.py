"""NEO 지휘자 모드의 팀원 도구 — 메인 AI(지휘자)가 필요할 때 다른 팀원 AI에게 묻는 MCP stdio 서버.

지휘자(Claude 또는 Codex)는 이 서버를 --mcp-config / -c mcp_servers.neo_team.* 로 띄운다.
팀원 한 명마다 도구가 하나 있다: ask_claude · ask_codex · ask_gemini (지휘자 자신은 빠진다).

안전 규칙
- 명령은 인자 목록으로만 실행한다 (셸 문자열·eval 없음).
- 팀원은 빈 임시 폴더에서, 도구 없이(Claude) 또는 읽기 전용 샌드박스(Codex)로 실행한다. 파일은 보내지 않는다.
- 60초가 지나면 팀원 프로세스 그룹 전체를 끝낸다.
- 팀원 환경에서 ANTHROPIC_* · OPENAI_API_KEY · CODEX_API_KEY · GEMINI_API_KEY 를 뺀다.
- Gemini 팀원은 neo_gemini_helper(Google AI Studio API 키)로만 묻는다. 키가 없으면 그렇다고 답하고 agy 로 대신하지 않는다.
- 오류 요약에는 키·토큰처럼 보이는 값을 남기지 않는다.

실행: python neo_team.py --config '<JSON>' [--key-file <임시 파일>]
  JSON = {"conductor": "claude", "staff": {"codex": {"launch": ["/path/codex"], "model": "..."}, "gemini": {}}}
"""
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import neo_gemini_helper  # noqa: E402

NAMES = {"claude": "Claude", "codex": "ChatGPT", "gemini": "Gemini"}
STAFF_TIMEOUT = 60
PROMPT_LIMIT = 20000
ANSWER_LIMIT = 12000
WIN = sys.platform.startswith("win")

STAFF_RULE = ("NEO 지휘자 모드에서 메인 AI가 팀원인 당신에게 의견을 묻고 있어요. "
              "파일·명령·도구를 쓰지 말고 아래 질문에 텍스트로만 답해 주세요. 확인할 수 없는 사실은 모른다고 적어 주세요.\n\n")

# ------------------------------------------------------------------ 환경 · 명령

DROP_PREFIX = ("ANTHROPIC_",)
DROP_KEYS = ("OPENAI_API_KEY", "CODEX_API_KEY", "GEMINI_API_KEY")


def staff_env(base=None):
    """팀원 CLI에 넘길 환경: API 키 계열을 빼서 구독 로그인만 쓰게 한다 (cloud._env 와 같은 규칙)."""
    env = dict(os.environ if base is None else base)
    for k in list(env):
        if k.startswith(DROP_PREFIX) or k in DROP_KEYS or k in ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SUBAGENT_MODEL"):
            env.pop(k)
    return env


def staff_command(who, launch, prompt, outfile, model=""):
    """팀원 실행 명령 (인자 목록, 표준 입력으로 보낼 글)."""
    launch = [str(x) for x in launch]
    if who == "claude":
        cmd = [*launch, "-p", prompt, "--output-format", "text", "--tools", "", "--strict-mcp-config",
               "--mcp-config", '{"mcpServers":{}}', "--no-session-persistence"]
        if model:
            cmd += ["--model", model]
        return cmd, None
    if who == "codex":
        cmd = [*launch, "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
               "--sandbox", "read-only", "-c", 'web_search="disabled"', "-c", 'forced_login_method="chatgpt"',
               "--output-last-message", str(outfile)]
        if model:
            cmd += ["-m", model]
        return cmd + ["-"], prompt
    raise ValueError(who)


# ------------------------------------------------------------------ 실행 · 결과 분류

class Result:
    """kind: answer(실제 답) · empty(빈 답) · error(실패) · timeout(시간 초과) · not_configured(설정 필요)"""

    def __init__(self, kind, text="", secs=0.0, model=""):
        self.kind, self.text, self.secs, self.model = kind, text, secs, model

    @property
    def ok(self):
        return self.kind == "answer"

    def as_dict(self):
        return {"kind": self.kind, "text": self.text, "secs": round(self.secs, 1), "model": self.model}


SECRET = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(bearer|token|key|secret|password|authorization)([\"'\s:=]+)[^\s\"',;]+"),
    re.compile(r"[A-Za-z0-9_\-]{32,}"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
]


def scrub(text, limit=240):
    """오류 요약: 키·토큰·이메일처럼 보이는 것을 가리고 짧게 줄인다."""
    t = " ".join(str(text or "").split())
    for i, p in enumerate(SECRET):
        t = p.sub((lambda m: m.group(1) + m.group(2) + "[가림]") if i == 2 else (lambda m: "[가림]"), t)
    return t[:limit] + ("…" if len(t) > limit else "")


def classify(returncode, text, timed_out):
    if timed_out:
        return "timeout"
    if returncode:
        return "error"
    return "answer" if (text or "").strip() else "empty"


def kill_tree(proc, platform=None, runner=subprocess.run, killpg=None):
    """프로세스와 그 아래 모든 자식 프로세스를 끝낸다."""
    platform = platform or ("windows" if WIN else "posix")
    try:
        if platform == "windows":
            runner(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=10,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            (killpg or os.killpg)(proc.pid, getattr(signal, "SIGKILL", 9))
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass


def run_staff(cmd, stdin_text, cwd, env, timeout=STAFF_TIMEOUT, popen=subprocess.Popen, killer=kill_tree):
    """팀원 CLI 한 번 실행 → (returncode, stdout, stderr, timed_out). 시간이 지나면 프로세스 그룹을 통째로 끝낸다."""
    opts = dict(cwd=str(cwd), env=env, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    if WIN:
        opts["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        opts["start_new_session"] = True
    proc = popen(cmd, **opts)
    try:
        out, err = proc.communicate(stdin_text, timeout=timeout)
        return proc.returncode, out or "", err or "", False
    except subprocess.TimeoutExpired:
        killer(proc)
        try:
            proc.communicate(timeout=5)
        except (subprocess.TimeoutExpired, ValueError, OSError):
            pass
        return None, "", "", True


def ask_cli(who, launch, question, model="", timeout=STAFF_TIMEOUT, runner=run_staff, env=None):
    """Claude·Codex 팀원에게 한 번 묻는다. 빈 임시 폴더에서 실행하고 끝나면 지운다."""
    t0 = time.monotonic()
    if not launch:
        return Result("error", f"{NAMES[who]} 명령줄 도구를 찾지 못했어요.")
    prompt = STAFF_RULE + str(question)[:PROMPT_LIMIT]
    with tempfile.TemporaryDirectory(prefix="neo-team-") as work:
        outfile = Path(work) / ".reply.txt"
        cmd, stdin_text = staff_command(who, launch, prompt, outfile, model)
        try:
            rc, out, err, timed_out = runner(cmd, stdin_text, work, staff_env(env), timeout)
        except OSError as e:
            return Result("error", f"{NAMES[who]} 실행 실패 · {scrub(e)}", time.monotonic() - t0, model)
        text = out
        if who == "codex":
            text = outfile.read_text(encoding="utf-8", errors="replace") if outfile.is_file() else ""
    kind = classify(rc, text, timed_out)
    secs = time.monotonic() - t0
    if kind == "answer":
        return Result(kind, text.strip()[:ANSWER_LIMIT], secs, model)
    if kind == "timeout":
        return Result(kind, f"{NAMES[who]}가 {timeout}초 안에 답하지 않아 중단했어요.", secs, model)
    if kind == "empty":
        return Result(kind, f"{NAMES[who]}가 빈 답을 보냈어요.", secs, model)
    return Result(kind, f"{NAMES[who]} 오류 (종료 코드 {rc}) · {scrub(err or out) or '자세한 내용 없음'}", secs, model)


def ask_gemini(question, helper=neo_gemini_helper, timeout=STAFF_TIMEOUT):
    """Gemini 팀원: Google AI Studio API 키로 텍스트만 묻는다. 키가 없으면 agy로 대신하지 않고 그렇다고 알린다."""
    t0 = time.monotonic()
    if not helper.configured():
        return Result("not_configured", "Gemini 팀원은 Google AI Studio의 GEMINI_API_KEY가 있어야 쓸 수 있어요. 지금은 설정되어 있지 않아요.")
    box = {}

    def go():
        try:
            box["v"] = helper.answer(STAFF_RULE + str(question)[:PROMPT_LIMIT], timeout=timeout)
        except Exception as e:  # noqa: BLE001 — 오류 종류와 관계없이 요약만 돌려준다
            box["e"] = e
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(timeout + 5)
    secs = time.monotonic() - t0
    if th.is_alive():
        return Result("timeout", f"Gemini가 {timeout}초 안에 답하지 않아 중단했어요.", secs)
    if "e" in box:
        return Result("error", f"Gemini 오류 · {scrub(box['e'])}", secs)
    text, model = box["v"]
    if not (text or "").strip():
        return Result("empty", "Gemini가 빈 답을 보냈어요.", secs, model)
    return Result("answer", text.strip()[:ANSWER_LIMIT], secs, model)


def ask(who, question, staff, **kw):
    if who == "gemini":
        return ask_gemini(question, **kw)
    cfg = staff.get(who) or {}
    return ask_cli(who, cfg.get("launch") or [], question, cfg.get("model") or "", **kw)


def tool_text(who, r):
    head = {"answer": f"[{NAMES[who]}의 답변]", "empty": "[빈 답변]", "error": "[오류]",
            "timeout": "[시간 초과]", "not_configured": "[설정 필요]"}[r.kind]
    return f"{head}\n{r.text}"


# ------------------------------------------------------------------ 연결 확인 (사용자가 버튼을 눌렀을 때만)

def login_state(who, launch, runner=None):
    """공식 상태 명령으로 로그인 상태만 읽는다. 인증 파일은 열지 않는다."""
    runner = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=15, env=staff_env(),
                                                   encoding="utf-8", errors="replace"))
    try:
        if who == "claude":
            r = runner([*launch, "auth", "status"])
            try:
                st = json.loads(r.stdout or "{}")
            except ValueError:
                st = {}
            if r.returncode == 0 and st.get("loggedIn"):
                method = st.get("authMethod") or ""
                return True, "Claude 구독 계정으로 로그인됨" if method == "claude.ai" else f"로그인됨 ({scrub(method, 40)})"
            return False, "로그인되어 있지 않아요"
        if who == "codex":
            r = runner([*launch, "login", "status"])
            text = ((r.stdout or "") + (r.stderr or "")).strip()
            if r.returncode == 0 and "chatgpt" in text.lower():
                return True, "ChatGPT 계정으로 로그인됨"
            if r.returncode == 0 and text:
                return False, "ChatGPT 계정 로그인이 아니에요 (API 키 로그인은 쓰지 않아요)"
            return False, "로그인되어 있지 않아요"
    except (OSError, subprocess.SubprocessError):
        return False, "상태 명령을 실행하지 못했어요"
    return False, ""


def check(who, launch=None, model="", probe=None, status=None, helper=neo_gemini_helper):
    """팀원 한 명 연결 확인: 실행 파일 경로 · 로그인 상태 · 모델 · 실제 답 또는 실패 종류."""
    prompt = helper.PROBE_PROMPT
    if who == "gemini":
        r = (probe or (lambda q: ask_gemini(q, helper=helper)))(prompt)
        return {"who": who, "name": NAMES[who], "binary": "Google AI Studio API (agy 사용 안 함)",
                "login": "API 키 설정됨" if helper.configured() else "API 키 없음", "logged_in": helper.configured(),
                "model": r.model, "result": r.kind, "reply": r.text}
    if not launch:
        return {"who": who, "name": NAMES[who], "binary": "", "login": "설치되지 않았어요", "logged_in": False,
                "model": model, "result": "error", "reply": f"{NAMES[who]} 명령줄 도구를 찾지 못했어요."}
    ok, login = (status or login_state)(who, launch)
    out = {"who": who, "name": NAMES[who], "binary": str(launch[-1] if len(launch) > 1 else launch[0]),
           "login": login, "logged_in": ok, "model": model or "기본 모델"}
    if not ok:
        return dict(out, result="error", reply="로그인을 먼저 확인해 주세요. 시험 문장은 보내지 않았어요.")
    r = (probe or (lambda q: ask_cli(who, launch, q, model)))(prompt)
    return dict(out, result=r.kind, reply=r.text)


# ------------------------------------------------------------------ MCP (stdio, 줄 단위 JSON-RPC)

def tools_for(staff, conductor):
    out = []
    for who in ("claude", "codex", "gemini"):
        if who == conductor or who not in staff:
            continue
        extra = " (Google AI Studio API로 텍스트만 묻는다)" if who == "gemini" else ""
        out.append({"name": f"ask_{who}",
                    "description": f"팀원 {NAMES[who]}에게 질문 하나를 보내고 답을 받는다{extra}. 파일·폴더는 전달되지 않으니 "
                                   f"필요한 코드나 내용은 question 에 직접 넣는다. 60초 안에 답이 없으면 시간 초과로 돌아온다.",
                    "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}})
    return out


def handle(msg, cfg, asker=ask):
    """MCP 요청 하나 → 답 (알림이면 None)."""
    mid, method = msg.get("id"), msg.get("method", "")
    if mid is None:
        return None
    staff, conductor = cfg.get("staff") or {}, cfg.get("conductor")
    if method == "initialize":
        ver = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
        result = {"protocolVersion": ver, "capabilities": {"tools": {}}, "serverInfo": {"name": "neo_team", "version": "1.0"}}
    elif method == "tools/list":
        result = {"tools": tools_for(staff, conductor)}
    elif method == "tools/call":
        p = msg.get("params") or {}
        name = str(p.get("name") or "")
        who = name[4:] if name.startswith("ask_") else ""
        question = str((p.get("arguments") or {}).get("question") or "").strip()
        if who not in NAMES or who == conductor or who not in staff:
            result = {"content": [{"type": "text", "text": "[오류] 이 팀원은 지금 팀에 없어요."}], "isError": True}
        elif not question:
            result = {"content": [{"type": "text", "text": "[오류] question 이 비어 있어요."}], "isError": True}
        else:
            r = asker(who, question, staff)
            result = {"content": [{"type": "text", "text": tool_text(who, r)}], "isError": r.kind in ("error", "timeout")}
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"지원하지 않는 요청: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def read_key_file(path):
    """NEO가 넘긴 Gemini 키 파일을 한 번 읽고 바로 지운다 (이 프로세스 안에서만 쓴다)."""
    try:
        key = Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if key:
        os.environ["GEMINI_API_KEY"] = key


def parse_args(argv):
    cfg, key_file, i = {}, None, 0
    while i < len(argv):
        if argv[i] == "--config" and i + 1 < len(argv):
            cfg = json.loads(argv[i + 1])
            i += 2
        elif argv[i] == "--key-file" and i + 1 < len(argv):
            key_file = argv[i + 1]
            i += 2
        else:
            i += 1
    return cfg, key_file


def main(argv=None):
    cfg, key_file = parse_args(sys.argv[1:] if argv is None else argv)
    if key_file:
        read_key_file(key_file)
    for stream in (sys.stdin, sys.stdout):          # 윈도우 기본 인코딩(cp949 등) 대신 MCP 표준인 UTF-8
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        out = handle(msg, cfg)
        if out is not None:
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
