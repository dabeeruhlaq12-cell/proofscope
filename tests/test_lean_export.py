import json
from pathlib import Path

import pytest

from proofscope.ingest.lean_export import ExportError, check_axioms, ingest_lean_export

RECORDS = [
    {"type": "meta", "lean_version": "4.x", "roots": ["Demo"], "modules": 2},
    {"type": "module", "name": "Init", "imports": []},
    {"type": "constant", "name": "propext", "kind": "axiom", "module": "Init", "refs": []},
    {"type": "constant", "name": "Eq", "kind": "inductive", "module": "Init", "refs": ["Eq.refl"]},
    {"type": "constant", "name": "Eq.refl", "kind": "constructor", "module": "Init", "refs": ["Eq"]},
    {"type": "module", "name": "Demo", "imports": ["Init"]},
    {"type": "constant", "name": "t", "kind": "theorem", "module": "Demo", "refs": ["Eq", "t.proof_1"]},
    {
        "type": "constant",
        "name": "t.proof_1",
        "kind": "theorem",
        "module": "Demo",
        "refs": ["propext"],
        "internal": True,
    },
    {
        "type": "constant",
        "name": "u",
        "kind": "theorem",
        "module": "Demo",
        "refs": ["t", "u._rarg"],
        "unsafe": True,
    },
    {"type": "axioms", "name": "u", "axioms": ["propext"]},
    {"type": "axioms", "name": "Eq", "axioms": []},
]


def write(tmp_path: Path, records: list[dict[str, object]]) -> Path:
    path = tmp_path / "export.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


def test_declaration_graph(tmp_path: Path) -> None:
    g = ingest_lean_export(write(tmp_path, RECORDS))
    assert g.nodes[g.index["u._rarg"]].kind == "unknown"
    assert g.meta["library"] == "Demo"
    assert g.nodes[g.index["u"]].attrs == {"unsafe": True}
    assert g.nodes[g.index["t.proof_1"]].attrs == {"internal": True}
    edges = {(g.nodes[a].id, g.nodes[b].id) for a, b in g.edges()}
    assert ("t", "t.proof_1") in edges and ("Eq", "Eq.refl") in edges


def test_hidden_internal_constants_keep_their_edges(tmp_path: Path) -> None:
    g = ingest_lean_export(write(tmp_path, RECORDS), include_internal=False)
    assert "t.proof_1" not in g.index
    assert "u._rarg" not in g.index  # an internal name with no record
    edges = {(g.nodes[a].id, g.nodes[b].id) for a, b in g.edges()}
    assert ("t", "propext") in edges
    assert g.meta["hidden_internal"] == 1


def test_module_graph(tmp_path: Path) -> None:
    g = ingest_lean_export(write(tmp_path, RECORDS), granularity="module")
    assert {(g.nodes[a].id, g.nodes[b].id) for a, b in g.edges()} == {("Demo", "Init")}


def test_check_axioms_agrees(tmp_path: Path) -> None:
    result = check_axioms(write(tmp_path, RECORDS))
    assert result.ok and result.checked == 2


def test_check_axioms_reports_mismatch(tmp_path: Path) -> None:
    records = [*RECORDS[:-2], {"type": "axioms", "name": "u", "axioms": []}]
    result = check_axioms(write(tmp_path, records))
    assert not result.ok
    assert result.mismatches == [("u", [], ["propext"])]


def test_bad_lines(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text('{"name": 1}\n', encoding="utf-8")
    with pytest.raises(ExportError):
        ingest_lean_export(path)
