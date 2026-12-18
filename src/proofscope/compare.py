"""Compare two libraries: which modules and declarations correspond, and
whether their import structure agrees.

The comparison is built for a library and a translation of it (Lean's
Mathlib and Rattle's AnTT Mathlib), but works for any two module graphs with
a module-name mapping.

**Import agreement.**  Two translations rarely have the *same* import edges:
AnTT files import each name from the module that declares it, while Lean files
import a few modules and get the rest transitively.  So ProofScope checks
reachability instead: for every Lean import ``A -> B`` with both ends mapped,
it asks whether AnTT's ``A'`` reaches ``B'`` (directly or transitively), and
the same in the other direction.  An AnTT edge with no Lean path is a
dependency the translation added; a Lean edge with no AnTT path is a
dependency the translation does not need.  Neither is an error by itself, but
both are the places to look when the two libraries disagree.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .algorithms import component_ids, strongly_connected_components
from .graph import MODULE, Graph
from .ingest.name_map import NameRow, antt_node_id


def reach_masks(succ: Sequence[Sequence[int]]) -> list[int]:
    """Per node, a bitmask of the nodes it reaches (itself included)."""
    comps = strongly_connected_components(succ)
    comp = component_ids(comps, len(succ))
    reach = [0] * len(comps)
    for cid, members in enumerate(comps):
        mask = 0
        for v in members:
            mask |= 1 << v
            for w in succ[v]:
                if comp[w] != cid:
                    mask |= reach[comp[w]]
        reach[cid] = mask
    return [reach[comp[v]] for v in range(len(succ))]


def map_module(name: str, prefixes: Sequence[tuple[str, str]]) -> str | None:
    for left, right in prefixes:
        if name == left or name.startswith(left + "."):
            return right + name[len(left) :]
    return None


def _module_subgraph(graph: Graph) -> tuple[list[str], list[list[int]]]:
    """Only module nodes and module-to-module edges, re-indexed."""
    mods = [i for i, n in enumerate(graph.nodes) if n.kind == MODULE and not n.attrs.get("missing")]
    new = {old: k for k, old in enumerate(mods)}
    succ: list[list[int]] = [[] for _ in mods]
    for u, v in graph.edges():
        if u in new and v in new:
            succ[new[u]].append(new[v])
    return [graph.nodes[i].id for i in mods], succ


@dataclass
class DirectionStats:
    edges: int = 0
    preserved: int = 0
    examples: list[tuple[str, str]] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return self.preserved / self.edges if self.edges else 1.0


def _edge_agreement(
    a_names: list[str],
    a_succ: list[list[int]],
    b_index: dict[str, int],
    b_reach: list[int],
    mapping: dict[str, str],
    limit: int,
    skip_sources: set[str],
) -> DirectionStats:
    stats = DirectionStats()
    for u, targets in enumerate(a_succ):
        if a_names[u] in skip_sources:
            continue
        mu = mapping.get(a_names[u])
        if mu is None:
            continue
        for v in targets:
            mv = mapping.get(a_names[v])
            if mv is None:
                continue
            stats.edges += 1
            if b_reach[b_index[mu]] >> b_index[mv] & 1:
                stats.preserved += 1
            elif len(stats.examples) < limit:
                stats.examples.append((a_names[u], a_names[v]))
    return stats


@dataclass
class Comparison:
    left: str
    right: str
    left_modules: int
    right_modules: int
    matched_modules: int
    only_left: list[str]
    only_right_by_area: Counter[str]
    left_to_right: DirectionStats
    right_to_left: DirectionStats
    coverage: dict[str, Any] | None = None

    def to_json(self) -> dict[str, Any]:
        def direction(d: DirectionStats) -> dict[str, Any]:
            return {
                "edges": d.edges,
                "preserved": d.preserved,
                "rate": round(d.rate, 6),
                "examples": d.examples,
            }

        return {
            "left": self.left,
            "right": self.right,
            "modules": {
                "left": self.left_modules,
                "right": self.right_modules,
                "matched": self.matched_modules,
                "only_left": self.only_left,
                "only_right_by_area": dict(self.only_right_by_area.most_common()),
            },
            "imports": {
                "left_edges_reachable_on_right": direction(self.left_to_right),
                "right_edges_reachable_on_left": direction(self.right_to_left),
            },
            "declarations": self.coverage,
        }


def compare(
    left: Graph,
    right: Graph,
    prefixes: Sequence[tuple[str, str]],
    *,
    names: Sequence[NameRow] | None = None,
    examples: int = 20,
    exclude_left_prefixes: Sequence[str] = (),
) -> Comparison:
    """Compare ``left`` with ``right``; ``prefixes`` maps left module names to right ones."""
    l_names, l_succ = _module_subgraph(left)
    r_names, r_succ = _module_subgraph(right)
    r_index = {n: i for i, n in enumerate(r_names)}
    l_index = {n: i for i, n in enumerate(l_names)}
    forward: dict[str, str] = {}
    for name in l_names:
        target = map_module(name, prefixes)
        if target is not None and target in r_index:
            forward[name] = target
    backward = {v: k for k, v in forward.items()}
    # A package's root module (`Mathlib`, `mathlib`) only gathers the others;
    # its edges say nothing about structure, so they are not compared.
    roots = {p for pair in prefixes for p in pair}
    only_left = sorted(n for n in l_names if n not in forward and map_module(n, prefixes) is not None)
    only_right = Counter(".".join(n.split(".")[:2]) for n in r_names if n not in backward)
    l_reach = reach_masks(l_succ)
    r_reach = reach_masks(r_succ)
    result = Comparison(
        left=str(left.meta.get("library", "left")),
        right=str(right.meta.get("library", "right")),
        left_modules=len(l_names),
        right_modules=len(r_names),
        matched_modules=len(forward),
        only_left=only_left,
        only_right_by_area=only_right,
        left_to_right=_edge_agreement(l_names, l_succ, r_index, r_reach, forward, examples, roots),
        right_to_left=_edge_agreement(r_names, r_succ, l_index, l_reach, backward, examples, roots),
    )
    if names is not None:
        result.coverage = declaration_coverage(left, right, names, exclude_left_prefixes, examples)
    return result


def declaration_coverage(
    left: Graph,
    right: Graph,
    names: Sequence[NameRow],
    exclude_left_prefixes: Sequence[str],
    examples: int,
) -> dict[str, Any]:
    """How many of the left library's indexed declarations have a row in the name map."""
    mapped = {row.lean for row in names}
    right_modules = {n.id for n in right.nodes if n.kind == MODULE}
    in_right_index = sum(1 for row in names if antt_node_id(row, right_modules) in right.index)
    by_kind: dict[str, dict[str, int]] = {}
    missing: dict[str, list[str]] = {}
    skipped = Counter[str]()
    for node in left.nodes:
        if node.kind in (MODULE, "external", "unknown"):
            continue
        if node.attrs.get("deprecated"):
            skipped["deprecated"] += 1
            continue
        if node.attrs.get("private"):
            skipped["private"] += 1
            continue
        if node.module and any(
            node.module == p or node.module.startswith(p + ".") for p in exclude_left_prefixes
        ):
            skipped["excluded modules"] += 1
            continue
        entry = by_kind.setdefault(node.kind, {"total": 0, "mapped": 0})
        entry["total"] += 1
        if node.id in mapped:
            entry["mapped"] += 1
        else:
            bucket = missing.setdefault(node.kind, [])
            if len(bucket) < examples:
                bucket.append(node.id)
    return {
        "name_rows": len(names),
        "name_rows_found_in_right_index": in_right_index,
        "by_kind": by_kind,
        "skipped": dict(skipped),
        "excluded_prefixes": list(exclude_left_prefixes),
        "missing_examples": missing,
    }


def _row(label: str, d: DirectionStats) -> str:
    return f"| {label} | {d.edges:,} | {d.preserved:,} | {100 * d.rate:.2f}% |"


def to_markdown(c: Comparison) -> str:
    def pct(x: float) -> str:
        return f"{100 * x:.2f}%"

    lines = [
        f"# {c.left} vs {c.right}",
        "",
        "## Modules",
        "",
        "| | count |",
        "|---|---:|",
        f"| {c.left} modules | {c.left_modules:,} |",
        f"| {c.right} modules | {c.right_modules:,} |",
        f"| matched by name | {c.matched_modules:,} |",
        f"| {c.left} modules with no counterpart | {len(c.only_left):,} |",
        f"| {c.right} modules with no counterpart | {sum(c.only_right_by_area.values()):,} |",
        "",
    ]
    if c.only_right_by_area:
        lines += [f"{c.right} modules with no counterpart, by top-level folder:", ""]
        lines += [f"- `{area}`: {count:,}" for area, count in c.only_right_by_area.most_common(15)]
        lines.append("")
    lines += [
        "## Import structure",
        "",
        "Each import between matched modules is checked for a path (direct or",
        "transitive) between the counterparts in the other library. The packages'",
        "root modules, which only gather the others, are left out.",
        "",
        "| direction | imports checked | with a path | rate |",
        "|---|---:|---:|---:|",
        _row(f"{c.left} import, path in {c.right}", c.left_to_right),
        _row(f"{c.right} import, path in {c.left}", c.right_to_left),
        "",
    ]
    for title, d in (
        (f"{c.left} imports with no path in {c.right}", c.left_to_right),
        (f"{c.right} imports with no path in {c.left}", c.right_to_left),
    ):
        if d.examples:
            lines += [f"{title} (first {len(d.examples)}):", ""]
            lines += [f"- `{a}` → `{b}`" for a, b in d.examples]
            lines.append("")
    if c.coverage:
        cov = c.coverage
        lines += [
            "## Declarations",
            "",
            f"Name-map rows: {cov['name_rows']:,}; rows whose AnTT name was found in the",
            f"{c.right} source index: {cov['name_rows_found_in_right_index']:,}.",
            "",
            f"{c.left} declarations from the source index with a row in the name map:",
            "",
            "| kind | declarations | in the map | rate |",
            "|---|---:|---:|---:|",
        ]
        for kind, e in sorted(cov["by_kind"].items(), key=lambda kv: -kv[1]["total"]):
            rate = e["mapped"] / e["total"] if e["total"] else 1.0
            lines.append(f"| {kind} | {e['total']:,} | {e['mapped']:,} | {pct(rate)} |")
        lines.append("")
        if cov["skipped"]:
            skipped = ", ".join(f"{k}: {v:,}" for k, v in sorted(cov["skipped"].items()))
            lines += [f"Not counted: {skipped}.", ""]
    return "\n".join(lines)
