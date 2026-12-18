"""Read a Lean 4 source tree (for example a Mathlib checkout) without Lean.

What this gives you:

* the **module import graph**, exactly as the files' headers state it;
* a **source index** of named declarations (``theorem``, ``def``, ...) with
  file and line, for search and for jumping from a statement to its proof.

What it does not give you: declaration-level dependencies or axioms.  Those
live in the compiled environment, not in the text, so ProofScope gets them
from the Lean exporter (``lean/ProofScopeExport.lean``).  The source index is
a lexical scan; it misses declarations that macros or attributes generate
(``to_additive``, ``alias``-style commands, structure projections) and can be
fooled by unusual formatting.  ``docs/LIMITATIONS.md`` lists the cases.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ..graph import AXIOM, MODULE, Graph

_IMPORT = re.compile(r"^(?:(?:public|private|meta)\s+)*import\s+(?:all\s+)?([A-Za-z_«][\w.'«»!?]*)\s*$")
_DECL = re.compile(
    r"""^(?P<indent>[ \t]*)
        (?P<attrs>(?:@\[[^\]]*\]\s*)*)
        (?P<mods>(?:(?:private|protected|public|noncomputable|nonrec|partial|unsafe|scoped|local)\s+)*)
        (?P<kw>theorem|lemma|def|abbrev|instance|structure|class\s+inductive|class|inductive|axiom|opaque|irreducible_def)
        \s+(?:\(priority\s*:=\s*[^)]*\)\s+)?
        (?P<name>«[^»]+»|[^\s:({\[⦃,]+)
    """,
    re.VERBOSE,
)
_SCOPE = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:noncomputable|public|private)\s+)*(?P<kw>namespace|section|mutual|end)\b\s*(?P<name>[^\s-]*)"
)

KIND_OF_KEYWORD = {
    "theorem": "theorem",
    "lemma": "theorem",
    "def": "definition",
    "abbrev": "definition",
    "irreducible_def": "definition",
    "instance": "instance",
    "structure": "structure",
    "class": "structure",
    "class inductive": "inductive",
    "inductive": "inductive",
    "axiom": AXIOM,
    "opaque": "opaque",
}


def strip_comments(text: str) -> str:
    """Blank out comments (``--`` and nested ``/- -/``) and string literals.

    Every removed character except newlines becomes a space, so line numbers
    and columns stay valid.
    """
    out = list(text)
    i, n, depth = 0, len(text), 0
    in_string = False
    while i < n:
        c = text[i]
        if depth:
            if text.startswith("/-", i):
                depth += 1
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if text.startswith("-/", i):
                depth -= 1
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if c != "\n":
                out[i] = " "
            i += 1
            continue
        if in_string:
            if c == "\\" and i + 1 < n:
                out[i] = " "
                if text[i + 1] != "\n":
                    out[i + 1] = " "
                i += 2
                continue
            if c == '"':
                in_string = False
            elif c != "\n":
                out[i] = " "
            i += 1
            continue
        if text.startswith("/-", i):
            depth = 1
            out[i] = out[i + 1] = " "
            i += 2
            continue
        if text.startswith("--", i):
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
            continue
        if c == '"':
            in_string = True
        elif c == "'" and i + 2 < n and text[i + 2] == "'" and text[i + 1] != "'":
            # A character literal such as '"' must not open a string.
            out[i + 1] = " "
            i += 3
            continue
        i += 1
    return "".join(out)


@dataclass(frozen=True)
class Declaration:
    name: str
    kind: str
    line: int
    private: bool = False
    deprecated: bool = False


@dataclass(frozen=True)
class ParsedFile:
    imports: list[str]
    declarations: list[Declaration]


def parse_lean(text: str) -> ParsedFile:
    """Parse one Lean file's import header and named declarations."""
    clean = strip_comments(text)
    lines = clean.split("\n")
    imports: list[str] = []
    header = True
    scopes: list[tuple[str, list[str]]] = []  # (keyword, namespace parts it added)
    namespace: list[str] = []
    decls: list[Declaration] = []
    pending_attrs = ""  # attribute lines (`@[...]`) seen just above a declaration
    for lineno, raw in enumerate(lines, start=1):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if header:
            if stripped == "module" or stripped.startswith("prelude"):
                continue
            m = _IMPORT.match(stripped)
            if m:
                imports.append(m.group(1).replace("«", "").replace("»", ""))
                continue
            header = False
        s = _SCOPE.match(line)
        if s:
            pending_attrs = ""
            kw, name = s.group("kw"), s.group("name")
            # `namespace A.B` opens two scopes, and `end B` / `end A.B` close as
            # many scopes as the name has components (one for a bare `end`).
            if kw == "namespace" and name:
                for part in name.split("."):
                    namespace.append(part)
                    scopes.append((kw, [part]))
            elif kw in ("section", "mutual"):
                scopes.append((kw, []))
            elif kw == "end":
                for _ in range(len(name.split(".")) if name else 1):
                    if not scopes:
                        break
                    _, parts = scopes.pop()
                    if parts:
                        del namespace[-len(parts) :]
            continue
        d = _DECL.match(line)
        if not d:
            pending_attrs = pending_attrs + stripped if stripped.startswith("@[") else ""
            continue
        attrs_text, pending_attrs = pending_attrs + d.group("attrs"), ""
        # `theorem foo.{u}` names universes after a dot; the name stops before it.
        name = d.group("name").replace("«", "").replace("»", "").rstrip(".")
        if name in (":", "where") or not (name[0].isalpha() or name[0] in "_«"):
            continue
        root = name.startswith("_root_.")
        full = name[len("_root_.") :] if root else ".".join([*namespace, name])
        kw = re.sub(r"\s+", " ", d.group("kw"))
        mods = d.group("mods").split()
        decls.append(
            Declaration(
                full,
                KIND_OF_KEYWORD[kw],
                lineno,
                private="private" in mods,
                deprecated="deprecated" in attrs_text,
            )
        )
    return ParsedFile(imports, decls)


def iter_lean_files(root: Path, package: str) -> Iterator[tuple[str, Path]]:
    """Yield ``(module name, path)`` for ``root/<package>.lean`` and ``root/<package>/**.lean``."""
    top = root / f"{package}.lean"
    if top.is_file():
        yield package, top
    base = root / package
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        for fname in sorted(filenames):
            if not fname.endswith(".lean"):
                continue
            path = Path(dirpath) / fname
            rel = path.relative_to(root).with_suffix("")
            yield ".".join(rel.parts), path


def ingest_lean_source(
    root: str | Path,
    package: str,
    *,
    declarations: bool = True,
    source_url: str | None = None,
) -> Graph:
    """Build a module graph (plus, optionally, a source index) from a Lean tree.

    ``root`` is the directory that contains ``<package>.lean`` and
    ``<package>/``.  Imports of modules outside the package become nodes of
    kind ``external``.  Axiom declarations are attached to their module by an
    edge ``module -> axiom``, so that module-level axiom reachability can be
    computed; other declarations are nodes without edges.
    """
    root = Path(root)
    graph = Graph(
        {
            "library": package,
            "source": "lean-source",
            "granularity": "module",
            "declarations": "source-index" if declarations else "none",
        }
    )
    if source_url:
        graph.meta["source_url"] = source_url
    files = list(iter_lean_files(root, package))
    if not files:
        raise FileNotFoundError(f"no {package}.lean or {package}/ under {root}")
    for module, path in files:
        rel = path.relative_to(root).as_posix()
        graph.add_node(module, MODULE, module=module, file=rel, line=1)
    prefix = package + "."
    duplicates = 0
    for module, path in files:
        parsed = parse_lean(path.read_text(encoding="utf-8", errors="replace"))
        mi = graph.index[module]
        for imp in parsed.imports:
            if imp not in graph.index:
                kind = MODULE if imp == package or imp.startswith(prefix) else "external"
                graph.add_node(imp, kind, module=imp, attrs={"missing": True} if kind == MODULE else None)
            graph.add_edge(mi, graph.index[imp])
        if not declarations:
            continue
        rel = path.relative_to(root).as_posix()
        for decl in parsed.declarations:
            if decl.name in graph.index:
                # Same name twice (private helpers, a name that is also a
                # module, or a scan mistake): keep the first and count it.
                duplicates += 1
                continue
            attrs: dict[str, bool] = {}
            if decl.private:
                attrs["private"] = True
            if decl.deprecated:
                attrs["deprecated"] = True
            di = graph.add_node(decl.name, decl.kind, module=module, file=rel, line=decl.line, attrs=attrs)
            if decl.kind == AXIOM:
                graph.add_edge(mi, di)
    if declarations:
        graph.meta["skipped_duplicate_names"] = duplicates
    return graph
