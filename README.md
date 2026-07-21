# covenant-diff

Differential testing for LLM-generated contract specs. An LLM reads a
credit agreement and writes a behavioral spec (`meridian_facility.allium`).
A human-encoded ground truth graph (`Graph_B.json`) captures the same
covenant dataflow independently. This pipeline extracts a graph from the
spec, diffs it against ground truth, and ranks the divergences by surfacing
places where the LLM's reading silently drops or invents a dependency.

## Contents

- `meridiancreditagreement.md` — source contract (Meridian Industrial
  Services credit agreement).
- `meridian_facility.allium` — LLM-generated Allium behavioral spec of the
  covenant/cure-right logic.
- `Graph_B.json` — hand-encoded ground-truth dataflow graph, anchored to
  contract section citations.
- `gold_findings.json` — answer key: the two known bugs the LLM's spec
  should be caught getting wrong.
- `covenant_diff/` — the pipeline:
  - `allium_to_graph.py` — deterministically extracts graph_A from the
    `.allium` spec (no LLM).
  - `graph_B_loader.py` — loads and schema-validates `Graph_B.json`.
  - `alignment.py` — matches graph_A nodes to graph_B nodes on section
    citation first, label similarity as fallback.
  - `closure.py` — transitive closure over each graph's dataflow edges.
  - `diff.py` — edge-set diff plus reachability-delta diff between the two
    graphs.
  - `ranker.py` — scores and ranks diff items into `findings.json`.
  - `validator.py` — grades `findings.json` against `gold_findings.json`.
  - `render.py` — renders the two graphs side by side as `graph_diff.svg`.
- `run_demo.py` — runs the full pipeline end to end.
- `tests/` — pytest suite validating the pipeline against the answer key.
- `out/` — generated outputs (gitignored).

## Setup

```
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

Rendering (`render.py`) also requires the Graphviz binary on your PATH.

## Running

```
make demo    # runs run_demo.py, writes out/*.json + out/graph_diff.svg
make test    # runs the pytest suite
make clean   # removes generated output
```

Or directly:

```
source venv/bin/activate
python run_demo.py
python -m covenant_diff.validator   # graded report against gold_findings.json
```

## Author

Suresh Nageswaran
firstname AT griddynamics period com
firstname AT alternativeinvestments period work

## License

MIT — see [LICENSE](LICENSE).
