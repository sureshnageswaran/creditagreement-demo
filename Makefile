VENV = venv/bin
PY = $(VENV)/python
PYTEST = $(VENV)/pytest

.PHONY: demo test clean

demo:
	$(PY) run_demo.py

test:
	$(PYTEST) -q

clean:
	rm -f out/*.jsonld out/*.json out/*.svg
