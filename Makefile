UV ?= uv
UV_CACHE_DIR ?= $(CURDIR)/.cache/uv
export UV_CACHE_DIR
RUN = $(UV) run --locked

.PHONY: all sync test benchmark reference-r

all: sync
	$(RUN) pytest -q
	$(RUN) python -B validation/reference.py
	$(RUN) python -B validation/study.py
	$(RUN) python -B validation/weather.py
	$(RUN) python -B validation/browser.py
	$(RUN) python -B validation/benchmark.py --output-dir _build

sync:
	$(UV) sync --locked

test: sync
	$(RUN) pytest -q
	$(RUN) python -B validation/browser.py --check

benchmark: sync
	$(RUN) python -B validation/benchmark.py --output-dir _build

reference-r: sync
	$(RUN) python -B validation/reference.py
	Rscript --vanilla validation/reference.R
