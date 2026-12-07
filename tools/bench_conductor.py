"""Nexus Full · Nexus Eco · 지휘자 모드를 같은 작은 코딩 과제 5개로 비교하는 로컬 벤치마크.

실제 AI를 호출하므로 구독 사용량이 듭니다. CI에서는 실행하지 않습니다 (CI 환경 변수가 있으면 바로 끝납니다).
NEO가 켜져 있어야 하며, NEO의 로컬 HTTP API(기본 http://127.0.0.1:8787)로만 요청합니다.

사용법:
    python tools/bench_conductor.py --yes
    python tools/bench_conductor.py --yes --modes conductor --tasks 2 --out ~/Desktop/neo-bench.json

기록하는 값: 걸린 시간 · 실패 수 · AI 호출 수(에이전트 카드 + 지휘자가 팀원에게 물은 횟수) · 만든 파이썬 파일이 실행되고 기대 출력과 맞는지.
결과는 이 컴퓨터, 이 시점, 이 과제에 대한 한 번의 측정이에요. 어느 모드가 더 빠르거나 낫다는 일반적인 결론으로 쓰지 마세요.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

TASKS = [
    ("fizzbuzz.py", "작업 폴더에 fizzbuzz.py 를 만들어 줘. 1부터 15까지 한 줄에 하나씩 출력하고, 3의 배수는 Fizz, 5의 배수는 Buzz, "
                    "둘 다면 FizzBuzz 를 출력해. 다른 출력은 하지 마.",
     "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz"),
    ("primes.py", "작업 폴더에 primes.py 를 만들어 줘. 30보다 작은 소수를 공백 하나로 구분해 한 줄로 출력해. 다른 출력은 하지 마.",
     "2 3 5 7 11 13 17 19 23 29"),
    ("fib.py", "작업 폴더에 fib.py 를 만들어 줘. F(1)=1, F(2)=1 인 피보나치 수열의 F(20) 값만 출력해.", "6765"),
    ("roman.py", "작업 폴더에 roman.py 를 만들어 줘. 정수를 로마 숫자로 바꾸는 함수를 만들고 1994를 바꾼 결과만 출력해.", "MCMXCIV"),
    ("wordcount.py", "작업 폴더에 wordcount.py 를 만들어 줘. 문자열 'the cat and the hat and the bat' 의 단어 수를 세서 "
                     "단어 알파벳 순으로 '단어 개수' 형식으로 한 줄씩 출력해. 다른 출력은 하지 마.",
     "and 2\nbat 1\ncat 1\nhat 1\nthe 3"),
]
MODES = {"full": {"eco": False, "conductor": False}, "eco": {"eco": True, "conductor": False},
         "conductor": {"eco": False, "conductor": True}}


def api(base, path, body=None, timeout=30):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    return urllib.request.urlopen(req, timeout=timeout)


def count_events(lines):
    """NEO가 보내는 ndjson 이벤트에서 AI 호출 수·실패 수·배지를 센다."""
    calls = fails = team_calls = 0
    badges, errors = [], []
    for raw in lines:
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        ts = e.get("tool_start") or {}
        te = e.get("tool_end") or {}
        st = e.get("agent_step") or {}
        if ts.get("name") == "agent":
            calls += 1
        if te.get("name") == "agent" and str(te.get("output", "")).startswith("[오류]"):
            fails += 1
        if str(st.get("text", "")).startswith("팀원에게 질문"):
            team_calls += 1
        if e.get("badge"):
            badges.append(e["badge"])
        if e.get("error"):
            errors.append(str(e["error"])[:200])
            fails += 1
    return {"agent_calls": calls, "team_calls": team_calls, "ai_calls": calls + team_calls,
            "failures": fails, "badges": badges[-8:], "errors": errors}


def run_python(path, expected, timeout=20):
    if not path.is_file():
        return {"exists": False, "runs": False, "correct": False}
    try:
        r = subprocess.run([sys.executable, "-I", path.name], cwd=str(path.parent), capture_output=True, text=True,
                           timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"exists": True, "runs": False, "correct": False, "note": "시간 초과"}
    out = "\n".join(line.rstrip() for line in r.stdout.strip().splitlines())
    return {"exists": True, "runs": r.returncode == 0, "correct": r.returncode == 0 and out == expected}


def one(base, mode, i, filename, prompt, expected, timeout):
    with tempfile.TemporaryDirectory(prefix=f"neo-bench-{mode}-") as folder:
        body = {"model": "cloud:meeting", "kind": "code", "folder": folder, "conv": f"bench-{mode}-{i}-{int(time.time())}",
                "messages": [{"role": "user", "content": prompt}]}
        t0 = time.monotonic()
        lines = []
        try:
            with api(base, "/api/chat", body, timeout=timeout) as r:
                for raw in r:
                    lines.append(raw.decode("utf-8", "replace"))
            transport = ""
        except Exception as e:  # noqa: BLE001
            transport = type(e).__name__
        secs = time.monotonic() - t0
        row = {"mode": mode, "task": filename, "secs": round(secs, 1), **count_events(lines),
               **run_python(Path(folder) / filename, expected)}
        if transport:
            row["failures"] += 1
            row["errors"].append(f"요청 실패: {transport}")
        return row


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=int(os.environ.get("LOCAL_CLAUDE_PORT", "8787")))
    ap.add_argument("--modes", default="full,eco,conductor")
    ap.add_argument("--tasks", type=int, default=len(TASKS))
    ap.add_argument("--timeout", type=int, default=1800, help="과제 하나의 최대 대기 시간(초)")
    ap.add_argument("--out", default="")
    ap.add_argument("--yes", action="store_true", help="실제 AI 호출과 구독 사용량 차감에 동의")
    a = ap.parse_args(argv)
    try:                       # 윈도우 콘솔 기본 인코딩(cp1252 등)에서도 한글 안내가 깨지지 않게
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        print("CI 환경에서는 실행하지 않아요 (실제 AI를 호출하는 벤치마크예요).")
        return 2
    if not a.yes:
        print("실제 AI를 호출해 구독 사용량이 들어요. 괜찮으면 --yes 를 붙여 다시 실행해 주세요.")
        return 2
    base = f"http://127.0.0.1:{a.port}"
    try:
        with api(base, "/api/settings") as r:
            saved = json.load(r)
    except Exception:  # noqa: BLE001
        print(f"NEO에 연결하지 못했어요 ({base}). NEO를 켠 뒤 다시 실행해 주세요.")
        return 1
    keep = {"eco": bool(saved.get("eco")), "conductor": bool(saved.get("conductor"))}
    modes = [m.strip() for m in a.modes.split(",") if m.strip() in MODES]
    rows = []
    try:
        for mode in modes:
            api(base, "/api/ai/prefs", MODES[mode]).close()
            for i, (filename, prompt, expected) in enumerate(TASKS[:a.tasks]):
                print(f"[{mode}] {filename} …", flush=True)
                row = one(base, mode, i, filename, prompt, expected, a.timeout)
                rows.append(row)
                print(f"  {row['secs']}초 · AI 호출 {row['ai_calls']}회(팀원 질문 {row['team_calls']}) · 실패 {row['failures']} · "
                      f"실행 {'됨' if row['runs'] else '안 됨'} · 출력 {'일치' if row['correct'] else '불일치'}", flush=True)
    finally:
        api(base, "/api/ai/prefs", keep).close()        # 원래 모드로 되돌린다
    print("\n모드별 합계 (한 번의 측정이에요)")
    for mode in modes:
        rs = [r for r in rows if r["mode"] == mode]
        if rs:
            print(f"- {mode}: 총 {sum(r['secs'] for r in rs):.0f}초 · AI 호출 {sum(r['ai_calls'] for r in rs)}회 · "
                  f"실패 {sum(r['failures'] for r in rs)} · 출력 일치 {sum(r['correct'] for r in rs)}/{len(rs)}")
    if a.out:
        Path(os.path.expanduser(a.out)).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"결과 저장: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
