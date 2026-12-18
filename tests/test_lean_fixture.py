"""Checks a real export of tests/lean/fixture, made by Lean in CI.

Set PROOFSCOPE_FIXTURE_EXPORT to the JSON Lines file that
`lean/ProofScopeExport.lean` wrote for the fixture; without it, these tests
are skipped (they need a Lean toolchain).
"""

import os
from pathlib import Path

import pytest

from proofscope.algorithms import axiom_closure, find_cycles, is_expected_cycle
from proofscope.ingest.lean_export import check_axioms, ingest_lean_export

EXPORT = os.environ.get("PROOFSCOPE_FIXTURE_EXPORT")
pytestmark = pytest.mark.skipif(not EXPORT, reason="needs PROOFSCOPE_FIXTURE_EXPORT (made by Lean in CI)")


def axioms(name: str) -> set[str]:
    g = ingest_lean_export(Path(str(EXPORT)))
    report = axiom_closure(g)
    return {g.nodes[a].id for a in report.axioms_of(g.find(name))}


def test_known_axioms() -> None:
    assert axioms("Fixture.usesAnswer") == {"Fixture.answer"}
    assert "Classical.choice" in axioms("Fixture.usesClassical")
    assert {"Fixture.answer", "Classical.choice"} <= axioms("Fixture.chain")
    assert "sorryAx" in axioms("Fixture.usesSorry")
    assert axioms("Fixture.double_zero") == set()


def test_agrees_with_lean() -> None:
    result = check_axioms(Path(str(EXPORT)))
    assert result.checked > 0
    assert result.mismatches == []


def test_a_real_environment_has_only_expected_cycles() -> None:
    g = ingest_lean_export(Path(str(EXPORT)))
    cycles = find_cycles(g)
    assert cycles, "inductive types and their constructors always form cycles"
    unexpected = [[g.nodes[v].id for v in c.witness] for c in cycles if not is_expected_cycle(g, c)]
    assert unexpected == []
