from pathlib import Path

from proofscope.compare import compare, map_module, to_markdown
from proofscope.graph import build
from proofscope.ingest.name_map import antt_node_id, read_name_tables


def test_map_module() -> None:
    prefixes = [("Mathlib", "mathlib")]
    assert map_module("Mathlib.Data.Nat", prefixes) == "mathlib.Data.Nat"
    assert map_module("Mathlib", prefixes) == "mathlib"
    assert map_module("MathlibExtra.X", prefixes) is None


def lean_graph():  # type: ignore[no-untyped-def]
    g = build(
        [("L", "module"), ("L.A", "module"), ("L.B", "module"), ("L.C", "module"), ("L.Only", "module")],
        [("L", "L.A"), ("L", "L.B"), ("L.B", "L.A"), ("L.C", "L.B"), ("L.C", "L.Only")],
        library="Lean side",
    )
    g.add_node("thm_a", "theorem", module="L.A")
    g.add_node("thm_b", "theorem", module="L.B")
    g.add_node("old", "theorem", module="L.B", attrs={"deprecated": True})
    g.add_node("def_c", "definition", module="L.C")
    return g


def antt_graph():  # type: ignore[no-untyped-def]
    g = build(
        [("l", "module"), ("l.A", "module"), ("l.B", "module"), ("l.C", "module"), ("l.Names", "module")],
        [("l.B", "l.A"), ("l.C", "l.A"), ("l.A", "l.Names")],
        library="AnTT side",
    )
    g.add_node("l.A.thm_a", "declaration", module="l.A")
    return g


def test_compare_modules_and_imports() -> None:
    c = compare(lean_graph(), antt_graph(), [("L", "l")])
    assert c.matched_modules == 4  # L, L.A, L.B, L.C
    assert c.only_left == ["L.Only"]
    assert dict(c.only_right_by_area) == {"l.Names": 1}
    # Lean edges between matched non-root modules: B->A (path), C->B (no path).
    assert (c.left_to_right.edges, c.left_to_right.preserved) == (2, 1)
    assert c.left_to_right.examples == [("L.C", "L.B")]
    # AnTT edges: B->A (path in Lean), C->A (path C->B->A).
    assert (c.right_to_left.edges, c.right_to_left.preserved) == (2, 2)
    assert "| L.Only" not in to_markdown(c)


def test_name_tables_and_coverage(tmp_path: Path) -> None:
    names = tmp_path / "names"
    names.mkdir()
    (names / "Area.tsv").write_text(
        "lean\tantt\tname there\ttranslator's name\n"
        "# A\n"
        "thm_a\tthm_a\n"
        "\t◌+◌\n"
        "# B.Block\n"
        "thm_b\tBlock.thm_b\n",
        encoding="utf-8",
    )
    (names / "aliases.tsv").write_text("lean\tkind\nold\tdeprecated\n", encoding="utf-8")
    rows = read_name_tables(names, "l")
    assert [(r.lean, r.module) for r in rows] == [("thm_a", "l.A"), ("thm_b", "l.B.Block")]
    assert antt_node_id(rows[1], {"l.B"}) == "l.B.Block.thm_b"
    c = compare(lean_graph(), antt_graph(), [("L", "l")], names=rows)
    assert c.coverage is not None
    assert c.coverage["by_kind"] == {
        "theorem": {"total": 2, "mapped": 2},
        "definition": {"total": 1, "mapped": 0},
    }
    assert c.coverage["skipped"] == {"deprecated": 1}
    assert c.coverage["name_rows_found_in_right_index"] == 1
    assert "## Declarations" in to_markdown(c)
