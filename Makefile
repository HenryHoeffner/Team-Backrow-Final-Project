# Lazy Prices pilot. Each target is one task from the README build plan.
# Uses the project virtualenv when it exists, otherwise python3 on PATH.
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
export PYTHONPATH := src
PILOT := $(PYTHON) -m pilot
FULL_CONFIG ?= config_full.yaml   # e.g. make full FULL_CONFIG=config_cohort2015.yaml
FULL := $(PILOT) --config $(FULL_CONFIG)

.PHONY: lm-dictionary full-universe full full-tidy full-from-scores setup hooks check-data download clean score bins returns plot coverage diffs snapshot all from-scores test app reset

setup:            ## create .venv and install dependencies
	python3 -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -e ".[dev]"
	git config core.hooksPath .githooks

hooks:            ## turn on the pre-commit check that blocks committing CRSP data
	git config core.hooksPath .githooks

check-data:       ## list any tracked file that looks like licensed CRSP data
	$(PYTHON) -m pilot.licensing

download:         ## T1: fetch 10-Ks from EDGAR, write data/filings_manifest.csv
	$(PILOT) download

clean:            ## T2: extract the 10-K document and write data/clean/*.txt
	$(PILOT) clean

score:            ## T3 + T4: similarity vs prior year, then within-year bins
	$(PILOT) score
	$(PILOT) bins

bins:             ## T4 only: within-year bins on the existing data/similarity.parquet
	$(PILOT) bins

returns:          ## T5: 12-month firm and S&P 500 returns after each filing (CRSP)
	$(PILOT) returns

plot:             ## T6: one PNG per firm in outputs/figures/
	$(PILOT) plot

coverage:         ## T7: outputs/coverage.txt
	$(PILOT) coverage

diffs:            ## T8 (stretch): sentence diffs for the three lowest-similarity filings
	$(PILOT) diff --lowest 3

snapshot:         ## copy the results the website needs into app_data/ (commit it to update the site)
	$(PYTHON) -m pilot.dashboard

all: download clean score returns plot coverage snapshot

from-scores: bins returns plot coverage snapshot  ## T4-T7 from the committed data/ files and your CRSP files, no SEC download

lm-dictionary:    ## download the Loughran-McDonald Master Dictionary into data/lm/ (git-ignored; academic use)
	$(PYTHON) -m pilot.lm

full-universe:    ## full sample, T0: point-in-time firm list (needs CRSP; builds data/cik_link.csv from SEC data)
	$(FULL) link
	$(FULL) universe

full:             ## full sample, T1-T7 (about 2 hours; safe to stop and rerun, finished filings are kept)
	$(FULL) download
	$(FULL) clean
	$(FULL) score
	$(MAKE) full-from-scores

full-tidy:        ## full sample: delete the full 10-Ks (about 25 GB), keep the scored sections
	$(FULL) tidy

full-from-scores: ## full sample, T4-T7
	$(FULL) bins
	$(FULL) returns
	$(FULL) plot
	$(FULL) coverage
	$(PYTHON) -m pilot.dashboard $(FULL_CONFIG)
	$(PYTHON) -m pilot.full_results $(FULL_CONFIG)

test:
	$(PYTHON) -m pytest -q

app:              ## dashboard at http://localhost:8501 (run `make all` first)
	$(PYTHON) -m streamlit run app.py

reset:            ## delete generated data and outputs (downloads included)
	rm -rf data outputs
