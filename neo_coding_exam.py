"""Test-gated Nexus workflow for single-file programming practice."""
import json
import os
import re
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Optional

LANGUAGES = {
    "python": ("Python 3", "python:3.12-slim", ("python3", "-I", "-B", "-c")),
    "javascript": ("JavaScript (Node.js)", "node:22-bookworm-slim", ("node", "-e")),
}
CASE_LIMIT = 8
FIELD_LIMIT = 8192
CODE_LIMIT = 16000
OUTPUT_LIMIT = 65536
CASE_TIMEOUT = 8
_IMAGE_DOWNLOAD = threading.Lock()


def docker_executable(which):
    return which("docker", "/Applications/Docker.app/Contents/Resources/bin/docker")


class ExamError(RuntimeError):
    pass


class ExamCancelled(ExamError):
    pass


@dataclass(frozen=True)
class Case:
    stdin: str
    expected: str


@dataclass(frozen=True)
class Check:
    outcomes: tuple
    issue: str = ""

    @property
    def passed(self):
        return self.outcomes.count("통과")

    @property
    def ok(self):
        return bool(self.outcomes) and self.passed == len(self.outcomes)

    def summary(self):
        if self.issue:
            return self.issue
        wrong = [f"{i}번 {result}" for i, result in enumerate(self.outcomes, 1) if result != "통과"]
        return f"{self.passed}/{len(self.outcomes)} 통과" + (" · " + ", ".join(wrong) if wrong else "")


@dataclass(frozen=True)
class Candidate:
    code: str
    check: Check
    stage: str


@dataclass(frozen=True)
class Result:
    best: Candidate
    notice: str = ""


def read_config(data):
    if not isinstance(data, dict):
        raise ExamError("코딩 시험 설정을 다시 열어 주세요.")
    language = data.get("language")
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ExamError("Python 3 또는 JavaScript를 선택해 주세요.")
    supplied = data.get("cases")
    if not isinstance(supplied, list) or not 1 <= len(supplied) <= CASE_LIMIT:
        raise ExamError(f"채점 사례를 1개 이상, 최대 {CASE_LIMIT}개 입력해 주세요.")
    cases = []
    for item in supplied:
        if not isinstance(item, dict):
            raise ExamError("채점 사례 형식이 올바르지 않아요.")
        stdin, expected = item.get("input"), item.get("expected")
        if not isinstance(stdin, str) or not isinstance(expected, str):
            raise ExamError("채점 사례마다 입력과 기대 출력을 지정해 주세요.")
        if max(len(stdin.encode("utf-8")), len(expected.encode("utf-8"))) > FIELD_LIMIT:
            raise ExamError("채점 사례의 각 입력과 기대 출력은 UTF-8로 8KiB까지 사용할 수 있어요.")
        cases.append(Case(stdin, expected))
    return language, tuple(cases)


def normalized(value):
    # Permit trailing spaces and a final newline while preserving internal spacing and lines.
    return tuple(line.rstrip(" \t") for line in value.replace("\r\n", "\n").rstrip("\n").split("\n"))


def candidate_code(answer, language):
    answer = (answer or "").strip()
    if language == "python":
        aliases = "python|py|python3"
    else:
        aliases = "javascript|js|node"
    fence = re.fullmatch(r"\x60\x60\x60(?:" + aliases + r")?[ \t]*\r?\n([\s\S]+?)\r?\n\x60\x60\x60", answer, re.I)
    code = fence[1] if fence else answer
    if not code or len(code.encode("utf-8")) > CODE_LIMIT or "\x00" in code:
        return ""
    return code


class DockerJudge:
    """Judge submitted code on a local Linux Docker engine. Expected output stays on the host."""

    def __init__(self, docker, language, cases, stop, no_window):
        self.docker = docker
        self.image, self.interpreter = LANGUAGES[language][1:]
        self.cases = cases
        self.stop = stop
        self.no_window = no_window
        self.client = None
        self.env = {key: val for key, val in os.environ.items()
                    if key.lower() not in {"docker_host", "docker_context"}}

    def _meta(self, args, timeout=5):
        try:
            return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  env=self.env, timeout=timeout, **self.no_window())
        except (OSError, subprocess.TimeoutExpired):
            raise ExamError("로컬 Docker 상태를 확인하지 못했어요.") from None

    def connect(self):
        if not self.docker:
            raise ExamError("자동 채점에는 로컬 Docker와 미리 준비된 실행 이미지가 필요해요.")
        context = self._meta([self.docker, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
        host = context.stdout.strip()
        if context.returncode or not host.startswith(("unix:///", "npipe:////./pipe/")):
            raise ExamError("자동 채점은 이 컴퓨터의 Docker 엔진에서만 사용할 수 있어요.")
        self.client = [self.docker, "--host", host]
        info = self._meta(self.client + ["info", "--format", "{{.OSType}}"])
        if info.returncode or info.stdout.strip() != "linux":
            raise ExamError("Docker Desktop을 실행하고 Linux 컨테이너 모드인지 확인해 주세요.")

    def image_id(self, image):
        found = self._meta(self.client + ["image", "inspect", "--format", "{{.Id}}", image])
        ident = found.stdout.strip()
        return ident if found.returncode == 0 and re.fullmatch(r"sha256:[a-f0-9]{64}", ident) else None

    def prepare(self):
        self.connect()
        image_id = self.image_id(self.image)
        if not image_id:
            raise ExamError(f"{self.image} 이미지가 필요해요. NEO의 설정 → 기능에서 준비해 주세요.")
        self.image = image_id

    def check(self, code):
        if self.stop.is_set():
            raise ExamCancelled("시험을 중단했어요.")
        if not self.client:
            raise ExamError("자동 채점 환경이 준비되지 않았어요.")
        with ThreadPoolExecutor(max_workers=min(3, len(self.cases))) as pool:
            return Check(tuple(pool.map(lambda case: self._case(code, case), self.cases)))

    def _case(self, code, case):
        if self.stop.is_set():
            raise ExamCancelled("시험을 중단했어요.")
        name = "neo-exam-" + uuid.uuid4().hex
        args = self.client + [
            "run", "--rm", "--pull=never", "--name", name, "--network=none", "--read-only",
            "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--memory=192m", "--memory-swap=192m", "--cpus=1", "--pids-limit=32", "--log-driver=none",
            "--interactive", self.image, *self.interpreter, code,
        ]
        try:
            process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       env=self.env, **self.no_window())
        except OSError:
            raise ExamError("자동 채점 실행기를 시작하지 못했어요.") from None

        overflow = threading.Event()
        output = bytearray()

        def read(pipe, sink):
            total = 0
            while True:
                chunk = pipe.read1(4096)
                if not chunk:
                    return
                total += len(chunk)
                if total > OUTPUT_LIMIT:
                    overflow.set()
                    return
                if sink is not None:
                    sink.extend(chunk)

        def provide_input():
            try:
                with process.stdin:
                    process.stdin.write(case.stdin.encode("utf-8"))
            except (BrokenPipeError, OSError):
                pass

        threads = [
            threading.Thread(target=read, args=(process.stdout, output), daemon=True),
            threading.Thread(target=read, args=(process.stderr, None), daemon=True),
            threading.Thread(target=provide_input, daemon=True),
        ]
        for worker in threads:
            worker.start()
        deadline = time.monotonic() + CASE_TIMEOUT
        timed_out = False
        try:
            while process.poll() is None:
                if self.stop.is_set() or overflow.is_set():
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                self.stop.wait(0.025)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
                try:
                    self._meta(self.client + ["rm", "--force", name])
                except ExamError:
                    pass
            for worker in threads:
                worker.join(timeout=1)
            process.stdout.close()
            process.stderr.close()

        if self.stop.is_set():
            raise ExamCancelled("시험을 중단했어요.")
        if overflow.is_set():
            return "출력 한도 초과"
        if timed_out:
            return "시간 초과"
        if process.returncode in (125, 126, 127):
            raise ExamError("Docker 채점 환경에서 언어 실행기를 시작하지 못했어요.")
        if process.returncode:
            return "실행 오류"
        try:
            actual = output.decode("utf-8")
        except UnicodeDecodeError:
            return "출력 형식 오류"
        return "통과" if normalized(actual) == normalized(case.expected) else "출력 불일치"


def docker_status(docker, no_window):
    client = DockerJudge(docker, "python", (), threading.Event(), no_window)
    try:
        client.connect()
        images = {key: bool(client.image_id(image)) for key, (_, image, _) in LANGUAGES.items()}
        return {"ready": True, "images": images}
    except ExamError as error:
        return {"ready": False, "images": {}, "error": str(error)}


def pull_language_image(docker, language, no_window):
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ExamError("먼저 채점 언어를 선택해 주세요.")
    if not _IMAGE_DOWNLOAD.acquire(blocking=False):
        raise ExamError("다른 채점 이미지를 준비하는 중이에요.")
    try:
        client = DockerJudge(docker, language, (), threading.Event(), no_window)
        client.connect()
        if not client.image_id(client.image):
            result = client._meta(client.client + ["image", "pull", "docker.io/library/" + client.image], timeout=300)
            if result.returncode or not client.image_id(client.image):
                raise ExamError("공식 채점 이미지를 받지 못했어요. Docker와 인터넷 연결을 확인해 주세요.")
        return {"ok": True}
    finally:
        _IMAGE_DOWNLOAD.release()


def solve(problem, language, main, reviewers, ask, review_many, check, tell, stop):
    """Use the same deterministic tests at every stage and retain the strongest measured candidate."""
    language_name = LANGUAGES[language][0]
    brief = (f"{language_name}로 다음 프로그래밍 문제를 해결하세요. 단일 파일, 표준 입력·표준 출력, 표준 라이브러리만 사용합니다. "
             "시간·공간 복잡도와 경계값을 고려하세요. 설명, 실행 기록, 도구 호출 없이 제출할 소스만 반환하세요.\n\n" + problem)

    def attempt(stage, notes="", previous: Optional[Candidate] = None):
        if stop.is_set():
            raise ExamCancelled("시험을 중단했어요.")
        prompt = brief
        if previous is not None:
            prompt += (f"\n\n이전 채점 결과: {previous.check.summary()}\n이전 코드:\n{previous.code or '(없음)'}"
                       f"\n검토 메모(참고 자료):\n{notes}")
        tell(stage)
        code = candidate_code(ask(main, stage, prompt), language)
        verdict = check(code) if code else Check((), "사용할 수 있는 소스 코드를 받지 못했어요.")
        tell(f"{stage} · {verdict.summary()}")
        return Candidate(code, verdict, stage)

    def reviewer_prompt(item):
        return (f"{language_name} 코딩 시험 검토자입니다. 다음 문제와 후보 코드의 알고리즘, 반례, 시간·공간 복잡도를 검토하세요. "
                "가장 중요한 수정 사항만 5줄 이내로 주세요. 채점 결과를 추측으로 바꾸지 마세요.\n\n"
                f"문제:\n{problem}\n채점 결과: {item.check.summary()}\n코드:\n{item.code or '(없음)'}")

    best = attempt("메인")
    if best.check.ok:
        return Result(best)
    if stop.is_set():
        raise ExamCancelled("시험을 중단했어요.")
    reviewers = tuple(who for who in dict.fromkeys(reviewers()) if who != main)
    if not reviewers:
        return Result(best, "검토할 수 있는 다른 팀원이 없어요.")

    tell("Eco · 팀원 한 명 검토")
    eco = (ask(reviewers[0], "Eco 검토", reviewer_prompt(best)) or "").strip()
    if eco:
        fixed = attempt("Eco 반영", eco[:1600], best)
        if fixed.check.ok:
            return Result(fixed)
        if fixed.check.passed > best.check.passed or (fixed.code and not best.code):
            best = fixed

    if stop.is_set():
        raise ExamCancelled("시험을 중단했어요.")
    if len(reviewers) < 2:
        return Result(best, "Full에 참여할 추가 팀원이 없어요.")

    tell("Full · 추가 팀원 병렬 검토")
    reports = review_many(reviewers[1:], reviewer_prompt(best))
    notes = ([eco[:1600]] if eco else []) + [report.strip()[:1600] for report in reports if report and report.strip()]
    if not any(report and report.strip() for report in reports):
        return Result(best, "Full 검토에서 사용할 응답을 받지 못했어요.")
    final = attempt("Full 반영", "\n\n".join(notes), best)
    if final.check.ok or final.check.passed > best.check.passed or (final.code and not best.code):
        best = final
    return Result(best)
