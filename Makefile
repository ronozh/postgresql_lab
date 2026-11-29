# Developer shortcuts. Uses the project venv (see README, "Tests").
PYTHON ?= .venv/bin/python

.PHONY: docs

# Regenerate docs/erd.mmd and docs/assets/erd.js from the SQLAlchemy models.
# Run after every schema change; tests/unit/test_erd.py fails until you do.
docs:
	$(PYTHON) -m scripts.gen_erd
