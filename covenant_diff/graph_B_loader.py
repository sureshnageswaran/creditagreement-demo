"""Load and schema-validate graph_B (the author's hand-encoded ground truth).

Per gold_findings.json's "annotation_fields" allowlist entry: the differ must key
only on nodes[].id and edges[].{src,dst,edge_type,section_anchor}. `_meta`, `note`,
and any other keys are ignored here rather than merely "not used downstream" --
loading them at all would risk them leaking into a diff by accident.
"""

from __future__ import annotations

import json
from pathlib import Path

from covenant_diff.schema import Edge, Graph, Node

GRAPH_B_PATH = Path(__file__).parent.parent / "Graph_B.json"


def load_graph_b(path: Path = GRAPH_B_PATH) -> Graph:
    raw = json.loads(path.read_text())

    nodes = [
        Node(
            id=n["id"],
            label=n["label"],
            section_anchor=n["section_anchor"],
            node_type=n["node_type"],
            graph="B",
        )
        for n in raw["nodes"]
    ]
    edges = [
        Edge(
            src=e["src"],
            dst=e["dst"],
            edge_type=e["edge_type"],
            section_anchor=e["section_anchor"],
            graph="B",
        )
        for e in raw["edges"]
    ]

    graph = Graph(graph_id="B", nodes=nodes, edges=edges)
    graph.validate()
    return graph


def main() -> None:
    graph = load_graph_b()
    print(f"graph_B: {len(graph.nodes)} nodes, {len(graph.edges)} edges (validated)")


if __name__ == "__main__":
    main()
