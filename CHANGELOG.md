# Changelog

## 0.1.0 (2026-12-18)

First release.

* Readers for Lean 4 source trees, AnTT libraries, and Lean environment exports.
* Lean 4 exporter (`lean/ProofScopeExport.lean`) whose edges match
  `Lean.CollectAxioms`, with an in-CI comparison against Lean's own answers.
* Strongly connected components with witness cycles, axiom closure, longest
  chains, transitive counts, reachability queries.
* Library comparison with module mapping, import-reachability agreement, and
  declaration coverage from Rattle's name tables.
* Static, dependency-free explorer (`proofscope site`).
* Results on Mathlib `56a0058` and Rattle `3237c14` in `docs/RESULTS.md`.
