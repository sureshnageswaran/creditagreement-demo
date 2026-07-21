#!/usr/bin/env python3
"""Entry point: runs A1 -> A7 end to end.

    python run_demo.py

Extracts graph_A from meridian_facility.allium, loads graph_B, computes
transitive closures, aligns nodes, diffs, ranks, and renders -- one command,
no manual steps. See gold_findings.json / tests/test_validator.py to check
the two known errors surface at the top of the ranking.
"""

from __future__ import annotations

import json
from pathlib import Path

from covenant_diff.alignment import align
from covenant_diff.allium_to_graph import build_graph_a, to_jsonld
from covenant_diff.diff import build_diff
from covenant_diff.graph_B_loader import load_graph_b
from covenant_diff.ranker import rank
from covenant_diff.render import findings_table, render_side_by_side

ROOT = Path(__file__).parent
OUT = ROOT / "out"


def main() -> None:
    OUT.mkdir(exist_ok=True)

    print("== A1: extracting graph_A from meridian_facility.allium ==")
    graph_a = build_graph_a()
    (OUT / "graph_A.jsonld").write_text(json.dumps(to_jsonld(graph_a), indent=2))
    print(f"   {len(graph_a.nodes)} nodes, {len(graph_a.edges)} edges")

    print("== A2: loading graph_B (author ground truth) ==")
    graph_b = load_graph_b()
    print(f"   {len(graph_b.nodes)} nodes, {len(graph_b.edges)} edges")

    print("== A3/A4: aligning graph_A <-> graph_B ==")
    alignment = align(graph_a, graph_b)
    (OUT / "alignment.json").write_text(json.dumps(alignment, indent=2))
    print(
        f"   {len(alignment['matched'])} matched, "
        f"{len(alignment['unmatched_in_A'])} unmatched in A, "
        f"{len(alignment['unmatched_in_B'])} unmatched in B"
    )

    print("== A5: diffing (edge set + reachability delta) ==")
    diff_items = build_diff(graph_a, graph_b, alignment)
    (OUT / "diff.json").write_text(json.dumps(diff_items, indent=2))
    print(f"   {len(diff_items)} diff items")

    print("== A6: ranking findings ==")
    findings = rank(diff_items)
    (OUT / "findings.json").write_text(json.dumps(findings, indent=2))

    print("== A7: rendering graph_diff.svg + findings table ==")
    svg_path = render_side_by_side(graph_a, graph_b, diff_items, OUT / "graph_diff")
    print(f"   rendered {svg_path}")
    print()
    print(findings_table(findings))
    print()
    print(f"Outputs written to {OUT}/")


if __name__ == "__main__":
    main()
