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


def main():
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
        for _ in range(80):
            if alive():
                break
            time.sleep(0.25)
    try:
        import webview
        webview.create_window("NEO", URL, width=1280, height=840, min_size=(760, 560), background_color="#5E5CE6")
        webview.start()
    except ImportError:
        import webbrowser
        webbrowser.open(URL)
        try:
            while proc and proc.poll() is None:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    finally:
        if proc and proc.poll() is None:
            proc.terminate()


if __name__ == "__main__":
    main()
