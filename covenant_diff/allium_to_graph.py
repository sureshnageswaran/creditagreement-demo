"""Extract graph_A (the LLM interpretation) from meridian_facility.allium.

Mechanical extraction rules (see A0 checkpoint for the confirmed scope):

Node inclusion, per TestPeriod field:
  - A field is a node IFF it is Decimal/Decimal?-typed with NO formula
    (node_type=primitive), OR it has a formula (node_type=derived_value,
    or covenant_test if the formula's top-level operator is a comparison).
  - Fields with a bare non-Decimal scalar type (Timestamp, Boolean, String),
    an entity-ref type, or an enum/status list, and NO formula, are
    structurally excluded -- they carry no numeric dataflow by construction.
  - `config.<name>` values referenced inside a TestPeriod formula, or inside
    a `requires:` clause gating a rule's `ensures:` assignment to a node
    field, become node_type=modifier nodes with a modified_by edge into
    the field they constrain.
  - Two fields (max_cure_amount_needed, cure_amount) have no formula at
    their declaration site but ARE assigned inside rule `ensures:` blocks;
    their edges are sourced from those rule bodies instead of the field
    declaration. max_cure_amount_needed's rule assignment is itself a real
    formula, so it is promoted from primitive to derived_value.

Section anchors: this source file only cites sections at comment-paragraph
granularity ("Section 1.01", "Section 8.03(d)(v)", ...), not per field. Each
node's section_anchor is the nearest explicit citation found in the
contiguous comment block immediately above its declaration
(anchor_provenance="explicit"); if none is directly above, the nearest
earlier citation in the file is used instead (anchor_provenance="inferred").
No section number is invented that does not appear verbatim in the source.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from covenant_diff.schema import Edge, Graph, Node

ALLIUM_PATH = Path(__file__).parent.parent / "meridian_facility.allium"

BASE_SCALAR_TYPES = {"Decimal", "Timestamp", "Boolean", "String", "Integer", "Duration"}

FIELD_START_RE = re.compile(r"^    ([a-zA-Z_]\w*)(\??)\s*:", re.MULTILINE)
CITATION_RE = re.compile(
    r"Section\s+(\d+\.\d+(?:\([a-z]\))?(?:\([ivx]+\))?(?:\s+proviso(?:\s*\([A-Z]\))?)?)"
    r"|Article\s+([IVXLC]+)"
    r"|Exhibit\s+([A-Z])"
)
COMPARISON_OPS = ("<=", ">=", "==", "!=", "<", ">")

KEYWORDS = {
    "if",
    "else",
    "when",
    "status",
    "null",
    "this",
    "true",
    "false",
    "awaiting_financials",
    "financials_delivered",
    "compliant",
    "breached",
    "cured",
    "uncured",
}


def extract_braced_block(source: str, header_pattern: str) -> str:
    """Return the text inside the first `{...}` following header_pattern, brace-matched."""
    m = re.search(header_pattern, source)
    if not m:
        raise ValueError(f"pattern not found: {header_pattern}")
    start = source.index("{", m.end())
    depth = 0
    for i in range(start, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start + 1 : i]
    raise ValueError(f"unbalanced braces for: {header_pattern}")


def build_citation_index(source: str) -> list[tuple[int, str]]:
    """(char_offset, citation_text) for every explicit Section/Article/Exhibit citation."""
    index = []
    for m in CITATION_RE.finditer(source):
        text = next(g for g in m.groups() if g)
        if m.group(0).startswith("Section"):
            text = f"{text}"
        elif m.group(0).startswith("Article"):
            text = f"Article {text}"
        elif m.group(0).startswith("Exhibit"):
            text = f"Exhibit {text}"
        index.append((m.start(), text))
    return index


def nearest_citation(
    citation_index: list[tuple[int, str]], offset: int, comment_block_start: int
) -> tuple[str, str]:
    """Explicit if a citation falls within [comment_block_start, offset]; else nearest prior (inferred)."""
    explicit = [c for o, c in citation_index if comment_block_start <= o <= offset]
    if explicit:
        return explicit[-1], "explicit"
    prior = [c for o, c in citation_index if o <= offset]
    if prior:
        return prior[-1], "inferred"
    return "unanchored", "inferred"


def comment_block_start_before(source: str, field_offset: int) -> int:
    """Walk backward from field_offset over a contiguous run of comment/blank lines."""
    lines_before = source[:field_offset].splitlines(keepends=True)
    start = field_offset
    for line in reversed(lines_before):
        stripped = line.strip()
        if stripped == "" or stripped.startswith("--"):
            start -= len(line)
        else:
            break
    return max(start, 0)


def split_fields(entity_body: str) -> list[tuple[str, bool, str, int]]:
    """Return (field_name, optional, raw_rhs_and_when_text, offset_in_body) per field.

    Each field's declaration is a contiguous run of non-blank lines (this file's
    style never puts a blank line inside a single field's type/formula/when-guard);
    a blank line always marks the boundary to the next field or comment paragraph,
    so truncating at the first blank line bounds the field correctly even when a
    non-field construct (e.g. `transitions status { ... }`) follows it directly.
    """
    starts = list(FIELD_START_RE.finditer(entity_body))
    fields = []
    for i, m in enumerate(starts):
        name = m.group(1)
        optional = m.group(2) == "?"
        end = starts[i + 1].start() if i + 1 < len(starts) else len(entity_body)
        raw = entity_body[m.end() : end]
        blank_match = re.search(r"\n\s*\n", raw)
        rhs = raw[: blank_match.start()] if blank_match else raw
        fields.append((name, optional, rhs, m.start()))
    return fields


def classify_rhs(rhs: str) -> tuple[str, str | None, str]:
    """Returns (kind, when_guard, body). kind in {'plain_type', 'formula'}.

    `body` is the RHS with any trailing `when <guard>` clause stripped -- callers
    must classify formula shape (comparison vs. arithmetic) and extract identifier
    references from `body`, not the raw RHS, since the guard clause itself often
    contains a `!=` that would otherwise look like a top-level comparison.
    """
    when_match = re.search(r"\bwhen\b(.*)$", rhs, re.DOTALL)
    guard = when_match.group(1).strip() if when_match else None
    body = (rhs[: when_match.start()] if when_match else rhs).strip()
    if re.fullmatch(r"[A-Z][A-Za-z]*\??", body):
        return "plain_type", guard, body
    if re.fullmatch(r"\w+(\s*\|\s*\w+)+", body):
        return "plain_type", guard, body
    return "formula", guard, body


def tokenize_identifiers(expr: str) -> list[str]:
    return [t for t in re.findall(r"\b[a-zA-Z_]\w*\b", expr) if t not in KEYWORDS]


def extract_config_refs(expr: str) -> list[str]:
    return re.findall(r"\bconfig\.(\w+)\b", expr)


def is_comparison(expr: str) -> bool:
    """True iff a comparison operator appears at paren-depth 0 -- i.e. the field's
    own value IS a boolean test, as opposed to a comparison merely nested inside
    an `(if cond: a else: b)` value-selector used to compute an ordinary amount
    (e.g. the cash-netting cap pick in consolidated_total_debt_net).
    """
    depth = 0
    i = 0
    while i < len(expr):
        c = expr[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0:
            for op in COMPARISON_OPS:
                if expr.startswith(op, i):
                    return True
        i += 1
    return False


def extract_test_period_field_refs(expr: str) -> list[str]:
    return re.findall(r"\btest_period\.(\w+)\b", expr)


CURE_RIGHT_HEADER_RE = re.compile(r"Cure Right \(Section (\d+\.\d+)\)")


def cure_right_anchor(source: str) -> str:
    """The file cites the Cure Right rules only at file-header granularity
    ("The Borrower's equity Cure Right (Section 8.03)") -- no rule body has its
    own inline citation. Rule-derived nodes/edges (max_cure_amount_needed,
    cure_amount's caps) use this instead of a nearest-preceding-citation guess,
    which would otherwise misattribute them to an unrelated, textually-closer
    TestPeriod field citation (e.g. "5.01") that has nothing to do with cure sizing.
    """
    m = CURE_RIGHT_HEADER_RE.search(source)
    if not m:
        raise ValueError("expected a 'Cure Right (Section X.XX)' citation in the file header")
    return m.group(1)


def build_graph_a() -> Graph:
    source = ALLIUM_PATH.read_text()
    citation_index = build_citation_index(source)
    tp_body = extract_braced_block(source, r"entity\s+TestPeriod\s*")
    tp_offset = source.index(tp_body)

    fields = split_fields(tp_body)
    field_names = {name for name, _, _, _ in fields}

    nodes: dict[str, Node] = {}
    edges: list[Edge] = []
    modifiers: dict[str, Node] = {}

    def anchor_for(local_offset: int) -> tuple[str, str]:
        global_offset = tp_offset + local_offset
        block_start = comment_block_start_before(source, global_offset)
        return nearest_citation(citation_index, global_offset, block_start)

    def humanize(field_name: str) -> str:
        return field_name.replace("_", " ").strip().capitalize()

    def get_or_make_modifier(config_name: str, anchor: str, prov: str) -> str:
        node_id = f"config_{config_name}"
        if node_id not in modifiers:
            modifiers[node_id] = Node(
                id=node_id,
                label=humanize(config_name),
                section_anchor=anchor,
                node_type="modifier",
                graph="A",
                note=f"config.{config_name}; anchor_provenance={prov}",
                anchor_provenance="explicit" if prov.startswith("explicit") else "inferred",
            )
        return node_id

    # Pass 1: classify each TestPeriod field declaration.
    formula_deps: dict[str, list[str]] = {}
    for name, optional, rhs, offset in fields:
        kind, guard, body = classify_rhs(rhs)
        anchor, prov = anchor_for(offset)

        if kind == "plain_type":
            is_decimal = re.search(r"\bDecimal\b", body) is not None
            guarded = bool(guard and "awaiting_financials" in guard)
            if not is_decimal:
                continue  # structurally excluded: Timestamp/Boolean/String/enum/entity-ref, no formula
            nodes[name] = Node(
                id=name,
                label=humanize(name),
                section_anchor=anchor,
                node_type="primitive",
                graph="A",
                note=f"compliance-certificate input; anchor_provenance={prov}"
                if guarded
                else f"anchor_provenance={prov}",
                anchor_provenance=prov,
            )
        else:
            node_type = "covenant_test" if is_comparison(body) else "derived_value"
            nodes[name] = Node(
                id=name,
                label=humanize(name),
                section_anchor=anchor,
                node_type=node_type,
                graph="A",
                note=f"anchor_provenance={prov}",
                anchor_provenance=prov,
            )
            deps = list(dict.fromkeys(t for t in tokenize_identifiers(body) if t in field_names and t != name))
            formula_deps[name] = deps
            for cfg in dict.fromkeys(extract_config_refs(body)):
                mod_id = get_or_make_modifier(cfg, anchor, prov)
                edges.append(
                    Edge(src=mod_id, dst=name, edge_type="modified_by", section_anchor=anchor, graph="A")
                )

    # Pass 2: rule bodies -- max_cure_amount_needed (promoted to derived_value) and
    # cure_amount (stays primitive; its rule assignment is a bare parameter, no formula).
    rules_text = source[source.index("-- Rules") :]

    def rule_body(rule_name: str) -> str:
        return extract_braced_block(rules_text, rf"rule\s+{rule_name}\s*")

    cure_anchor = cure_right_anchor(source)

    eval_rule = rule_body("EvaluateCovenantCompliance")
    m = re.search(
        r"test_period\.max_cure_amount_needed\s*=\s*(.+?)(?=\n\s*test_period\.\w+\s*=|\n\s*\})",
        eval_rule,
        re.DOTALL,
    )
    if m and "max_cure_amount_needed" in nodes:
        expr = m.group(1)
        anchor = cure_anchor
        nodes["max_cure_amount_needed"] = Node(
            id="max_cure_amount_needed",
            label=humanize("max_cure_amount_needed"),
            section_anchor=anchor,
            node_type="derived_value",
            graph="A",
            note="computed in rule EvaluateCovenantCompliance; anchor_provenance=inferred (file-header Cure Right citation)",
            anchor_provenance="inferred",
        )
        for dep in dict.fromkeys(extract_test_period_field_refs(expr)):
            if dep in nodes and dep != "max_cure_amount_needed":
                edges.append(
                    Edge(
                        src=dep,
                        dst="max_cure_amount_needed",
                        edge_type="depends_on",
                        section_anchor=anchor,
                        graph="A",
                    )
                )

    fund_rule = rule_body("SponsorFundsCure")
    if "cure_amount" in nodes:
        req_match = re.search(r"requires:(.+?)ensures:", fund_rule, re.DOTALL)
        requires_text = req_match.group(1) if req_match else ""
        cap_anchor = cure_anchor

        if re.search(r"amount\s*<=\s*test_period\.max_cure_amount_needed", requires_text):
            edges.append(
                Edge(
                    src="max_cure_amount_needed",
                    dst="cure_amount",
                    edge_type="modified_by",
                    section_anchor=cap_anchor,
                    graph="A",
                )
            )
        for cfg in dict.fromkeys(extract_config_refs(requires_text)):
            mod_id = get_or_make_modifier(cfg, cap_anchor, "inferred (file-header Cure Right citation)")
            edges.append(
                Edge(src=mod_id, dst="cure_amount", edge_type="modified_by", section_anchor=cap_anchor, graph="A")
            )

    # Pass 3: emit depends_on edges for formula fields now that all node ids are known.
    for dst, deps in formula_deps.items():
        for src in deps:
            if src in nodes:
                anchor = nodes[dst].section_anchor
                edges.append(Edge(src=src, dst=dst, edge_type="depends_on", section_anchor=anchor, graph="A"))

    all_nodes = list(nodes.values()) + list(modifiers.values())
    graph = Graph(graph_id="A", nodes=all_nodes, edges=edges)
    graph.validate()
    return graph


def to_jsonld(graph: Graph) -> dict:
    return {
        "@context": {
            "id": "@id",
            "label": "rdfs:label",
            "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
        },
        "graph": graph.graph_id,
        "nodes": [
            {
                "id": n.id,
                "label": n.label,
                "section_anchor": n.section_anchor,
                "node_type": n.node_type,
                "graph": n.graph,
                **({"note": n.note} if n.note else {}),
            }
            for n in graph.nodes
        ],
        "edges": [
            {"src": e.src, "dst": e.dst, "edge_type": e.edge_type, "section_anchor": e.section_anchor}
            for e in graph.edges
        ],
    }


def main() -> None:
    graph = build_graph_a()
    out_path = Path(__file__).parent.parent / "out" / "graph_A.jsonld"
    out_path.write_text(json.dumps(to_jsonld(graph), indent=2))
    print(f"graph_A: {len(graph.nodes)} nodes, {len(graph.edges)} edges -> {out_path}")


if __name__ == "__main__":
    main()
