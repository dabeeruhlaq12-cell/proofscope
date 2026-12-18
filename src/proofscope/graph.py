"""The library graph that every ProofScope command works on.

A graph has *nodes* (modules or declarations) and directed *edges*.  An edge
``u -> v`` always means "``u`` depends on ``v``": ``u`` imports ``v``, or the
statement or proof of ``u`` mentions ``v``.  Importers translate their source
format into this model; every analysis and the viewer read only this model.

The on-disk form is a single JSON document (see :data:`FORMAT` and
``docs/FORMAT.md``).  Edges are stored as pairs of node indices so that graphs
with hundreds of thousands of nodes stay compact.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FORMAT = "proofscope-graph"
VERSION = 1

#: Node kinds that ProofScope gives special meaning to.  Importers may use
#: other kinds as well (``"definition"``, ``"inductive"``, ...); they are shown
#: as-is.
AXIOM = "axiom"
MODULE = "module"


class GraphError(ValueError):
    """Raised when a graph document is malformed."""


@dataclass
class Node:
    """One vertex of the graph."""

    id: str
    kind: str
    module: str | None = None
    file: str | None = None
    line: int | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "kind": self.kind}
        if self.module is not None:
            out["module"] = self.module
        if self.file is not None:
            out["file"] = self.file
        if self.line is not None:
            out["line"] = self.line
        if self.attrs:
            out["attrs"] = self.attrs
        return out


class Graph:
    """A directed dependency graph with string ids and integer indices."""

    def __init__(self, meta: dict[str, Any] | None = None) -> None:
        self.meta: dict[str, Any] = dict(meta or {})
        self.nodes: list[Node] = []
        self.index: dict[str, int] = {}
        self.succ: list[list[int]] = []
        self._edge_set: set[tuple[int, int]] = set()

    # -- construction -----------------------------------------------------

    def add_node(
        self,
        node_id: str,
        kind: str,
        *,
        module: str | None = None,
        file: str | None = None,
        line: int | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> int:
        """Add a node, or update the fields of an existing one.

        Returns the node's index.  Fields given as ``None`` never overwrite
        known values, so a node first created as a bare edge target can be
        filled in later.
        """
        idx = self.index.get(node_id)
        if idx is None:
            idx = len(self.nodes)
            self.index[node_id] = idx
            self.nodes.append(Node(node_id, kind, module, file, line, dict(attrs or {})))
            self.succ.append([])
            return idx
        node = self.nodes[idx]
        if kind and node.kind == "unknown":
            node.kind = kind
        if module is not None:
            node.module = module
        if file is not None:
            node.file = file
        if line is not None:
            node.line = line
        if attrs:
            node.attrs.update(attrs)
        return idx

    def ensure(self, node_id: str) -> int:
        """Return the index of ``node_id``, creating an ``unknown`` node if needed."""
        idx = self.index.get(node_id)
        if idx is None:
            idx = self.add_node(node_id, "unknown")
        return idx

    def add_edge(self, src: int, dst: int) -> bool:
        """Add ``src -> dst`` (``src`` depends on ``dst``).  Returns False for duplicates."""
        key = (src, dst)
        if key in self._edge_set:
            return False
        self._edge_set.add(key)
        self.succ[src].append(dst)
        return True

    # -- queries ----------------------------------------------------------

    def __len__(self) -> int:
        return len(self.nodes)

    @property
    def edge_count(self) -> int:
        return len(self._edge_set)

    def edges(self) -> Iterator[tuple[int, int]]:
        for u, targets in enumerate(self.succ):
            for v in targets:
                yield u, v

    def predecessors(self) -> list[list[int]]:
        """Reverse adjacency: for each node, the nodes that depend on it."""
        pred: list[list[int]] = [[] for _ in self.nodes]
        for u, v in self.edges():
            pred[v].append(u)
        return pred

    def find(self, node_id: str) -> int:
        """Index of ``node_id``; raises :class:`KeyError` with a helpful message."""
        try:
            return self.index[node_id]
        except KeyError:
            raise KeyError(f"no node named {node_id!r} in this graph") from None

    def kinds(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for node in self.nodes:
            counts[node.kind] = counts.get(node.kind, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    # -- serialisation ----------------------------------------------------

    def to_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": VERSION,
            "meta": self.meta,
            "nodes": [n.to_json() for n in self.nodes],
            "edges": sorted(self._edge_set),
        }

    def save(self, path: str | Path) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_json(), fh, ensure_ascii=False, separators=(",", ":"))
            fh.write("\n")

    @classmethod
    def from_json(cls, doc: Any) -> Graph:
        if not isinstance(doc, dict) or doc.get("format") != FORMAT:
            raise GraphError(f"not a {FORMAT} document")
        if doc.get("version") != VERSION:
            raise GraphError(f"unsupported version {doc.get('version')!r}; expected {VERSION}")
        graph = cls(doc.get("meta") or {})
        nodes = doc.get("nodes")
        edges = doc.get("edges")
        if not isinstance(nodes, list) or not isinstance(edges, list):
            raise GraphError("'nodes' and 'edges' must be lists")
        for i, raw in enumerate(nodes):
            if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
                raise GraphError(f"node {i} has no string 'id'")
            if raw["id"] in graph.index:
                raise GraphError(f"duplicate node id {raw['id']!r}")
            graph.add_node(
                raw["id"],
                str(raw.get("kind", "unknown")),
                module=raw.get("module"),
                file=raw.get("file"),
                line=raw.get("line"),
                attrs=raw.get("attrs"),
            )
        n = len(graph.nodes)
        for i, pair in enumerate(edges):
            if (
                not isinstance(pair, list | tuple)
                or len(pair) != 2
                or not all(isinstance(x, int) and 0 <= x < n for x in pair)
            ):
                raise GraphError(f"edge {i} is not a pair of node indices: {pair!r}")
            graph.add_edge(pair[0], pair[1])
        return graph

    @classmethod
    def load(cls, path: str | Path) -> Graph:
        with open(path, encoding="utf-8") as fh:
            try:
                doc = json.load(fh)
            except json.JSONDecodeError as exc:
                raise GraphError(f"{path}: invalid JSON: {exc}") from exc
        return cls.from_json(doc)


def build(nodes: Iterable[tuple[str, str]], edges: Iterable[tuple[str, str]], **meta: Any) -> Graph:
    """Convenience constructor used by tests: ``nodes`` are ``(id, kind)`` pairs."""
    graph = Graph(meta)
    for node_id, kind in nodes:
        graph.add_node(node_id, kind)
    for a, b in edges:
        graph.add_edge(graph.ensure(a), graph.ensure(b))
    return graph
