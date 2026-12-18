"""Read the JSON Lines file that ``lean/ProofScopeExport.lean`` writes.

The exporter runs inside Lean, on the compiled environment, so its edges are
exact: an edge ``c -> d`` means the kernel term of ``c`` mentions ``d``.
For each constant it records the constants used by its type and by its value
(definitions, theorems, opaque constants), and for an inductive type its
constructors.  These are exactly the edges that Lean's own
``Lean.CollectAxioms`` follows, so axiom sets computed by ProofScope can be
checked against Lean's answer; see :func:`check_axioms`.

Record types (one JSON object per line):

``{"type": "meta", ...}``
    Lean version, the requested root modules, counts.
``{"type": "module", "name": M, "imports": [...]}``
    One per module in the environment.
``{"type": "constant", "name": C, "kind": K, "module": M, "refs": [...], "unsafe": b, "internal": b}``
    One per constant.
``{"type": "axioms", "name": C, "axioms": [...]}``
    Lean's own ``CollectAxioms`` result for a sample of constants.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..algorithms import axiom_closure
from ..graph import MODULE, Graph


class ExportError(ValueError):
    pass


def read_records(path: str | Path) -> Iterator[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ExportError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
            if not isinstance(record, dict) or "type" not in record:
                raise ExportError(f"{path}:{lineno}: record without a 'type'")
            yield record


def is_internal_name(name: str) -> bool:
    """Lean's ``Name.isInternal``: some component starts with ``_``."""
    return any(part.startswith("_") for part in name.split("."))


def ingest_lean_export(
    path: str | Path,
    *,
    granularity: str = "declaration",
    include_internal: bool = True,
    source_url: str | None = None,
) -> Graph:
    """Build a declaration graph (default) or a module graph from an export.

    With ``include_internal=False``, compiler-generated constants (names with
    a component that starts with ``_``, as Lean's ``Name.isInternal`` has it)
    are left out and edges are routed through them, so that every visible
    dependency survives.  References to internal names that have no record
    at all (the old code generator's ``_rarg``, ``_closed_N`` and ``_lambda_N``
    helpers, which are not kernel constants) are dropped too.
    """
    if granularity not in ("declaration", "module"):
        raise ValueError("granularity must be 'declaration' or 'module'")
    graph = Graph({"source": "lean-export", "granularity": granularity})
    if source_url:
        graph.meta["source_url"] = source_url
    constants: list[dict[str, Any]] = []
    for record in read_records(path):
        kind = record["type"]
        if kind == "meta":
            graph.meta["lean"] = {k: v for k, v in record.items() if k != "type"}
            roots = record.get("roots") or []
            graph.meta["library"] = ", ".join(roots) if roots else "lean-export"
        elif kind == "module" and granularity == "module":
            mi = graph.add_node(record["name"], MODULE, module=record["name"])
            for imp in record.get("imports", []):
                graph.add_edge(mi, graph.add_node(imp, MODULE, module=imp))
        elif kind == "constant" and granularity == "declaration":
            constants.append(record)
    if granularity == "module":
        return graph

    hidden: dict[str, list[str]] = {}
    known = {rec["name"] for rec in constants}
    for rec in constants:
        if not include_internal and rec.get("internal"):
            hidden[rec["name"]] = rec.get("refs", [])
            continue
        attrs: dict[str, Any] = {}
        if rec.get("unsafe"):
            attrs["unsafe"] = True
        if rec.get("internal"):
            attrs["internal"] = True
        graph.add_node(rec["name"], rec["kind"], module=rec.get("module"), attrs=attrs)

    def visible_refs(refs: list[str]) -> Iterator[str]:
        stack, seen = list(refs), set()
        while stack:
            r = stack.pop()
            if r in seen:
                continue
            seen.add(r)
            if r in hidden:
                stack.extend(hidden[r])
            elif include_internal or r in known or not is_internal_name(r):
                yield r

    for rec in constants:
        if rec["name"] in hidden:
            continue
        src = graph.index[rec["name"]]
        for ref in visible_refs(rec.get("refs", [])):
            graph.add_edge(src, graph.ensure(ref))
    graph.meta["hidden_internal"] = len(hidden)
    return graph


@dataclass
class AxiomCheck:
    checked: int = 0
    mismatches: list[tuple[str, list[str], list[str]]] = field(default_factory=list)
    """``(constant, Lean's axioms, ProofScope's axioms)`` for every disagreement."""

    @property
    def ok(self) -> bool:
        return self.checked > 0 and not self.mismatches


def check_axioms(path: str | Path) -> AxiomCheck:
    """Compare ProofScope's axiom closure with Lean's ``CollectAxioms`` answers.

    The export must contain ``axioms`` records (the exporter writes them with
    ``check-axioms=N``).  The graph is built with internal constants kept,
    since Lean's traversal goes through them too.
    """
    graph = ingest_lean_export(path)
    report = axiom_closure(graph)
    result = AxiomCheck()
    for record in read_records(path):
        if record["type"] != "axioms":
            continue
        name = record["name"]
        expected = sorted(record.get("axioms", []))
        ours = sorted(graph.nodes[a].id for a in report.axioms_of(graph.find(name)))
        result.checked += 1
        if expected != ours:
            result.mismatches.append((name, expected, ours))
    return result
