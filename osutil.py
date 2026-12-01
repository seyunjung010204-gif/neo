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



if WIN:
    # 안전망: 창 옵션 없이 실행되는 모든 하위 프로그램은 기본으로 창을 띄우지 않는다 (다시 시작할 때 cmd 창 깜빡임 방지)
    _popen_init = subprocess.Popen.__init__
    def _quiet_init(self, *a, **kw):
        if not kw.get("creationflags") and "startupinfo" not in kw:
            kw["creationflags"] = 0x08000000                 # CREATE_NO_WINDOW
        _popen_init(self, *a, **kw)
    if not getattr(subprocess.Popen, "_neo_quiet", False):
        subprocess.Popen.__init__ = _quiet_init
        subprocess.Popen._neo_quiet = True


def no_window(console=False):
    """윈도우에서 프로그램을 창 없이 실행하는 subprocess 옵션.
    console=True: AI 도구(Claude Code 등)용. 숨긴 '진짜' 콘솔을 하나 만들어 준다. 그 도구가 명령마다 띄우는 bash·git 같은
    하위 프로그램이 이 숨은 콘솔을 물려받아, 질문할 때마다 명령 프롬프트 창이 켜졌다 꺼지는 깜빡임이 없어진다."""
    if not WIN:
        return {}
    if console:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0                                   # SW_HIDE
        return {"creationflags": 0x00000200 | 0x00000010, "startupinfo": si}   # 새 프로세스 그룹 + 새(숨긴) 콘솔
    return {"creationflags": 0x08000000}                     # CREATE_NO_WINDOW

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
                os.path.join(la, "Microsoft", "WinGet", "Links"), r"C:\Program Files\GitHub CLI", r"C:\Program Files\Git\cmd",
                os.path.join(la, "Programs", "Git", "cmd")]
    return [str(HOME / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]


def win_reg_path():
    """윈도우에 방금 설치한 프로그램(Node.js·Git 등)도 NEO를 다시 켜지 않고 찾도록, 레지스트리의 최신 PATH를 읽는다."""
    if not WIN:
        return []
    out = []
    try:
        import winreg
        for root, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                          (winreg.HKEY_CURRENT_USER, r"Environment")):
            try:
                with winreg.OpenKey(root, sub) as k:
                    v = winreg.QueryValueEx(k, "Path")[0]
                    out += [os.path.expandvars(x) for x in v.split(";") if x.strip()]
            except OSError:
                pass
    except Exception:
        pass
    return out


def env_path(env=None):
    e = dict(env or os.environ)
    parts = extra_paths() + [e.get("PATH", "")] + win_reg_path()
    seen, keep = set(), []
    for x in os.pathsep.join(parts).split(os.pathsep):
        if x and x.lower() not in seen:
            seen.add(x.lower())
            keep.append(x)
    e["PATH"] = os.pathsep.join(keep)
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
