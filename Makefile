.PHONY: day fetch debug debug2 debugmeasure debugmeasure2 check check2 solve solve2 submit submit2

DAY := $(word 2, $(MAKECMDGOALS))
PY := uv run python aoc.py

# Swallow the day number so `make check 3` doesn't try to build target "3".
%:
	@:

day:      ; @$(PY) day $(DAY)
fetch:    ; @$(PY) fetch $(DAY)
debug:    ; @$(PY) debug $(DAY) 1
debug2:   ; @$(PY) debug $(DAY) 2
debugmeasure:  ; @$(PY) measure $(DAY) 1
debugmeasure2: ; @$(PY) measure $(DAY) 2
check:    ; @$(PY) check $(DAY) 1
check2:   ; @$(PY) check $(DAY) 2
solve:    ; @$(PY) solve $(DAY) 1
solve2:   ; @$(PY) solve $(DAY) 2
submit:   ; @$(PY) submit $(DAY) 1
submit2:  ; @$(PY) submit $(DAY) 2
