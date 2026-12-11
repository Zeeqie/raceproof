PYTHON ?= python3.12
VENV   := .venv
PY     := $(VENV)/bin/python

SEEDS     := 1000
STEPS     := 600
ENDPOINTS := 3
K         := 3
SIM       := $(PY) -m raceproof.sim --seeds $(SEEDS) --steps $(STEPS) --endpoints $(ENDPOINTS) --k $(K)

.PHONY: test e1 e1-check e2 replay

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

# Prove the regenerated E1 CSVs match the original run (commit 5f743db)
# seed by seed. Fails on any mismatch.
E1_REF := 5f743db

e1-check: $(PY)
	{ $(PY) scripts/compare_e1.py experiments/e1_buggy.csv $(E1_REF) && echo && \
	  $(PY) scripts/compare_e1.py experiments/e1_control_no_cleanup.csv $(E1_REF); \
	} > experiments/e1_regeneration_check.txt; s=$$?; cat experiments/e1_regeneration_check.txt; exit $$s

# E2 ablation: same seeds and settings as E1, one CSV per fix set, plus
# Fix B with keep_newest=1 to isolate the conditional delete.
E2_FIXES := none A B C A,B A,C B,C A,B,C

e2: $(PY)
	mkdir -p experiments/e2
	for f in $(E2_FIXES); do \
	  $(SIM) --fixes $$f --out experiments/e2/fixes_$$(echo $$f | tr , _).csv || exit 1; \
	done
	$(SIM) --fixes B --keep-newest 1 --out experiments/e2/fixes_B_keep_newest_1.csv
	$(PY) scripts/ablation.py experiments/e2/fixes_*.csv --out experiments/e2/ablation.md

# Replay one seed with its trace tail: make replay SEED=8 [ARGS=--no-cleanup]
replay: $(PY)
	@test -n "$(SEED)" || { echo "usage: make replay SEED=N [ARGS=...]"; exit 2; }
	$(PY) -m raceproof.sim --seed $(SEED) --steps $(STEPS) --endpoints $(ENDPOINTS) --k $(K) --tail 40 $(ARGS)
