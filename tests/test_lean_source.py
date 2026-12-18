from pathlib import Path

from proofscope.algorithms import axiom_closure
from proofscope.ingest.lean_source import ingest_lean_source, parse_lean, strip_comments

SAMPLE = """module

public import Pkg.Base
import all Pkg.Other  -- a comment
meta import Lean.Elab

/-! # Doc comment with `theorem not_real` inside
/- nested -/ still a comment: def nope -/

namespace Foo.Bar

@[simp]
theorem one : 1 = 1 := rfl

/-- Docstring. -/
@[deprecated (since := "2025-01-01")]
lemma old : True := trivial

private def hidden := "theorem inString"

section Inner
protected noncomputable def «weird name» : Nat := 0
end Inner

end Bar

theorem two.{u} : True := trivial
theorem _root_.Top : True := trivial

end Foo

instance : Inhabited Nat := ⟨0⟩
instance (priority := 100) namedInst : Inhabited Bool := ⟨true⟩
axiom ax : False
"""


def test_imports_and_header() -> None:
    parsed = parse_lean(SAMPLE)
    assert parsed.imports == ["Pkg.Base", "Pkg.Other", "Lean.Elab"]


def test_declarations_and_namespaces() -> None:
    decls = {d.name: d for d in parse_lean(SAMPLE).declarations}
    assert set(decls) == {
        "Foo.Bar.one",
        "Foo.Bar.old",
        "Foo.Bar.hidden",
        "Foo.Bar.weird name",
        "Foo.two",
        "Top",
        "namedInst",
        "ax",
    }
    assert decls["Foo.Bar.old"].kind == "theorem" and decls["Foo.Bar.old"].deprecated
    assert not decls["Foo.Bar.one"].deprecated
    assert decls["Foo.Bar.hidden"].private
    assert decls["ax"].kind == "axiom"
    assert decls["namedInst"].kind == "instance"
    assert decls["Foo.Bar.one"].line == 13


def test_partial_end_closes_one_component() -> None:
    text = "namespace A.B\ntheorem x : True := trivial\nend B\ntheorem y : True := trivial\nend A\n"
    names = [d.name for d in parse_lean(text).declarations]
    assert names == ["A.B.x", "A.y"]


def test_strip_comments_keeps_positions() -> None:
    text = 'a -- c\n/- x\n -/ b "s -- t" \'"\''
    out = strip_comments(text)
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")
    assert "c" not in out and "x" not in out and "b" in out and "t" not in out


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ingest_tree(tmp_path: Path) -> None:
    write(tmp_path, "Pkg.lean", "import Pkg.A\nimport Pkg.B\n")
    write(tmp_path, "Pkg/A.lean", "import Std.Data\naxiom choice : True\ntheorem a : True := trivial\n")
    write(tmp_path, "Pkg/B.lean", "import Pkg.A\nimport Pkg.Gone\ntheorem b : True := trivial\n")
    g = ingest_lean_source(tmp_path, "Pkg", source_url="https://example.org/{file}#L{line}")
    assert g.nodes[g.index["Pkg.A"]].file == "Pkg/A.lean"
    assert g.nodes[g.index["Std.Data"]].kind == "external"
    assert g.nodes[g.index["Pkg.Gone"]].attrs == {"missing": True}
    assert g.nodes[g.index["b"]].module == "Pkg.B" and g.nodes[g.index["b"]].line == 3
    report = axiom_closure(g)
    used = {g.nodes[a].id for a in report.axioms_of(g.index["Pkg.B"])}
    assert used == {"choice"}
    assert g.meta["source_url"].startswith("https://")


def test_modules_only(tmp_path: Path) -> None:
    write(tmp_path, "Pkg.lean", "theorem t : True := trivial\n")
    g = ingest_lean_source(tmp_path, "Pkg", declarations=False)
    assert [n.id for n in g.nodes] == ["Pkg"]


def test_attribute_before_section() -> None:
    text = (
        "@[expose] public section\nnamespace N\ntheorem a : True := trivial\nend N\nend\n"
        "theorem b : True := trivial\n"
    )
    assert [d.name for d in parse_lean(text).declarations] == ["N.a", "b"]
