"""Align graph_A nodes to graph_B nodes on (normalized_label, section_anchor).

Per the mission spec: "Anchor on section provenance FIRST, string similarity
only as fallback." Concretely: a shared section_anchor makes a label match much
easier to accept (+ANCHOR_BONUS), since agreement on provenance is strong
corroboration even when the two elicitations phrase a concept very differently
(e.g. A's mechanical "is_within_covenant" vs B's authored "Financial Covenant
(max leverage)" -- both anchored at 5.01, weak label similarity alone). Without
a shared anchor, only a strong label match (>=THRESHOLD) is accepted.

Matching is global greedy bipartite: every (A, B) candidate pair is scored, then
pairs are consumed highest-score-first, each node usable in at most one match.
This is deterministic and avoids order-dependent mismatches when one A node is
a plausible fuzzy match for more than one B node (e.g. graph_A's single
collapsed leverage ratio against graph_B's two split leverage ratios).
"""

from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz

from covenant_diff.schema import Graph, Node, normalize_label

SAME_ANCHOR_FLOOR = 40
CROSS_ANCHOR_THRESHOLD = 70
TYPE_MISMATCH_PENALTY = 25


@dataclass
class Match:
    a_id: str
    b_id: str
    score: float
    same_anchor: bool
    label_exact: bool
    both_explicit: bool = False


def score_pair(a: Node, b: Node) -> float:
    """Raw label similarity, penalized when node_type crosses the primitive /
    non-primitive line -- a leaf input (primitive) matching a computed quantity
    (derived_value/covenant_test/modifier) is a strong sign the label similarity
    is coincidental, not the same concept (e.g. a raw "gross debt" primitive
    fuzzy-matching an unrelated cure-period *derived* debt figure)."""
    raw = fuzz.token_sort_ratio(normalize_label(a.label), normalize_label(b.label))
    is_primitive = {"primitive"}
    if (a.node_type in is_primitive) != (b.node_type in is_primitive):
        raw = max(0.0, raw - TYPE_MISMATCH_PENALTY)
    return raw


def align(graph_a: Graph, graph_b: Graph) -> dict:
    a_nodes = {n.id: n for n in graph_a.nodes}
    b_nodes = {n.id: n for n in graph_b.nodes}

    same_anchor: list[Match] = []
    cross_anchor: list[Match] = []
    for a in graph_a.nodes:
        for b in graph_b.nodes:
            score = score_pair(a, b)
            if a.section_anchor == b.section_anchor and a.section_anchor != "unanchored":
                if score >= SAME_ANCHOR_FLOOR:
                    both_explicit = a.anchor_provenance == "explicit" and b.anchor_provenance == "explicit"
                    same_anchor.append(
                        Match(
                            a.id,
                            b.id,
                            score,
                            True,
                            normalize_label(a.label) == normalize_label(b.label),
                            both_explicit,
                        )
                    )
            elif score >= CROSS_ANCHOR_THRESHOLD:
                cross_anchor.append(
                    Match(a.id, b.id, score, False, normalize_label(a.label) == normalize_label(b.label))
                )

    # Same-anchor candidates resolve first, regardless of raw label score, per
    # "anchor on section provenance FIRST" -- a shared explicit/inferred citation
    # is stronger corroboration than an incidental cross-anchor label overlap.
    # Within that, a citation both sides state explicitly outranks one where
    # either side's anchor was only inferred (nearest-preceding-citation guess) --
    # an inferred anchor can coincidentally coincide with an unrelated field.
    same_anchor.sort(key=lambda m: (not m.both_explicit, -m.score, m.a_id, m.b_id))
    cross_anchor.sort(key=lambda m: (-m.score, m.a_id, m.b_id))

    matched_a: set[str] = set()
    matched_b: set[str] = set()
    matches: list[Match] = []
    for m in same_anchor + cross_anchor:
        if m.a_id in matched_a or m.b_id in matched_b:
            continue
        matches.append(m)
        matched_a.add(m.a_id)
        matched_b.add(m.b_id)

    unmatched_a = sorted(set(a_nodes) - matched_a)
    unmatched_b = sorted(set(b_nodes) - matched_b)

    return {
        "matched": [
            {
                "a_id": m.a_id,
                "b_id": m.b_id,
                "score": round(m.score, 1),
                "same_anchor": m.same_anchor,
                "label_exact": m.label_exact,
                "a_label": a_nodes[m.a_id].label,
                "b_label": b_nodes[m.b_id].label,
            }
            for m in sorted(matches, key=lambda m: m.a_id)
        ],
        "unmatched_in_A": [
            {"id": nid, "label": a_nodes[nid].label, "section_anchor": a_nodes[nid].section_anchor}
            for nid in unmatched_a
        ],
        "unmatched_in_B": [
            {"id": nid, "label": b_nodes[nid].label, "section_anchor": b_nodes[nid].section_anchor}
            for nid in unmatched_b
        ],
    }


def a_to_b_map(alignment: dict) -> dict[str, str]:
    return {m["a_id"]: m["b_id"] for m in alignment["matched"]}


def b_to_a_map(alignment: dict) -> dict[str, str]:
    return {m["b_id"]: m["a_id"] for m in alignment["matched"]}


def main() -> None:
    import json
    from pathlib import Path

    from covenant_diff.allium_to_graph import build_graph_a
    from covenant_diff.graph_B_loader import load_graph_b

    alignment = align(build_graph_a(), load_graph_b())
    out_path = Path(__file__).parent.parent / "out" / "alignment.json"
    out_path.write_text(json.dumps(alignment, indent=2))
    print(
        f"alignment: {len(alignment['matched'])} matched, "
        f"{len(alignment['unmatched_in_A'])} unmatched in A, "
        f"{len(alignment['unmatched_in_B'])} unmatched in B -> {out_path}"
    )


if __name__ == "__main__":
    main()
