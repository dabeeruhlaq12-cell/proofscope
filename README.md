# ProofScope

[![CI](https://github.com/dabeeruhlaq12-cell/proofscope/actions/workflows/ci.yml/badge.svg)](https://github.com/dabeeruhlaq12-cell/proofscope/actions/workflows/ci.yml)

ProofScope reads large formal mathematics libraries and answers structural
questions about them: what a theorem or module depends on, which axioms it
ultimately rests on, whether the dependency metadata contains cycles, and how
two libraries that are supposed to say the same thing (Lean's
[Mathlib](https://github.com/leanprover-community/mathlib4) and the AnTT
translation of it in Anthropic's
[Rattle](https://github.com/anthropics/rattle) repository) line up module by
module and declaration by declaration. It also writes a static, dependency-free
web page for browsing any of these graphs.

It is a small Python package (standard library only) plus a Lean 4
metaprogram. Everything it reports can be reproduced from pinned commits with
the commands in [docs/RESULTS.md](docs/RESULTS.md).

## Why

Formal libraries are now big enough that their *structure* is a research
object of its own. Mathlib has about 8,600 modules, and Rattle counts 230,940
theorems and 39,425 definitions in it; Rattle's AnTT translation has over
11,000 modules. Questions
that matter for trusting and maintaining them include:

* Which axioms does this result use, and is that what I expect?
* If I change this module, how much of the library is downstream of it?
* Is the imported metadata consistent (no cycles, no dangling imports)?
* A translation claims to cover a library. Which declarations have a
  counterpart, and does the translation's import structure respect the
  original's?

Several good tools answer one of these. None answers all of them, offline, on
both libraries:

| Tool | What it does | What ProofScope adds |
|---|---|---|
| [MathlibExplorer](https://github.com/Crispher/MathlibExplorer) | Interactive map of Mathlib's import graph | Declarations, axioms, cycles, comparison; regenerable from any commit |
| [Astrolabe](https://github.com/Xinze-Li-Bryan/Astrolabe) | 3D declaration graph viewer; needs a local Lean + Mathlib build | Runs without Lean for module graphs and the source index; axiom and cycle analysis |
| [axiom-audit](https://github.com/leanprover-community/axiom-audit) | CI check that declarations only use allowed axioms | Same check offline from an export (`proofscope axioms --allow`), plus a browsable per-node view |
| [MathlibGraph](https://huggingface.co/datasets/MathNetwork/MathlibGraph) / [LeanDojo graph](https://data.mendeley.com/datasets/f53dn65y88/1) | Static datasets of Mathlib's dependency graph | A tool that rebuilds them from a commit, not a snapshot |
| `lake exe graph` ([import-graph](https://reservoir.lean-lang.org/@leanprover-community/importGraph)) | Renders Lean import graphs | AnTT support, axioms, cross-library comparison |

Rattle's own `held` check compares translated statements with Lean's, inside
its build and with AnTT and Lean installed. ProofScope looks at the structure
from the outside, with neither installed; I found no other tool that reads AnTT
libraries or compares a library with a translation of it.

## What it found

On Mathlib at
[`56a0058`](https://github.com/leanprover-community/mathlib4/tree/56a005855ea17e0b0958f73ec801ae140b0a1679)
(the commit that Rattle's `NOTICE.md` says it translated) and Rattle at
[`3237c14`](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56).
Full output and commands: [docs/RESULTS.md](docs/RESULTS.md).

* **Rattle's claim checks out in its own words.** Rattle's
  `antt/mathlib/README.md` says the translation has "all but 88 of the
  230,940 theorems" of Mathlib outside its tactics and deprecated names. That
  count is of Lean's compiled environment, which ProofScope does not read
  here. What ProofScope can check independently from source: of 186,015
  theorems its scan finds in Mathlib's source (outside `Mathlib.Tactic`,
  `Mathlib.Util`, `Mathlib.Lean`, and leaving out private and deprecated
  ones), **185,452 (99.70%) have a row in Rattle's Lean-to-AnTT name tables**.
  The other 563 are a mix of declarations the translation leaves out and
  names the source scan gets wrong; the report lists them.
* **The two import graphs agree closely.** 7,840 modules have the same name
  in both. For 96.4% of Mathlib's imports between them, the AnTT counterpart
  reaches the imported module too, and 99.85% of AnTT's 242,830 imports
  between matched modules follow a path that already exists in Mathlib. The
  357 that do not are dependencies with no counterpart path in Mathlib; the
  report lists them as places to look.
* **Both import graphs are acyclic.** An early version of the AnTT reader
  reported 42 cycles; every one turned out to be a mis-resolved relative path
  in ProofScope, not a problem in Rattle. Each reported cycle comes with a
  shortest witness, which is how they were checked by hand.
* **Axiom sets agree with Lean's own, exactly.** In CI, ProofScope's axiom
  closure is compared with Lean's `collectAxioms` (what `#print axioms`
  shows) for every one of 61,886 constants of a Lean 4.19.0 environment and
  69,613 of a Lean 4.37.1 one: no differences.
* **Mathlib declares no axioms; the translation's one extra axiom is used by
  9,902 of its 11,162 modules.** The AnTT translation adds a choice function
  `coded.Choice.eps` (Rattle's `TRUST.md` explains why). At module level,
  9,902 modules import it directly or transitively. That is an upper bound on
  declaration-level use; Rattle's own docs say over half of the proofs use it.

## Quickstart

```sh
pip install git+https://github.com/dabeeruhlaq12-cell/proofscope
```

Module graph and source index of a Mathlib checkout (no Lean needed, about 25 s):

```sh
proofscope ingest lean-source path/to/mathlib4 -o mathlib.graph.json \
  --source-url 'https://github.com/leanprover-community/mathlib4/blob/<commit>/{file}#L{line}'
proofscope stats mathlib.graph.json
proofscope deps mathlib.graph.json Mathlib.Algebra.Group.Defs --reverse --depth 1
proofscope site mathlib.graph.json -o site/   # open site/index.html
```

The AnTT translation, read together with the `coded` library that declares its
axiom:

```sh
R=path/to/rattle/antt/mathlib
proofscope ingest antt-source $R/third_party/mathlib/src --also coded=$R/coded/src -o antt.graph.json
proofscope cycles antt.graph.json
proofscope axioms antt.graph.json
proofscope compare mathlib.graph.json antt.graph.json --map Mathlib=mathlib \
  --names $R/names --exclude Mathlib.Tactic -o comparison.md
```

Exact declaration-level dependencies and axioms come from Lean itself. Run the
exporter with the library's own toolchain:

```sh
cd path/to/your/lean/project
lake env lean --run path/to/proofscope/lean/ProofScopeExport.lean export.jsonl Mathlib check-axioms=1000
proofscope check-axioms export.jsonl          # compares with Lean's CollectAxioms
proofscope ingest lean-export export.jsonl -o decls.graph.json --hide-internal
proofscope axioms decls.graph.json --allow propext,Classical.choice,Quot.sound
```

## How it works

```
 Lean source ──┐                         ┌── stats, deps, cycles, axioms
 AnTT source ──┼─► ingest ─► graph.json ─┼── compare (with Rattle's name tables)
 Lean export ──┘   (one JSON format)     └── site  (static HTML explorer)
```

* **One graph model.** Every reader produces the same JSON document: nodes
  (modules or declarations, with kind, module, file and line) and edges meaning
  "depends on". Format: [docs/FORMAT.md](docs/FORMAT.md).
* **Readers.** `lean-source` and `antt-source` read files lexically: exact
  import graphs, and a declaration index for search and jump-to-source.
  `lean-export` reads what `lean/ProofScopeExport.lean` writes from Lean's
  kernel environment, so its declaration edges are exact.
* **Algorithms** (`algorithms.py`) are iterative and linear-time: Tarjan's
  strongly connected components, shortest witness cycles, axiom closure as
  one bitmask pass over the condensation, longest chains, and per-node
  transitive counts.
* **Checking the checker.** The exporter writes, for each constant, exactly
  the edges that Lean's `CollectAxioms` follows, and Lean's own answer for a
  sample of constants. CI builds a small Lean library with known axiom use
  (`tests/lean/fixture`) and Lean's core library, and fails if ProofScope's
  axiom set differs from Lean's for any sampled constant. Python tests compare
  every algorithm with brute force on random graphs.
* **Viewer.** `proofscope site` writes four static files with no third-party
  code. Search, a layered view of a node's dependencies and dependents,
  per-node axioms and source links, and tabs for axioms, cycles and
  statistics. All text from the data is inserted as text, never as HTML.

## Limitations

Read [docs/LIMITATIONS.md](docs/LIMITATIONS.md) before relying on a number.
In short: the source readers are lexical, so they miss generated declarations
(Mathlib's `@[to_additive]` alone generates thousands) and module-level axiom
reachability is an upper bound; a name-table row says a translation exists,
not that it means the same thing (Rattle's `TRUST.md` is explicit about
this); and Rattle is a research preview, so its formats may change.

## Development

```sh
python -m pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

The Lean exporter is tested in CI only (`.github/workflows/ci.yml`), against
the toolchain pinned in `tests/lean/fixture/lean-toolchain` and, as a
non-blocking job, Lean's current stable release.

## License

Apache-2.0. Mathlib and Rattle are separate projects under their own licenses;
this repository contains none of their code or data.
