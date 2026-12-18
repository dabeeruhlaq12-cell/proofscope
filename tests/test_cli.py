import json
from pathlib import Path

import pytest

from proofscope.cli import main
from proofscope.site import site_data


@pytest.fixture
def lean_tree(tmp_path: Path) -> Path:
    root = tmp_path / "src"
    (root / "Pkg").mkdir(parents=True)
    (root / "Pkg.lean").write_text("import Pkg.A\nimport Pkg.B\n", encoding="utf-8")
    (root / "Pkg" / "A.lean").write_text("axiom bad : False\ntheorem a : True := trivial\n", encoding="utf-8")
    (root / "Pkg" / "B.lean").write_text("import Pkg.A\ntheorem b : True := trivial\n", encoding="utf-8")
    return root


def run(*args: str) -> int:
    return main(list(args))


def test_end_to_end(lean_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    graph = tmp_path / "g.json"
    assert (
        run(
            "ingest", "lean-source", str(lean_tree), "--package", "Pkg", "-o", str(graph), "--revision", "abc"
        )
        == 0
    )
    assert run("stats", str(graph), "--json") == 0
    stats = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert stats["nodes"] == 6 and stats["cycles"] == 0 and stats["axioms"] == 1

    assert run("cycles", str(graph)) == 0
    assert run("axioms", str(graph)) == 0
    assert run("axioms", str(graph), "Pkg.B", "--json") == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1]) == {
        "name": "Pkg.B",
        "axioms": ["bad"],
    }
    assert run("axioms", str(graph), "--allow", "propext") == 1
    assert run("deps", str(graph), "Pkg.B", "--json") == 0
    assert run("deps", str(graph), "Pkg.A", "--reverse") == 0

    out = tmp_path / "site"
    assert run("site", str(graph), "-o", str(out)) == 0
    for name in ("index.html", "app.js", "style.css", "data.js"):
        assert (out / name).is_file()
    payload = (out / "data.js").read_text(encoding="utf-8")
    assert payload.startswith("window.PROOFSCOPE_DATA = ")
    data = json.loads(payload[len("window.PROOFSCOPE_DATA = ") :].rstrip().rstrip(";"))
    assert data["ids"][:3] == ["Pkg", "Pkg.A", "Pkg.B"]
    assert data["meta"]["revision"] == "abc"


def test_cycles_exit_code(tmp_path: Path) -> None:
    root = tmp_path / "src"
    (root / "P").mkdir(parents=True)
    (root / "P" / "A.lean").write_text("import P.B\n", encoding="utf-8")
    (root / "P" / "B.lean").write_text("import P.A\n", encoding="utf-8")
    graph = tmp_path / "g.json"
    assert run("ingest", "lean-source", str(root), "--package", "P", "-o", str(graph)) == 0
    assert run("cycles", str(graph)) == 1


def test_errors_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("stats", str(tmp_path / "missing.json")) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("[]", encoding="utf-8")
    assert run("stats", str(bad)) == 2
    assert "proofscope:" in capsys.readouterr().err


def test_unknown_node(lean_tree: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    graph = tmp_path / "g.json"
    run("ingest", "lean-source", str(lean_tree), "--package", "Pkg", "-o", str(graph))
    assert run("deps", str(graph), "Nope") == 2
    assert "no node named 'Nope'" in capsys.readouterr().err


def test_site_data_escapes_script_end(tmp_path: Path) -> None:
    from proofscope.graph import build

    g = build([("</script>", "theorem")], [])
    out = tmp_path / "site"
    run_graph = tmp_path / "g.json"
    g.save(run_graph)
    assert run("site", str(run_graph), "-o", str(out)) == 0
    assert "</script>" not in (out / "data.js").read_text(encoding="utf-8")
    assert site_data(g)["ids"] == ["</script>"]
