"""Shared node/edge schema for graph_A and graph_B.

Both graphs must conform to this schema so they can be aligned and diffed.
See gold_findings.json for the answer key this schema is built to support.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

NODE_TYPES = ("defined_term", "derived_value", "covenant_test", "primitive", "modifier")
EDGE_TYPES = ("reads", "depends_on", "modified_by")
GRAPHS = ("A", "B")

NodeType = Literal["defined_term", "derived_value", "covenant_test", "primitive", "modifier"]
EdgeType = Literal["reads", "depends_on", "modified_by"]
GraphId = Literal["A", "B"]


@dataclass(frozen=True)
class Node:
    id: str
    label: str
    section_anchor: str
    node_type: NodeType
    graph: GraphId
    note: Optional[str] = None
    anchor_provenance: str = "explicit"  # "explicit" | "inferred" -- see allium_to_graph.py

    def __post_init__(self):
        if self.node_type not in NODE_TYPES:
            raise ValueError(f"{self.id}: invalid node_type {self.node_type!r}")
        if self.graph not in GRAPHS:
            raise ValueError(f"{self.id}: invalid graph {self.graph!r}")
        if not self.section_anchor:
            raise ValueError(f"{self.id}: missing section_anchor")


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    edge_type: EdgeType
    section_anchor: str
    graph: GraphId

    def __post_init__(self):
        if self.edge_type not in EDGE_TYPES:
            raise ValueError(f"{self.src}->{self.dst}: invalid edge_type {self.edge_type!r}")
        if self.graph not in GRAPHS:
            raise ValueError(f"{self.src}->{self.dst}: invalid graph {self.graph!r}")


@dataclass
class Graph:
    graph_id: GraphId
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)

    def validate(self) -> None:
        ids = [n.id for n in self.nodes]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"graph {self.graph_id}: duplicate node ids {dupes}")
        id_set = set(ids)
        for e in self.edges:
            if e.src not in id_set:
                raise ValueError(f"graph {self.graph_id}: edge references unknown src {e.src!r}")
            if e.dst not in id_set:
                raise ValueError(f"graph {self.graph_id}: edge references unknown dst {e.dst!r}")

    def node_by_id(self, node_id: str) -> Node:
        for n in self.nodes:
            if n.id == node_id:
                return n
        raise KeyError(node_id)


def normalize_label(label: str) -> str:
    """Canonical form for alignment: lowercase, strip punctuation/whitespace variance."""
    import re

    s = label.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")
