"""Write a self-contained static explorer for a graph.

The output folder holds ``index.html``, ``app.js``, ``style.css`` and
``data.js``.  It opens from the file system (no server) and has no
third-party dependencies, so it can be published as-is, for example on
GitHub Pages.
"""

from __future__ import annotations

import json
import shutil
from importlib import resources
from pathlib import Path
from typing import Any

from .algorithms import axiom_closure, closure_sizes, depths, find_cycles, is_expected_cycle
from .graph import Graph

#: Above this many nodes, transitive counts are computed in the browser on
#: demand instead of for every node up front.
CLOSURE_LIMIT = 30_000

_ASSETS = ("index.html", "app.js", "style.css")


def _interned(values: list[str | None]) -> tuple[list[str], list[int]]:
    table: dict[str, int] = {}
    codes: list[int] = []
    for v in values:
        if v is None:
            codes.append(-1)
            continue
        code = table.get(v)
        if code is None:
            code = table[v] = len(table)
        codes.append(code)
    return list(table), codes


def site_data(graph: Graph) -> dict[str, Any]:
    """The JSON payload that ``app.js`` reads (columnar, with interned strings)."""
    n = len(graph)
    kinds, kind_codes = _interned([node.kind for node in graph.nodes])
    modules, module_codes = _interned([node.module for node in graph.nodes])
    files, file_codes = _interned([node.file for node in graph.nodes])
    report = axiom_closure(graph)
    cycles = find_cycles(graph)
    data: dict[str, Any] = {
        "meta": graph.meta,
        "ids": [node.id for node in graph.nodes],
        "kinds": kinds,
        "kind": kind_codes,
        "modules": modules,
        "module": module_codes,
        "files": files,
        "file": file_codes,
        "line": [node.line if node.line is not None else 0 for node in graph.nodes],
        "attrs": {str(i): node.attrs for i, node in enumerate(graph.nodes) if node.attrs},
        "edges": [x for pair in sorted(graph.edges()) for x in pair],
        "axioms": report.axioms,
        "axiomMask": [format(m, "x") for m in report.masks],
        "depth": depths(graph),
        "cycles": [
            {"members": list(c.members), "witness": list(c.witness), "expected": is_expected_cycle(graph, c)}
            for c in cycles
        ],
    }
    if n <= CLOSURE_LIMIT:
        data["reachCount"] = closure_sizes(graph)
        data["usedByCount"] = closure_sizes(graph, reverse=True)
    return data


def write_site(graph: Graph, out_dir: str | Path) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    assets = resources.files("proofscope") / "viewer"
    for name in _ASSETS:
        with resources.as_file(assets / name) as src:
            shutil.copyfile(src, out / name)
    payload = json.dumps(site_data(graph), ensure_ascii=False, separators=(",", ":"))
    # "</" cannot end a <script> here (data.js is loaded by src), but escape it
    # anyway so the payload is also safe to inline.
    payload = payload.replace("</", "<\\/")
    (out / "data.js").write_text(f"window.PROOFSCOPE_DATA = {payload};\n", encoding="utf-8")
    return out / "index.html"
