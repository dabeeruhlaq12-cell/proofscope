# Limitations

ProofScope reports what it can see, and these are the edges of that.

## Source readers are lexical

`lean-source` and `antt-source` read text, not elaborated terms.

* **Import graphs are exact** for the forms they recognise: Lean's
  `import`, `public import`, `meta import`, `import all`; AnTT's
  `from P use ...`, `use P.Name`, `use P as Alias` with `Alias.x`
  references, and relative paths to child files declared with `pub mod`.
* **Generated declarations are missing.** Mathlib's `@[to_additive]`,
  `alias`, structure projections, `simps` lemmas and other attribute- or
  macro-generated names are not in the Lean source index. That is why
  `add_comm` is not found by search while `mul_comm` is, and why the index has
  fewer theorems than Lean's environment.
* **Names can be wrong in unusual code.** The scanner tracks `namespace`,
  `section`, `end` (including partial `end`), `_root_` and `«»`, and strips
  comments and strings, but code that builds names through macros or
  `open ... in` constructions it does not model will get the wrong name.
* **AnTT kinds are coarse.** A plain `pub name` is a theorem or a definition
  that does not unfold; the text does not say which, so its kind is
  `declaration`. `abbrev` is `definition`, `instance` is `instance`.
* **AnTT import paths that name a `mod … where` block in the same file** are
  not dependencies between files and are counted in
  `meta.unresolved_import_paths` instead of becoming edges.

## Axioms at module level are an upper bound

In a source-level graph, a module "depends on" an axiom when it can reach a
module that declares it. Its declarations may not use the axiom at all. Exact,
per-declaration axiom sets need a Lean export.

AnTT's built-in axioms (`Prim.Axiom.lem`, `Prim.Axiom.ac`) live in AnTT
itself, not in a library ProofScope reads, so they appear only as the external
module `Prim.Axiom`.

## The export reflects `CollectAxioms`, not every kind of dependency

The exporter's edges are the ones Lean's `CollectAxioms` follows, so that the
axiom check is exact. Consequences: an axiom's own type and the quotient
primitives have no outgoing edges, and an inductive type points to its
constructors (which point back), which ProofScope classifies as an *expected*
cycle. So is recursion among `unsafe` constants and the `…._unsafe_rec`
helpers Lean generates for compiling recursive definitions (hundreds of them
in Lean's core library); no proof uses those. Dependencies that live outside
kernel terms (tactics used to build a proof, `implemented_by` targets,
attributes) are not edges.

In Lean's core library, about 10,000 references point to names that are not
kernel constants: helpers of the old code generator (`…._rarg`,
`…._closed_N`, `…._lambda_N`), mentioned by compiler-generated declarations.
They become nodes of kind `unknown`; `ingest lean-export --hide-internal`
leaves them out together with other compiler-generated names.

CI runs the exporter against the toolchain pinned in
`tests/lean/fixture/lean-toolchain` and Lean's current stable release, on a
fixture library and on Lean's `Init`, and compares the result with Lean's own
`CollectAxioms`. It has not been run on a full Mathlib
build by this project; that needs about 10 GB and a Mathlib cache.

## Comparison is structural

A row in Rattle's name tables means the translation has a declaration that
stands for the Lean one. It does not prove that the two mean the same thing;
Rattle's `TRUST.md` lists the known differences. Likewise, "import agreement"
is about reachability between modules with the same name, which is a
consistency signal, not a proof of anything.

Mathlib declarations counted as "without a row" are a mix of declarations the
translation leaves out and names the source scan gets wrong. The comparison
lists examples so each can be checked by hand.

## Scale

Graph files for all of Mathlib's or AnTT's declarations are large (45 MB and
100 MB of JSON). The viewer handles them (it loads the AnTT graph in about a
second in a headless test), but per-node transitive counts are only
precomputed for graphs of up to 30,000 nodes; above that the viewer counts
on request. Use `--modules-only` for a small, fast module graph.

## Upstream status

Rattle is a research preview. If its folder layout or name tables change,
`antt-source` and the name-table reader may need updating; the commits used
for the published results are pinned in `docs/RESULTS.md`.
