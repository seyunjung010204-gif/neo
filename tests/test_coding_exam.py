"""Offline coverage for the staged exam workflow. No container or AI CLI is started."""

import ast
import io
import re
import subprocess
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from neo_coding_exam import (
    Case, Check, DockerJudge, ExamCancelled, ExamError,
    candidate_code, docker_status, normalized, pull_language_image, read_config, solve,
)


class ExamStages(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.reviewers = Mock(return_value=["gemini", "claude", "gemini", "codex"])
        self.ask = Mock()
        self.parallel = Mock()
        self.judge = Mock()
        self.tell = Mock()

    def solve(self):
        return solve("합을 출력하세요.", "python", "codex", self.reviewers,
                     self.ask, self.parallel, self.judge, self.tell, self.stop)

    def test_first_pass_matches_solo_call_count_and_does_not_probe_reviewers(self):
        self.ask.return_value = "print(42)"
        self.judge.return_value = Check(("통과", "통과"))
        self.assertTrue(self.solve().best.check.ok)
        self.ask.assert_called_once()
        self.judge.assert_called_once_with("print(42)")
        self.reviewers.assert_not_called()
        self.parallel.assert_not_called()

    def test_eco_uses_exactly_one_independent_reviewer_and_stops(self):
        self.ask.side_effect = ["print(0)", "경계값 확인", "print(42)"]
        self.judge.side_effect = [Check(("통과", "출력 불일치")), Check(("통과", "통과"))]
        self.assertEqual(self.solve().best.stage, "Eco 반영")
        self.assertEqual([(c.args[0], c.args[1]) for c in self.ask.call_args_list],
                         [("codex", "메인"), ("gemini", "Eco 검토"), ("codex", "Eco 반영")])
        self.parallel.assert_not_called()

    def test_full_runs_after_eco_failure_and_reuses_prior_review(self):
        self.ask.side_effect = ["print(0)", "큰 입력 점검", "print(1)", "print(42)"]
        self.parallel.return_value = ["작은 입력의 경계값도 점검"]
        self.judge.side_effect = [
            Check(("실행 오류", "출력 불일치")), Check(("통과", "출력 불일치")), Check(("통과", "통과")),
        ]
        self.assertEqual(self.solve().best.stage, "Full 반영")
        people, prompt = self.parallel.call_args.args
        self.assertEqual(people, ("claude",))
        self.assertIn("print(1)", prompt)
        self.assertIn("큰 입력 점검", self.ask.call_args.args[2])
        self.assertIn("작은 입력", self.ask.call_args.args[2])
        self.assertEqual(self.judge.call_count, 3)

    def test_final_regression_does_not_replace_best_candidate(self):
        self.ask.side_effect = ["print(0)", "수정", "print(1)", "print(2)"]
        self.parallel.return_value = ["다른 접근"]
        self.judge.side_effect = [
            Check(("통과", "통과", "출력 불일치")), Check(("통과", "출력 불일치", "출력 불일치")),
            Check(("실행 오류", "실행 오류", "실행 오류")),
        ]
        result = self.solve()
        self.assertEqual(result.best.code, "print(0)")
        self.assertFalse(result.best.check.ok)

    def test_one_teammate_does_not_get_called_twice_as_full(self):
        self.reviewers.return_value = ["gemini"]
        self.ask.side_effect = ["print(0)", "점검", "print(1)"]
        self.judge.return_value = Check(("출력 불일치",))
        self.assertIn("추가 팀원", self.solve().notice)
        self.assertEqual(self.ask.call_count, 3)
        self.parallel.assert_not_called()

    def test_no_reviewers_reports_failed_tests_without_switching_ai(self):
        self.reviewers.return_value = ["codex"]
        self.ask.return_value = "print(0)"
        self.judge.return_value = Check(("출력 불일치",))
        self.assertIn("다른 팀원", self.solve().notice)
        self.ask.assert_called_once()

    def test_judge_error_does_not_waste_ai_calls(self):
        self.ask.return_value = "print(0)"
        self.judge.side_effect = ExamError("Docker unavailable")
        with self.assertRaisesRegex(ExamError, "Docker unavailable"):
            self.solve()
        self.ask.assert_called_once()
        self.reviewers.assert_not_called()

    def test_cancelled_never_calls_a_provider(self):
        self.stop.set()
        with self.assertRaises(ExamCancelled):
            self.solve()
        self.ask.assert_not_called()

    def test_empty_code_is_not_a_pass(self):
        self.ask.return_value = ""
        self.reviewers.return_value = []
        self.assertFalse(self.solve().best.check.ok)
        self.judge.assert_not_called()


class JudgeTests(unittest.TestCase):
    def test_requires_explicit_user_supplied_cases(self):
        for data in ({}, {"language": "python", "cases": []}, {"language": "python", "cases": [{}]}):
            with self.subTest(data=data), self.assertRaises(ExamError):
                read_config(data)

    def test_expected_blank_is_valid_and_comparison_preserves_inner_whitespace(self):
        self.assertEqual(read_config({"language": "python", "cases": [{"input": "", "expected": ""}]}),
                         ("python", (Case("", ""),)))
        self.assertEqual(normalized("A \r\nB\t\n"), normalized("A\nB"))
        self.assertNotEqual(normalized("A B"), normalized("A  B"))

    def test_code_fences_are_removed_and_empty_check_is_not_success(self):
        self.assertEqual(candidate_code("\x60\x60\x60python\nprint(42)\n\x60\x60\x60", "python"), "print(42)")
        self.assertEqual(candidate_code("x" * 17000, "python"), "")
        self.assertFalse(Check(()).ok)

    def build(self):
        return DockerJudge("docker", "python", (Case("21\n", "42"),), threading.Event(), lambda: {})

    def test_missing_docker_does_not_start_any_process(self):
        judge = self.build()
        judge.docker = None
        with patch("neo_coding_exam.subprocess.run") as run:
            with self.assertRaisesRegex(ExamError, "로컬 Docker"):
                judge.prepare()
        run.assert_not_called()

    def test_remote_docker_endpoint_is_rejected(self):
        judge = self.build()
        with patch.object(judge, "_meta", return_value=subprocess.CompletedProcess([], 0, "ssh://some-host")) as run:
            with self.assertRaisesRegex(ExamError, "이 컴퓨터"):
                judge.prepare()
        run.assert_called_once()

    def test_image_is_pinned_at_preflight_without_pull(self):
        judge = self.build()
        image = "sha256:" + "a" * 64
        with patch.object(judge, "_meta", side_effect=[
            subprocess.CompletedProcess([], 0, "npipe:////./pipe/docker_engine\n"),
            subprocess.CompletedProcess([], 0, "linux\n"),
            subprocess.CompletedProcess([], 0, image + "\n"),
        ]) as run:
            judge.prepare()
        self.assertEqual(judge.image, image)
        self.assertEqual(run.call_args.args[0], ["docker", "--host", "npipe:////./pipe/docker_engine",
                                                 "image", "inspect", "--format", "{{.Id}}", "python:3.12-slim"])

    def test_docker_settings_only_check_and_uses_local_engine(self):
        image = "sha256:" + "b" * 64
        with patch.object(DockerJudge, "_meta", side_effect=[
            subprocess.CompletedProcess([], 0, "unix:///var/run/docker.sock"),
            subprocess.CompletedProcess([], 0, "linux"),
            subprocess.CompletedProcess([], 0, image),
            subprocess.CompletedProcess([], 1, ""),
        ]) as run:
            self.assertEqual(docker_status("docker", lambda: {}),
                             {"ready": True, "images": {"python": True, "javascript": False}})
        self.assertFalse(any("pull" in call.args[0] for call in run.call_args_list))

    def test_explicit_image_download_uses_only_official_selected_image(self):
        image = "sha256:" + "a" * 64
        with patch.object(DockerJudge, "_meta", side_effect=[
            subprocess.CompletedProcess([], 0, "unix:///var/run/docker.sock"),
            subprocess.CompletedProcess([], 0, "linux"),
            subprocess.CompletedProcess([], 1, ""),
            subprocess.CompletedProcess([], 0, ""),
            subprocess.CompletedProcess([], 0, image),
        ]) as run:
            self.assertEqual(pull_language_image("docker", "javascript", lambda: {}), {"ok": True})
        calls = run.call_args_list
        self.assertEqual(calls[3].args[0][-3:], ["image", "pull", "docker.io/library/node:22-bookworm-slim"])
        self.assertEqual(calls[3].kwargs["timeout"], 300)

    def test_invalid_language_cannot_select_arbitrary_image(self):
        with patch.object(DockerJudge, "_meta") as run, self.assertRaises(ExamError):
            pull_language_image("docker", "untrusted/repository", lambda: {})
        run.assert_not_called()

    def test_run_has_no_network_or_bind_mount_and_never_sends_expected_output(self):
        judge = DockerJudge("docker", "python", (Case("21\n", "expected-output-only"),), threading.Event(), lambda: {})
        judge.client = ["docker", "--host", "unix:///var/run/docker.sock"]
        process = Mock(returncode=0, stdin=io.BytesIO(), stdout=io.BytesIO(b"expected-output-only\n"), stderr=io.BytesIO())
        process.poll.return_value = 0
        with patch("neo_coding_exam.subprocess.Popen", return_value=process) as start:
            result = judge.check("print(2 * int(input()))")
        self.assertTrue(result.ok)
        args = start.call_args.args[0]
        for flag in ("--network=none", "--read-only", "--pull=never", "--cap-drop=ALL"):
            self.assertIn(flag, args)
        self.assertFalse(any(arg.startswith(("--volume", "--mount")) for arg in args))
        self.assertNotIn("expected-output-only", " ".join(args))

    def test_real_mismatch_is_not_success_when_process_returns_zero(self):
        judge = self.build()
        judge.client = ["docker"]
        process = Mock(returncode=0, stdin=io.BytesIO(), stdout=io.BytesIO(b"41\n"), stderr=io.BytesIO())
        process.poll.return_value = 0
        with patch("neo_coding_exam.subprocess.Popen", return_value=process):
            result = judge.check("print(41)")
        self.assertEqual(result.outcomes, ("출력 불일치",))

    def test_docker_failure_is_not_misrepresented_as_wrong_answer(self):
        judge = self.build()
        judge.client = ["docker"]
        process = Mock(returncode=125, stdin=io.BytesIO(), stdout=io.BytesIO(), stderr=io.BytesIO())
        process.poll.return_value = 125
        with patch("neo_coding_exam.subprocess.Popen", return_value=process):
            with self.assertRaisesRegex(ExamError, "채점 환경"):
                judge.check("print(42)")

    def test_output_limit_is_detected_even_when_process_exits_immediately(self):
        judge = self.build()
        judge.client = ["docker"]
        process = Mock(returncode=0, stdin=io.BytesIO(), stdout=io.BytesIO(b"x" * 65537), stderr=io.BytesIO())
        process.poll.return_value = 0
        with patch("neo_coding_exam.subprocess.Popen", return_value=process):
            self.assertEqual(judge.check("print(42)").outcomes, ("출력 한도 초과",))


class AppIntegration(unittest.TestCase):
    def test_cloud_exam_commands_are_isolated_from_project_connectors(self):
        tree = ast.parse((Path(__file__).parents[1] / "cloud.py").read_text(encoding="utf-8"))
        command = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_cmd")
        namespace = {
            "OV": Mock(**{"get.return_value": {"coding_exam": True}}),
            "providers": types.SimpleNamespace(launch=lambda value: [value]),
            "BIN": {"claude": "fake-claude", "codex": "fake-codex"},
            "model_of": lambda who: "fake-model",
            "effort_of": lambda who, edit: "medium",
        }
        exec(compile(ast.Module(body=[command], type_ignores=[]), "<exam adapter>", "exec"), namespace)
        claude, _ = namespace["_cmd"]("claude", "answer", ".", False, None, "out")
        codex, stdin = namespace["_cmd"]("codex", "answer", ".", False, None, "out")
        self.assertEqual(claude[claude.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", claude)
        self.assertIn("--ignore-user-config", codex)
        self.assertIn("read-only", codex)
        self.assertIn('web_search="disabled"', codex)
        self.assertEqual(stdin, "answer")

    def test_exam_controls_are_sent_only_for_a_study_nexus_request(self):
        root = Path(__file__).parents[1]
        server = (root / "server.py").read_text(encoding="utf-8")
        frontend = (root / "index.html").read_text(encoding="utf-8")
        study = (root / "workspace.js").read_text(encoding="utf-8")
        self.assertIn('if d.get("study") is True and model == "cloud:meeting":', server)
        self.assertIn("submit({model:'cloud:meeting',exam})", frontend)
        self.assertIn("req.coding_exam=opt.exam", frontend)
        self.assertRegex(study, re.compile(r"data-coding-exam.*AI 코딩 시험"))
