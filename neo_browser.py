"""NEO 에이전트 브라우저 — Claude·GPT(Codex)가 함께 쓰는 브라우저 조작 도구 (MCP stdio 서버).

추가 설치 없이 표준 라이브러리만 쓴다: 컴퓨터에 있는 Chrome/Edge/Brave 를 NEO 전용 프로필로 띄우고
Chrome 원격 디버깅 프로토콜(CDP, WebSocket)로 조작한다. 사용자의 평소 Chrome 프로필·로그인은 건드리지 않는다.
여러 AI가 동시에 써도 되도록 AI마다 자기 탭을 하나씩 쓴다.

실행: python neo_browser.py <데이터 폴더>   (Claude --mcp-config / Codex -c mcp_servers.* 로 띄운다)
"""
import base64, json, os, random, re, shutil, socket, struct, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

WIN = sys.platform.startswith("win")
MAC = sys.platform == "darwin"
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / ".neo"
PROFILE = DATA / "browser_profile"
WORK = Path.cwd()

def prefs():
    try:
        return json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def site_ok(url):
    """설정 → 브라우저·사이트 권한: 기본값(허용/차단)과 사이트별 규칙으로 이 주소를 열어도 되는지."""
    if not re.match(r"^https?://", url or "", re.I):
        return True
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    st = prefs()
    rules = {str(k).lower().lstrip("*.").strip(): v for k, v in (st.get("site_rules") or {}).items()}
    for d in sorted(rules, key=len, reverse=True):
        if host == d or host.endswith("." + d):
            return rules[d] != "block"
    return st.get("site_default", "allow") != "block"


# ------------------------------------------------------------------ 브라우저 찾기 · 띄우기
def find_browser():
    c = []
    if MAC:
        for app, exe in [("Google Chrome", "Google Chrome"), ("Microsoft Edge", "Microsoft Edge"), ("Brave Browser", "Brave Browser"),
                         ("Chromium", "Chromium")]:
            c += [f"/Applications/{app}.app/Contents/MacOS/{exe}", str(Path.home() / f"Applications/{app}.app/Contents/MacOS/{exe}")]
    elif WIN:
        for base in [os.environ.get("PROGRAMFILES", r"C:\Program Files"), os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                     os.environ.get("LOCALAPPDATA", "")]:
            c += [os.path.join(base, r"Google\Chrome\Application\chrome.exe"), os.path.join(base, r"Microsoft\Edge\Application\msedge.exe"),
                  os.path.join(base, r"BraveSoftware\Brave-Browser\Application\brave.exe")]
    else:
        c += [shutil.which(n) or "" for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")]
    want = {"chrome": "chrome", "edge": "edge", "brave": "brave"}.get(prefs().get("browser_pref", ""), "")
    if want:
        c.sort(key=lambda p: 0 if want in p.lower() else 1)
    return next((p for p in c if p and os.path.exists(p)), None)


def _http(port, path, method="GET", timeout=3):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read() or b"{}")


def _port():
    """이미 떠 있는 NEO 브라우저가 있으면 그 포트를 쓴다."""
    try:
        port = int((PROFILE / "DevToolsActivePort").read_text(encoding="utf-8").split()[0])
        _http(port, "/json/version", timeout=1)
        return port
    except Exception:
        return None


def ensure_browser():
    port = _port()
    if port:
        return port
    exe = find_browser()
    if not exe:
        raise RuntimeError("Chrome·Edge·Brave 중 하나가 설치되어 있어야 브라우저 작업을 할 수 있어요")
    PROFILE.mkdir(parents=True, exist_ok=True)
    try:
        (PROFILE / "DevToolsActivePort").unlink()
    except OSError:
        pass
    args = [exe, "--remote-debugging-port=0", f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
            "--remote-allow-origins=*", "--window-size=1280,900", "about:blank"]
    kw = {"creationflags": 0x00000008 | 0x00000200} if WIN else {"start_new_session": True}
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **kw)
    for _ in range(100):
        time.sleep(0.15)
        port = _port()
        if port:
            return port
    raise RuntimeError("브라우저를 띄우지 못했어요")


# ------------------------------------------------------------------ 아주 작은 WebSocket 클라이언트 (CDP 용)
class WS:
    def __init__(self, url):
        u = urllib.parse.urlparse(url)
        self.s = socket.create_connection((u.hostname, u.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            ch = self.s.recv(1)
            if not ch:
                raise RuntimeError("브라우저 연결이 끊겼어요")
            head += ch
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise RuntimeError("브라우저 연결 실패: " + head.split(b"\r\n")[0].decode(errors="ignore"))
        self.buf = b""

    def send(self, text):
        data = text.encode()
        n = len(data)
        hdr = bytes([0x81])
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        while len(self.buf) < n:
            ch = self.s.recv(65536)
            if not ch:
                raise RuntimeError("브라우저 연결이 끊겼어요")
            self.buf += ch
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        msg = b""
        while True:
            b1, b2 = self._read(2)
            op, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 8:
                raise RuntimeError("브라우저 탭이 닫혔어요")
            if op == 9:                       # ping → pong
                continue
            msg += data
            if b1 & 0x80:
                return msg.decode(errors="replace")


class Tab:
    """이 AI 전용 탭 하나."""
    def __init__(self):
        self.port = ensure_browser()
        t = _http(self.port, "/json/new?about:blank", method="PUT")
        self.id = t["id"]
        self.ws = WS(t["webSocketDebuggerUrl"])
        self.n = 0
        self.call("Page.enable")
        self.call("Runtime.enable")

    def call(self, method, params=None, timeout=30):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            m = json.loads(self.ws.recv())
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(m["error"].get("message", "CDP 오류"))
                return m.get("result", {})
        raise RuntimeError(f"{method} 시간 초과")

    def js(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if r.get("exceptionDetails"):
            raise RuntimeError("페이지 스크립트 오류: " + str(r["exceptionDetails"].get("text", ""))[:200])
        return (r.get("result") or {}).get("value")

    def wait_ready(self, t=15):
        end = time.time() + t
        time.sleep(0.4)
        while time.time() < end:
            try:
                if self.js("document.readyState") == "complete":
                    break
            except Exception:
                pass
            time.sleep(0.3)
        time.sleep(0.5)

    def close(self):
        try:
            _http(self.port, f"/json/close/{self.id}")
        except Exception:
            pass


SNAPSHOT_JS = r"""(() => {
  const sel = 'a[href],button,input,textarea,select,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=option],[contenteditable=true],[onclick]';
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && r.bottom > -50 && r.top < innerHeight + 1500; };
  let i = 0; const items = [];
  document.querySelectorAll('[data-neo-ref]').forEach(e => e.removeAttribute('data-neo-ref'));
  for (const e of document.querySelectorAll(sel)) {
    if (!vis(e) || items.length >= 150) continue;
    const ref = String(++i); e.setAttribute('data-neo-ref', ref);
    const tag = e.tagName.toLowerCase(), type = e.getAttribute('type') || '';
    let name = (e.getAttribute('aria-label') || e.innerText || e.value || e.getAttribute('placeholder') || e.getAttribute('title') || e.getAttribute('alt') || '').trim().replace(/\s+/g, ' ').slice(0, 80);
    if (tag === 'a' && !name) name = (e.getAttribute('href') || '').slice(0, 80);
    items.push(`[${ref}] ${tag}${type ? '(' + type + ')' : ''} ${JSON.stringify(name)}${tag === 'a' ? ' → ' + (e.getAttribute('href') || '').slice(0, 100) : ''}`);
  }
  const text = (document.body ? document.body.innerText : '').replace(/\n{3,}/g, '\n\n').slice(0, 7000);
  return {title: document.title, url: location.href, items, text};
})()"""

TAB = None


def tab():
    global TAB
    if TAB is None:
        TAB = Tab()
    return TAB


BLOCK = re.compile(r"^(file|chrome|edge|brave|about|javascript|data|view-source):", re.I)


def snapshot(short=False):
    s = tab().js(SNAPSHOT_JS) or {}
    if not site_ok(s.get("url", "")):
        tab().call("Page.navigate", {"url": "about:blank"})
        raise RuntimeError("사용자가 설정에서 막아 둔 사이트로 이동해서 닫았어요 (설정 → 브라우저 · 사이트 권한)")
    out = f"제목: {s.get('title', '')}\n주소: {s.get('url', '')}\n\n[누를 수 있는 것·입력칸 — 번호(ref)로 조작]\n" + "\n".join(s.get("items") or ["(없음)"])
    if not short:
        out += "\n\n[페이지 글]\n" + (s.get("text") or "")
    return out


def do(name, a):
    t = tab()
    if name == "browser_open":
        url = (a.get("url") or "").strip()
        if not url:
            raise RuntimeError("url 이 필요해요")
        local = None
        if url.lower().startswith("file:") or (not re.match(r"^[a-z]+://", url, re.I) and (url.startswith("/") or re.match(r"^[A-Za-z]:\\", url) or (WORK / url).exists())):
            raw = urllib.parse.unquote(re.sub(r"^file:/*", "/" if not WIN else "", url))
            local = Path(raw) if Path(raw).is_absolute() else (WORK / raw)
            try:
                local.resolve().relative_to(WORK.resolve())
            except ValueError:
                raise RuntimeError("작업 폴더 안의 파일만 열 수 있어요")
            if not local.exists():
                raise RuntimeError(f"파일이 없어요: {local}")
            url = local.resolve().as_uri()
        elif BLOCK.match(url):
            raise RuntimeError("이 주소는 열 수 없어요 (웹 주소나 작업 폴더의 파일만 가능)")
        elif not re.match(r"^https?://", url, re.I):
            url = "https://" + url
        if not site_ok(url):
            raise RuntimeError("사용자가 설정에서 이 사이트를 막아 두었어요 (설정 → 브라우저 · 사이트 권한)")
        t.call("Page.navigate", {"url": url})
        t.wait_ready()
        return snapshot()
    if name == "browser_snapshot":
        return snapshot()
    if name == "browser_click":
        ref = str(a.get("ref", "")).strip()
        ok = t.js(f"""(() => {{ const e = document.querySelector('[data-neo-ref="{int(ref)}"]'); if (!e) return false;
            e.scrollIntoView({{block:'center'}}); e.click(); return true; }})()""")
        if not ok:
            raise RuntimeError(f"[{ref}] 요소를 찾지 못했어요 — browser_snapshot 으로 번호를 다시 확인하세요")
        t.wait_ready(8)
        return "눌렀어요.\n\n" + snapshot(short=True)
    if name == "browser_type":
        ref, text = int(str(a.get("ref", "0"))), str(a.get("text", ""))
        ok = t.js(f"""(() => {{ const e = document.querySelector('[data-neo-ref="{ref}"]'); if (!e) return false;
            e.scrollIntoView({{block:'center'}}); e.focus();
            if (e.isContentEditable) {{ e.textContent = ''; return true; }}
            const p = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
            const d = Object.getOwnPropertyDescriptor(p, 'value'); d && d.set ? d.set.call(e, '') : (e.value = '');
            e.dispatchEvent(new Event('input', {{bubbles:true}})); return true; }})()""")
        if not ok:
            raise RuntimeError(f"[{ref}] 입력칸을 찾지 못했어요 — browser_snapshot 으로 번호를 다시 확인하세요")
        t.call("Input.insertText", {"text": text})
        t.js(f"""(() => {{ const e = document.querySelector('[data-neo-ref="{ref}"]'); e && e.dispatchEvent(new Event('change', {{bubbles:true}})); }})()""")
        if a.get("submit"):
            _key(t, "Enter")
            t.wait_ready(8)
            return "입력하고 Enter 를 눌렀어요.\n\n" + snapshot(short=True)
        return "입력했어요."
    if name == "browser_press":
        _key(t, str(a.get("key", "Enter")))
        t.wait_ready(5)
        return "눌렀어요.\n\n" + snapshot(short=True)
    if name == "browser_scroll":
        dy = {"down": 700, "up": -700}.get(a.get("direction", "down"), 700)
        t.js(f"window.scrollBy(0, {dy})")
        time.sleep(0.4)
        return snapshot()
    if name == "browser_back":
        t.js("history.back()")
        t.wait_ready(8)
        return snapshot(short=True)
    if name == "browser_screenshot":
        fn = re.sub(r"[^\w.-]", "_", a.get("filename") or f"screenshot_{int(time.time())}.png")
        if not fn.lower().endswith(".png"):
            fn += ".png"
        r = t.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": bool(a.get("full_page"))})
        p = WORK / fn
        p.write_bytes(base64.b64decode(r["data"]))
        return f"화면을 저장했어요: {p}"
    raise RuntimeError(f"모르는 도구: {name}")


KEYS = {"Enter": (13, "\r"), "Tab": (9, "\t"), "Escape": (27, ""), "Backspace": (8, ""), "ArrowDown": (40, ""), "ArrowUp": (38, ""),
        "ArrowLeft": (37, ""), "ArrowRight": (39, ""), "PageDown": (34, ""), "PageUp": (33, ""), "Space": (32, " ")}


def _key(t, key):
    code, txt = KEYS.get(key, (0, ""))
    base = {"key": "Enter" if key == "Enter" else key, "code": key, "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code}
    t.call("Input.dispatchKeyEvent", dict(base, type="keyDown", **({"text": txt} if txt else {})))
    t.call("Input.dispatchKeyEvent", dict(base, type="keyUp"))


RULE = " 결제·구매·송금, 메시지·메일 보내기, 게시글 올리기, 계정·보안 설정 바꾸기, 비밀번호·카드번호 입력은 하지 않는다."
TOOLS = [
    {"name": "browser_open", "description": "웹 페이지를 연다 (NEO 전용 브라우저 창). 작업 폴더 안의 html 파일 경로도 열 수 있다 (만든 웹페이지 확인). 페이지 글과 누를 수 있는 요소 목록(번호)을 돌려준다." + RULE,
     "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "browser_snapshot", "description": "지금 페이지의 글과 누를 수 있는 요소 목록(번호)을 다시 읽는다.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "browser_click", "description": "번호(ref)의 요소를 누른다 (링크·버튼·탭 등)." + RULE,
     "inputSchema": {"type": "object", "properties": {"ref": {"type": "string"}}, "required": ["ref"]}},
    {"name": "browser_type", "description": "번호(ref)의 입력칸에 글을 넣는다. submit=true 면 Enter 까지 누른다 (검색 등)." + RULE,
     "inputSchema": {"type": "object", "properties": {"ref": {"type": "string"}, "text": {"type": "string"}, "submit": {"type": "boolean"}},
                     "required": ["ref", "text"]}},
    {"name": "browser_press", "description": "키를 누른다: Enter, Tab, Escape, Backspace, ArrowDown/Up/Left/Right, PageDown/PageUp, Space",
     "inputSchema": {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]}},
    {"name": "browser_scroll", "description": "페이지를 위(up)·아래(down)로 스크롤하고 다시 읽는다.",
     "inputSchema": {"type": "object", "properties": {"direction": {"type": "string", "enum": ["up", "down"]}}}},
    {"name": "browser_back", "description": "뒤로 가기.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "browser_screenshot", "description": "지금 화면을 작업 폴더에 png 로 저장한다 (직접 열어 눈으로 확인할 때, 만든 웹페이지 검사할 때).",
     "inputSchema": {"type": "object", "properties": {"filename": {"type": "string"}, "full_page": {"type": "boolean"}}}},
]


# ------------------------------------------------------------------ MCP (stdio, 줄 단위 JSON-RPC)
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
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        mid, method = msg.get("id"), msg.get("method", "")
        if mid is None:
            continue                       # 알림(notification)은 답하지 않는다
        if method == "initialize":
            ver = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
            reply(mid, {"protocolVersion": ver, "capabilities": {"tools": {}},
                        "serverInfo": {"name": "neo_browser", "version": "1.0"}})
        elif method == "tools/list":
            reply(mid, {"tools": TOOLS})
        elif method == "tools/call":
            p = msg.get("params") or {}
            try:
                text = do(p.get("name"), p.get("arguments") or {})
                reply(mid, {"content": [{"type": "text", "text": text}]})
            except Exception as e:
                reply(mid, {"content": [{"type": "text", "text": f"[실패] {e}"}], "isError": True})
        elif method == "ping":
            reply(mid, {})
        else:
            reply(mid, error=f"지원하지 않는 요청: {method}")
    if TAB:
        TAB.close()


if __name__ == "__main__":
    main()
