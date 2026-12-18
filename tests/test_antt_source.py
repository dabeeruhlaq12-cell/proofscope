import json
from pathlib import Path

from proofscope.algorithms import axiom_closure, find_cycles
from proofscope.ingest.antt_source import ingest_antt_source, parse_antt

FILE = """-- A header comment
from lib.Alg.Group use
    Group, Group-mul, ◌*◌
use lib.Alg.Ring.Ring
from std.Equiv use ◌≃◌
use lib.Alg as Up
pub mod Sub

pub record Thing {ℓ} : Type ℓ where
  pub x : Nat

mod Thing where
  instance abbrev pub coded : Coded Thing
  pub from Sub use helper
  pub lemma_one : 1 ≡ 1
  lemma_one = refl

pub top_level : Up.Ring.Ring
"""


def test_parse_antt() -> None:
    parsed = parse_antt(FILE)
    assert parsed.imports == [
        ("lib.Alg.Group", True, False),
        ("lib.Alg.Ring.Ring", False, False),
        ("std.Equiv", True, False),
        ("lib.Alg", False, False),
        ("Sub", True, True),
    ]
    assert parsed.aliases == {"Up": "lib.Alg"}
    assert parsed.alias_refs == ["lib.Alg.Ring.Ring"]
    assert parsed.children == ["Sub"]
    decls = {d.name: (d.kind, d.line) for d in parsed.declarations}
    assert decls == {
        "Thing": ("structure", 9),
        "Thing.coded": ("instance", 13),
        "Thing.lemma_one": ("declaration", 15),
        "top_level": ("declaration", 18),
    }


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_library(root: Path) -> tuple[Path, Path]:
    src = root / "lib" / "src"
    write(src, "Lib.antt", "pub mod Alg\n")
    write(src, "Alg.antt", "pub mod Group\npub mod Ring\npub mod Thing\n")
    write(src, "Alg/Group.antt", "from base.Choice use eps\npub mul_comm : True\n")
    write(src, "Alg/Ring.antt", "from lib.Alg.Group use mul_comm\npub record Ring where\n  pub r : Nat\n")
    write(src, "Alg/Thing.antt", FILE)
    write(src, "Alg/Thing/Sub.antt", "pub helper : True\n")
    write(root / "lib", "antt-project.json", json.dumps({"mounts": {"std": "../std", "base": "../base"}}))
    base = root / "base" / "src"
    write(base, "Choice.antt", "axiom pub eps : Choice\n")
    return src, base


def test_ingest_library(tmp_path: Path) -> None:
    src, base = make_library(tmp_path)
    g = ingest_antt_source([("lib", src), ("base", base)])
    edges = {(g.nodes[u].id, g.nodes[v].id) for u, v in g.edges()}
    assert ("lib.Alg.Ring", "lib.Alg.Group") in edges
    assert ("lib.Alg.Thing", "lib.Alg.Ring") in edges  # `use lib.Alg.Ring.Ring` and `Up.Ring.Ring`
    assert ("lib.Alg.Thing", "lib.Alg.Thing.Sub") in edges  # relative path to a child file
    assert ("lib.Alg.Thing", "std.Equiv") in edges
    assert g.nodes[g.index["std.Equiv"]].kind == "external"
    # `pub mod` is containment and `use lib.Alg as Up` an alias: neither is a dependency.
    assert ("lib.Alg", "lib.Alg.Group") not in edges
    assert ("lib.Alg.Thing", "lib.Alg") not in edges
    assert find_cycles(g) == []
    report = axiom_closure(g)
    users = {g.nodes[i].id for i, m in enumerate(report.masks) if m and g.nodes[i].kind == "module"}
    assert users == {"base.Choice", "lib.Alg.Group", "lib.Alg.Ring", "lib.Alg.Thing"}
    assert g.nodes[g.index["lib.Alg.Thing.Thing.coded"]].kind == "instance"


def test_without_re_exports(tmp_path: Path) -> None:
    src, base = make_library(tmp_path)
    g = ingest_antt_source([("lib", src), ("base", base)], re_exports=False)
    edges = {(g.nodes[u].id, g.nodes[v].id) for u, v in g.edges()}
    assert ("lib.Alg.Thing", "lib.Alg.Thing.Sub") not in edges


def test_single_folder_form(tmp_path: Path) -> None:
    src, _ = make_library(tmp_path)
    g = ingest_antt_source(src, "lib", declarations=False, file_prefix="x/")
    assert g.nodes[g.index["lib.Alg.Group"]].file == "x/Alg/Group.antt"
    # base is not read, and is not a mount of an unread package's prefix here,
    # so `from base.Choice` becomes an external node from antt-project.json.
    assert g.nodes[g.index["base.Choice"]].kind == "external"
