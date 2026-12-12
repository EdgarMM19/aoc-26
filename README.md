# Advent of Code 2026

Solving this year's challenges in Python.

## Setup (once)

1. Install [uv](https://docs.astral.sh/uv/).
2. Log in to adventofcode.com, open DevTools → Application → Cookies, copy the `session` value and save it:
   ```sh
   echo 'your-session-cookie' > .session
   ```
   (`.session` is gitignored. Alternatively `export AOC_SESSION=...`.)

## Daily flow

| Command | What it does |
| --- | --- |
| `make day N` | Creates `day_N/` with `solution1.py` and `solution2.py`, downloads `input.in`, and guesses `ex1.in` / `ex1.gold` from the puzzle page |
| `make debug N` / `make debug2 N` | Runs part 1 / 2 on `exP.in` and shows everything it prints (no comparison) |
| `make check N` / `make check2 N` | Runs part 1 / 2 on `exP.in` and compares the last printed line with `exP.gold` |
| `make solve N` / `make solve2 N` | Runs part 1 / 2 on `input.in` and prints the answer |
| `make submit N` / `make submit2 N` | Solves and submits. After a correct part 1 it copies `solution1.py` to `solution2.py` (only if part 2 is still the empty template) and fetches part 2's example |
| `make fetch N` | Re-downloads the input and fills any empty example files |

Solutions read the input from stdin and print the answer. Only the last printed line counts, so debug prints before it are fine.

The examples are guessed from the page (first code block, last bold code value), so check `exP.in` / `exP.gold` before trusting them. Non-empty files are never overwritten.
Every submitted answer is logged in `day_N/submissions.json`, and the same answer is never submitted twice.

Need a library? `uv add numpy` and every solution can import it.
