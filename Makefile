UV ?= uv
UV_CACHE_DIR ?= $(CURDIR)/.cache/uv
export UV_CACHE_DIR
RUN = $(UV) run --locked

.PHONY: all sync test test-core research-check benchmark reference-r figures browser-check browser-ui

all: sync
	$(RUN) pytest -q
	$(RUN) python -B validation/reference.py
	$(RUN) python -B validation/study.py
	$(RUN) python -B validation/r1_examples.py
	$(RUN) python -B validation/r1_study.py
	$(RUN) python -B validation/r2_closed.py
	$(RUN) python -B validation/r2_study.py
	$(RUN) python -B -m validation.r3_power
	$(RUN) python -B validation/r3_reuse.py
	$(RUN) python -B -m validation.r4_dependence
	$(RUN) python -B -m validation.r4_runs
	$(RUN) python -B -m validation.r5_closed
	$(RUN) python -B -m validation.r6_closed
	$(RUN) python -B validation/weather.py
	$(RUN) python -B validation/browser.py
	$(RUN) python -B validation/benchmark.py --output-dir _build

sync:
	$(UV) sync --locked

test:
	$(RUN) pytest -q

test-core:
	$(RUN) pytest -q --ignore-glob='tests/test_r[0-9]*.py' --ignore=tests/test_weather.py

browser-check:
	$(RUN) python -B validation/browser.py --check

research-check:
	$(RUN) python -B validation/r1_examples.py --check
	$(RUN) python -B validation/r2_closed.py --check
	$(RUN) python -B validation/r2_study.py --check
	$(RUN) python -B -m validation.r3_power --check
	$(RUN) python -B validation/r3_reuse.py --check
	$(RUN) python -B -m validation.r4_dependence --check
	$(RUN) python -B -m validation.r4_runs --check
	$(RUN) python -B -m validation.r5_closed --check
	$(RUN) python -B -m validation.r6_closed --check

browser-ui:
	$(RUN) --with playwright==1.55.0 python -B validation/browser_ui.py

benchmark: sync
	$(RUN) python -B validation/benchmark.py --output-dir _build

reference-r: sync
	$(RUN) python -B validation/reference.py
	Rscript --vanilla validation/reference.R

figures:
	MPLCONFIGDIR="$(CURDIR)/.cache/mpl" $(RUN) --with matplotlib==3.9.4 python -B docs/figures/make_figures.py
