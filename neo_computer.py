"""NEO 컴퓨터 사용 — AI가 화면을 보고 마우스·키보드로 앱을 다루는 도구 (MCP stdio 서버, 표준 라이브러리만).

설정 → 컴퓨터 사용에서 켠 경우에만 AI에게 주어진다.
- 거부된 앱(설정에서 추가)이 맨 앞에 있으면 클릭·입력·키를 거부하고, 그 앱은 열지도 않는다.
- 'Claude가 완료되면 앱 숨기기 해제'처럼, 작업 중 숨긴 앱은 이 도구가 끝날 때 다시 보이게 한다(설정에서 켠 경우).
맥: 처음 쓸 때 시스템 설정 → 개인정보 보호 및 보안 → 손쉬운 사용·화면 기록에서 NEO(또는 Python)를 허용해야 한다.

실행: python neo_computer.py <데이터 폴더>
"""
import ctypes, json, os, re, subprocess, sys, time
from pathlib import Path

WIN = sys.platform.startswith("win")
MAC = sys.platform == "darwin"
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / ".neo"
WORK = Path.cwd()
HIDDEN = []


def prefs():
    try:
        return json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def run(cmd, inp=None, timeout=20):
    return subprocess.run(cmd, input=inp, capture_output=True, text=True, timeout=timeout,
                          creationflags=0x08000000 if WIN else 0).stdout.strip()


def osa(script):
    return run(["osascript", "-e", script], timeout=10)


# ------------------------------------------------------------------ 맨 앞 앱 · 거부 목록
def front_app():
    if MAC:                       # 권한 없이 읽힌다
        out = run(["lsappinfo", "info", "-only", "name", run(["lsappinfo", "front"])], timeout=5)
        m = re.search(r'"(?:LSDisplayName|name)"\s*=\s*"([^"]*)"', out) or re.match(r'\s*"([^"]*)"', out)
        return m.group(1) if m else ""
    if WIN:
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
        h = k.OpenProcess(0x1000, False, pid.value)
        buf, n = ctypes.create_unicode_buffer(512), ctypes.c_ulong(512)
        ok = h and k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        if h:
            k.CloseHandle(h)
        return Path(buf.value).stem if ok else ""
    return ""


def denied(name):
    name = (name or "").lower()
    return any(d and (d.lower() in name or name in d.lower()) for d in (prefs().get("cu_denied") or []) if name)


def guard():
    if not prefs().get("cu_on"):
        raise RuntimeError("설정 → 컴퓨터 사용이 꺼져 있어요")
    a = front_app()
    if denied(a):
        raise RuntimeError(f"‘{a}’은(는) 사용자가 거부한 앱이라 다룰 수 없어요")
    return a


# ------------------------------------------------------------------ 화면
def screen_size():
    if MAC:
        cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")

        class R(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("w", ctypes.c_double), ("h", ctypes.c_double)]
        cg.CGMainDisplayID.restype = ctypes.c_uint32
        cg.CGDisplayBounds.restype = R
        cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]
        r = cg.CGDisplayBounds(cg.CGMainDisplayID())
        return int(r.w), int(r.h)
    if WIN:
        ctypes.windll.user32.SetProcessDPIAware()
        return ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    return 0, 0


def capture_to(f, max_w=0):
    """화면 전체를 f(png)로 저장. NEO 화면 공유(Nexus 세 AI가 같은 화면 보기)도 이걸 쓴다."""
    f = Path(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    w, h = screen_size()
    if max_w and w > max_w:
        w = max_w
    if MAC:
        run(["screencapture", "-x", "-C", str(f)])
        if w:
            run(["sips", "--resampleWidth", str(w), str(f)])
    elif WIN:
        ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
              "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
              "$g=[System.Drawing.Graphics]::FromImage($i);$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
              f"$i.Save('{f}',[System.Drawing.Imaging.ImageFormat]::Png)")
        run(["powershell", "-NoProfile", "-Command", ps])
    return f.exists()


def screenshot(name=None):
    out = WORK / ".neo" / "screens"
    out.mkdir(parents=True, exist_ok=True)
    f = out / (re.sub(r"[^\w.-]", "_", name or "") or time.strftime("screen-%H%M%S.png"))
    if f.suffix.lower() != ".png":
        f = f.with_suffix(".png")
    capture_to(f)
    w, h = screen_size()
    if not f.exists():
        raise RuntimeError("화면을 찍지 못했어요 (맥: 시스템 설정 → 개인정보 보호 및 보안 → 화면 기록에서 허용)")
    return f"화면을 저장했어요: {f}\n크기 {w}×{h} (클릭 좌표도 이 크기 기준) · 맨 앞 앱: {front_app()}\n이 이미지 파일을 열어 보고 좌표를 정하세요."


# ------------------------------------------------------------------ 마우스
def click(x, y, button="left", double=False):
    if MAC:
        cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

        class P(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
        cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
        cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, P, ctypes.c_uint32]
        cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        cg.CGEventSetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int64]
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        right = button == "right"
        down, up, b = (3, 4, 1) if right else (1, 2, 0)
        p = P(float(x), float(y))

        def post(t, n=1):
            e = cg.CGEventCreateMouseEvent(None, t, p, b)
            cg.CGEventSetIntegerValueField(e, 1, n)       # click state (더블클릭)
            cg.CGEventPost(0, e)
            cf.CFRelease(e)
        post(5)
        time.sleep(.05)
        for n in ((1, 2) if double else (1,)):
            post(down, n)
            post(up, n)
            time.sleep(.06)
        return
    if WIN:
        u = ctypes.windll.user32
        u.SetProcessDPIAware()
        u.SetCursorPos(int(x), int(y))
        d, up = (0x0008, 0x0010) if button == "right" else (0x0002, 0x0004)
        for _ in range(2 if double else 1):
            u.mouse_event(d, 0, 0, 0, 0)
            u.mouse_event(up, 0, 0, 0, 0)
            time.sleep(.06)


def scroll(direction, amount=5):
    n = int(amount) * (1 if direction == "up" else -1)
    if MAC:
        cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cg.CGEventCreateScrollWheelEvent.restype = ctypes.c_void_p
        cg.CGEventCreateScrollWheelEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32]
        cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        cg.CGEventPost(0, cg.CGEventCreateScrollWheelEvent(None, 1, 1, n))
    elif WIN:
        ctypes.windll.user32.mouse_event(0x0800, 0, 0, n * 120, 0)


# ------------------------------------------------------------------ 키보드
MAC_KEYS = {"enter": 36, "return": 36, "tab": 48, "escape": 53, "esc": 53, "backspace": 51, "delete": 117, "space": 49,
            "left": 123, "right": 124, "down": 125, "up": 126, "home": 115, "end": 119, "pageup": 116, "pagedown": 121}
WIN_KEYS = {"enter": "{ENTER}", "return": "{ENTER}", "tab": "{TAB}", "escape": "{ESC}", "esc": "{ESC}", "backspace": "{BACKSPACE}",
            "delete": "{DELETE}", "space": " ", "left": "{LEFT}", "right": "{RIGHT}", "down": "{DOWN}", "up": "{UP}", "home": "{HOME}",
            "end": "{END}", "pageup": "{PGUP}", "pagedown": "{PGDN}"}


def type_text(text):
    if MAC:                       # 한글도 정확히: 클립보드로 붙여 넣고, 원래 클립보드를 되돌린다
        old = run(["pbpaste"])
        run(["pbcopy"], inp=text)
        osa('tell application "System Events" to keystroke "v" using command down')
        time.sleep(.15)
        run(["pbcopy"], inp=old)
    elif WIN:
        class KI(ctypes.Structure):
            _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_void_p)]

        class INP(ctypes.Structure):
            _fields_ = [("type", ctypes.c_ulong), ("ki", KI), ("pad", ctypes.c_byte * 8)]
        for ch in text:
            for fl in (0x0004, 0x0004 | 0x0002):      # KEYEVENTF_UNICODE (+ KEYUP)
                i = INP(1, KI(0, ord(ch), fl, 0, None))
                ctypes.windll.user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(i))


def press(combo):
    parts = [p.strip().lower() for p in re.split(r"[+\-]", combo) if p.strip()]
    key, mods = parts[-1], parts[:-1]
    if MAC:
        m = {"cmd": "command down", "command": "command down", "ctrl": "control down", "control": "control down",
             "alt": "option down", "option": "option down", "shift": "shift down"}
        using = [m[x] for x in mods if x in m]
        u = (" using {" + ", ".join(using) + "}") if using else ""
        if key in MAC_KEYS:
            osa(f'tell application "System Events" to key code {MAC_KEYS[key]}{u}')
        else:
            osa(f'tell application "System Events" to keystroke "{key[:1]}"{u}')
    elif WIN:
        m = {"ctrl": "^", "control": "^", "alt": "%", "shift": "+", "cmd": "^", "win": "^"}
        s = "".join(m.get(x, "") for x in mods) + WIN_KEYS.get(key, key[:1])
        run(["powershell", "-NoProfile", "-Command", f"Add-Type -AssemblyName System.Windows.Forms;[System.Windows.Forms.SendKeys]::SendWait('{s}')"])


# ------------------------------------------------------------------ 앱
def open_app(name):
    if denied(name):
        raise RuntimeError(f"‘{name}’은(는) 사용자가 거부한 앱이에요")
    if MAC:
        r = subprocess.run(["open", "-a", name], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"‘{name}’ 앱을 찾지 못했어요")
    elif WIN:
        subprocess.run(["cmd", "/c", "start", "", name], creationflags=0x08000000)
    time.sleep(1.2)
    return f"‘{name}’을(를) 열었어요. 맨 앞 앱: {front_app()}"


def hide_others():
    if not MAC:
        return "윈도우에서는 지원하지 않아요"
    me = front_app()
    names = osa('tell application "System Events" to get name of every application process whose visible is true and frontmost is false')
    for n in [x.strip() for x in names.split(",") if x.strip()]:
        osa(f'tell application "System Events" to set visible of application process "{n}" to false')
        HIDDEN.append(n)
    return f"‘{me}’ 말고 다른 앱 {len(HIDDEN)}개를 숨겼어요"


def restore():
    if HIDDEN and prefs().get("cu_restore", True) and MAC:
        for n in HIDDEN:
            osa(f'tell application "System Events" to set visible of application process "{n}" to true')


RULE = " 결제·구매·송금, 메시지·메일 보내기, 게시글 올리기, 계정·보안 설정 바꾸기, 비밀번호·카드번호 입력, 파일 영구 삭제는 하지 않는다."
TOOLS = [
    {"name": "computer_screenshot", "description": "컴퓨터 화면 전체를 png로 저장하고 경로·크기·맨 앞 앱을 알려 준다. 저장된 이미지를 열어 보고 클릭 좌표를 정한다.",
     "inputSchema": {"type": "object", "properties": {"filename": {"type": "string"}}}},
    {"name": "computer_click", "description": "화면 좌표(스크린샷 크기 기준)를 클릭한다. button=left|right, double=true면 더블클릭." + RULE,
     "inputSchema": {"type": "object", "properties": {"x": {"type": "number"}, "y": {"type": "number"}, "button": {"type": "string"}, "double": {"type": "boolean"}}, "required": ["x", "y"]}},
    {"name": "computer_type", "description": "지금 커서가 있는 곳에 글을 입력한다 (한글 가능)." + RULE,
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "computer_key", "description": "키·단축키를 누른다. 예: enter, tab, escape, cmd+c, ctrl+shift+t, up, down." + RULE,
     "inputSchema": {"type": "object", "properties": {"keys": {"type": "string"}}, "required": ["keys"]}},
    {"name": "computer_scroll", "description": "마우스 위치에서 위(up)·아래(down)로 스크롤한다.",
     "inputSchema": {"type": "object", "properties": {"direction": {"type": "string", "enum": ["up", "down"]}, "amount": {"type": "number"}}}},
    {"name": "computer_open_app", "description": "앱을 이름으로 열고 맨 앞으로 가져온다 (예: Safari, Finder, Notes, 메모).",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "computer_hide_others", "description": "맨 앞 앱만 남기고 다른 앱 창을 숨긴다 (맥). 설정에 따라 작업이 끝나면 다시 보이게 한다.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def do(name, a):
    if name == "computer_screenshot":
        if not prefs().get("cu_on"):
            raise RuntimeError("설정 → 컴퓨터 사용이 꺼져 있어요")
        return screenshot(a.get("filename"))
    if name == "computer_open_app":
        if not prefs().get("cu_on"):
            raise RuntimeError("설정 → 컴퓨터 사용이 꺼져 있어요")
        return open_app(str(a.get("name", "")))
    app = guard()
    if name == "computer_click":
        click(a.get("x", 0), a.get("y", 0), a.get("button") or "left", bool(a.get("double")))
        time.sleep(.4)
        return f"({a.get('x')}, {a.get('y')})를 클릭했어요 · 맨 앞 앱: {front_app()}"
    if name == "computer_type":
        type_text(str(a.get("text", "")))
        return f"‘{app}’에 입력했어요"
    if name == "computer_key":
        press(str(a.get("keys", "")))
        return f"{a.get('keys')}를 눌렀어요 · 맨 앞 앱: {front_app()}"
    if name == "computer_scroll":
        scroll(a.get("direction") or "down", a.get("amount") or 5)
        return "스크롤했어요"
    if name == "computer_hide_others":
        return hide_others()
    raise RuntimeError(f"모르는 도구: {name}")


def reply(mid, result=None, error=None):
    m = {"jsonrpc": "2.0", "id": mid}
    if error:
        m["error"] = {"code": -32000, "message": error}
    else:
        m["result"] = result
    sys.stdout.write(json.dumps(m, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    try:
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
                continue
            if method == "initialize":
                ver = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
                reply(mid, {"protocolVersion": ver, "capabilities": {"tools": {}}, "serverInfo": {"name": "neo_computer", "version": "1.0"}})
            elif method == "tools/list":
                reply(mid, {"tools": TOOLS})
            elif method == "tools/call":
                p = msg.get("params") or {}
                try:
                    reply(mid, {"content": [{"type": "text", "text": do(p.get("name"), p.get("arguments") or {})}]})
                except Exception as e:
                    reply(mid, {"content": [{"type": "text", "text": f"[실패] {e}"}], "isError": True})
            elif method == "ping":
                reply(mid, {})
            else:
                reply(mid, error=f"지원하지 않는 요청: {method}")
    finally:
        restore()


if __name__ == "__main__":
    main()
