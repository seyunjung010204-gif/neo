"""NEO 데스크톱 실행기 (윈도우·리눅스, 맥 개발용).

서버(server.py)를 내장 파이썬으로 켜고, 운영체제 기본 웹뷰(윈도우는 WebView2) 창에 띄운다.
창을 닫으면 서버도 끈다. 사용자 데이터는 %APPDATA%\\NEO (윈도우) 에 저장한다.
"""
import os, subprocess, sys, time, urllib.request
from pathlib import Path

APPDIR = Path(__file__).resolve().parent
PORT = int(os.environ.get("LOCAL_CLAUDE_PORT", "8787"))
URL = f"http://localhost:{PORT}/"


def data_dir():
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home()) / "NEO"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "NEO"
    else:
        base = Path.home() / ".neo"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _ver(d):
    try:
        import re
        return tuple(int(x) for x in re.findall(r"\d+", (Path(d) / "VERSION").read_text())[:3])
    except Exception:
        return (0,)


def code_dir(data):
    """자동 업데이트로 받아 둔 새 버전 코드가 있고 설치된 것보다 새로우면 그것을 쓴다."""
    try:
        cur = (Path(data) / "app_versions" / "current").read_text().strip()
        d = Path(data) / "app_versions" / cur
        if (d / "server.py").exists() and _ver(d) > _ver(APPDIR):
            return d
    except Exception:
        pass
    return APPDIR


def alive():
    try:
        urllib.request.urlopen(URL + "api/net", timeout=1)
        return True
    except Exception:
        return False


def running_version():
    """이미 떠 있는 NEO 서버의 버전 (옛 서버는 이 주소가 없어서 (0,))."""
    try:
        import json, re
        j = json.loads(urllib.request.urlopen(URL + "api/version", timeout=2).read())
        return tuple(int(x) for x in re.findall(r"\d+", j.get("version", ""))[:3]), j.get("pid")
    except Exception:
        return (0,), None


def kill_port(pid=None):
    """옛 버전 서버가 남아 있으면 끈다 (업데이트 뒤에도 옛 서버를 계속 쓰는 문제 방지)."""
    pids = {int(pid)} if pid else set()
    if not pids and sys.platform.startswith("win"):
        try:
            out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, creationflags=0x08000000).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[1].endswith(f":{PORT}") and parts[3].upper() == "LISTENING":
                    pids.add(int(parts[4]))
        except Exception:
            pass
    for p in pids:
        try:
            if sys.platform.startswith("win"):
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p)], capture_output=True, creationflags=0x08000000)
            else:
                os.kill(p, 9)
        except Exception:
            pass
    for _ in range(20):
        if not alive():
            return
        time.sleep(0.25)


def windows_dark():
    """윈도우 설정이 다크 모드인지 (앱 화면과 제목줄 색을 맞추려고)."""
    if not sys.platform.startswith("win"):
        return True
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except Exception:
        return True


def style_titlebar(dark):
    """흰 제목줄 대신 앱 화면과 같은 색으로 (윈도우 11: 색 지정, 윈도우 10: 다크 모드)."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        hwnd = 0
        for _ in range(40):
            hwnd = user32.FindWindowW(None, "NEO")
            if hwnd:
                break
            time.sleep(0.1)
        if not hwnd:
            return
        on = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):                       # DWMWA_USE_IMMERSIVE_DARK_MODE (신·구 번호)
            if dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(on), 4) == 0:
                break
        bg = 0x001E1C1C if dark else 0x00FFFFFF      # #1C1C1E (COLORREF 는 BGR 순서)
        fg = 0x00F7F5F5 if dark else 0x001F1D1D
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 35, ctypes.byref(ctypes.c_int(bg)), 4)   # 제목줄 배경
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 36, ctypes.byref(ctypes.c_int(fg)), 4)   # 제목 글자
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 34, ctypes.byref(ctypes.c_int(bg)), 4)   # 테두리
    except Exception:
        pass


def main():
    # 자동 업데이트로 받은 새 버전에 실행기(창 모양 등)도 들어 있으면 그것으로 실행한다 → 다시 설치할 필요 없음
    if not os.environ.get("NEO_SHELL_HANDOFF"):
        code = code_dir(data_dir())
        if code != APPDIR and (code / "neo_desktop.py").exists():
            os.environ["NEO_SHELL_HANDOFF"] = "1"
            try:
                import runpy
                runpy.run_path(str(code / "neo_desktop.py"), run_name="__main__")
                return
            except SystemExit:
                return
            except Exception:
                pass             # 새 실행기에 문제가 있으면 설치된 실행기로 계속
    env = dict(os.environ)
    env.setdefault("NEO_DATA", str(data_dir()))
    env.setdefault("OLLAMA_CONTEXT_LENGTH", "32768")
    env["PYTHONIOENCODING"] = "utf-8"
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    # AI가 실행하는 python 도 내장 파이썬(PPT·PDF 라이브러리 포함)을 쓰게
    env["PATH"] = os.pathsep.join([str(py.parent), str(py.parent / "Scripts"), env.get("PATH", "")])
    proc = None
    if alive():
        rv, pid = running_version()
        if rv < _ver(code_dir(env["NEO_DATA"])):
            kill_port(pid)
    if not alive():
        log = open(Path(env["NEO_DATA"]) / "server.log", "a", encoding="utf-8")
        flags = 0x08000000 if sys.platform.startswith("win") else 0      # 콘솔 창 숨김
        code = code_dir(env["NEO_DATA"])
        proc = subprocess.Popen([str(py), str(code / "server.py")], cwd=str(code), env=env,
                                stdout=log, stderr=log, creationflags=flags)

    def wait_server():
        for _ in range(120):
            if alive():
                return True
            time.sleep(0.25)
        return alive()
    try:
        import webview
        dark = windows_dark()
        sp = Path(__file__).with_name("splash.html")
        html = sp.read_text(encoding="utf-8") if sp.exists() and not alive() else None
        win = webview.create_window("NEO", None if html else URL, html=html, width=1280, height=840, min_size=(760, 560), maximized=True,
                                    background_color="#1C1C1E" if dark else "#FFFFFF")
        if sys.platform.startswith("win"):
            win.events.shown += lambda: style_titlebar(dark)

        def boot():               # 시작 화면(진행률)을 먼저 보여 주고, 서버가 뜨면 NEO 화면으로
            if not html:
                return
            try:
                win.evaluate_js("P(18,'NEO 서버 시작 중')")
            except Exception:
                pass
            wait_server()
            try:
                win.evaluate_js("P(30,'화면 여는 중')")
            except Exception:
                pass
            win.load_url(URL + "?b=30")
        webview.start(boot)
    except ImportError:
        wait_server()
        import webbrowser
        webbrowser.open(URL)
        try:
            while proc and proc.poll() is None:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    finally:
        if proc:          # 이 실행기가 켠 서버는 끈다 (앱 안에서 업데이트해 새로 뜬 서버까지 포트로 찾아서)
            if proc.poll() is None:
                proc.terminate()
            kill_port()


if __name__ == "__main__":
    main()
