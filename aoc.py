#!/usr/bin/env python3
"""Advent of Code 2026 helper: scaffold days, fetch inputs/examples, check, solve, submit.

Usage (normally via the Makefile):
    python aoc.py day <N>          scaffold day_N and fetch input + examples
    python aoc.py fetch <N>        (re)fetch input + examples (run again after part 1 for part 2's example)
    python aoc.py debug <N> <P>    run part P on the examples and show all its output
    python aoc.py measure <N> <P>  like debug, then show how much time each function took
    python aoc.py check <N> <P>    run part P on the example and compare to the gold file
    python aoc.py solve <N> <P>    run part P on the real input and print the answer
    python aoc.py submit <N> <P>   solve part P and submit the answer

The session cookie is read from $AOC_SESSION or from the .session file at the repo root.
"""

from __future__ import annotations

import html
import json
import os
import pstats
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

YEAR = int(os.environ.get("AOC_YEAR", "2026"))
ROOT = Path(__file__).resolve().parent
BASE_URL = f"https://adventofcode.com/{YEAR}/day"
USER_AGENT = os.environ.get("AOC_USER_AGENT", "aoc26-personal-tooling (python urllib)")

TEMPLATE = '''import re
import sys


def main(data: str):
    pass


if __name__ == "__main__":
    # ex*.in can hold several examples separated by a line with only §§§: solve each one.
    # Answers are printed at the end, one per line, so debug prints inside main() are fine.
    examples = [e.strip("\\n") for e in re.split(r"^§§§$", sys.stdin.read(), flags=re.M) if e.strip()]
    answers = [main(e) for e in examples]
    print(*answers, sep="\\n")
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
_NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_PRE = re.compile(r"<pre><code>(.*?)</code></pre>", re.S)


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment))


def _guess_answer(fragment: str) -> str | None:
    """Last bolded single token in the fragment (outside code blocks), preferring ones with a digit."""
    fragment = _PRE.sub("", fragment)
    tokens = [t.strip() for t in map(_text, re.findall(r"<em[^>]*>(.*?)</em>", fragment, re.S))]
    tokens = [t for t in tokens if t and " " not in t]
    with_digit = [t for t in tokens if re.search(r"\d", t)]
    return (with_digit or tokens or [None])[-1]


def _stated_count(intro: str) -> tuple[str | None, bool]:
    """Number an intro states about the block(s) after it, e.g. "These maps each contain two squares:".

    Returns (number, is_bold)."""
    bold = [t for t in map(_text, re.findall(r"<em[^>]*>(.*?)</em>", intro, re.S)) if re.fullmatch(r"-?\d+", t.strip())]
    if bold:
        return bold[-1].strip(), True
    match = re.search(r"\b(contains?|has|have|gives?|produces?)\s+(?:only\s+|exactly\s+)?(-?\d+|"
                      + "|".join(_NUMBER_WORDS) + r")\b", _text(intro), re.I)
    return (_NUMBER_WORDS.get(match.group(2).lower(), match.group(2)), False) if match else (None, False)


def _chars(blocks) -> set[str]:
    return {c for m in blocks for c in _text(m.group(1)) if not c.isspace()}


def _list_examples(article: str) -> list[tuple[str, str]]:
    """Examples given as bullet points after "Here are a few more examples:", e.g.
    "A robot with program <code>roygbv</code> would travel <code><em>11</em></code>."."""
    found = []
    for ul in re.finditer(r"<ul>(.*?)</ul>", article, re.S):
        before = article[:ul.start()]
        intro = _text(before[before.rfind("<p>"):]).strip()
        if not _MORE_EXAMPLES.search(intro) or _NOT_NEW_EXAMPLE.search(intro):
            continue
        for li in re.findall(r"<li>(.*?)</li>", ul.group(1), re.S):
            inputs = [c for c in re.findall(r"<code>(.*?)</code>", li, re.S) if "<em>" not in c]
            answer = _guess_answer(li)
            if inputs and answer:
                found.append((_text(inputs[0]), answer))
    return found


def extract_examples(page: str) -> list[list[tuple[str, str | None]]]:
    """Best-effort guess of the examples of each part: a list of (input, answer) per part.

    Code blocks that touch each other form a group sharing one intro sentence. The first group
    whose intro says "example" (and isn't "the example from before") is an example. Later groups
    count when they say "another/larger example", or - on pages whose first example states its
    answer up front ("each of these maps contains one square:") - when they state a count too.
    In part 2+, a new example must only use characters seen in part 1's examples.
    Also understood: an inline example right before a walkthrough ("suppose the program was
    <code>obbvb</code>:") and bullet lists of examples. Answer: the count stated in the intro,
    else the last bold value after the example. A part with no new example reuses part 1's.
    These are heuristics - always eyeball ex*.in / ex*.gold before trusting them.
    """
    parts = []
    part1_chars: set[str] = set()
    for article in re.findall(r'<article class="day-desc">(.*?)</article>', page, re.S):
        groups = []
        for m in _PRE.finditer(article):
            if groups and not article[groups[-1][-1].end():m.start()].strip():
                groups[-1].append(m)
            else:
                groups.append([m])

        selected = []  # (group, intro html, answer stated in intro or None)
        counted_style = False
        seen_chars: set[str] = set()
        for group in groups:
            before = article[:group[0].start()]
            intro = before[max(before.rfind("<p>"), before.rfind("</pre>")):]
            sentence = re.split(r"[.!?]\s", _text(intro).strip())[-1]
            if _NOT_NEW_EXAMPLE.search(sentence):
                continue
            count, bold = _stated_count(intro)
            if not selected:
                ok = bool(_EXAMPLE_INTRO.search(sentence))
                if ok and parts and part1_chars and not _chars(group) <= part1_chars:
                    ok = False  # a walkthrough drawing, not a new input
                use_count = count is not None and (bold or len(group) > 1)
                counted_style = use_count
            elif _MORE_EXAMPLES.search(sentence):
                ok, use_count = True, count is not None and (bold or len(group) > 1)
            else:
                ok = counted_style and count is not None and _chars(group) <= seen_chars
                use_count = True
            if ok:
                selected.append((group, intro, count if use_count else None))
                seen_chars |= _chars(group)
        if not selected and groups and not parts:  # part 1 with unusual wording: take the first block
            selected = [([groups[0][0]], "", None)]

        # The last paragraph is the question for your real input ("connect the 1000 pairs..."),
        # so its numbers are never the example's answer.
        body_end = article.rfind("<p>") if article.count("<p>") > 1 else len(article)
        examples = []
        for i, (group, intro, count) in enumerate(selected):
            if count is None:
                stop = article.rfind("<p>", 0, selected[i + 1][0][0].start()) if i + 1 < len(selected) else body_end
                region = article[group[-1].end():max(stop, group[-1].end())]
                for para in re.finditer(r"<p>(.*?)</p>", region, re.S):  # stop at "Here are more examples:"
                    if _MORE_EXAMPLES.search(_text(para.group(1))):
                        region = region[:para.start()]
                        break
                count = _guess_answer(region)
            inline = re.search(r"<code>([^<]+)</code>\s*:\s*(?:</p>)?\s*$", intro)
            if inline and i == 0 and len(group) == 1:  # "suppose the program was <code>obbvb</code>:"
                examples.append((html.unescape(inline.group(1)), count))
            else:
                examples += [(_text(m.group(1)).strip("\n"), count) for m in group]
        if not examples:  # inline example without a code block: "suppose the program was <code>rybryb</code>:"
            for para in re.finditer(r"<p>(.*?)</p>", article[:body_end], re.S):
                sentence = re.split(r"[.!?]\s", _text(para.group(1)).strip())[-1]
                inline = re.search(r"<code>([^<]+)</code>\s*:\s*$", para.group(1))
                if inline and _EXAMPLE_INTRO.search(sentence) and not _NOT_NEW_EXAMPLE.search(sentence):
                    region = article[para.end():body_end]
                    for later in re.finditer(r"<p>(.*?)</p>", region, re.S):
                        if _MORE_EXAMPLES.search(_text(later.group(1))):
                            region = region[:later.start()]
                            break
                    examples.append((html.unescape(inline.group(1)), _guess_answer(region)))
                    break
        examples += _list_examples(article[:body_end])
        if not examples and parts and parts[0]:
            answer = _guess_answer(article[:body_end])
            if answer and re.search(r"\d", answer):
                examples = [(parts[0][0][0], answer)]
        if not parts:
            part1_chars = {c for e, _ in examples for c in e if not c.isspace()}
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


def run(day: int, part: int, data: str, capture: bool = True) -> tuple[list[str], float]:
    """Run a solution with `data` on stdin. Returns (printed lines, seconds)."""
    sol = solution_path(day, part)
    start = time.perf_counter()
    proc = subprocess.run([sys.executable, str(sol)], input=data, text=True, cwd=sol.parent,
                          stdout=subprocess.PIPE if capture else None)
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        if capture and proc.stdout:
            print(proc.stdout, end="")
        die(f"solution{part}.py exited with code {proc.returncode}")
    return [line.strip() for line in (proc.stdout or "").strip().splitlines()], elapsed


def read_examples(day: int, part: int) -> str:
    path = day_dir(day) / f"ex{part}.in"
    if not path.exists() or not split_examples(path.read_text()):
        die(f"{path.relative_to(ROOT)} is empty")
    return path.read_text().strip("\n")


def debug(day: int, part: int) -> None:
    """Run part P on ex{P}.in (all its examples) and show everything it prints, unfiltered."""
    run(day, part, read_examples(day, part), capture=False)


def measure(day: int, part: int, top: int = 20) -> None:
    """Like debug, but under cProfile; then show how much time went into each solution function."""
    sol = solution_path(day, part)
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "profile"
        start = time.perf_counter()
        proc = subprocess.run([sys.executable, "-m", "cProfile", "-o", str(profile), str(sol)],
                              input=read_examples(day, part), text=True, cwd=sol.parent)
        elapsed = time.perf_counter() - start
        if proc.returncode != 0 or not profile.exists():
            die(f"solution{part}.py exited with code {proc.returncode}")
        stats = pstats.Stats(str(profile))

    # stats.stats: (file, line, function) -> (primitive calls, calls, own time, total time, callers)
    rows = [(own, total, calls, f"{name} (line {line})")
            for (file, line, name), (_, calls, own, total, _) in stats.stats.items()
            if Path(file).resolve() == sol.resolve()]
    rows.sort(reverse=True)
    grand_total = stats.total_tt or 1e-9
    other = grand_total - sum(own for own, *_ in rows)

    print(f"\n── time per function in solution{part}.py "
          f"({elapsed:.2f}s wall, profiler makes it a few times slower) ──")
    print("  own: time in the function's own lines; total: including everything it calls\n")
    print(f"  {'own s':>8} {'own %':>6} {'total s':>8} {'calls':>10}  function")
    for own, total, calls, label in rows[:top]:
        print(f"  {own:8.3f} {100 * own / grand_total:5.1f}% {total:8.3f} {calls:10}  {label}")
    if len(rows) > top:
        rest = sum(own for own, *_ in rows[top:])
        print(f"  {rest:8.3f} {100 * rest / grand_total:5.1f}% {'':8} {'':10}  ({len(rows) - top} more functions)")
    print(f"  {other:8.3f} {100 * other / grand_total:5.1f}% {'':8} {'':10}  "
          "builtins, stdlib and generated code (dataclass/Enum methods...)")


def check(day: int, part: int) -> None:
    data = read_examples(day, part)
    n = len(split_examples(data))
    gold_file = day_dir(day) / f"ex{part}.gold"
    golds = [g.strip() for g in gold_file.read_text().splitlines() if g.strip()] if gold_file.exists() else []
    if not golds:
        die(f"{gold_file.relative_to(ROOT)} is empty - fill in the expected example answer(s)")
    if len(golds) != n:
        die(f"{n} examples in ex{part}.in but {len(golds)} answers in ex{part}.gold (one answer per line)")
    lines, elapsed = run(day, part, data)
    got = lines[-n:] if len(lines) >= n else [""] * (n - len(lines)) + lines
    failed = 0
    for i, (answer, gold) in enumerate(zip(got, golds), start=1):
        label = f"Part {part} example {i}/{n}" if n > 1 else f"Part {part} example"
        if answer == gold:
            print(f"{GREEN}✓ {label} OK: {answer}{RESET}")
        else:
            failed += 1
            print(f"{RED}✗ {label}: expected {gold!r}, got {answer!r}{RESET}")
    print(f"  ({elapsed:.3f}s)")
    if failed:
        sys.exit(1)


def solve(day: int, part: int) -> str:
    inp = day_dir(day) / "input.in"
    if not inp.exists() or not inp.read_text().strip():
        die(f"{inp.relative_to(ROOT)} is empty (run `make fetch {day}`)")
    lines, elapsed = run(day, part, inp.read_text())
    answer = lines[-1] if lines else ""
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
    elif cmd == "measure":
        measure(day, part)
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
