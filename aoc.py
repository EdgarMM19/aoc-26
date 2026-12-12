#!/usr/bin/env python3
"""Advent of Code 2026 helper: scaffold days, fetch inputs/examples, check, solve, submit.

Usage (normally via the Makefile):
    python aoc.py day <N>          scaffold day_N and fetch input + examples
    python aoc.py fetch <N>        (re)fetch input + examples (run again after part 1 for part 2's example)
    python aoc.py debug <N> <P>    run part P on the example and show all its output
    python aoc.py check <N> <P>    run part P on the example and compare to the gold file
    python aoc.py solve <N> <P>    run part P on the real input and print the answer
    python aoc.py submit <N> <P>   solve part P and submit the answer

The session cookie is read from $AOC_SESSION or from the .session file at the repo root.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

YEAR = int(os.environ.get("AOC_YEAR", "2026"))
ROOT = Path(__file__).resolve().parent
BASE_URL = f"https://adventofcode.com/{YEAR}/day"
USER_AGENT = os.environ.get("AOC_USER_AGENT", "aoc26-personal-tooling (python urllib)")

TEMPLATE = '''import sys


def main(data: str):
    pass


if __name__ == "__main__":
    print(main(sys.stdin.read()))
'''

GREEN, RED, YELLOW, RESET = "\033[32m", "\033[31m", "\033[33m", "\033[0m"


def die(msg: str) -> None:
    print(f"{RED}{msg}{RESET}", file=sys.stderr)
    sys.exit(1)


def day_dir(day: int) -> Path:
    return ROOT / f"day_{day}"


# ---------------------------------------------------------------- HTTP

def session_cookie() -> str:
    token = os.environ.get("AOC_SESSION", "").strip()
    if not token:
        path = ROOT / ".session"
        if path.exists():
            token = path.read_text().strip()
    if not token:
        die("No session cookie. Put it in .session (or export AOC_SESSION). See README.")
    return token


def request(url: str, data: dict | None = None) -> str:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers={
        "Cookie": f"session={session_cookie()}",
        "User-Agent": USER_AGENT,
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            die(f"404 for {url} - puzzle not unlocked yet?")
        if e.code in (400, 500):
            die(f"{e.code} for {url} - session cookie probably expired, refresh .session")
        raise


# ---------------------------------------------------------------- fetch

def extract_examples(page: str) -> list[tuple[str | None, str | None]]:
    """Best-effort guess of (example input, example answer) for each part on the puzzle page.

    Input: first <pre><code> block of the part. Answer: last <code><em> in the part.
    These are heuristics - always eyeball ex*.in / ex*.gold before trusting them.
    """
    results = []
    for article in re.findall(r'<article class="day-desc">(.*?)</article>', page, re.S):
        pre = re.search(r"<pre><code>(.*?)</code></pre>", article, re.S)
        example = html.unescape(re.sub(r"<[^>]+>", "", pre.group(1))) if pre else None
        answers = re.findall(r"<code><em>(.*?)</em></code>", article, re.S)
        if not answers:
            answers = re.findall(r"<em><code>(.*?)</code></em>", article, re.S)
        answer = html.unescape(re.sub(r"<[^>]+>", "", answers[-1])) if answers else None
        results.append((example, answer))
    return results


def write_if_empty(path: Path, content: str, label: str) -> None:
    if path.exists() and path.read_text().strip():
        print(f"  {label}: kept existing {path.relative_to(ROOT)}")
        return
    path.write_text(content)
    print(f"  {label}: wrote {path.relative_to(ROOT)}")


def fetch(day: int) -> None:
    d = day_dir(day)
    d.mkdir(exist_ok=True)
    print(f"Fetching day {day}...")

    inp = d / "input.in"
    if not (inp.exists() and inp.stat().st_size):
        inp.write_text(request(f"{BASE_URL}/{day}/input"))
        print(f"  input: wrote {inp.relative_to(ROOT)}")
    else:
        print(f"  input: kept existing {inp.relative_to(ROOT)}")

    page = request(f"{BASE_URL}/{day}")
    (d / "puzzle.html").write_text(page)
    examples = extract_examples(page)
    for part, (example, answer) in enumerate(examples, start=1):
        # Part 2 usually reuses part 1's example input.
        example = example if example is not None else (examples[0][0] if examples else None)
        if example is not None:
            write_if_empty(d / f"ex{part}.in", example, f"ex{part}.in")
        if answer is not None:
            write_if_empty(d / f"ex{part}.gold", answer + "\n", f"ex{part}.gold")
    if len(examples) < 2:
        print(f"  {YELLOW}part 2 not unlocked yet - run `make fetch {day}` again after part 1{RESET}")
    print(f"  {YELLOW}examples are guessed from the page: double-check ex*.in / ex*.gold{RESET}")


def scaffold(day: int) -> None:
    d = day_dir(day)
    d.mkdir(exist_ok=True)
    for part in (1, 2):
        sol = d / f"solution{part}.py"
        if not sol.exists():
            sol.write_text(TEMPLATE)
        for name in (f"ex{part}.in", f"ex{part}.gold"):
            (d / name).touch()
    print(f"Created day_{day}")
    fetch(day)


# ---------------------------------------------------------------- run

def run(day: int, part: int, input_file: Path) -> tuple[str, float]:
    sol = day_dir(day) / f"solution{part}.py"
    if not sol.exists():
        die(f"{sol.relative_to(ROOT)} not found (run `make day {day}`)")
    if not input_file.exists() or not input_file.read_text().strip():
        die(f"{input_file.relative_to(ROOT)} is empty")
    start = time.perf_counter()
    with input_file.open() as stdin:
        proc = subprocess.run([sys.executable, str(sol)], stdin=stdin,
                              stdout=subprocess.PIPE, cwd=sol.parent, text=True)
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        die(f"solution{part}.py exited with code {proc.returncode}")
    lines = proc.stdout.strip().splitlines()
    return (lines[-1].strip() if lines else ""), elapsed


def debug(day: int, part: int) -> None:
    """Run part P on its example and show everything it prints, unfiltered."""
    d = day_dir(day)
    sol, input_file = d / f"solution{part}.py", d / f"ex{part}.in"
    if not sol.exists():
        die(f"{sol.relative_to(ROOT)} not found (run `make day {day}`)")
    with input_file.open() as stdin:
        sys.exit(subprocess.run([sys.executable, str(sol)], stdin=stdin, cwd=d).returncode)


def check(day: int, part: int) -> None:
    d = day_dir(day)
    gold_file = d / f"ex{part}.gold"
    gold = gold_file.read_text().strip() if gold_file.exists() else ""
    if not gold:
        die(f"{gold_file.relative_to(ROOT)} is empty - fill in the expected example answer")
    got, elapsed = run(day, part, d / f"ex{part}.in")
    if got == gold:
        print(f"{GREEN}✓ Part {part} example OK: {got}{RESET}  ({elapsed:.3f}s)")
    else:
        die(f"✗ Part {part} example mismatch: expected {gold!r}, got {got!r}")


def solve(day: int, part: int) -> str:
    answer, elapsed = run(day, part, day_dir(day) / "input.in")
    (day_dir(day) / f"{part}.out").write_text(answer + "\n")
    print(f"Part {part}: {answer}  ({elapsed:.3f}s)")
    return answer


# ---------------------------------------------------------------- submit

def submit(day: int, part: int) -> None:
    answer = solve(day, part)
    if not answer or answer == "None":
        die("Refusing to submit an empty/None answer")

    log_file = day_dir(day) / "submissions.json"
    log = json.loads(log_file.read_text()) if log_file.exists() else {}
    previous = log.get(str(part), {})
    if answer in previous:
        die(f"Already submitted {answer!r} for part {part}: {previous[answer]}")

    page = request(f"{BASE_URL}/{day}/answer", {"level": part, "answer": answer})
    article = re.search(r"<article>(.*?)</article>", page, re.S)
    text = re.sub(r"<[^>]+>", "", article.group(1) if article else page)
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()

    if "That's the right answer" in text:
        verdict, color = "correct", GREEN
    elif "not the right answer" in text:
        verdict, color = "wrong" + (" (too high)" if "too high" in text else
                                    " (too low)" if "too low" in text else ""), RED
    elif "gave an answer too recently" in text:
        verdict, color = None, YELLOW  # rate limited: don't record
    elif "Did you already complete it" in text:
        verdict, color = None, YELLOW
    else:
        verdict, color = None, YELLOW

    print(f"{color}{text}{RESET}")
    if verdict:
        log.setdefault(str(part), {})[answer] = verdict
        log_file.write_text(json.dumps(log, indent=2) + "\n")
    if verdict == "correct" and part == 1:
        copy_part1_to_part2(day)
        print("Fetching part 2 example...")
        fetch(day)


def copy_part1_to_part2(day: int) -> None:
    """Start part 2 from part 1's code, unless part 2 already has real work in it."""
    d = day_dir(day)
    sol2 = d / "solution2.py"
    if sol2.exists() and sol2.read_text().strip() not in ("", TEMPLATE.strip()):
        print(f"  {YELLOW}solution2.py already edited - not overwriting it with part 1{RESET}")
        return
    sol2.write_text((d / "solution1.py").read_text())
    print("  copied solution1.py -> solution2.py")


# ---------------------------------------------------------------- main

def main(argv: list[str]) -> None:
    if len(argv) < 2 or not argv[1].isdigit():
        die(__doc__)
    cmd, day = argv[0], int(argv[1])
    part = int(argv[2]) if len(argv) > 2 else 1
    if cmd == "day":
        scaffold(day)
    elif cmd == "fetch":
        fetch(day)
    elif cmd == "debug":
        debug(day, part)
    elif cmd == "check":
        check(day, part)
    elif cmd == "solve":
        solve(day, part)
    elif cmd == "submit":
        submit(day, part)
    else:
        die(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
