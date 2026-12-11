PYTHON ?= python3.12
VENV   := .venv
PY     := $(VENV)/bin/python

SEEDS     := 1000
STEPS     := 600
ENDPOINTS := 3
K         := 3
SIM       := $(PY) -m raceproof.sim --seeds $(SEEDS) --steps $(STEPS) --endpoints $(ENDPOINTS) --k $(K)

.PHONY: test e1 replay

$(PY):
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install -q -e '.[dev]'

test: $(PY)
	$(PY) -m pytest -q

# E1 (reproduction rate) + E3 (time to failure), buggy mode, plus the
# no-cleanup negative control. Seeds 0..SEEDS-1.
e1: $(PY)
	mkdir -p experiments
	$(SIM) --out experiments/e1_buggy.csv
	$(SIM) --no-cleanup --out experiments/e1_control_no_cleanup.csv
	$(PY) scripts/summarise.py experiments/e1_buggy.csv --out experiments/e1_buggy_summary.md
	$(PY) scripts/summarise.py experiments/e1_control_no_cleanup.csv --out experiments/e1_control_no_cleanup_summary.md

# Replay one seed with its trace tail: make replay SEED=8 [ARGS=--no-cleanup]
replay: $(PY)
	@test -n "$(SEED)" || { echo "usage: make replay SEED=N [ARGS=...]"; exit 2; }
	$(PY) -m raceproof.sim --seed $(SEED) --steps $(STEPS) --endpoints $(ENDPOINTS) --k $(K) --tail 40 $(ARGS)
