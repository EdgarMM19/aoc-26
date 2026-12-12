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
| `make debug N` / `make debug2 N` | Runs part 1 / 2 on each example in `exP.in` and shows everything it prints (no comparison) |
| `make check N` / `make check2 N` | Runs part 1 / 2 on each example in `exP.in` and compares the last printed line with `exP.gold` |
| `make solve N` / `make solve2 N` | Runs part 1 / 2 on `input.in` and prints the answer |
| `make submit N` / `make submit2 N` | Solves and submits. After a correct part 1 it copies `solution1.py` to `solution2.py` (only if part 2 is still the empty template) and fetches part 2's example |
| `make fetch N` | Re-downloads the input and fills any empty example files |

Solutions read the input from stdin and print the answer. Only the last printed line counts, so debug prints before it are fine. Inputs and examples are saved without a trailing newline.

### Several examples

`exP.in` can hold several examples separated by a line containing only `§§§`; `exP.gold` then has one answer per line, in the same order:

```
ex1.in          ex1.gold
------          --------
1abc2           142
pqr3stu8vwx     99
§§§
a1
b2
```

`check` and `debug` run the solution once per example. `make day` / `make fetch` fill these in automatically when the page has more than one example.

The examples are guessed from the page (code blocks introduced as an example, and the last bold value after each), so check `exP.in` / `exP.gold` before trusting them. Non-empty files are never overwritten.
Every submitted answer is logged in `day_N/submissions.json`, and the same answer is never submitted twice.

Need a library? `uv add numpy` and every solution can import it.
