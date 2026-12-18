"""Graph algorithms: strongly connected components, cycles, reachability and
axiom closure.

Everything here is iterative (no recursion), so it runs on graphs with
millions of edges without hitting Python's recursion limit, and linear in the
size of the graph unless stated otherwise.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from .graph import AXIOM, Graph


def strongly_connected_components(succ: Sequence[Sequence[int]]) -> list[list[int]]:
    """Tarjan's algorithm, iterative.

    Components are returned in *reverse topological order* of the
    condensation: if any node of component A has an edge into component B,
    then B appears before A.  With ProofScope's edge direction ("depends on")
    that means dependencies come first.
    """
    n = len(succ)
    index = [-1] * n
    low = [0] * n
    on_stack = [False] * n
    stack: list[int] = []
    components: list[list[int]] = []
    counter = 0

    for root in range(n):
        if index[root] != -1:
            continue
        # Each frame is (node, position of the next successor to visit).
        work: list[tuple[int, int]] = [(root, 0)]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack[root] = True
        while work:
            v, pos = work[-1]
            targets = succ[v]
            if pos < len(targets):
                work[-1] = (v, pos + 1)
                w = targets[pos]
                if index[w] == -1:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack[w] = True
                    work.append((w, 0))
                elif on_stack[w] and index[w] < low[v]:
                    low[v] = index[w]
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                if low[v] < low[parent]:
                    low[parent] = low[v]
            if low[v] == index[v]:
                component: list[int] = []
                while True:
                    w = stack.pop()
                    on_stack[w] = False
                    component.append(w)
                    if w == v:
                        break
                components.append(component)
    return components


def component_ids(components: Sequence[Sequence[int]], n: int) -> list[int]:
    comp = [0] * n
    for cid, members in enumerate(components):
        for v in members:
            comp[v] = cid
    return comp


@dataclass(frozen=True)
class Cycle:
    """A strongly connected component with more than one node, or a self-loop."""

    members: tuple[int, ...]
    witness: tuple[int, ...]
    """One concrete cycle through the component: ``witness[0] -> ... -> witness[0]``."""


def find_cycles(graph: Graph) -> list[Cycle]:
    """Every dependency cycle, as one entry per strongly connected component.

    A correct import graph or kernel environment has none (apart from
    declarations Lean marks ``unsafe``), so each entry points at metadata that
    disagrees with itself.  Each entry carries a shortest witness cycle through
    its first member so that the problem can be inspected by hand.
    """
    comps = strongly_connected_components(graph.succ)
    comp = component_ids(comps, len(graph))
    cycles: list[Cycle] = []
    for cid, members in enumerate(comps):
        if len(members) == 1:
            v = members[0]
            if v in graph.succ[v]:
                cycles.append(Cycle((v,), (v,)))
            continue
        ordered = tuple(sorted(members, key=lambda i: graph.nodes[i].id))
        start = ordered[0]
        cycles.append(Cycle(ordered, _shortest_cycle(graph.succ, comp, cid, start)))
    cycles.sort(key=lambda c: (-len(c.members), graph.nodes[c.members[0]].id))
    return cycles


#: Kinds whose cycles are part of how Lean represents them: an inductive type
#: lists its constructors, and each constructor's type mentions the type.
_SELF_REFERENTIAL_KINDS = {"inductive", "constructor"}


def is_expected_cycle(graph: Graph, cycle: Cycle) -> bool:
    """True for cycles that a correct Lean environment contains by design.

    Those are an inductive type with its constructors (``Eq -> Eq.refl -> Eq``,
    the edges Lean's ``CollectAxioms`` follows), and recursion among the
    constants that Lean compiles recursive definitions to: those it marks
    ``unsafe``, and the ``…._unsafe_rec`` helpers, which exist only for code
    generation and which no proof uses.  Everything else, including any cycle
    in an import graph, is unexpected.
    """
    for v in cycle.members:
        node = graph.nodes[v]
        if not (
            node.attrs.get("unsafe")
            or node.kind in _SELF_REFERENTIAL_KINDS
            or node.id.endswith("._unsafe_rec")
        ):
            return False
    return True


def _shortest_cycle(
    succ: Sequence[Sequence[int]], comp: Sequence[int], cid: int, start: int
) -> tuple[int, ...]:
    """BFS inside one component from ``start`` back to ``start``."""
    parent: dict[int, int] = {}
    queue: deque[int] = deque([start])
    while queue:
        v = queue.popleft()
        for w in succ[v]:
            if comp[w] != cid:
                continue
            if w == start:
                path = [v]
                while path[-1] != start:
                    path.append(parent[path[-1]])
                return tuple(reversed(path))
            if w not in parent:
                parent[w] = v
                queue.append(w)
    raise AssertionError("component without a cycle")  # pragma: no cover


def reachable(succ: Sequence[Sequence[int]], start: int, max_depth: int | None = None) -> dict[int, int]:
    """Nodes reachable from ``start`` (excluding it), mapped to their BFS distance."""
    dist: dict[int, int] = {start: 0}
    queue: deque[int] = deque([start])
    while queue:
        v = queue.popleft()
        d = dist[v]
        if max_depth is not None and d >= max_depth:
            continue
        for w in succ[v]:
            if w not in dist:
                dist[w] = d + 1
                queue.append(w)
    del dist[start]
    return dist


def is_reachable(succ: Sequence[Sequence[int]], src: int, dst: int) -> bool:
    if src == dst:
        return True
    seen = {src}
    stack = [src]
    while stack:
        v = stack.pop()
        for w in succ[v]:
            if w == dst:
                return True
            if w not in seen:
                seen.add(w)
                stack.append(w)
    return False


@dataclass
class AxiomReport:
    """Which axioms each node depends on, transitively."""

    axioms: list[int]
    """Indices of the axiom nodes, in a fixed order; bit ``k`` of a mask is ``axioms[k]``."""
    masks: list[int]
    """For every node, a bitmask over :attr:`axioms`."""

    def axioms_of(self, node: int) -> list[int]:
        mask = self.masks[node]
        return [ax for k, ax in enumerate(self.axioms) if mask >> k & 1]

    def users_of(self, axiom: int) -> int:
        """Number of nodes (other than the axiom itself) that depend on ``axiom``."""
        k = self.axioms.index(axiom)
        bit = 1 << k
        return sum(1 for i, m in enumerate(self.masks) if m & bit and i != axiom)


def axiom_closure(graph: Graph, axiom_kind: str = AXIOM) -> AxiomReport:
    """Transitive axiom dependencies of every node, in time O(V + E) bit operations.

    A node's set is the union of the sets of its dependencies, plus itself if
    it is an axiom.  Cycles are handled by working on strongly connected
    components, which all share one set.
    """
    axioms = sorted(
        (i for i, node in enumerate(graph.nodes) if node.kind == axiom_kind),
        key=lambda i: graph.nodes[i].id,
    )
    bit_of = {ax: 1 << k for k, ax in enumerate(axioms)}
    comps = strongly_connected_components(graph.succ)
    comp = component_ids(comps, len(graph))
    comp_mask = [0] * len(comps)
    # Components arrive with dependencies first, so every successor
    # component outside the current one is already final.
    for cid, members in enumerate(comps):
        mask = 0
        for v in members:
            mask |= bit_of.get(v, 0)
            for w in graph.succ[v]:
                if comp[w] != cid:
                    mask |= comp_mask[comp[w]]
        comp_mask[cid] = mask
    return AxiomReport(axioms, [comp_mask[comp[v]] for v in range(len(graph))])


def depths(graph: Graph) -> list[int]:
    """Length of the longest dependency chain below each node (0 for leaves).

    Nodes in one cycle share a value; a cycle itself counts as one step.
    """
    comps = strongly_connected_components(graph.succ)
    comp = component_ids(comps, len(graph))
    comp_depth = [0] * len(comps)
    for cid, members in enumerate(comps):
        best = -1
        for v in members:
            for w in graph.succ[v]:
                if comp[w] != cid and comp_depth[comp[w]] > best:
                    best = comp_depth[comp[w]]
        comp_depth[cid] = best + 1
    return [comp_depth[comp[v]] for v in range(len(graph))]


def closure_sizes(graph: Graph, *, reverse: bool = False) -> list[int]:
    """Number of nodes each node reaches (or, with ``reverse``, is reached by).

    Uses one bitset per component, so memory is O(V^2 / 8) bytes in the worst
    case.  Intended for module graphs (thousands of nodes); for declaration
    graphs prefer :func:`reachable` on single nodes.
    """
    succ = graph.predecessors() if reverse else graph.succ
    comps = strongly_connected_components(succ)
    comp = component_ids(comps, len(graph))
    reach = [0] * len(comps)
    for cid, members in enumerate(comps):
        mask = 0
        for v in members:
            mask |= 1 << v
            for w in succ[v]:
                if comp[w] != cid:
                    mask |= reach[comp[w]]
        reach[cid] = mask
    return [reach[comp[v]].bit_count() - 1 for v in range(len(graph))]
