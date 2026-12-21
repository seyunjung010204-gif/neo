"""Offline coverage for Nexus conductor mode. No AI CLI or API is contacted: CLIs are fake Python processes or mocks."""

import ast
import contextvars
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import neo_team

ROOT = Path(__file__).parents[1]


def extract(path, names, namespace, cls=None):
    """Load selected top-level (or class) functions from a module without importing it (keeps the app's side effects out)."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    body = tree.body
    if cls:
        body = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
    nodes = [n for n in body if isinstance(n, (ast.FunctionDef, ast.Assign)) and
             (getattr(n, "name", None) in names or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)))]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), f"<{path}>", "exec"), namespace)
    return namespace


class StaffCommandTests(unittest.TestCase):
    def test_claude_staff_is_an_argument_list_without_tools_or_mcp(self):
        cmd, stdin = neo_team.staff_command("claude", ["/bin/claude"], "a; rm -rf / && $(x)", "out.txt", "m1")
        self.assertIsInstance(cmd, list)
        self.assertEqual(cmd[:3], ["/bin/claude", "-p", "a; rm -rf / && $(x)"])
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", cmd)
        self.assertEqual(json.loads(cmd[cmd.index("--mcp-config") + 1]), {"mcpServers": {}})
        self.assertEqual(cmd[cmd.index("--model") + 1], "m1")
        self.assertIsNone(stdin)

    def test_codex_staff_is_read_only_ephemeral_and_reads_prompt_from_stdin(self):
        cmd, stdin = neo_team.staff_command("codex", ["node", "codex.js"], "질문", Path("r.txt"))
        self.assertEqual(cmd[:3], ["node", "codex.js", "exec"])
        self.assertEqual(cmd[cmd.index("--sandbox") + 1], "read-only")
        for flag in ("--ephemeral", "--ignore-user-config", "--skip-git-repo-check"):
            self.assertIn(flag, cmd)
        self.assertIn('web_search="disabled"', cmd)
        self.assertEqual(cmd[cmd.index("--output-last-message") + 1], "r.txt")
        self.assertEqual(cmd[-1], "-")
        self.assertEqual(stdin, "질문")
        self.assertNotIn("질문", cmd)

    def test_staff_env_drops_api_keys_only(self):
        env = neo_team.staff_env({"PATH": "/bin", "HOME": "/h", "ANTHROPIC_API_KEY": "x", "ANTHROPIC_BASE_URL": "y",
                                  "OPENAI_API_KEY": "x", "CODEX_API_KEY": "x", "GEMINI_API_KEY": "x"})
        self.assertEqual(env, {"PATH": "/bin", "HOME": "/h"})


class ClassificationTests(unittest.TestCase):
    def fake(self, rc, out="", err="", timed_out=False, codex_reply=None):
        seen = {}

        def runner(cmd, stdin, cwd, env, timeout):
            seen.update(cmd=cmd, cwd=cwd, env=env, timeout=timeout, files=os.listdir(cwd))
            if codex_reply is not None:
                Path(cmd[cmd.index("--output-last-message") + 1]).write_text(codex_reply, encoding="utf-8")
            return rc, out, err, timed_out
        return runner, seen

    def test_real_answer(self):
        runner, seen = self.fake(0, "  좋은 생각이에요  ")
        r = neo_team.ask_cli("claude", ["claude"], "q", runner=runner, env={"PATH": "/bin", "ANTHROPIC_API_KEY": "k"})
        self.assertEqual((r.kind, r.text), ("answer", "좋은 생각이에요"))
        self.assertEqual(seen["files"], [])                      # empty temp folder, no files sent
        self.assertNotIn("ANTHROPIC_API_KEY", seen["env"])
        self.assertEqual(seen["timeout"], 60)
        self.assertFalse(Path(seen["cwd"]).exists())             # cleaned up afterwards

    def test_codex_answer_comes_from_its_last_message_file(self):
        runner, _ = self.fake(0, out="log noise", codex_reply="코덱스 답")
        r = neo_team.ask_cli("codex", ["codex"], "q", runner=runner)
        self.assertEqual((r.kind, r.text), ("answer", "코덱스 답"))

    def test_empty_answer(self):
        runner, _ = self.fake(0, "   \n")
        self.assertEqual(neo_team.ask_cli("claude", ["claude"], "q", runner=runner).kind, "empty")
        runner, _ = self.fake(0, out="stdout text but no reply file")
        self.assertEqual(neo_team.ask_cli("codex", ["codex"], "q", runner=runner).kind, "empty")

    def test_error_summary_hides_secrets(self):
        runner, _ = self.fake(1, err="auth failed for me@example.com with key sk-abcdefghijklmnop1234 and AIzaSyA1234567890abcdefghijklmn")
        r = neo_team.ask_cli("codex", ["codex"], "q", runner=runner)
        self.assertEqual(r.kind, "error")
        for secret in ("me@example.com", "sk-abcdefghijklmnop1234", "AIzaSyA1234567890abcdefghijklmn"):
            self.assertNotIn(secret, r.text)
        self.assertIn("종료 코드 1", r.text)

    def test_timeout(self):
        runner, _ = self.fake(None, timed_out=True)
        r = neo_team.ask_cli("claude", ["claude"], "q", runner=runner)
        self.assertEqual(r.kind, "timeout")
        self.assertIn("[시간 초과]", neo_team.tool_text("claude", r))

    def test_missing_binary_is_an_error_without_running(self):
        runner = Mock()
        self.assertEqual(neo_team.ask_cli("claude", [], "q", runner=runner).kind, "error")
        runner.assert_not_called()

    def test_classify(self):
        self.assertEqual(neo_team.classify(0, "x", False), "answer")
        self.assertEqual(neo_team.classify(0, "", False), "empty")
        self.assertEqual(neo_team.classify(2, "x", False), "error")
        self.assertEqual(neo_team.classify(None, "", True), "timeout")


class KillTreeTests(unittest.TestCase):
    def test_timeout_kills_child_and_grandchild(self):
        with tempfile.TemporaryDirectory() as d:
            flag = Path(d) / "grandchild-alive.txt"
            grandchild = f"import time, pathlib; time.sleep(4); pathlib.Path({str(flag)!r}).write_text('x')"
            child = (f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {grandchild!r}]); "
                     "print('started', flush=True); time.sleep(30)")
            t0 = time.monotonic()
            rc, out, err, timed_out = neo_team.run_staff([sys.executable, "-c", child], None, d, dict(os.environ), timeout=2)
            self.assertTrue(timed_out)
            self.assertLess(time.monotonic() - t0, 15)
            time.sleep(5)
            self.assertFalse(flag.exists(), "grandchild survived the timeout kill")

    def test_posix_kill_uses_process_group(self):
        proc = Mock(pid=4321, **{"poll.return_value": 0})
        killpg = Mock()
        neo_team.kill_tree(proc, platform="posix", killpg=killpg)
        killpg.assert_called_once_with(4321, 9)

    def test_windows_kill_uses_taskkill_tree(self):
        proc = Mock(pid=77, **{"poll.return_value": 0})
        runner = Mock()
        neo_team.kill_tree(proc, platform="windows", runner=runner)
        self.assertEqual(runner.call_args.args[0], ["taskkill", "/T", "/F", "/PID", "77"])


class GeminiStaffTests(unittest.TestCase):
    def test_not_configured_never_calls_api_or_agy(self):
        helper = types.SimpleNamespace(configured=lambda: False, answer=Mock(), PROBE_PROMPT="p")
        r = neo_team.ask_gemini("q", helper=helper)
        self.assertEqual(r.kind, "not_configured")
        self.assertIn("GEMINI_API_KEY", r.text)
        helper.answer.assert_not_called()

    def test_configured_uses_helper_only(self):
        helper = types.SimpleNamespace(configured=lambda: True, answer=Mock(return_value=("답", "gemini-x-flash")))
        r = neo_team.ask_gemini("q", helper=helper)
        self.assertEqual((r.kind, r.text, r.model), ("answer", "답", "gemini-x-flash"))

    def test_helper_error_is_scrubbed(self):
        helper = types.SimpleNamespace(configured=lambda: True, answer=Mock(side_effect=RuntimeError("bad key AIzaSyA1234567890abcdefghijklmn")))
        r = neo_team.ask_gemini("q", helper=helper)
        self.assertEqual(r.kind, "error")
        self.assertNotIn("AIzaSyA1234567890abcdefghijklmn", r.text)

    def test_key_file_is_read_once_and_deleted(self):
        fd, path = tempfile.mkstemp()
        os.write(fd, b"test-value\n")
        os.close(fd)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            neo_team.read_key_file(path)
            self.assertEqual(os.environ.get("GEMINI_API_KEY"), "test-value")
        self.assertFalse(os.path.exists(path))


class McpTests(unittest.TestCase):
    cfg = {"conductor": "claude", "staff": {"claude": {}, "codex": {"launch": ["codex"]}, "gemini": {}}}

    def test_tools_list_has_one_tool_per_staff_member_and_not_the_conductor(self):
        out = neo_team.handle({"id": 1, "method": "tools/list"}, self.cfg)
        self.assertEqual([t["name"] for t in out["result"]["tools"]], ["ask_codex", "ask_gemini"])

    def test_call_routes_to_staff_and_marks_failures(self):
        asker = Mock(return_value=neo_team.Result("timeout", "늦음"))
        out = neo_team.handle({"id": 2, "method": "tools/call", "params": {"name": "ask_codex", "arguments": {"question": "검토"}}},
                              self.cfg, asker=asker)
        asker.assert_called_once_with("codex", "검토", self.cfg["staff"])
        self.assertTrue(out["result"]["isError"])
        self.assertTrue(out["result"]["content"][0]["text"].startswith("[시간 초과]"))

    def test_conductor_cannot_call_itself(self):
        asker = Mock()
        out = neo_team.handle({"id": 3, "method": "tools/call", "params": {"name": "ask_claude", "arguments": {"question": "x"}}},
                              self.cfg, asker=asker)
        self.assertTrue(out["result"]["isError"])
        asker.assert_not_called()

    def test_initialize_and_notifications(self):
        self.assertEqual(neo_team.handle({"id": 1, "method": "initialize", "params": {}}, self.cfg)["result"]["serverInfo"]["name"], "neo_team")
        self.assertIsNone(neo_team.handle({"method": "notifications/initialized"}, self.cfg))

    def test_stdio_server_answers_without_calling_any_ai(self):
        cfg = json.dumps({"conductor": "codex", "staff": {"gemini": {}}})
        env = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
        msgs = "\n".join(json.dumps(m) for m in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "ask_gemini", "arguments": {"question": "안녕"}}},
        ]) + "\n"
        r = subprocess.run([sys.executable, str(ROOT / "neo_team.py"), "--config", cfg], input=msgs, capture_output=True,
                           text=True, encoding="utf-8", timeout=30, env=env)
        replies = [json.loads(line) for line in r.stdout.splitlines()]
        self.assertEqual([x["id"] for x in replies], [1, 2, 3])
        self.assertEqual([t["name"] for t in replies[1]["result"]["tools"]], ["ask_gemini"])
        self.assertTrue(replies[2]["result"]["content"][0]["text"].startswith("[설정 필요]"))


class ConnectionCheckTests(unittest.TestCase):
    helper = types.SimpleNamespace(PROBE_PROMPT="연결 확인 문장", configured=lambda: False)

    def test_logged_out_cli_never_receives_the_probe(self):
        probe = Mock()
        row = neo_team.check("codex", ["/usr/bin/codex"], "gpt-x", probe=probe, status=lambda w, l: (False, "로그인되어 있지 않아요"),
                             helper=self.helper)
        probe.assert_not_called()
        self.assertEqual((row["binary"], row["result"]), ("/usr/bin/codex", "error"))

    def test_logged_in_cli_reports_path_login_model_and_reply(self):
        probe = Mock(return_value=neo_team.Result("answer", "연결 확인"))
        row = neo_team.check("claude", ["node", "/x/cli.js"], "claude-m", probe=probe,
                             status=lambda w, l: (True, "Claude 구독 계정으로 로그인됨"), helper=self.helper)
        probe.assert_called_once_with("연결 확인 문장")
        self.assertEqual(row["binary"], "/x/cli.js")
        self.assertEqual((row["login"], row["model"], row["result"], row["reply"]),
                         ("Claude 구독 계정으로 로그인됨", "claude-m", "answer", "연결 확인"))

    def test_login_state_uses_official_status_commands(self):
        calls = []

        def runner(cmd):
            calls.append(cmd)
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({"loggedIn": True, "authMethod": "claude.ai"})
                                         if "auth" in cmd else "Logged in using ChatGPT", stderr="")
        self.assertEqual(neo_team.login_state("claude", ["claude"], runner), (True, "Claude 구독 계정으로 로그인됨"))
        self.assertEqual(neo_team.login_state("codex", ["codex"], runner), (True, "ChatGPT 계정으로 로그인됨"))
        self.assertEqual(calls, [["claude", "auth", "status"], ["codex", "login", "status"]])

    def test_gemini_check_never_uses_agy(self):
        row = neo_team.check("gemini", None, helper=self.helper)
        self.assertEqual(row["result"], "not_configured")
        self.assertIn("agy 사용 안 함", row["binary"])


class ConductorCommandTests(unittest.TestCase):
    def ns(self):
        return extract("cloud.py", {"CONDUCTOR_ROLE", "TEAM_TOOL_TIMEOUT", "TEAM_ENV_VARS", "team_server", "conductor_args", "conductor_cmd"}, {
            "json": json, "sys": sys, "Path": Path, "__file__": str(ROOT / "cloud.py"),
            "providers": types.SimpleNamespace(launch=lambda b: [b]),
            "BIN": {"claude": "/bin/claude", "codex": "/bin/codex"}, "model_of": lambda w: f"{w}-model",
        })

    def test_claude_conductor_merges_mcp_config_and_allows_only_staff_tools(self):
        ns = self.ns()
        base = ["/bin/claude", "-p", "q", "--allowedTools", "Read,Edit", "--mcp-config", json.dumps({"mcpServers": {"neo_db": {"command": "py"}}})]
        cmd = ns["conductor_cmd"]("claude", base, {"staff": ["codex", "gemini", "claude"], "key_file": None})
        self.assertEqual(cmd.count("--mcp-config"), 1)
        servers = json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]
        self.assertEqual(set(servers), {"neo_db", "neo_team"})
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "Read,Edit,mcp__neo_team__ask_codex,mcp__neo_team__ask_gemini")
        team = servers["neo_team"]
        self.assertEqual(team["command"], sys.executable)
        cfg = json.loads(team["args"][team["args"].index("--config") + 1])
        self.assertEqual(cfg["conductor"], "claude")
        self.assertEqual(cfg["staff"], {"codex": {"launch": ["/bin/codex"], "model": "codex-model"}, "gemini": {}})
        self.assertIn("--append-system-prompt", cmd)
        self.assertIn("지휘자", cmd[cmd.index("--append-system-prompt") + 1])

    def test_codex_conductor_adds_verified_config_keys_before_stdin_marker(self):
        ns = self.ns()
        base = ["/bin/codex", "exec", "--json", "-s", "workspace-write", "-o", "out", "-"]
        cmd = ns["conductor_cmd"]("codex", base, {"staff": ["claude", "gemini"], "key_file": "/tmp/k"})
        self.assertEqual(cmd[-1], "-")
        sets = [cmd[i + 1] for i, x in enumerate(cmd) if x == "-c"]
        keys = {s.split("=", 1)[0] for s in sets}
        self.assertEqual(keys, {f"mcp_servers.neo_team.{k}" for k in ("command", "args", "env_vars", "startup_timeout_sec",
                                                                      "tool_timeout_sec", "required", "default_tools_approval_mode")}
                         | {"developer_instructions"})
        args = json.loads(next(s for s in sets if s.startswith("mcp_servers.neo_team.args=")).split("=", 1)[1])
        self.assertEqual(args[-2:], ["--key-file", "/tmp/k"])
        self.assertIn("mcp_servers.neo_team.required=true", sets)
        self.assertNotIn("GEMINI_API_KEY", json.dumps(sets))

    def test_exam_and_non_conductor_runs_keep_the_plain_command(self):
        ns = self.ns()
        ns.update(OV=contextvars.ContextVar("ov", default=None), _cmd=lambda *a: (["/bin/claude", "-p", "q"], None))
        extract("cloud.py", {"_agent_cmd"}, ns)
        self.assertEqual(ns["_agent_cmd"]("claude", "q", ".", False, None, "o")[0], ["/bin/claude", "-p", "q"])
        ns["OV"].set({"conductor": {"staff": ["codex"]}, "coding_exam": True})
        self.assertEqual(ns["_agent_cmd"]("claude", "q", ".", False, None, "o")[0], ["/bin/claude", "-p", "q"])
        ns["OV"].set({"conductor": {"staff": ["codex"]}})
        self.assertEqual(ns["_agent_cmd"]("gemini", "q", ".", False, None, "o")[0], ["/bin/claude", "-p", "q"])


class NexusFallbackTests(unittest.TestCase):
    def test_plan_falls_back_for_auto_gemini_and_empty_team(self):
        ns = extract("server.py", {"conductor_plan"}, {})
        plan = ns["conductor_plan"]
        self.assertFalse(plan("auto", "claude", ["codex"])[0])
        self.assertIn("Nexus", plan("auto", "claude", ["codex"])[1])
        self.assertFalse(plan("gemini", "gemini", ["claude"])[0])
        self.assertIn("Gemini", plan("gemini", "gemini", ["claude"])[1])
        self.assertFalse(plan("claude", "claude", [])[0])
        self.assertEqual(plan("claude", "claude", ["codex"]), (True, ""))
        self.assertEqual(plan("claude", "codex", ["claude"]), (True, ""))     # backup took over from a limited main AI

    def run_conductor(self, ok):
        ov = contextvars.ContextVar("ov", default=None)
        removed = []
        ns = extract("server.py", {"_run_conductor"}, {
            "swap_badge": lambda lead: "", "CODEX_MCP_NOTE": "codex note", "GUIDE": {}, "EXEC_PROMPT": "", "TOOLKIT": "", "HOME": Path("."),
            "ASK_PROMPT": "{ctx}{name}{others}{strength}{hist}{text}{imgs}", "snapshot": lambda w: {}, "file_entry": Mock(), "Path": Path,
            "os": types.SimpleNamespace(remove=removed.append),
            "cloud": types.SimpleNamespace(NAMES={"claude": "Claude", "codex": "ChatGPT", "gemini": "Gemini"}, STRENGTH={"codex": "s"},
                                           OV=ov, gemini_key_file=lambda: "/tmp/neo-team-x.key"),
        }, cls="CloudRun")
        seen = {}

        def agent(who, role, prompt, **kw):
            seen.update(who=who, ov=ov.get(), kw=kw)
            return ("답" if ok else "[오류] x"), ok
        run = types.SimpleNamespace(emit=Mock(), agent=agent, why={"codex": "로그인 문제"}, stop=threading.Event(), work=Path("."), answered=False)
        result = ns["_run_conductor"](run, "codex", ["claude", "gemini"], "chat", "c", "h", "t", "", [])
        return result, run, seen, removed, ov

    def test_conductor_failure_hands_the_request_back_to_nexus(self):
        result, run, seen, removed, ov = self.run_conductor(False)
        self.assertFalse(result)
        self.assertFalse(run.answered)
        badges = [c.args[0].get("badge") for c in run.emit.call_args_list if "badge" in c.args[0]]
        self.assertIn("codex note", badges)
        self.assertTrue(any("Nexus로 이어서" in b and "로그인 문제" in b for b in badges))
        self.assertEqual(seen["ov"]["conductor"], {"staff": ["claude", "gemini"], "key_file": "/tmp/neo-team-x.key"})
        self.assertIsNone(ov.get())                      # override is reset after the run
        self.assertEqual(removed, ["/tmp/neo-team-x.key"])

    def test_conductor_success_answers_once(self):
        result, run, seen, _, _ = self.run_conductor(True)
        self.assertTrue(result)
        self.assertTrue(run.answered)
        self.assertEqual(seen["who"], "codex")
        self.assertTrue(seen["kw"]["stream"])


class WiringTests(unittest.TestCase):
    def test_setting_is_saved_like_eco_and_full_eco_stay_default(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        ui = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('st["conductor"] = bool(b["conductor"])', server)
        self.assertIn('.get("conductor"))', server)
        self.assertIn("if self.target == \"meeting\" and conductor_on() and not exam:", server)
        self.assertIn('data-mode="cond"', ui)
        self.assertIn("CSET.conductor?'· <b class=\"cm-eco\">지휘자</b>'", ui)
        self.assertIn("/api/ai/team-check", ui)

    def test_benchmark_refuses_to_run_in_ci(self):
        sys.path.insert(0, str(ROOT / "tools"))
        try:
            import bench_conductor
        finally:
            sys.path.pop(0)
        with patch.dict(os.environ, {"CI": "true"}), patch.object(bench_conductor, "api") as api:
            self.assertEqual(bench_conductor.main(["--yes"]), 2)
            api.assert_not_called()
        stats = bench_conductor.count_events([json.dumps({"tool_start": {"name": "agent"}}),
                                              json.dumps({"agent_step": {"text": "팀원에게 질문 · ChatGPT · x"}}),
                                              json.dumps({"tool_end": {"name": "agent", "output": "[오류] y"}})])
        self.assertEqual((stats["ai_calls"], stats["team_calls"], stats["failures"]), (2, 1, 1))


if __name__ == "__main__":
    unittest.main()
