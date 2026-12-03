"""Run the vendor installers and browser sign-in without opening a shell window."""

import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import urllib.request
from pathlib import Path

VERSION_NUMBER = re.compile(r"(?<![\d.])\d+\.\d+\.\d+(?![\d.])")
INSTALL_URL = {
    "claude": "https://claude.ai/install.sh",
    "gemini": "https://antigravity.google/cli/install.sh",
}
SIGN_IN_HELP = {
    "claude": "https://code.claude.com/docs/en/troubleshoot-install",
    "codex": "https://developers.openai.com/codex/auth",
    "gemini": "https://antigravity.google/docs/install?tab=cli",
}


class SetupError(RuntimeError):
    pass


class AiSetup:
    def __init__(self, platform, app, env, which, binary, launch, no_window, invalidate):
        self.platform = platform
        self.app = app
        self.env = env
        self.which = which
        self.binary = binary
        self.launch = launch
        self.no_window = no_window
        self.invalidate = invalidate
        self._lock = threading.Lock()
        self._states = {}

    def states(self):
        with self._lock:
            return {who: dict(state) for who, state in self._states.items()}

    def _set(self, who, phase, message):
        with self._lock:
            self._states[who] = {"phase": phase, "message": message, "help": SIGN_IN_HELP[who]}
        self.invalidate(who)

    def start(self, who, install):
        with self._lock:
            current = self._states.get(who, {})
            if current.get("phase") in ("installing", "signing_in"):
                return {"ok": True, "setup": dict(current)}
            state = {
                "phase": "installing" if install else "signing_in",
                "message": "설치하는 중이에요." if install else "로그인을 준비하고 있어요.",
                "help": SIGN_IN_HELP[who],
            }
            self._states[who] = state
        self.invalidate(who)
        worker = threading.Thread(target=self._work, args=(who, install), daemon=True)
        worker.start()
        return {"ok": True, "setup": state}

    def _run(self, args, timeout, cwd=None, kill_tree=False):
        env = self.env()
        env.pop("ANTHROPIC_API_KEY", None)
        env.pop("ANTHROPIC_AUTH_TOKEN", None)
        env.pop("OPENAI_API_KEY", None)
        env.pop("CODEX_API_KEY", None)
        env.pop("GEMINI_API_KEY", None)
        options = dict(env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace", **self.no_window())
        if not kill_tree:
            return subprocess.run(args, timeout=timeout, **options)
        if self.platform == "windows":
            options["creationflags"] = options.get("creationflags", 0) | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            options["start_new_session"] = True
        with subprocess.Popen(args, **options) as process:
            try:
                stdout, _ = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    if self.platform == "windows":
                        subprocess.run(["taskkill.exe", "/T", "/F", "/PID", str(process.pid)],
                                       capture_output=True, timeout=10, **self.no_window())
                    else:
                        os.killpg(process.pid, signal.SIGKILL)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.stdout.close()
                raise
            return subprocess.CompletedProcess(args, process.returncode, stdout)

    def _working_binary(self, who):
        binary = self.binary(who)
        if not binary:
            return None
        try:
            result = self._run([*self.launch(binary), "--version"], timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return binary if result.returncode == 0 and VERSION_NUMBER.search(result.stdout) else None

    def account_probe(self, who, prompt):
        binary = self._working_binary(who)
        if not binary:
            raise SetupError("설치된 CLI의 버전을 확인할 수 없어요.")
        cmd = self.launch(binary)
        with tempfile.TemporaryDirectory(prefix="neo-ai-probe-") as directory:
            if who == "claude":
                auth = self._run([*cmd, "auth", "status"], timeout=15, cwd=directory)
                try:
                    status = json.loads(auth.stdout)
                except ValueError:
                    status = {}
                if auth.returncode or not status.get("loggedIn") or status.get("authMethod") != "claude.ai":
                    raise SetupError("Claude 구독 계정의 공식 로그인을 확인해 주세요.")
                result = self._run([*cmd, "-p", prompt, "--tools", "", "--strict-mcp-config",
                                    "--mcp-config", '{"mcpServers":{}}'], timeout=60, cwd=directory, kill_tree=True)
                reply = result.stdout
            else:
                auth = self._run([*cmd, "login", "status"], timeout=15, cwd=directory)
                if auth.returncode or "logged in using chatgpt" not in auth.stdout.lower():
                    raise SetupError("Codex의 ChatGPT 계정 로그인을 확인해 주세요.")
                output = Path(directory) / "reply.txt"
                result = self._run([*cmd, "exec", "--skip-git-repo-check", "--sandbox", "read-only",
                                    "--output-last-message", str(output), prompt], timeout=60, cwd=directory, kill_tree=True)
                reply = output.read_text(encoding="utf-8") if not result.returncode and output.is_file() else ""
            if result.returncode or reply.strip(" .!\r\n\t\"'") != "연결 확인":
                raise SetupError("시험에서 확인 가능한 한 문장 응답을 받지 못했어요.")
            return {"ok": True, "reply": "연결 확인"}

    def _checked_install(self, args):
        result = self._run(args, timeout=900)
        if result.returncode:
            raise SetupError(f"설치 명령이 실패했어요. (종료 코드 {result.returncode})")

    def _install(self, who):
        if self.platform == "windows" and who in INSTALL_URL:
            powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            script = self.app / "win_install.ps1"
            if not script.is_file():
                raise SetupError("NEO Windows 설치 파일이 없어요. NEO를 업데이트해 주세요.")
            self._checked_install([str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), who])
            return

        if self.platform == "mac" and who in INSTALL_URL:
            with tempfile.TemporaryDirectory(prefix="neo-ai-") as directory:
                script = Path(directory) / "install.sh"
                with urllib.request.urlopen(INSTALL_URL[who], timeout=30) as response:
                    data = response.read(1024 * 1024 + 1)
                if not data.startswith(b"#!") or len(data) > 1024 * 1024:
                    raise SetupError("공식 설치 스크립트를 확인할 수 없어요.")
                script.write_bytes(data)
                self._checked_install(["/bin/bash", str(script)])
            return

        if self.platform == "mac":
            brew = self.which("brew", "/opt/homebrew/bin/brew", "/usr/local/bin/brew")
            if brew:
                self._checked_install([brew, "install", "--cask", "codex"])
                return
        if self.platform == "windows":
            node = self.which("node.exe", str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs/node.exe"))
            npm_cli = Path(node).parent / "node_modules/npm/bin/npm-cli.js" if node else None
            if npm_cli and npm_cli.is_file():
                self._checked_install([node, str(npm_cli), "install", "-g", "@openai/codex"])
                return
        else:
            npm = self.which("npm", "/opt/homebrew/bin/npm", "/usr/local/bin/npm")
            if npm:
                self._checked_install([npm, "install", "-g", "@openai/codex"])
                return
        raise SetupError("Codex 설치에 Homebrew 또는 Node.js의 npm이 필요해요. 공식 안내에서 설치한 뒤 다시 시도해 주세요."
                         if self.platform == "mac" else "Codex 설치에 Node.js의 npm이 필요해요. Node.js를 설치한 뒤 다시 시도해 주세요.")

    def _open_antigravity(self):
        if self.platform == "mac":
            found = self._run(["/usr/bin/open", "-Ra", "Antigravity"], timeout=15)
            if found.returncode == 0:
                return self._run(["/usr/bin/open", "-a", "Antigravity"], timeout=15).returncode == 0
        if self.platform == "windows":
            roots = [Path(os.environ[k]) for k in ("LOCALAPPDATA", "ProgramFiles") if os.environ.get(k)]
            for root in roots:
                for relative in ("Programs/Antigravity/Antigravity.exe", "Antigravity/Antigravity.exe"):
                    desktop = root / relative
                    if desktop.is_file():
                        os.startfile(str(desktop))
                        return True
        return False

    def _work(self, who, install):
        try:
            binary = self._working_binary(who)
            if install and not binary:
                self._install(who)
                binary = self._working_binary(who)
            if not binary:
                raise SetupError("설치된 CLI를 실행해 버전 번호를 확인할 수 없어요.")
        except (SetupError, OSError, subprocess.TimeoutExpired) as error:
            message = str(error) if isinstance(error, SetupError) else "설치에 실패했어요. 인터넷 연결과 시스템 권한을 확인해 주세요."
            self._set(who, "install_failed", message)
            return

        self._set(who, "signing_in", "설치를 확인했어요. 공식 로그인 화면을 준비하고 있어요.")
        try:
            if who == "gemini":
                if self._open_antigravity():
                    self._set(who, "login_needed", "Antigravity 앱에서 Google 계정으로 로그인해 주세요.")
                else:
                    self._set(who, "login_needed", "Antigravity 앱 또는 IDE 확장 프로그램에서 Google 계정으로 로그인해 주세요.")
                return
            args = ["auth", "login"] if who == "claude" else ["login"]
            if self._run([*self.launch(binary), *args], timeout=360).returncode:
                raise SetupError("공식 로그인이 완료되지 않았어요.")
        except (SetupError, OSError, subprocess.TimeoutExpired):
            self._set(who, "login_failed", "로그인을 완료하지 못했어요. 다시 시도하거나 공식 안내를 열어 주세요.")
            return
        self._set(who, "checking_login", "공식 로그인 절차를 마쳤어요. NEO에서 연결 상태를 확인하고 있어요.")
