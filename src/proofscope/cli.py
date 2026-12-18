"""Command-line interface: ``proofscope <command> ...``.

Run ``proofscope --help`` or ``proofscope <command> --help`` for details.
Exit status: 0 on success, 1 when a check finds a problem (cycles, a
disallowed axiom, an axiom mismatch), 2 on usage or input errors.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .algorithms import axiom_closure, depths, find_cycles, is_expected_cycle, reachable
from .compare import compare, to_markdown
from .graph import Graph, GraphError
from .ingest.antt_source import ingest_antt_source
from .ingest.lean_export import ExportError, check_axioms, ingest_lean_export
from .ingest.lean_source import ingest_lean_source
from .ingest.name_map import read_name_tables
from .site import write_site


def _print(text: str = "") -> None:
    sys.stdout.write(text + "\n")


def _summary(graph: Graph) -> dict[str, object]:
    cycles = [c for c in find_cycles(graph) if not is_expected_cycle(graph, c)]
    report = axiom_closure(graph)
    depth = depths(graph)
    return {
        "library": graph.meta.get("library"),
        "source": graph.meta.get("source"),
        "nodes": len(graph),
        "edges": graph.edge_count,
        "kinds": graph.kinds(),
        "cycles": len(cycles),
        "axioms": len(report.axioms),
        "max_chain_length": max(depth, default=0),
    }


def cmd_ingest(args: argparse.Namespace) -> int:
    if args.format == "lean-source":
        graph = ingest_lean_source(
            args.path,
            args.package or "Mathlib",
            declarations=not args.modules_only,
            source_url=args.source_url,
        )
    elif args.format == "antt-source":
        roots: list[tuple[str, str]] = [(args.package or "mathlib", args.path)]
        for spec in args.also:
            pkg, sep, folder = spec.partition("=")
            if not sep:
                raise SystemExit(f"--also expects PACKAGE=FOLDER, got {spec!r}")
            roots.append((pkg, folder))
        graph = ingest_antt_source(
            roots,
            declarations=not args.modules_only,
            source_url=args.source_url,
            file_prefix=args.file_prefix,
            re_exports=not args.no_re_exports,
        )
    else:
        graph = ingest_lean_export(
            args.path,
            granularity="module" if args.modules_only else "declaration",
            include_internal=not args.hide_internal,
            source_url=args.source_url,
        )
    if args.library:
        graph.meta["library"] = args.library
    if args.revision:
        graph.meta["revision"] = args.revision
    graph.save(args.output)
    s = _summary(graph)
    _print(f"wrote {args.output}: {s['nodes']:,} nodes, {s['edges']:,} edges, {s['cycles']} cycle(s)")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    s = _summary(Graph.load(args.graph))
    if args.json:
        _print(json.dumps(s, indent=2))
        return 0
    _print(f"library        {s['library']}")
    _print(f"source         {s['source']}")
    _print(f"nodes          {s['nodes']:,}")
    _print(f"edges          {s['edges']:,}")
    _print(f"cycles         {s['cycles']}")
    _print(f"axioms         {s['axioms']}")
    _print(f"longest chain  {s['max_chain_length']}")
    _print("kinds")
    for kind, count in s["kinds"].items():  # type: ignore[attr-defined]
        _print(f"  {kind:<14} {count:,}")
    return 0


def cmd_cycles(args: argparse.Namespace) -> int:
    graph = Graph.load(args.graph)
    cycles = find_cycles(graph)
    expected = [c for c in cycles if is_expected_cycle(graph, c)]
    unexpected = [c for c in cycles if not is_expected_cycle(graph, c)]
    if args.json:
        _print(
            json.dumps(
                [
                    {
                        "size": len(c.members),
                        "expected": is_expected_cycle(graph, c),
                        "witness": [graph.nodes[v].id for v in c.witness],
                    }
                    for c in cycles
                ],
                indent=2,
            )
        )
        return 1 if unexpected else 0
    if expected:
        _print(
            f"{len(expected)} expected cycle(s) (inductive types with their constructors, unsafe recursion)"
        )
    if not unexpected:
        _print("no unexpected cycles")
        return 0
    _print(f"{len(unexpected)} unexpected cycle(s):")
    for c in unexpected[: args.limit]:
        path = " -> ".join(graph.nodes[v].id for v in (*c.witness, c.witness[0]))
        _print(f"  [{len(c.members)} node(s)] {path}")
    return 1


def cmd_axioms(args: argparse.Namespace) -> int:
    graph = Graph.load(args.graph)
    report = axiom_closure(graph)
    names = [graph.nodes[a].id for a in report.axioms]
    if args.name:
        idx = graph.find(args.name)
        used = [graph.nodes[a].id for a in report.axioms_of(idx)]
        if args.json:
            _print(json.dumps({"name": args.name, "axioms": used}))
        else:
            _print(f"{args.name} depends on {len(used)} axiom(s)")
            for a in used:
                _print(f"  {a}")
        return 0
    allowed = set(args.allow.split(",")) if args.allow else None
    rows = sorted(((report.users_of(a), graph.nodes[a].id) for a in report.axioms), reverse=True)
    if args.json and allowed is None:
        _print(json.dumps([{"axiom": name, "users": users} for users, name in rows], indent=2))
    elif allowed is None:
        if not rows:
            _print("no axiom nodes in this graph")
        for users, name in rows:
            _print(f"{users:>10,}  {name}")
    if allowed is None:
        return 0
    bad_axioms = [k for k, a in enumerate(report.axioms) if names[k] not in allowed]
    bad_mask = sum(1 << k for k in bad_axioms)
    offenders = [
        i
        for i, m in enumerate(report.masks)
        if m & bad_mask and graph.nodes[i].kind != "axiom" and not graph.nodes[i].attrs.get("internal")
    ]
    if args.json:
        _print(
            json.dumps(
                {
                    "allowed": sorted(allowed),
                    "violations": [
                        {
                            "name": graph.nodes[i].id,
                            "axioms": [
                                graph.nodes[a].id
                                for a in report.axioms_of(i)
                                if graph.nodes[a].id not in allowed
                            ],
                        }
                        for i in offenders
                    ],
                },
                indent=2,
            )
        )
    else:
        _print(f"{len(offenders):,} node(s) depend on an axiom outside: {', '.join(sorted(allowed))}")
        for i in offenders[: args.limit]:
            extra = [graph.nodes[a].id for a in report.axioms_of(i) if graph.nodes[a].id not in allowed]
            _print(f"  {graph.nodes[i].id}: {', '.join(extra)}")
    return 1 if offenders else 0


def cmd_deps(args: argparse.Namespace) -> int:
    graph = Graph.load(args.graph)
    start = graph.find(args.name)
    succ = graph.predecessors() if args.reverse else graph.succ
    found = reachable(succ, start, args.depth)
    rows = sorted(found.items(), key=lambda kv: (kv[1], graph.nodes[kv[0]].id))
    if args.json:
        _print(json.dumps([{"name": graph.nodes[v].id, "distance": d} for v, d in rows], indent=2))
        return 0
    word = "dependents" if args.reverse else "dependencies"
    _print(f"{len(rows):,} {word} of {args.name}" + (f" within distance {args.depth}" if args.depth else ""))
    for v, d in rows[: args.limit]:
        _print(f"  {d:>3}  {graph.nodes[v].id}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    left = Graph.load(args.left)
    right = Graph.load(args.right)
    prefixes = []
    for spec in args.map:
        if "=" not in spec:
            raise SystemExit(f"--map expects LEFT=RIGHT, got {spec!r}")
        a, b = spec.split("=", 1)
        prefixes.append((a, b))
    names = read_name_tables(args.names, args.names_package) if args.names else None
    result = compare(left, right, prefixes, names=names, exclude_left_prefixes=args.exclude)
    text = json.dumps(result.to_json(), indent=2) if args.json else to_markdown(result)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        _print(f"wrote {args.output}")
    else:
        _print(text)
    return 0


def cmd_check_axioms(args: argparse.Namespace) -> int:
    result = check_axioms(args.export)
    _print(
        f"checked {result.checked:,} constant(s) against Lean's CollectAxioms; "
        f"{len(result.mismatches)} mismatch(es)"
    )
    for name, lean, ours in result.mismatches[:20]:
        _print(f"  {name}: Lean {lean} / ProofScope {ours}")
    if result.checked == 0:
        _print("no 'axioms' records in the export; run the exporter with --check-axioms N")
    return 0 if result.ok else 1


def cmd_site(args: argparse.Namespace) -> int:
    index = write_site(Graph.load(args.graph), args.output)
    _print(f"wrote {index}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="proofscope", description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=f"proofscope {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    q = sub.add_parser("ingest", help="build a graph file from a library")
    q.add_argument("format", choices=["lean-source", "antt-source", "lean-export"])
    q.add_argument("path", help="source root (lean-source, antt-source) or export file (lean-export)")
    q.add_argument("-o", "--output", required=True)
    q.add_argument("--package", help="top-level module name (default: Mathlib / mathlib)")
    q.add_argument(
        "--modules-only",
        action="store_true",
        help="skip the declaration index (or, for lean-export, build the module graph)",
    )
    q.add_argument(
        "--hide-internal",
        action="store_true",
        help="lean-export: drop compiler-generated constants, keeping their edges",
    )
    q.add_argument(
        "--source-url",
        help="link template with {file} and {line}, e.g. https://github.com/o/r/blob/REV/{file}#L{line}",
    )
    q.add_argument("--file-prefix", default="", help="antt-source: prefix for file paths in links")
    q.add_argument(
        "--also",
        action="append",
        default=[],
        metavar="PACKAGE=FOLDER",
        help="antt-source: read another package into the same graph (e.g. coded=antt/mathlib/coded/src)",
    )
    q.add_argument(
        "--no-re-exports", action="store_true", help="antt-source: ignore `pub from` / `pub use` lines"
    )
    q.add_argument("--library", help="display name for the library")
    q.add_argument("--revision", help="commit or version the graph was built from (recorded in the file)")
    q.set_defaults(func=cmd_ingest)

    q = sub.add_parser("stats", help="summary of a graph")
    q.add_argument("graph")
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_stats)

    q = sub.add_parser("cycles", help="list dependency cycles (exit 1 if any)")
    q.add_argument("graph")
    q.add_argument("--json", action="store_true")
    q.add_argument("--limit", type=int, default=50)
    q.set_defaults(func=cmd_cycles)

    q = sub.add_parser("axioms", help="axiom usage, for the whole graph or one node")
    q.add_argument("graph")
    q.add_argument("name", nargs="?")
    q.add_argument("--allow", help="comma-separated allowlist; exit 1 if any node uses another axiom")
    q.add_argument("--json", action="store_true")
    q.add_argument("--limit", type=int, default=50)
    q.set_defaults(func=cmd_axioms)

    q = sub.add_parser("deps", help="dependencies (or, with --reverse, dependents) of a node")
    q.add_argument("graph")
    q.add_argument("name")
    q.add_argument("--reverse", action="store_true")
    q.add_argument("--depth", type=int)
    q.add_argument("--json", action="store_true")
    q.add_argument("--limit", type=int, default=100)
    q.set_defaults(func=cmd_deps)

    q = sub.add_parser("compare", help="compare two libraries' modules, imports and declarations")
    q.add_argument("left")
    q.add_argument("right")
    q.add_argument(
        "--map",
        action="append",
        default=[],
        metavar="LEFT=RIGHT",
        help="module prefix mapping, e.g. Mathlib=mathlib",
    )
    q.add_argument("--names", help="folder of Lean-to-AnTT name tables (Rattle's antt/mathlib/names)")
    q.add_argument("--names-package", default="mathlib")
    q.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PREFIX",
        help="left modules to leave out of declaration coverage",
    )
    q.add_argument("--json", action="store_true")
    q.add_argument("-o", "--output")
    q.set_defaults(func=cmd_compare)

    q = sub.add_parser(
        "check-axioms", help="compare axiom sets with Lean's CollectAxioms (exit 1 on mismatch)"
    )
    q.add_argument("export", help="JSON Lines file from lean/ProofScopeExport.lean")
    q.set_defaults(func=cmd_check_axioms)

    q = sub.add_parser("site", help="write the interactive explorer for a graph")
    q.add_argument("graph")
    q.add_argument("-o", "--output", required=True)
    q.set_defaults(func=cmd_site)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (GraphError, ExportError, FileNotFoundError, KeyError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
        sys.stderr.write(f"proofscope: {message}\n")
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
