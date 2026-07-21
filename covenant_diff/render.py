"""Render graph_A vs graph_B side by side, with divergent edges in red, plus a
terminal findings table."""

from __future__ import annotations

from pathlib import Path

import graphviz

from covenant_diff.alignment import a_to_b_map
from covenant_diff.schema import Graph

NODE_TYPE_COLOR = {
    "primitive": "#dbe9f6",
    "derived_value": "#fef3d0",
    "covenant_test": "#f6d5d5",
    "modifier": "#e2ded3",
    "defined_term": "#dbe9f6",
}

# Terminal ANSI colors, cycled one-per-cluster of equal rank_score so that
# adjacent same-score findings (a "cluster") read as one visual block and the
# boundary to the next cluster is obvious at a glance.
RANK_CLUSTER_COLORS = ("\033[91m", "\033[93m", "\033[92m", "\033[96m", "\033[95m", "\033[94m")
RANK_RESET = "\033[0m"


def _divergent_edge_keys(diff_items: list[dict]) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """(a_edge_keys, b_edge_keys) touched by missing_edge/spurious_edge items."""
    a_keys: set[tuple[str, str]] = set()
    b_keys: set[tuple[str, str]] = set()
    for item in diff_items:
        if item["tag"] == "spurious_edge":
            e = item["a_edge"]
            a_keys.add((e["src"], e["dst"]))
        elif item["tag"] == "missing_edge":
            e = item["b_edge"]
            b_keys.add((e["src"], e["dst"]))
    return a_keys, b_keys


def _render_one(graph: Graph, name: str, divergent_edges: set[tuple[str, str]], orphan_ids: set[str]) -> graphviz.Digraph:
    dot = graphviz.Digraph(name=name, graph_attr={"rankdir": "TB", "label": name, "fontsize": "20"})
    for n in graph.nodes:
        color = NODE_TYPE_COLOR.get(n.node_type, "#ffffff")
        penwidth = "3" if n.id in orphan_ids else "1"
        pencolor = "#c0392b" if n.id in orphan_ids else "#555555"
        dot.node(
            n.id,
            label=f"{n.label}\\n[{n.section_anchor}]",
            style="filled",
            fillcolor=color,
            color=pencolor,
            penwidth=penwidth,
            fontsize="10",
        )
    for e in graph.edges:
        is_divergent = (e.src, e.dst) in divergent_edges
        dot.edge(
            e.src,
            e.dst,
            color="#c0392b" if is_divergent else "#888888",
            penwidth="2.5" if is_divergent else "1",
            label=e.edge_type if is_divergent else "",
            fontsize="8",
            fontcolor="#c0392b",
        )
    return dot


def render_side_by_side(graph_a: Graph, graph_b: Graph, diff_items: list[dict], out_path: Path) -> Path:
    a_keys, b_keys = _divergent_edge_keys(diff_items)
    orphan_a = {i["id"] for i in diff_items if i["tag"] == "orphan_node" and i["present_in"] == "A"}
    orphan_b = {i["id"] for i in diff_items if i["tag"] == "orphan_node" and i["present_in"] == "B"}

    root = graphviz.Digraph(name="graph_diff", graph_attr={"rankdir": "TB"})
    root.attr(compound="true")
    with root.subgraph(name="cluster_A") as c:
        c.attr(label="graph_A (LLM interpretation)", style="dashed", color="#2c3e50")
        sub = _render_one(graph_a, "graph_A", a_keys, orphan_a)
        for line in sub.body:
            c.body.append(line)
    with root.subgraph(name="cluster_B") as c:
        c.attr(label="graph_B (author ground truth)", style="dashed", color="#2c3e50")
        sub = _render_one(graph_b, "graph_B", b_keys, orphan_b)
        for line in sub.body:
            c.body.append(line)

    svg_path = out_path.with_suffix(".svg")
    root.render(outfile=str(svg_path), cleanup=True)
    return svg_path


def findings_table(findings: list[dict], top_n: int = 25) -> str:
    lines = [f"{'#':>3}  {'score':>5}  {'tag':18s}  detail"]
    lines.append("-" * 100)
    color_idx = -1
    prev_score = None
    for item in findings[:top_n]:
        if item["rank_score"] != prev_score:
            color_idx = (color_idx + 1) % len(RANK_CLUSTER_COLORS)
            prev_score = item["rank_score"]
        color = RANK_CLUSTER_COLORS[color_idx]
        detail = _describe(item)
        lines.append(
            f"{color}{item['rank']:3d}  {item['rank_score']:5.0f}  {item['tag']:18s}  {detail}{RANK_RESET}"
        )
    return "\n".join(lines)


def _describe(item: dict) -> str:
    tag = item["tag"]
    if tag == "reachability_delta":
        return f"{item['direction']}: {item['a_src']} -> {item['a_dst']}  (B: {item['b_src']} -> {item['b_dst']})"
    if tag == "orphan_node":
        return f"{item['id']} ({item['label']}) present_in={item['present_in']} type={item['node_type']} anchor={item['section_anchor']}"
    if tag == "missing_edge":
        e = item["b_edge"]
        return f"B has {e['src']} -[{e['edge_type']}]-> {e['dst']} (anchor {item['section_anchor']}); no A counterpart"
    if tag == "spurious_edge":
        e = item["a_edge"]
        return f"A has {e['src']} -[{e['edge_type']}]-> {e['dst']} (anchor {item['section_anchor']}); no B counterpart"
    return json_fallback(item)


def json_fallback(item: dict) -> str:
    import json

    return json.dumps(item)


def main() -> None:
    import json

    from covenant_diff.allium_to_graph import build_graph_a
    from covenant_diff.graph_B_loader import load_graph_b

    root = Path(__file__).parent.parent
    diff_items = json.loads((root / "out" / "diff.json").read_text())
    findings = json.loads((root / "out" / "findings.json").read_text())

    graph_a = build_graph_a()
    graph_b = load_graph_b()

    svg_path = render_side_by_side(graph_a, graph_b, diff_items, root / "out" / "graph_diff")
    print(f"rendered: {svg_path}")
    print()
    print(findings_table(findings))


if __name__ == "__main__":
    main()
