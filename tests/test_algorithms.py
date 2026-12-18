import random

import pytest

from proofscope.algorithms import (
    axiom_closure,
    closure_sizes,
    depths,
    find_cycles,
    is_reachable,
    reachable,
    strongly_connected_components,
)
from proofscope.graph import build


def random_succ(n: int, p: float, rng: random.Random) -> list[list[int]]:
    return [[v for v in range(n) if rng.random() < p] for _ in range(n)]


def brute_reach(succ: list[list[int]]) -> list[set[int]]:
    out = []
    for s in range(len(succ)):
        seen, stack = {s}, [s]
        while stack:
            for w in succ[stack.pop()]:
                if w not in seen:
                    seen.add(w)
                    stack.append(w)
        out.append(seen)
    return out


@pytest.mark.parametrize("seed", range(25))
def test_scc_matches_mutual_reachability(seed: int) -> None:
    rng = random.Random(seed)
    n = rng.randint(1, 40)
    succ = random_succ(n, rng.choice([0.02, 0.05, 0.1, 0.3]), rng)
    reach = brute_reach(succ)
    comps = strongly_connected_components(succ)
    assert sorted(v for c in comps for v in c) == list(range(n))
    comp_of = {v: k for k, c in enumerate(comps) for v in c}
    for u in range(n):
        for v in range(n):
            same = u in reach[v] and v in reach[u]
            assert (comp_of[u] == comp_of[v]) == same
    # Dependencies first: an edge never points to a later component.
    for u in range(n):
        for v in succ[u]:
            assert comp_of[v] <= comp_of[u]


def test_scc_handles_long_chains_without_recursion() -> None:
    n = 200_000
    succ = [[i + 1] for i in range(n - 1)] + [[0]]
    comps = strongly_connected_components(succ)
    assert len(comps) == 1 and len(comps[0]) == n


def test_find_cycles_reports_witnesses() -> None:
    g = build(
        [],
        [("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"), ("d", "d"), ("e", "a")],
    )
    cycles = find_cycles(g)
    assert len(cycles) == 2
    big = cycles[0]
    assert {g.nodes[v].id for v in big.members} == {"a", "b", "c"}
    w = big.witness
    for k, v in enumerate(w):
        assert w[(k + 1) % len(w)] in g.succ[v]
    assert [g.nodes[v].id for v in cycles[1].witness] == ["d"]


def test_acyclic_graph_has_no_cycles() -> None:
    g = build([], [("a", "b"), ("a", "c"), ("b", "c")])
    assert find_cycles(g) == []


@pytest.mark.parametrize("seed", range(15))
def test_axiom_closure_matches_brute_force(seed: int) -> None:
    rng = random.Random(100 + seed)
    n = rng.randint(2, 35)
    succ = random_succ(n, 0.08, rng)
    axioms = set(rng.sample(range(n), k=min(4, n)))
    nodes = [(f"n{i}", "axiom" if i in axioms else "theorem") for i in range(n)]
    edges = [(f"n{u}", f"n{v}") for u in range(n) for v in succ[u]]
    g = build(nodes, edges)
    report = axiom_closure(g)
    reach = brute_reach(g.succ)
    for v in range(n):
        expected = {a for a in reach[v] if g.nodes[a].kind == "axiom"}
        assert set(report.axioms_of(v)) == expected


def test_users_of_excludes_the_axiom_itself() -> None:
    g = build([("ax", "axiom"), ("t", "theorem"), ("u", "theorem")], [("t", "ax"), ("u", "t")])
    report = axiom_closure(g)
    assert report.users_of(g.index["ax"]) == 2


def test_depths() -> None:
    g = build([], [("a", "b"), ("b", "c"), ("a", "c"), ("x", "y"), ("y", "x"), ("z", "x")])
    d = dict(zip((n.id for n in g.nodes), depths(g), strict=True))
    assert d["c"] == 0 and d["b"] == 1 and d["a"] == 2
    assert d["x"] == d["y"] == 0 and d["z"] == 1


@pytest.mark.parametrize("seed", range(10))
def test_closure_sizes(seed: int) -> None:
    rng = random.Random(200 + seed)
    n = rng.randint(1, 30)
    succ = random_succ(n, 0.1, rng)
    g = build([(f"n{i}", "m") for i in range(n)], [(f"n{u}", f"n{v}") for u in range(n) for v in succ[u]])
    reach = brute_reach(g.succ)
    assert closure_sizes(g) == [len(r) - 1 for r in reach]
    pred_reach = brute_reach(g.predecessors())
    assert closure_sizes(g, reverse=True) == [len(r) - 1 for r in pred_reach]


def test_reachable_with_depth() -> None:
    g = build([], [("a", "b"), ("b", "c"), ("c", "d")])
    idx = g.index
    assert reachable(g.succ, idx["a"]) == {idx["b"]: 1, idx["c"]: 2, idx["d"]: 3}
    assert reachable(g.succ, idx["a"], max_depth=2) == {idx["b"]: 1, idx["c"]: 2}
    assert is_reachable(g.succ, idx["a"], idx["d"])
    assert not is_reachable(g.succ, idx["d"], idx["a"])


def test_expected_cycles() -> None:
    from proofscope.algorithms import is_expected_cycle

    g = build(
        [
            ("Eq", "inductive"),
            ("Eq.refl", "constructor"),
            ("f._unsafe_rec", "definition"),
            ("a", "theorem"),
            ("b", "theorem"),
        ],
        [("Eq", "Eq.refl"), ("Eq.refl", "Eq"), ("f._unsafe_rec", "f._unsafe_rec"), ("a", "b"), ("b", "a")],
    )
    verdicts = {
        tuple(sorted(g.nodes[v].id for v in c.members)): is_expected_cycle(g, c) for c in find_cycles(g)
    }
    assert verdicts == {("Eq", "Eq.refl"): True, ("f._unsafe_rec",): True, ("a", "b"): False}
