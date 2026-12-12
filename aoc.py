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
    # data = the whole input, without a trailing newline. With several examples in ex*.in
    # (separated by a §§§ line), this file is run once per example. Debug prints are fine:
    # only the last printed line counts as the answer.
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

# Several examples can live in one ex*.in file, separated by a line containing only this.
# ex*.gold then holds one expected answer per line, in the same order.
EXAMPLE_SEP = "§§§"

_EXAMPLE_INTRO = re.compile(r"\bexamples?\b", re.I)
# After the first example of a part, only these phrasings introduce another input
# ("For example, you could make a rectangle..." is just an illustration).
_MORE_EXAMPLES = re.compile(r"\b(another|larger|bigger|second|third|more|other|additional)\b.*\bexamples?\b", re.I)
_NOT_NEW_EXAMPLE = re.compile(r"\b(before|again|above|same|previous|earlier|this example|that example)\b", re.I)


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment))


def _guess_answer(fragment: str) -> str | None:
    """Last bolded single token in the fragment, preferring ones with a digit in them."""
    tokens = [t.strip() for t in map(_text, re.findall(r"<em[^>]*>(.*?)</em>", fragment, re.S))]
    tokens = [t for t in tokens if t and " " not in t]
    with_digit = [t for t in tokens if re.search(r"\d", t)]
    return (with_digit or tokens or [None])[-1]


def extract_examples(page: str) -> list[list[tuple[str, str | None]]]:
    """Best-effort guess of the examples of each part: a list of (input, answer) per part.

    An example is a <pre><code> block whose introducing sentence mentions "example" (and isn't
    "the example from before"); its answer is the last bolded value before the next example.
    A part with no new example (usually part 2) reuses part 1's first example input.
    These are heuristics - always eyeball ex*.in / ex*.gold before trusting them.
    """
    parts = []
    for article in re.findall(r'<article class="day-desc">(.*?)</article>', page, re.S):
        blocks = list(re.finditer(r"<pre><code>(.*?)</code></pre>", article, re.S))
        starts = []
        for m in blocks:
            before = article[:m.start()]
            paragraph = before[max(before.rfind("<p>"), before.rfind("</pre>")):]
            sentence = re.split(r"[.!?]\s", _text(paragraph).strip())[-1]
            pattern = _MORE_EXAMPLES if starts else _EXAMPLE_INTRO
            if pattern.search(sentence) and not _NOT_NEW_EXAMPLE.search(sentence):
                starts.append(m)
        if not starts and blocks and not parts:  # part 1 with unusual wording: take the first block
            starts = blocks[:1]
        # The last paragraph is the question for your real input ("connect the 1000 pairs..."),
        # so its numbers are never the example's answer.
        body = article[:article.rfind("<p>")] if article.count("<p>") > 1 else article
        examples = []
        for i, m in enumerate(starts):
            stop = starts[i + 1].start() if i + 1 < len(starts) else len(body)
            examples.append((_text(m.group(1)).strip("\n"), _guess_answer(body[m.end():stop])))
        if not examples and parts and parts[0]:
            answer = _guess_answer(body)
            if answer and re.search(r"\d", answer):
                examples = [(parts[0][0][0], answer)]
        parts.append(examples)
    return parts


def split_examples(text: str) -> list[str]:
    chunks = re.split(rf"^[ \t]*{re.escape(EXAMPLE_SEP)}[ \t]*$", text, flags=re.M)
    return [c.strip("\n") for c in chunks if c.strip()]


def write_if_empty(path: Path, content: str, label: str) -> None:
    if path.exists() and path.read_text().strip():
        print(f"  {label}: kept existing {path.relative_to(ROOT)}")
        return
    path.write_text(content.rstrip("\n"))
    print(f"  {label}: wrote {path.relative_to(ROOT)}")


def fetch(day: int) -> None:
    d = day_dir(day)
    d.mkdir(exist_ok=True)
    print(f"Fetching day {day}...")

    inp = d / "input.in"
    if not (inp.exists() and inp.stat().st_size):
        inp.write_text(request(f"{BASE_URL}/{day}/input").rstrip("\n"))
        print(f"  input: wrote {inp.relative_to(ROOT)}")
    else:
        print(f"  input: kept existing {inp.relative_to(ROOT)}")

    page = request(f"{BASE_URL}/{day}")
    (d / "puzzle.html").write_text(page)
    parts = extract_examples(page)
    for part, examples in enumerate(parts, start=1):
        if not examples:
            print(f"  {YELLOW}ex{part}: no example found on the page{RESET}")
            continue
        write_if_empty(d / f"ex{part}.in", f"\n{EXAMPLE_SEP}\n".join(e for e, _ in examples), f"ex{part}.in")
        answers = [a for _, a in examples]
        if all(answers):
            write_if_empty(d / f"ex{part}.gold", "\n".join(answers), f"ex{part}.gold")
        else:
            print(f"  {YELLOW}ex{part}.gold: couldn't find every answer, fill it in by hand{RESET}")
        if len(examples) > 1:
            print(f"  ex{part}: {len(examples)} examples")
    if len(parts) < 2:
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

def solution_path(day: int, part: int) -> Path:
    sol = day_dir(day) / f"solution{part}.py"
    if not sol.exists():
        die(f"{sol.relative_to(ROOT)} not found (run `make day {day}`)")
    return sol


def run(day: int, part: int, data: str, capture: bool = True) -> tuple[str, float]:
    """Run a solution with `data` on stdin. Returns (last printed line, seconds)."""
    sol = solution_path(day, part)
    start = time.perf_counter()
    proc = subprocess.run([sys.executable, str(sol)], input=data, text=True, cwd=sol.parent,
                          stdout=subprocess.PIPE if capture else None)
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        if capture and proc.stdout:
            print(proc.stdout, end="")
        die(f"solution{part}.py exited with code {proc.returncode}")
    lines = (proc.stdout or "").strip().splitlines()
    return (lines[-1].strip() if lines else ""), elapsed


def load_examples(day: int, part: int) -> list[str]:
    path = day_dir(day) / f"ex{part}.in"
    examples = split_examples(path.read_text()) if path.exists() else []
    if not examples:
        die(f"{path.relative_to(ROOT)} is empty")
    return examples


def debug(day: int, part: int) -> None:
    """Run part P on each example and show everything it prints, unfiltered."""
    examples = load_examples(day, part)
    for i, example in enumerate(examples, start=1):
        if len(examples) > 1:
            print(f"{YELLOW}── example {i}/{len(examples)} ──{RESET}", flush=True)
        run(day, part, example, capture=False)


def check(day: int, part: int) -> None:
    examples = load_examples(day, part)
    gold_file = day_dir(day) / f"ex{part}.gold"
    golds = [g.strip() for g in gold_file.read_text().splitlines() if g.strip()] if gold_file.exists() else []
    if not golds:
        die(f"{gold_file.relative_to(ROOT)} is empty - fill in the expected example answer(s)")
    if len(golds) != len(examples):
        die(f"{len(examples)} examples in ex{part}.in but {len(golds)} answers in ex{part}.gold "
            "(one answer per line)")
    failed = 0
    for i, (example, gold) in enumerate(zip(examples, golds), start=1):
        got, elapsed = run(day, part, example)
        label = f"Part {part} example {i}/{len(examples)}" if len(examples) > 1 else f"Part {part} example"
        if got == gold:
            print(f"{GREEN}✓ {label} OK: {got}{RESET}  ({elapsed:.3f}s)")
        else:
            failed += 1
            print(f"{RED}✗ {label}: expected {gold!r}, got {got!r}{RESET}")
    if failed:
        sys.exit(1)


def solve(day: int, part: int) -> str:
    inp = day_dir(day) / "input.in"
    if not inp.exists() or not inp.read_text().strip():
        die(f"{inp.relative_to(ROOT)} is empty (run `make fetch {day}`)")
    answer, elapsed = run(day, part, inp.read_text())
    (day_dir(day) / f"{part}.out").write_text(answer)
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
    def code(text: str) -> str:  # ignore comments/blank lines so older templates still count as untouched
        return "\n".join(l for l in text.splitlines() if l.strip() and not l.strip().startswith("#"))

    if sol2.exists() and code(sol2.read_text()) not in ("", code(TEMPLATE)):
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
