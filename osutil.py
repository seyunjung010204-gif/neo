"""맥·윈도우 공통 처리 (파일 열기, 브라우저 열기, 클립보드, 실행 파일 찾기)."""
import os, shutil, subprocess, sys, webbrowser
from pathlib import Path

WIN = sys.platform.startswith("win")
MAC = sys.platform == "darwin"
HOME = Path.home()
APP = Path(__file__).resolve().parent
# 사용자 데이터(설정·대화·로그인 정보)가 저장되는 곳. 배포판은 실행기가 NEO_DATA 를 사용자 폴더로 정해 준다.
DATA = Path(os.environ.get("NEO_DATA") or APP)
DATA.mkdir(parents=True, exist_ok=True)


def open_url(url):
    webbrowser.open(url)


def open_path(path, reveal=False):
    p = str(path)
    if WIN:
        if reveal:
            subprocess.Popen(["explorer", "/select,", p])
        else:
            os.startfile(p)  # noqa
    elif MAC:
        subprocess.Popen(["open", "-R", p] if reveal else ["open", p])
    else:
        subprocess.Popen(["xdg-open", str(Path(p).parent) if reveal else p])


def copy_clipboard(text):
    try:
        if WIN:
            subprocess.run(["clip"], input=text.encode("utf-16le"), check=False)
        elif MAC:
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=False)
        else:
            subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode("utf-8"), check=False)
    except Exception:
        pass


def extra_paths():
    if WIN:
        a = os.environ.get("APPDATA", "")
        la = os.environ.get("LOCALAPPDATA", "")
        return [str(HOME / ".local" / "bin"), os.path.join(a, "npm"), os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "nodejs"),
                os.path.join(la, "Programs", "Ollama"),
                os.path.join(la, "Microsoft", "WinGet", "Links"), r"C:\Program Files\GitHub CLI", r"C:\Program Files\Git\cmd"]
    return [str(HOME / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]


def env_path(env=None):
    e = dict(env or os.environ)
    e["PATH"] = os.pathsep.join(extra_paths() + [e.get("PATH", "")])
    return e


def which(name, *more):
    """PATH와 흔한 설치 위치에서 실행 파일을 찾는다 (윈도우는 .cmd/.exe 도)."""
    found = shutil.which(name, path=env_path()["PATH"])
    if found and WIN and not os.path.splitext(found)[1]:
        # npm 은 확장자 없는 sh 스크립트도 함께 둔다 — 윈도우에서 실행되는 .cmd/.exe 를 고른다
        for ext in (".cmd", ".exe", ".bat"):
            if os.path.exists(found + ext):
                return found + ext
    if found:
        return found
    for m in more:
        if m and os.path.exists(m):
            return m
    return None
