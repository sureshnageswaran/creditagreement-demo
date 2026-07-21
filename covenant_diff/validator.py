"""Check findings.json against gold_findings.json (the answer key).

For each gold finding, checks its primary_signature AND corroborating_signatures
against the computed diff (per the earlier decision: either counts as
"detected", since we report which one actually fired rather than silently
picking one). Also computes an "adjacent" signal for F1 -- NOT part of
gold_findings.json -- since graph_A's own documented scope (Article VII
baskets and TermLoan pricing are marked "COARSE -- structure only" in the
source file) means F1's literal primary_signature targets don't exist in
graph_A at all; the adjacent check surfaces the closest real signal the
pipeline actually produces, labeled honestly as not gold's own definition.

Classifies every diff item that outranks the worse of the two gold findings
as gold-related, covered by benign_residual_allowlist (as many entries as can
be checked mechanically), or unexplained -- then reports precision/recall per
gold_findings.json's own acceptance_criteria.
"""

from __future__ import annotations

import json
from pathlib import Path

from covenant_diff.alignment import b_to_a_map
from covenant_diff.closure import GraphClosure
from covenant_diff.render import RANK_CLUSTER_COLORS, RANK_RESET
from covenant_diff.schema import Graph

GOLD_PATH = Path(__file__).parent.parent / "gold_findings.json"


def load_gold(path: Path = GOLD_PATH) -> dict:
    return json.loads(path.read_text())


def check_f1_primary(findings: list[dict], gold: dict) -> list[dict]:
    sources = set(gold["reference_sets"]["cure_path_sources"]["graph_B_ids"])
    targets = set(gold["reference_sets"]["leverage_base_only_consumers"]["graph_B_ids"])
    return [
        f
        for f in findings
        if f["tag"] == "reachability_delta"
        and f["direction"] == "reaches_in_A_not_B"
        and f.get("b_src") in sources
        and f.get("b_dst") in targets
    ]


def check_f1_corroborating(findings: list[dict]) -> list[dict]:
    candidates = {"leverage_ratio_base", "leverage_ratio_covenant"}
    return [f for f in findings if f["tag"] == "orphan_node" and f["present_in"] == "B" and f["id"] in candidates]


def check_f1_adjacent(findings: list[dict], gold: dict) -> list[dict]:
    """Not in gold_findings.json. A reachability_delta whose B-side source is a
    cure_path_source, reaching the base leverage ratio or the covenant test
    itself -- one hop from the six named (but, in graph_A, nonexistent)
    consumers -- reported for transparency, not counted toward gold recall."""
    sources = set(gold["reference_sets"]["cure_path_sources"]["graph_B_ids"])
    near_targets = {"leverage_ratio_base", "financial_covenant"}
    return [
        f
        for f in findings
        if f["tag"] == "reachability_delta"
        and f["direction"] == "reaches_in_A_not_B"
        and (f.get("b_src") in sources or f.get("b_dst") in near_targets)
    ]


def check_f2_primary(findings: list[dict]) -> list[dict]:
    return [
        f
        for f in findings
        if (f["tag"] == "orphan_node" and f["present_in"] == "B" and f["id"] == "mod_no_debt_netting")
        or (f["tag"] == "missing_edge" and f.get("section_anchor") == "8.03(d)(iii)")
    ]


def check_f2_corroborating(findings: list[dict]) -> list[dict]:
    return [
        f
        for f in findings
        if f["tag"] == "orphan_node" and f["present_in"] == "B" and f["id"] == "consolidated_total_debt_covenant"
    ]


def is_primitive_granularity(
    item: dict, alignment: dict, closure_a: GraphClosure, closure_b: GraphClosure
) -> bool:
    if item["tag"] != "orphan_node" or item.get("node_type") != "primitive":
        return False
    if item["present_in"] == "A":
        target = b_to_a_map(alignment).get("consolidated_ebitda_base")
        return bool(target) and closure_a.reachability(item["id"], target)
    return closure_b.reachability(item["id"], "consolidated_ebitda_base")


def is_label_variant_residual(item: dict, graph_a: Graph, graph_b: Graph, alignment: dict) -> bool:
    if item["tag"] != "orphan_node":
        return False
    anchor = item["section_anchor"]
    if item["present_in"] == "A":
        other_unmatched = {u["id"] for u in alignment["unmatched_in_B"]}
        other_nodes = graph_b.nodes
    else:
        other_unmatched = {u["id"] for u in alignment["unmatched_in_A"]}
        other_nodes = graph_a.nodes
    return any(n.id in other_unmatched and n.section_anchor == anchor for n in other_nodes)


def classify_residual(
    item: dict, graph_a: Graph, graph_b: Graph, alignment: dict, closure_a: GraphClosure, closure_b: GraphClosure
) -> str | None:
    if is_primitive_granularity(item, alignment, closure_a, closure_b):
        return "primitive_granularity"
    if is_label_variant_residual(item, graph_a, graph_b, alignment):
        return "alignment_absorbable_label_variants"
    return None


def build_report(graph_a: Graph, graph_b: Graph, alignment: dict, findings: list[dict], gold: dict) -> dict:
    closure_a = GraphClosure(graph_a)
    closure_b = GraphClosure(graph_b)

    f1_primary = check_f1_primary(findings, gold)
    f1_corrob = check_f1_corroborating(findings)
    f1_adjacent = check_f1_adjacent(findings, gold)
    f2_primary = check_f2_primary(findings)
    f2_corrob = check_f2_corroborating(findings)

    f1_detected = bool(f1_primary or f1_corrob)
    f2_detected = bool(f2_primary or f2_corrob)

    f1_rank = min((h["rank"] for h in (f1_primary + f1_corrob)), default=None)
    f2_rank = min((h["rank"] for h in (f2_primary + f2_corrob)), default=None)

    recall = sum([f1_detected, f2_detected]) / 2

    detected_ranks = [r for r in (f1_rank, f2_rank) if r is not None]
    worst_rank = max(detected_ranks) if detected_ranks else None
    gold_item_ranks = {h["rank"] for h in (f1_primary + f1_corrob + f2_primary + f2_corrob)}

    unexplained_above: list[dict] = []
    explained_above: list[tuple[dict, str]] = []
    if worst_rank is not None:
        for f in findings:
            if f["rank"] < worst_rank and f["rank"] not in gold_item_ranks:
                category = classify_residual(f, graph_a, graph_b, alignment, closure_a, closure_b)
                if category is None:
                    unexplained_above.append(f)
                else:
                    explained_above.append((f, category))

    n_at_or_above = len([f for f in findings if worst_rank is not None and f["rank"] <= worst_rank])
    n_gold_or_allowlisted = len(gold_item_ranks) + len(explained_above)
    precision = (n_gold_or_allowlisted / n_at_or_above) if n_at_or_above else 1.0

    return {
        "f1_detected": f1_detected,
        "f1_primary_hits": f1_primary,
        "f1_corroborating_hits": f1_corrob,
        "f1_adjacent_hits_not_in_gold_findings": f1_adjacent,
        "f1_rank": f1_rank,
        "f2_detected": f2_detected,
        "f2_primary_hits": f2_primary,
        "f2_corroborating_hits": f2_corrob,
        "f2_rank": f2_rank,
        "recall": recall,
        "precision": precision,
        "unexplained_above_worst_gold_rank": unexplained_above,
        "explained_benign_above": explained_above,
        "total_diff_items": len(findings),
    }


def _cluster_colors(items: list, score_of) -> list[str]:
    """One color per item, cycling one step per contiguous run of equal score_of(item)."""
    colors = []
    color_idx = -1
    prev_score = None
    for item in items:
        score = score_of(item)
        if score != prev_score:
            color_idx = (color_idx + 1) % len(RANK_CLUSTER_COLORS)
            prev_score = score
        colors.append(RANK_CLUSTER_COLORS[color_idx])
    return colors


def print_report(report: dict) -> None:
    print(f"F1 (leverage bifurcation collapse): detected={report['f1_detected']}  rank={report['f1_rank']}")
    print(f"  primary_signature hits:       {len(report['f1_primary_hits'])}")
    print(f"  corroborating_signature hits: {len(report['f1_corroborating_hits'])}")
    print(f"  adjacent signal (NOT in gold_findings.json, shown for transparency): "
          f"{len(report['f1_adjacent_hits_not_in_gold_findings'])}")
    adjacent_hits = report["f1_adjacent_hits_not_in_gold_findings"]
    for h, color in zip(adjacent_hits, _cluster_colors(adjacent_hits, lambda h: h["rank_score"])):
        print(
            f"{color}    #{h['rank']:2d} score={h['rank_score']:4.0f}  {h['direction']}: {h['a_src']} -> {h['a_dst']}{RANK_RESET}"
        )
    print()
    print(f"F2 (missing debt-netting carve-out): detected={report['f2_detected']}  rank={report['f2_rank']}")
    print(f"  primary_signature hits:       {len(report['f2_primary_hits'])}")
    print(f"  corroborating_signature hits: {len(report['f2_corroborating_hits'])}")
    print()
    print(f"Recall (gold findings detected / 2): {report['recall']:.2f}")
    print(f"Precision (at/above worst gold rank, gold+allowlisted / total): {report['precision']:.2f}")
    print()
    print(f"Explained benign residuals above worst gold rank: {len(report['explained_benign_above'])}")
    explained_benign = report["explained_benign_above"]
    for (f, category), color in zip(
        explained_benign, _cluster_colors(explained_benign, lambda pair: pair[0]["rank_score"])
    ):
        label = f.get("id") or f.get("a_dst") or ""
        print(f"{color}    #{f['rank']:2d} [{category}] {f['tag']} {label}{RANK_RESET}")
    print()
    print(f"UNEXPLAINED residuals above worst gold rank: {len(report['unexplained_above_worst_gold_rank'])}")
    unexplained = report["unexplained_above_worst_gold_rank"]
    for f, color in zip(unexplained, _cluster_colors(unexplained, lambda f: f["rank_score"])):
        label = f.get("id") or f.get("a_dst") or ""
        print(f"{color}    #{f['rank']:2d} score={f['rank_score']:4.0f} {f['tag']:18s} {label}{RANK_RESET}")


def main() -> None:
    from covenant_diff.alignment import align
    from covenant_diff.allium_to_graph import build_graph_a
    from covenant_diff.diff import build_diff
    from covenant_diff.graph_B_loader import load_graph_b
    from covenant_diff.ranker import rank

    graph_a = build_graph_a()
    graph_b = load_graph_b()
    alignment = align(graph_a, graph_b)
    diff_items = build_diff(graph_a, graph_b, alignment)
    findings = rank(diff_items)
    gold = load_gold()

    report = build_report(graph_a, graph_b, alignment, findings, gold)
    print_report(report)


if __name__ == "__main__":
    main()
