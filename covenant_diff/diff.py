"""Diff engine: node/edge set diff + reachability delta over aligned graph_A/graph_B.

Reachability deltas are computed over closures across ALL matched-node pairs,
not just direct edges -- this is what catches a leak that travels through
several hops (e.g. a tainted EBITDA figure reaching a ratio it should never
reach, even with no single edge directly connecting them).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from covenant_diff.alignment import a_to_b_map, align, b_to_a_map
from covenant_diff.allium_to_graph import build_graph_a
from covenant_diff.closure import GraphClosure
from covenant_diff.graph_B_loader import load_graph_b
from covenant_diff.schema import Graph


def diff_edges(graph_a: Graph, graph_b: Graph, alignment: dict) -> list[dict]:
    a2b = a_to_b_map(alignment)
    b2a = b_to_a_map(alignment)
    a_edges = {(e.src, e.dst): e for e in graph_a.edges}
    b_edges = {(e.src, e.dst): e for e in graph_b.edges}

    items = []
    for (b_src, b_dst), e in b_edges.items():
        if b_src in b2a and b_dst in b2a:
            a_src, a_dst = b2a[b_src], b2a[b_dst]
            if (a_src, a_dst) not in a_edges:
                items.append(
                    {
                        "tag": "missing_edge",
                        "direction": "present_in_B_absent_in_A",
                        "b_edge": {"src": b_src, "dst": b_dst, "edge_type": e.edge_type},
                        "aligned_a_nodes": {"src": a_src, "dst": a_dst},
                        "section_anchor": e.section_anchor,
                    }
                )
    for (a_src, a_dst), e in a_edges.items():
        if a_src in a2b and a_dst in a2b:
            b_src, b_dst = a2b[a_src], a2b[a_dst]
            if (b_src, b_dst) not in b_edges:
                items.append(
                    {
                        "tag": "spurious_edge",
                        "direction": "present_in_A_absent_in_B",
                        "a_edge": {"src": a_src, "dst": a_dst, "edge_type": e.edge_type},
                        "aligned_b_nodes": {"src": b_src, "dst": b_dst},
                        "section_anchor": e.section_anchor,
                    }
                )
    return items


def diff_orphans(graph_a: Graph, graph_b: Graph, alignment: dict) -> list[dict]:
    a_types = {n.id: n.node_type for n in graph_a.nodes}
    b_types = {n.id: n.node_type for n in graph_b.nodes}
    items = []
    for u in alignment["unmatched_in_A"]:
        items.append(
            {
                "tag": "orphan_node",
                "present_in": "A",
                "absent_in": "B",
                "node_type": a_types[u["id"]],
                **u,
            }
        )
    for u in alignment["unmatched_in_B"]:
        items.append(
            {
                "tag": "orphan_node",
                "present_in": "B",
                "absent_in": "A",
                "node_type": b_types[u["id"]],
                **u,
            }
        )
    return items


def diff_reachability(
    graph_a: Graph, graph_b: Graph, alignment: dict, closure_a: GraphClosure, closure_b: GraphClosure
) -> list[dict]:
    a2b = a_to_b_map(alignment)
    a_types = {n.id: n.node_type for n in graph_a.nodes}
    b_types = {n.id: n.node_type for n in graph_b.nodes}
    matched_a_ids = list(a2b.keys())

    items = []
    for a_src in matched_a_ids:
        for a_dst in matched_a_ids:
            if a_src == a_dst:
                continue
            b_src, b_dst = a2b[a_src], a2b[a_dst]
            a_reach = closure_a.reachability(a_src, a_dst)
            b_reach = closure_b.reachability(b_src, b_dst)
            if a_reach == b_reach:
                continue
            direction = "reaches_in_A_not_B" if a_reach else "reaches_in_B_not_A"
            items.append(
                {
                    "tag": "reachability_delta",
                    "direction": direction,
                    "a_src": a_src,
                    "a_dst": a_dst,
                    "b_src": b_src,
                    "b_dst": b_dst,
                    "a_src_type": a_types[a_src],
                    "a_dst_type": a_types[a_dst],
                    "b_src_type": b_types[b_src],
                    "b_dst_type": b_types[b_dst],
                }
            )
    return items


def build_diff(graph_a: Graph, graph_b: Graph, alignment: dict) -> list[dict]:
    closure_a = GraphClosure(graph_a)
    closure_b = GraphClosure(graph_b)
    items: list[dict] = []
    items += diff_edges(graph_a, graph_b, alignment)
    items += diff_orphans(graph_a, graph_b, alignment)
    items += diff_reachability(graph_a, graph_b, alignment, closure_a, closure_b)
    return items


def main() -> None:
    graph_a = build_graph_a()
    graph_b = load_graph_b()
    alignment = align(graph_a, graph_b)
    items = build_diff(graph_a, graph_b, alignment)

    out_path = Path(__file__).parent.parent / "out" / "diff.json"
    out_path.write_text(json.dumps(items, indent=2))
    counts = Counter(i["tag"] for i in items)
    print(f"diff: {len(items)} items -> {out_path}")
    for tag, c in sorted(counts.items()):
        print(f"  {tag}: {c}")


if __name__ == "__main__":
    main()
