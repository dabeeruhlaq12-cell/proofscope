"""Read an AnTT library (for example the Mathlib translation in Anthropic's
Rattle repository) without AnTT.

AnTT modules are files: ``src/A/B.antt`` is the module ``<package>.A.B`` and
``src/Lib.antt`` is the package itself.  A file imports names with

* ``from <path> use a, b, c`` (the list may continue on indented lines), and
* ``use <path>.<Name>``,

where ``<path>`` may run into a ``mod … where`` block inside the file it
names.  ProofScope resolves every path to the longest prefix that is a file
module of the package, so the graph is a file-level import graph, like Lean's.
Paths into other mounted libraries (``std``, ``coded``, ...) become
``external`` nodes.  ``pub mod X`` without ``where`` makes the file ``X`` a
child of the current one in the namespace tree; that is containment, not a
dependency, so it adds no edge (the child's name already says where it sits).
``use <ancestor> as Up`` is a namespace alias too: the edges come from the
``Up.File.x`` references in the file instead.

Declarations are indexed lexically (``pub name``, ``abbrev pub name``,
``instance … pub name``, ``pub record Name``, ``pub data Name``), with the
names of enclosing ``mod Name where`` blocks.  As with Lean, this is an index
for search and navigation, not a dependency graph.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..graph import AXIOM, MODULE, Graph

_FROM = re.compile(r"^\s*(?P<mods>(?:(?:unfoldable|pub)\s+)*)from\s+(\S+)\s+use\b")
_USE = re.compile(r"^\s*(?P<mods>(?:(?:unfoldable|pub)\s+)*)use\s+([^\s,]+)(?:\s+as\s+(\S+))?\s*$")
_CHILD = re.compile(r"^pub\s+mod\s+(\S+)\s*$")
_BLOCK = re.compile(r"^(?P<indent>\s*)(?:pub\s+)?mod\s+(?P<name>\S+)\b.*\bwhere\s*$")
_DECL = re.compile(
    r"""^(?P<indent>\s*)
        (?P<mods>(?:(?:instance|unfoldable|abbrev|opaque|axiom)\s+)*)
        pub\s+(?:(?P<kw>record|data)\s+)?
        (?P<name>[^\s{(⦃:]+)""",
    re.VERBOSE,
)
_NOT_NAMES = {"mod", "from", "use", "ruleset"}


@dataclass
class AnttDeclaration:
    name: str
    kind: str
    line: int


@dataclass
class ParsedAntt:
    imports: list[tuple[str, bool, bool]] = field(default_factory=list)
    """``(path, names_a_module, re_export)``: ``from`` paths name a module, ``use``
    paths a name in one; ``re_export`` marks ``pub from`` / ``pub use``."""
    aliases: dict[str, str] = field(default_factory=dict)
    """``use <path> as Alias``: the alias, and the path it stands for."""
    alias_refs: list[str] = field(default_factory=list)
    """Every ``Alias.x.y`` in the file, with the alias replaced by its path."""
    children: list[str] = field(default_factory=list)
    declarations: list[AnttDeclaration] = field(default_factory=list)


def _kind(mods: str, kw: str | None) -> str:
    if kw == "record":
        return "structure"
    if kw == "data":
        return "inductive"
    words = mods.split()
    if "axiom" in words:
        return AXIOM
    if "instance" in words:
        return "instance"
    if "abbrev" in words:
        return "definition"
    # Plain `pub name` is a theorem or a definition that does not unfold;
    # the text alone does not say which.
    return "declaration"


def parse_antt(text: str) -> ParsedAntt:
    out = ParsedAntt()
    blocks: list[tuple[int, str]] = []  # (indent, name or "") of open `mod … where` blocks
    record_indent = -1  # indent of the record whose fields we are inside, if any
    for lineno, line in enumerate(text.split("\n"), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        indent = len(line) - len(line.lstrip())
        while blocks and indent <= blocks[-1][0]:
            blocks.pop()
        if record_indent >= 0:
            if indent > record_indent:
                continue  # a field or a continuation line of the record
            record_indent = -1
        m = _FROM.match(line)
        if m:
            out.imports.append((m.group(2), True, "pub" in m.group("mods").split()))
            continue
        m = _USE.match(line)
        if m:
            if m.group(3):
                # `use P as A` may name a module (often the parent, as `Up`),
                # whose members the file then reaches as `A.File.x`; the
                # edges come from those references, collected below.
                out.aliases[m.group(3)] = m.group(2)
            out.imports.append((m.group(2), False, "pub" in m.group("mods").split()))
            continue
        if indent == 0:
            m = _CHILD.match(stripped)
            if m:
                out.children.append(m.group(1))
                continue
        m = _BLOCK.match(line)
        if m:
            name = m.group("name")
            blocks.append((indent, "" if name == "_" else name))
            continue
        m = _DECL.match(line)
        if m and m.group("name") not in _NOT_NAMES:
            if m.group("kw") in ("record", "data"):
                record_indent = indent
            scope = [b for _, b in blocks if b]
            out.declarations.append(
                AnttDeclaration(
                    ".".join([*scope, m.group("name")]), _kind(m.group("mods"), m.group("kw")), lineno
                )
            )
    if out.aliases:
        pattern = re.compile(r"(?<![\w.])(" + "|".join(re.escape(a) for a in out.aliases) + r")\.([\w'.-]+)")
        for alias, rest in pattern.findall(text):
            out.alias_refs.append(f"{out.aliases[alias]}.{rest}")
    return out


def iter_antt_files(src: Path, package: str) -> Iterator[tuple[str, Path]]:
    for dirpath, dirnames, filenames in os.walk(src, followlinks=True):
        dirnames.sort()
        for fname in sorted(filenames):
            if not fname.endswith(".antt"):
                continue
            path = Path(dirpath) / fname
            rel = path.relative_to(src).with_suffix("")
            if rel.parts == ("Lib",):
                yield package, path
            else:
                yield ".".join([package, *rel.parts]), path


def resolve(path: str, modules: set[str]) -> str | None:
    """The longest prefix of ``path`` that is a module in ``modules``."""
    parts = path.split(".")
    for end in range(len(parts), 0, -1):
        candidate = ".".join(parts[:end])
        if candidate in modules:
            return candidate
    return None


class _Resolver:
    """Turns an import path written in module ``here`` into a module name."""

    def __init__(self, modules: set[str], packages: set[str], mounts: set[str]) -> None:
        self.modules = modules
        self.packages = packages
        self.mounts = mounts

    def __call__(
        self, path: str, here: str, names_module: bool, children: Sequence[str] = ()
    ) -> tuple[str | None, bool]:
        """``(target, external)``; ``target`` is None when nothing matches.

        A path that does not start with a package or mount name is relative:
        it names a ``mod … where`` block of the same file (not a dependency),
        or a child file that this file declares with ``pub mod``.
        """
        head = path.split(".", 1)[0]
        if head in self.packages:
            return resolve(path, self.modules), False
        if head in children:
            return resolve(f"{here}.{path}", self.modules), False
        if head in self.mounts:
            return (path if names_module else path.rpartition(".")[0] or path), True
        return None, False


def _read_mounts(src: Path) -> set[str]:
    """Mount names from the ``antt-project.json`` next to the source folder, if any."""
    for folder in list(src.resolve().parents)[:3]:
        project = folder / "antt-project.json"
        if project.is_file():
            try:
                data = json.loads(project.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return set()
            mounts = data.get("mounts")
            return set(mounts) if isinstance(mounts, dict) else set()
    return set()


def ingest_antt_source(
    roots: Sequence[tuple[str, str | Path]] | str | Path,
    package: str | None = None,
    *,
    declarations: bool = True,
    source_url: str | None = None,
    file_prefix: str = "",
    mounts: Sequence[str] = (),
    re_exports: bool = True,
) -> Graph:
    """Build a module graph (plus, optionally, a source index) of AnTT libraries.

    ``roots`` is a list of ``(package, folder)`` pairs, where ``folder``
    holds the package's ``Lib.antt``; several packages that import each other
    (Rattle's ``mathlib`` and ``coded``) can be read into one graph.  For a
    single package, ``ingest_antt_source(folder, "mathlib")`` also works.
    Paths into packages that are not read become ``external`` nodes when
    their first segment is a mount (``std``, ``reals``, ...), taken from
    ``mounts`` and from an ``antt-project.json`` in the first folder or up to three folders above it.
    ``file_prefix`` is put in front of the first package's file paths, so
    that links built from ``source_url`` point into the right folder.
    With ``re_exports=False``, ``pub from`` / ``pub use`` lines (names that a
    module passes on rather than uses) add no edges.
    """
    if isinstance(roots, str | Path):
        if package is None:
            raise ValueError("give the package name for a single source folder")
        roots = [(package, roots)]
    pairs = [(pkg, Path(folder)) for pkg, folder in roots]
    graph = Graph(
        {
            "library": pairs[0][0],
            "source": "antt-source",
            "granularity": "module",
            "declarations": "source-index" if declarations else "none",
            "packages": [pkg for pkg, _ in pairs],
            "re_exports": re_exports,
        }
    )
    if source_url:
        graph.meta["source_url"] = source_url
    files: list[tuple[str, Path, str]] = []
    for k, (pkg, folder) in enumerate(pairs):
        found = list(iter_antt_files(folder, pkg))
        if not found:
            raise FileNotFoundError(f"no .antt files under {folder}")
        prefix = file_prefix if k == 0 else f"{pkg}/"
        files += [(m, p, prefix + p.relative_to(folder).as_posix()) for m, p in found]
    modules = {m for m, _, _ in files}
    all_mounts = set(mounts) | _read_mounts(pairs[0][1]) | {"Prim"}
    resolver = _Resolver(modules, {pkg for pkg, _ in pairs}, all_mounts - {pkg for pkg, _ in pairs})
    for module, _, rel in files:
        graph.add_node(module, MODULE, module=module, file=rel, line=1)
    unresolved = 0
    duplicates = 0
    for module, path, rel in files:
        parsed = parse_antt(path.read_text(encoding="utf-8", errors="replace"))
        mi = graph.index[module]
        targets: list[str] = []
        aliased = set(parsed.aliases.values())
        for imp, names_module, re_export in parsed.imports:
            if re_export and not re_exports:
                continue
            target, external = resolver(imp, module, names_module, parsed.children)
            if target is None:
                unresolved += 1
                continue
            if imp in aliased and target == imp and module.startswith(target + "."):
                # `use <ancestor> as Up`: a namespace alias, not a dependency
                # on the ancestor; its `Up.x` references are resolved below.
                continue
            if external and target not in graph.index:
                graph.add_node(target, "external", module=target)
            targets.append(target)
        for ref in parsed.alias_refs:
            target, external = resolver(ref, module, True, parsed.children)
            if target is not None and not external and not module.startswith(target + "."):
                targets.append(target)
        for target in targets:
            if target != module:
                graph.add_edge(mi, graph.index[target])
        if not declarations:
            continue
        for decl in parsed.declarations:
            node_id = f"{module}.{decl.name}"
            if node_id in graph.index:
                duplicates += 1
                continue
            di = graph.add_node(node_id, decl.kind, module=module, file=rel, line=decl.line)
            if decl.kind == AXIOM:
                graph.add_edge(mi, di)
    # Paths that name no module file: mostly `from Block use ...` for a
    # `mod Block where` in the same file, which is not a module dependency.
    graph.meta["unresolved_import_paths"] = unresolved
    if declarations:
        graph.meta["skipped_duplicate_names"] = duplicates
    return graph
