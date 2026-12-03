"""Offline regressions. No provider CLI, package manager, browser, or network is used."""

import io
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from neo_ai_setup import AiSetup, SetupError
import neo_gemini_helper as gemini


class AiSetupTests(unittest.TestCase):
    def build(self, platform, directory=Path(".")):
        self.invalidate = Mock()
        return AiSetup(platform, Path(directory), lambda: {}, lambda *a: None,
                       lambda who: "/installed/" + who, lambda binary: [binary], lambda: {}, self.invalidate)

    def test_mac_installer_uses_downloaded_script_and_validates_before_browser_login(self):
        setup = self.build("mac")
        run = Mock(side_effect=[
            subprocess.CompletedProcess([], 9, ""),
            subprocess.CompletedProcess([], 0, ""),
            subprocess.CompletedProcess([], 0, "Claude 1.2.3"),
            subprocess.CompletedProcess([], 0, ""),
        ])
        with patch.object(setup, "_run", run), patch(
            "neo_ai_setup.urllib.request.urlopen", return_value=io.BytesIO(b"#!/bin/bash\nexit 0\n")
        ) as download:
            setup._work("claude", install=True)
        calls = [call.args[0] for call in run.call_args_list]
        self.assertEqual(calls[0][-1], "--version")
        self.assertEqual(calls[1][0], "/bin/bash")
        self.assertFalse(Path(calls[1][1]).exists())
        self.assertEqual(calls[2][-1], "--version")
        self.assertEqual(calls[3][-2:], ["auth", "login"])
        download.assert_called_once_with("https://claude.ai/install.sh", timeout=30)
        self.assertEqual(setup.states()["claude"]["phase"], "checking_login")

    def test_macos_uses_antigravity_vendor_url_and_offers_manual_login_without_desktop_app(self):
        setup = self.build("mac")
        with patch.object(setup, "_run", side_effect=[
            subprocess.CompletedProcess([], 1, ""),
            subprocess.CompletedProcess([], 0, ""),
            subprocess.CompletedProcess([], 0, "agy 1.2.3"),
            subprocess.CompletedProcess([], 1, ""),
        ]) as run, patch(
            "neo_ai_setup.urllib.request.urlopen", return_value=io.BytesIO(b"#!/usr/bin/env bash\n")
        ) as download:
            setup._work("gemini", install=True)
        download.assert_called_once_with("https://antigravity.google/cli/install.sh", timeout=30)
        self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "-Ra", "Antigravity"])
        self.assertEqual(setup.states()["gemini"]["phase"], "login_needed")

    def test_macos_opens_existing_antigravity_app_without_a_terminal(self):
        setup = self.build("mac")
        with patch.object(setup, "_run", side_effect=[
            subprocess.CompletedProcess([], 0, "agy 1.2.3"),
            subprocess.CompletedProcess([], 0, ""),
            subprocess.CompletedProcess([], 0, ""),
        ]) as run:
            setup._work("gemini", install=False)
        self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "-a", "Antigravity"])
        self.assertEqual(setup.states()["gemini"]["phase"], "login_needed")

    def test_rejects_non_script_download_without_running_shell(self):
        setup = self.build("mac")
        with patch.object(setup, "_working_binary", return_value=None), patch.object(setup, "_run") as run, patch(
            "neo_ai_setup.urllib.request.urlopen", return_value=io.BytesIO(b"<html>error</html>")
        ):
            setup._work("claude", install=True)
        run.assert_not_called()
        self.assertEqual(setup.states()["claude"]["phase"], "install_failed")

    def test_install_error_never_starts_login(self):
        setup = self.build("mac")
        with patch.object(setup, "_working_binary", return_value=None) as probe, patch.object(
            setup, "_install", side_effect=SetupError("설치 명령이 실패했어요.")
        ), patch.object(setup, "_run") as run:
            setup._work("claude", install=True)
        self.assertEqual(probe.call_count, 1)
        run.assert_not_called()
        self.assertEqual(setup.states()["claude"]["phase"], "install_failed")

    def test_zero_install_exit_still_needs_cli_version(self):
        setup = self.build("mac")
        with patch.object(setup, "_run", side_effect=[
            subprocess.CompletedProcess([], 1, ""),
            subprocess.CompletedProcess([], 0, "unknown output"),
        ]) as run, patch.object(setup, "_install") as install:
            setup._work("claude", install=True)
        install.assert_called_once_with("claude")
        self.assertEqual(run.call_count, 2)
        self.assertEqual(setup.states()["claude"]["phase"], "install_failed")

    def test_installed_codex_goes_directly_to_browser_login(self):
        setup = self.build("mac")
        with patch.object(setup, "_working_binary", return_value="/installed/codex"), patch.object(
            setup, "_install"
        ) as install, patch.object(setup, "_run", return_value=subprocess.CompletedProcess([], 0, "")) as run:
            setup._work("codex", install=True)
        install.assert_not_called()
        run.assert_called_once_with(["/installed/codex", "login"], timeout=360)
        self.assertEqual(setup.states()["codex"]["phase"], "checking_login")

    def test_windows_invokes_existing_verified_installer_without_start_or_noexit(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "win_install.ps1"
            script.touch()
            setup = self.build("windows", directory)
            with patch.object(setup, "_run", return_value=subprocess.CompletedProcess([], 0, "")) as run:
                setup._install("gemini")
            args = run.call_args.args[0]
            self.assertEqual(args[-3:], ["-File", str(script), "gemini"])
            self.assertIn("-NonInteractive", args)
            self.assertNotIn("-NoExit", args)

    def test_mac_codex_prefers_homebrew(self):
        setup = self.build("mac")
        setup.which = Mock(return_value="/opt/homebrew/bin/brew")
        with patch.object(setup, "_run", return_value=subprocess.CompletedProcess([], 0, "")) as run:
            setup._install("codex")
        run.assert_called_once_with(["/opt/homebrew/bin/brew", "install", "--cask", "codex"], timeout=900)

    def test_duplicate_click_keeps_one_background_task(self):
        setup = self.build("mac")
        with patch("neo_ai_setup.threading.Thread") as thread:
            first = setup.start("claude", install=True)
            second = setup.start("claude", install=False)
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()
        self.assertEqual(first, second)
        self.assertEqual(second["setup"]["phase"], "installing")

    def test_login_failure_is_reported_after_install_verification(self):
        setup = self.build("mac")
        with patch.object(setup, "_working_binary", return_value="/installed/claude"), patch.object(
            setup, "_run", side_effect=subprocess.TimeoutExpired(["claude"], 360)
        ):
            setup._work("claude", install=False)
        self.assertEqual(setup.states()["claude"]["phase"], "login_failed")

    def test_process_receives_args_no_interactive_window_or_api_keys(self):
        setup = self.build("windows")
        setup.env = lambda: {"OPENAI_API_KEY": "fake-secret", "PATH": "fake-path"}
        setup.no_window = lambda: {"creationflags": 0x08000000}
        with patch("neo_ai_setup.subprocess.run") as run:
            setup._run(["C:/path with spaces/codex.exe", "login"], timeout=5)
        self.assertEqual(run.call_args.args[0], ["C:/path with spaces/codex.exe", "login"])
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(run.call_args.kwargs["env"], {"PATH": "fake-path"})
        self.assertEqual(run.call_args.kwargs["creationflags"], 0x08000000)

    def test_claude_probe_requires_subscription_and_disables_tools(self):
        setup = self.build("mac")
        with patch.object(setup, "_working_binary", return_value="/installed/claude"), patch.object(
            setup, "_run", side_effect=[
                subprocess.CompletedProcess([], 0, '{"loggedIn":true,"authMethod":"claude.ai"}'),
                subprocess.CompletedProcess([], 0, "연결 확인"),
            ]
        ) as run:
            self.assertEqual(setup.account_probe("claude", gemini.PROBE_PROMPT)["reply"], "연결 확인")
        self.assertEqual(run.call_args.args[0][3:5], ["--tools", ""])
        self.assertIn("--strict-mcp-config", run.call_args.args[0])
        self.assertFalse(Path(run.call_args.kwargs["cwd"]).exists())

    def test_codex_api_key_is_not_a_chatgpt_login(self):
        setup = self.build("windows")
        with patch.object(setup, "_working_binary", return_value="/installed/codex"), patch.object(
            setup, "_run", return_value=subprocess.CompletedProcess([], 0, "Logged in using an API key")
        ) as run:
            with self.assertRaisesRegex(SetupError, "ChatGPT"):
                setup.account_probe("codex", gemini.PROBE_PROMPT)
        run.assert_called_once()

    def test_codex_probe_uses_read_only_and_reads_its_own_result(self):
        setup = self.build("mac")

        def run(args, timeout, cwd, kill_tree=False):
            if args[1:] == ["login", "status"]:
                return subprocess.CompletedProcess([], 0, "Logged in using ChatGPT")
            self.assertIn("read-only", args)
            self.assertTrue(kill_tree)
            output = Path(args[args.index("--output-last-message") + 1])
            self.assertEqual(output.parent, Path(cwd))
            output.write_text("연결 확인", encoding="utf-8")
            return subprocess.CompletedProcess([], 0, "unrelated logs")

        with patch.object(setup, "_working_binary", return_value="/installed/codex"), patch.object(setup, "_run", run):
            self.assertEqual(setup.account_probe("codex", gemini.PROBE_PROMPT)["reply"], "연결 확인")


class NexusTests(unittest.TestCase):
    def test_explicit_team_never_adds_unselected_workers(self):
        order = ("claude", "codex", "gemini", "liner")
        available = dict.fromkeys(order, True)
        members = gemini.meeting_members(order, available, ["claude"], "codex", None)
        self.assertEqual(members, ["claude", "codex"])
        self.assertEqual(gemini.assistants(members + ["claude"], "codex"), ["claude"])
        self.assertEqual(gemini.assistants(members, "claude"), ["codex"])
        self.assertEqual(gemini.assistants(members + ["gemini"], "gemini"), ["claude", "codex"])

    def test_unavailable_explicit_team_does_not_expand(self):
        available = {"claude": True, "codex": False}
        self.assertEqual(gemini.meeting_members(available, available, ["codex"], "auto", None), [])

    def test_no_key_never_contacts_api(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(gemini, "_request") as request:
            with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
                gemini.answer("test")
        request.assert_not_called()

    def test_cancelled_request_never_contacts_api(self):
        stop = threading.Event()
        stop.set()
        with patch.dict("os.environ", {"GEMINI_API_KEY": "mock-key"}), patch.object(gemini, "_request") as request:
            with self.assertRaisesRegex(RuntimeError, "중단"):
                gemini.answer("test", stop)
        request.assert_not_called()

    def test_mock_response_uses_listed_text_model_and_keeps_key_out_of_url(self):
        models = {"models": [
            {"name": "models/gemini-test-flash-image", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-test-flash", "supportedGenerationMethods": ["generateContent"]},
        ]}
        output = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "연결 확인"}]}}]}
        with patch.dict("os.environ", {"GEMINI_API_KEY": "mock-key"}), patch(
            "neo_gemini_helper.urllib.request.urlopen",
            side_effect=[io.BytesIO(json.dumps(models).encode()), io.BytesIO(json.dumps(output).encode())],
        ) as opener:
            self.assertEqual(gemini.answer(gemini.PROBE_PROMPT), ("연결 확인", "gemini-test-flash"))
        get_models, generate = [call.args[0] for call in opener.call_args_list]
        self.assertIn("models?pageSize=", get_models.full_url)
        self.assertTrue(generate.full_url.endswith("gemini-test-flash:generateContent"))
        self.assertNotIn("mock-key", generate.full_url)
        self.assertEqual(generate.get_header("X-goog-api-key"), "mock-key")
        self.assertNotIn("tools", json.loads(generate.data))

    def test_empty_model_reply_is_not_success(self):
        models = {"models": [{"name": "models/gemini-test-flash", "supportedGenerationMethods": ["generateContent"]}]}
        with patch.dict("os.environ", {"GEMINI_API_KEY": "mock-key"}), patch.object(
            gemini, "_request", side_effect=[models, {"candidates": []}]
        ):
            with self.assertRaisesRegex(RuntimeError, "텍스트 응답"):
                gemini.answer("test")


if __name__ == "__main__":
    unittest.main()
