PYTHON ?= python3.12
VENV   := .venv
PY     := $(VENV)/bin/python

SEEDS     := 1000
STEPS     := 600
ENDPOINTS := 3
K         := 3
SIM       := $(PY) -m raceproof.sim --seeds $(SEEDS) --steps $(STEPS) --endpoints $(ENDPOINTS) --k $(K)

.PHONY: test e1 e2 e4 e4-summary charts check-readme regen-check replay ddb-up ddb-down test-ddb aws-dry-run aws-cost

$(PY):
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install -q -e '.[dev,aws,charts]' -c constraints.txt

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

# After a measurement change, prove the regenerated CSVs match a committed
# run per seed except where the change is allowed (see the script).
REGEN_REF ?= ef09794
REGEN_CSVS := experiments/e1_buggy.csv experiments/e1_control_no_cleanup.csv \
	experiments/e2/fixes_none.csv experiments/e2/fixes_A.csv experiments/e2/fixes_B.csv \
	experiments/e2/fixes_B_keep_newest_1.csv experiments/e2/fixes_C.csv \
	experiments/e2/fixes_A_B.csv experiments/e2/fixes_A_C.csv experiments/e2/fixes_B_C.csv \
	experiments/e2/fixes_A_B_C.csv

regen-check: $(PY)
	$(PY) scripts/check_regeneration.py $(REGEN_REF) $(REGEN_CSVS) --out experiments/regeneration_check.md

# Replay one seed with its trace tail: make replay SEED=8 [ARGS=--no-cleanup]
replay: $(PY)
	@test -n "$(SEED)" || { echo "usage: make replay SEED=N [ARGS=...]"; exit 2; }
	$(PY) -m raceproof.sim --seed $(SEED) --steps $(STEPS) --endpoints $(ENDPOINTS) --k $(K) --tail 40 $(ARGS)

# DynamoDB Local (Docker, bound to 127.0.0.1 only). No AWS account involved.
DDB_ENDPOINT ?= http://127.0.0.1:8000

ddb-up: $(PY)
	docker compose up -d dynamodb-local
	$(PY) scripts/wait_for_ddb.py $(DDB_ENDPOINT) 60

ddb-down:
	docker compose down

# Store contract tests against DynamoDB Local; fails (not skips) if it is down.
test-ddb: $(PY)
	RACEPROOF_REQUIRE_DDB=1 RACEPROOF_DDB_ENDPOINT=$(DDB_ENDPOINT) $(PY) -m pytest -q tests/test_store_contract.py tests/test_threaded.py

# E4 (real backend) + E5 (cost of the fix) on DynamoDB Local: E4_RUNS runs
# per config, E4_DURATION seconds each, fresh tables per run. Needs
# `make ddb-up`. NOT reproducible run by run (real threads, see
# src/raceproof/threaded.py); the summary is reproducible from the raw files.
E4_RUNS     ?= 40
E4_DURATION ?= 3

e4: $(PY)
	$(PY) scripts/e4.py --runs $(E4_RUNS) --duration $(E4_DURATION) --endpoint $(DDB_ENDPOINT) --out-dir experiments/e4
	$(MAKE) e4-summary

e4-summary: $(PY)
	$(PY) scripts/e4_summary.py experiments/e4 --out experiments/e4/summary.md

# AWS demo, step 1 (free): measure the exact requests the AWS run would make,
# on DynamoDB Local, then price them. Needs `make ddb-up`. The AWS run itself
# has no make target on purpose: it is run by hand from docs/aws-demo.md.
aws-dry-run: $(PY)
	$(PY) scripts/aws_demo.py --target local --out-dir experiments/aws_demo/local_dry_run

aws-cost: $(PY)
	$(PY) scripts/aws_cost.py

# README charts (SVG, byte-for-byte deterministic) from committed results only.
# Older venvs made before the charts extra get matplotlib from constraints.
charts: $(PY)
	@$(PY) -c 'import matplotlib' 2>/dev/null || $(PY) -m pip install -q -e '.[charts]' -c constraints.txt
	$(PY) scripts/charts.py

# Every number in README's Results section must appear in a committed result.
check-readme: $(PY)
	$(PY) scripts/check_readme_numbers.py
