"""Transitive closure over a graph's dataflow edges (all edge_types collapsed
into one directed reachability relation -- the diff cares whether a value can
influence a consumer at all, not which specific edge_type carries it)."""

from __future__ import annotations

import networkx as nx

from covenant_diff.schema import Graph


def to_networkx(graph: Graph) -> nx.DiGraph:
    g = nx.DiGraph()
    g.add_nodes_from(n.id for n in graph.nodes)
    g.add_edges_from((e.src, e.dst) for e in graph.edges)
    return g


class GraphClosure:
    def __init__(self, graph: Graph):
        self.graph = graph
        self._nx = to_networkx(graph)
        self._closure = nx.transitive_closure(self._nx, reflexive=False)

    def reachability(self, x: str, y: str) -> bool:
        """True iff y is reachable from x (x's value can influence y)."""
        if x not in self._closure or y not in self._closure:
            return False
        return self._closure.has_edge(x, y)

    def descendants(self, x: str) -> set[str]:
        if x not in self._nx:
            return set()
        return set(self._closure.successors(x))

    def ancestors(self, x: str) -> set[str]:
        if x not in self._nx:
            return set()
        return set(self._closure.predecessors(x))
