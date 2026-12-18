import json
from pathlib import Path

import pytest

from proofscope.graph import Graph, GraphError, build


def test_round_trip(tmp_path: Path) -> None:
    g = build([("A", "module"), ("A.x", "theorem")], [("A.x", "A")], library="demo")
    g.add_node("A.x", "theorem", file="A.lean", line=3, attrs={"deprecated": True})
    path = tmp_path / "g.json"
    g.save(path)
    h = Graph.load(path)
    assert h.meta == {"library": "demo"}
    assert [n.to_json() for n in h.nodes] == [n.to_json() for n in g.nodes]
    assert sorted(h.edges()) == sorted(g.edges())


def test_add_node_fills_in_unknown_nodes() -> None:
    g = Graph()
    i = g.ensure("x")
    assert g.nodes[i].kind == "unknown"
    assert g.add_node("x", "theorem", module="M") == i
    assert g.nodes[i].kind == "theorem" and g.nodes[i].module == "M"


def test_duplicate_edges_are_ignored() -> None:
    g = build([], [("a", "b"), ("a", "b")])
    assert g.edge_count == 1


@pytest.mark.parametrize(
    "doc",
    [
        {"format": "other", "version": 1, "nodes": [], "edges": []},
        {"format": "proofscope-graph", "version": 99, "nodes": [], "edges": []},
        {"format": "proofscope-graph", "version": 1, "nodes": [{"id": "a"}, {"id": "a"}], "edges": []},
        {"format": "proofscope-graph", "version": 1, "nodes": [{"id": "a"}], "edges": [[0, 1]]},
        {"format": "proofscope-graph", "version": 1, "nodes": [{"kind": "x"}], "edges": []},
    ],
)
def test_invalid_documents_are_rejected(doc: dict[str, object]) -> None:
    with pytest.raises(GraphError):
        Graph.from_json(doc)


def test_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(GraphError):
        Graph.load(path)


def test_saved_file_is_compact_json(tmp_path: Path) -> None:
    g = build([("a", "module")], [])
    path = tmp_path / "g.json"
    g.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["format"] == "proofscope-graph"
