"""Validate findings.json against gold_findings.json.

Documents the ACTUAL computed result rather than asserting the answer key's
literal expectations always hold -- see covenant_diff/validator.py for the
detection logic and the A1/A4 checkpoints (in the session transcript) for why
F1's literal gold signature doesn't fire against this particular graph_A.
"""

from __future__ import annotations

import pytest

from covenant_diff.alignment import align
from covenant_diff.allium_to_graph import build_graph_a
from covenant_diff.diff import build_diff
from covenant_diff.graph_B_loader import load_graph_b
from covenant_diff.ranker import rank
from covenant_diff.validator import build_report, load_gold


@pytest.fixture(scope="module")
def report():
    graph_a = build_graph_a()
    graph_b = load_graph_b()
    alignment = align(graph_a, graph_b)
    diff_items = build_diff(graph_a, graph_b, alignment)
    findings = rank(diff_items)
    gold = load_gold()
    return build_report(graph_a, graph_b, alignment, findings, gold)


def test_f2_missing_debt_netting_carveout_is_detected(report):
    """F2's primary_signature (orphan_node mod_no_debt_netting) fires cleanly --
    graph_A never modeled the cure-period cash-netting exclusion at all."""
    assert report["f2_detected"]
    assert report["f2_primary_hits"], "expected mod_no_debt_netting orphan_node or a missing_edge at 8.03(d)(iii)"
    assert report["f2_rank"] is not None


def test_f1_literal_gold_signature_does_not_fire(report):
    """Known, documented gap: gold's F1 primary_signature targets six consumer
    nodes (applicable_margin, rp_leverage_condition, incurrence_test,
    investment_pa_leverage, ecf_percentage, unrestricted_sub_designation) that
    do not exist anywhere in graph_A -- meridian_facility.allium's own header
    marks Article VII baskets and TermLoan pricing "COARSE -- structure only"
    this session. A reachability_delta needs a matching node on both sides, so
    it cannot fire against a target with no A-side counterpart. The
    corroborating signature (an unmatched leverage_ratio_base/covenant node)
    also doesn't fire here because alignment placed both leverage nodes onto
    existing A nodes (imperfectly, but not as literal orphans).

    If this assertion starts failing, gold_findings.json's match_policy now
    matches something in graph_A -- worth investigating why the scope changed
    before treating it as a demo improvement.
    """
    assert not report["f1_detected"]
    assert not report["f1_primary_hits"]
    assert not report["f1_corroborating_hits"]


def test_f1_adjacent_signal_is_the_top_ranked_finding(report):
    """The real bug (cure-inflated EBITDA reaching the leverage ratio/covenant
    test via a path absent in graph_B) still surfaces, and ranks #1 overall --
    it just isn't framed as gold_findings.json's exact named target list.
    Reported for transparency, not counted toward gold's own recall number."""
    hits = report["f1_adjacent_hits_not_in_gold_findings"]
    assert hits, "expected at least one reachability_delta whose B-source is a cure_path_source"
    assert min(h["rank"] for h in hits) == 1


def test_recall_and_precision_are_computed(report):
    assert report["recall"] == pytest.approx(0.5)
    assert 0.0 <= report["precision"] <= 1.0


def test_precision_gap_is_the_disclosed_article_vii_scope_cluster(report):
    """Everything outranking F2 (rank 22) is either the F1 adjacent signal
    (rank 1) or the 13 covenant_test orphan_nodes for Article VII baskets /
    pricing that graph_A's source file explicitly scopes out -- not silent
    diff-engine noise. This test pins that shape down so a future change to
    the extractor's scope (e.g. covering Article VII) is visible here."""
    unexplained = report["unexplained_above_worst_gold_rank"]
    non_covenant_test_unexplained = [
        u for u in unexplained if u.get("node_type") != "covenant_test" and u["tag"] != "reachability_delta"
    ]
    # The remaining 7 are modifier/config orphans (config_*_deadline, mod_cash_netting_cap,
    # mod_cure_amount_cap, mod_cure_frequency, mod_ebitda_addback_cap) -- each a real,
    # individually-inspectable divergence, not engine noise. Pinned exactly so a future
    # change to the extractor's scope shows up here rather than silently drifting.
    assert len(non_covenant_test_unexplained) == 7
    assert all(u.get("node_type") == "modifier" for u in non_covenant_test_unexplained)
