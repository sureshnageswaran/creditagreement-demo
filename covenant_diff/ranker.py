"""Score and rank diff.json items -> findings.json.

Per the mission spec: "reachability deltas touching covenant_test nodes rank
top." Generalized consistently to every diff tag (not just reachability_delta):
any item where an endpoint is node_type=covenant_test gets a large bonus, since
a divergence that reaches (or fails to reach) the covenant test itself is the
most consequential kind of error this demo exists to catch. A smaller bonus
goes to node_type=modifier orphans, since a missing modifier is often a missing
carve-out/exception clause (structurally the shape Finding 2 takes) rather than
an ordinary primitive/derived-value granularity difference.

None of this looks at gold_findings.json -- it is a general scoring rule over
diff.json's own tags and node_types, applied before any comparison to the
answer key (that comparison is the validator's job, not the ranker's).
"""

from __future__ import annotations

import json
from pathlib import Path

TAG_BASE_SCORE = {
    "reachability_delta": 50,
    "orphan_node": 40,
    "missing_edge": 35,
    "spurious_edge": 30,
}

COVENANT_TEST_BONUS = 100
MODIFIER_ORPHAN_BONUS = 15

# Cycled one-per-cluster of equal rank_score in main()'s Top 10 printout, so
# adjacent same-score findings read as one visual block.
RANK_CLUSTER_COLORS = ("\033[91m", "\033[93m", "\033[92m", "\033[96m", "\033[95m", "\033[94m")
RANK_RESET = "\033[0m"


def _touches_covenant_test(item: dict) -> bool:
    type_fields = [
        "a_src_type",
        "a_dst_type",
        "b_src_type",
        "b_dst_type",
        "node_type",
    ]
    return any(item.get(f) == "covenant_test" for f in type_fields)


def score_item(item: dict) -> float:
    score = TAG_BASE_SCORE[item["tag"]]
    if _touches_covenant_test(item):
        score += COVENANT_TEST_BONUS
    if item["tag"] == "orphan_node" and item.get("node_type") == "modifier":
        score += MODIFIER_ORPHAN_BONUS
    return score


def rank(diff_items: list[dict]) -> list[dict]:
    scored = [{**item, "rank_score": score_item(item)} for item in diff_items]
    scored.sort(key=lambda i: (-i["rank_score"], i["tag"]))
    for i, item in enumerate(scored, start=1):
        item["rank"] = i
    return scored


def main() -> None:
    diff_path = Path(__file__).parent.parent / "out" / "diff.json"
    diff_items = json.loads(diff_path.read_text())
    findings = rank(diff_items)

    out_path = Path(__file__).parent.parent / "out" / "findings.json"
    out_path.write_text(json.dumps(findings, indent=2))
    print(f"findings: {len(findings)} ranked items -> {out_path}")
    print("Top 10:")
    color_idx = -1
    prev_score = None
    for item in findings[:10]:
        if item["rank_score"] != prev_score:
            color_idx = (color_idx + 1) % len(RANK_CLUSTER_COLORS)
            prev_score = item["rank_score"]
        color = RANK_CLUSTER_COLORS[color_idx]
        label = item.get("a_dst") or item.get("id") or item.get("b_edge", {}).get("dst") or item.get(
            "a_edge", {}
        ).get("dst")
        print(f"{color}  #{item['rank']:2d} score={item['rank_score']:5.0f}  {item['tag']:18s}  {label}{RANK_RESET}")


if __name__ == "__main__":
    main()
