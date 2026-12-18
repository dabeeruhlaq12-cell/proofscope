# Results on Mathlib and Rattle's AnTT translation

Everything below was produced on 2026-12-18 with ProofScope 0.1.0 from these
commits:

| Library | Repository | Commit |
|---|---|---|
| Mathlib | leanprover-community/mathlib4 | `56a005855ea17e0b0958f73ec801ae140b0a1679` |
| AnTT Mathlib | anthropics/rattle | `3237c1496bb7566637d2bacf51c67d8c984d4e56` |

The Mathlib commit is the one Rattle's `antt/mathlib/NOTICE.md` names as the
version it translated. Neither Lean nor AnTT is needed.

## Reproduce

```sh
# Mathlib at the pinned commit (only the Mathlib/ folder is read)
git clone --filter=blob:none --no-checkout https://github.com/leanprover-community/mathlib4
git -C mathlib4 checkout 56a005855ea17e0b0958f73ec801ae140b0a1679

# Rattle at the pinned commit
git clone --filter=blob:none https://github.com/anthropics/rattle
git -C rattle checkout 3237c1496bb7566637d2bacf51c67d8c984d4e56
R=rattle/antt/mathlib

proofscope ingest lean-source mathlib4 -o mathlib.graph.json --library Mathlib \
  --revision 56a005855ea17e0b0958f73ec801ae140b0a1679 \
  --source-url 'https://github.com/leanprover-community/mathlib4/blob/56a005855ea17e0b0958f73ec801ae140b0a1679/{file}#L{line}'

proofscope ingest antt-source $R/third_party/mathlib/src --also coded=$R/coded/src \
  -o antt.graph.json --library "AnTT Mathlib (Rattle)" \
  --revision 3237c1496bb7566637d2bacf51c67d8c984d4e56 \
  --file-prefix antt/mathlib/third_party/mathlib/src/ \
  --source-url 'https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/{file}#L{line}'

proofscope stats mathlib.graph.json
proofscope stats antt.graph.json
proofscope cycles antt.graph.json
proofscope axioms antt.graph.json
proofscope compare mathlib.graph.json antt.graph.json --map Mathlib=mathlib \
  --names $R/names --exclude Mathlib.Tactic --exclude Mathlib.Util --exclude Mathlib.Lean \
  -o comparison.md

proofscope site mathlib.graph.json -o site-mathlib
proofscope site antt.graph.json -o site-antt
```

Each `ingest` takes about 25 seconds on one core; `compare` about 8 seconds.

## Summary

| | Mathlib (source) | AnTT Mathlib (source) |
|---|---:|---:|
| Modules | 8,625 | 11,162 (incl. 6 of `coded`) |
| Import edges (incl. external modules) | 32,522 | 371,886 |
| Indexed declarations | 243,685 | 386,598 |
| Import cycles | 0 | 0 |
| Axioms declared in the library | 0 | 1 (`coded.Choice.eps`) |
| Modules that can reach an axiom | 0 | 9,902 |
| Longest import chain | 177 | 211 |

The AnTT reader counts `pub from` / `pub use` re-exports as imports. Without
them (`--no-re-exports`) the AnTT graph has 241,853 edges and is still acyclic.

Theorem counts from the source index are below Lean's environment counts
because generated declarations (`@[to_additive]`, `alias`, projections) are
not in the source text; see [LIMITATIONS.md](LIMITATIONS.md).

## Axiom sets agree with Lean's

CI (`.github/workflows/ci.yml`, job "Lean exporter") builds the fixture in
`tests/lean/fixture`, exports its environment (the fixture plus Lean's
`Init`) and `Init` alone with `lean/ProofScopeExport.lean`, and runs
`proofscope check-axioms`, which compares ProofScope's axiom closure with
Lean's own `collectAxioms` (what `#print axioms` shows). First green run,
2026-12-18:

| Toolchain | Export | Constants | Compared with Lean | Mismatches |
|---|---|---:|---:|---:|
| Lean 4.19.0 (pinned) | fixture + `Init` | 61,886 | all 61,886 | 0 |
| Lean 4.19.0 (pinned) | `Init` | 61,856 | every 20th: 3,093 | 0 |
| Lean 4.37.1 (stable) | fixture + `Init` | 69,613 | all 69,613 | 0 |
| Lean 4.37.1 (stable) | `Init` | 69,587 | every 20th: 3,480 | 0 |

On the same Lean 4.19.0 `Init` export, counting compiler-generated constants,
ProofScope finds 729 cycles, every one expected (an inductive type with its
constructors, or recursion among compiled helpers), and none unexpected.
Of `Init`'s declarations, 23,748 depend on `propext`, 11,073 on `Quot.sound`
and 3,262 on `Classical.choice`.

## Cycles: a lesson in checking the checker

The first version of the AnTT reader reported 42 import cycles, the largest
with 375 modules. Following the shortest witness cycles by hand showed two
bugs in ProofScope, not in Rattle:

1. A `use mathlib.Computability as Up` line names the parent module as an
   alias (its members are then written `Up.File.x`); treating it as an import
   of the parent closed a loop through the parent's `pub mod` list.
2. A relative path such as `from ModuleCat.Algebra use ...` names a
   `mod … where` block in the same file, but was resolved by climbing to an
   ancestor folder, where it happened to match a different file.

With both fixed, the graph is acyclic, with and without re-exports.

## Comparison output

## Mathlib vs AnTT Mathlib (Rattle)

### Modules

| | count |
|---|---:|
| Mathlib modules | 8,625 |
| AnTT Mathlib (Rattle) modules | 11,162 |
| matched by name | 7,840 |
| Mathlib modules with no counterpart | 785 |
| AnTT Mathlib (Rattle) modules with no counterpart | 3,322 |

AnTT Mathlib (Rattle) modules with no counterpart, by top-level folder:

- `mathlib.Names`: 1,185
- `mathlib.Algebra`: 299
- `mathlib.Core`: 243
- `mathlib.CategoryTheory`: 179
- `mathlib.SolverAdapter`: 144
- `mathlib.Analysis`: 140
- `mathlib.RingTheory`: 115
- `mathlib.Topology`: 114
- `mathlib.Data`: 98
- `mathlib.Instances`: 83
- `mathlib.LinearAlgebra`: 58
- `mathlib.MeasureTheory`: 56
- `mathlib.Base`: 50
- `mathlib.NumberTheory`: 49
- `mathlib.Batteries`: 48

### Import structure

Each import between matched modules is checked for a path (direct or
transitive) between the counterparts in the other library. The packages'
root modules, which only gather the others, are left out.

| direction | imports checked | with a path | rate |
|---|---:|---:|---:|
| Mathlib import, path in AnTT Mathlib (Rattle) | 20,494 | 19,752 | 96.38% |
| AnTT Mathlib (Rattle) import, path in Mathlib | 242,830 | 242,473 | 99.85% |

Mathlib imports with no path in AnTT Mathlib (Rattle) (first 20):

- `Mathlib.Tactic` → `Mathlib.Tactic.Abel`
- `Mathlib.Tactic` → `Mathlib.Tactic.ApplyFun`
- `Mathlib.Tactic` → `Mathlib.Tactic.Bound`
- `Mathlib.Tactic` → `Mathlib.Tactic.ComputeDegree`
- `Mathlib.Tactic` → `Mathlib.Tactic.Contrapose`
- `Mathlib.Tactic` → `Mathlib.Tactic.DepRewrite`
- `Mathlib.Tactic` → `Mathlib.Tactic.FieldSimp`
- `Mathlib.Tactic` → `Mathlib.Tactic.GCongr`
- `Mathlib.Tactic` → `Mathlib.Tactic.Group`
- `Mathlib.Tactic` → `Mathlib.Tactic.Inhabit`
- `Mathlib.Tactic` → `Mathlib.Tactic.IntervalCases`
- `Mathlib.Tactic` → `Mathlib.Tactic.Lift`
- `Mathlib.Tactic` → `Mathlib.Tactic.Linarith`
- `Mathlib.Tactic` → `Mathlib.Tactic.LinearCombination`
- `Mathlib.Tactic` → `Mathlib.Tactic.NoncommRing`
- `Mathlib.Tactic` → `Mathlib.Tactic.Nontriviality`
- `Mathlib.Tactic` → `Mathlib.Tactic.NormNum`
- `Mathlib.Tactic` → `Mathlib.Tactic.Positivity`
- `Mathlib.Tactic` → `Mathlib.Tactic.Push`
- `Mathlib.Tactic` → `Mathlib.Tactic.Qify`

AnTT Mathlib (Rattle) imports with no path in Mathlib (first 20):

- `mathlib.Algebra.Algebra.NonUnitalHom` → `mathlib.Algebra.Algebra.Equiv`
- `mathlib.Algebra.BigOperators.Associated` → `mathlib.Algebra.Order.Group.Unbundled.Abs`
- `mathlib.Algebra.BigOperators.Group.Finset.Basic` → `mathlib.Algebra.Group.Action.Defs`
- `mathlib.Algebra.BigOperators.Ring.Finset` → `mathlib.Algebra.Order.Group.Unbundled.Abs`
- `mathlib.Algebra.Category.CommAlgCat.Monoidal` → `mathlib.RingTheory.Bialgebra.Basic`
- `mathlib.Algebra.Category.Grp.Kernels` → `mathlib.Algebra.Category.Grp.Colimits`
- `mathlib.Algebra.Category.Grp.Kernels` → `mathlib.Algebra.Category.Grp.Limits`
- `mathlib.Algebra.Category.Grp.Limits` → `mathlib.Algebra.Module.Equiv.Defs`
- `mathlib.Algebra.Category.ModuleCat.ChangeOfRings` → `mathlib.Algebra.Category.ModuleCat.Monoidal.Basic`
- `mathlib.Algebra.Category.ModuleCat.ChangeOfRings` → `mathlib.Algebra.Category.Ring.Basic`
- `mathlib.Algebra.Category.ModuleCat.Monoidal.Adjunction` → `mathlib.Algebra.Category.CoalgCat.ComonEquivalence`
- `mathlib.Algebra.Category.MonCat.Adjunctions` → `mathlib.Basic.Denumerable`
- `mathlib.Algebra.Category.Ring.Limits` → `mathlib.Basic.Denumerable`
- `mathlib.Algebra.Central.End` → `mathlib.LinearAlgebra.DFinsupp`
- `mathlib.Algebra.CharP.Defs` → `mathlib.Algebra.Order.Group.Unbundled.Abs`
- `mathlib.Algebra.DirectSum.Module` → `mathlib.LinearAlgebra.TensorProduct.Defs`
- `mathlib.Algebra.Divisibility.Units` → `mathlib.Algebra.Order.Group.Unbundled.Abs`
- `mathlib.Algebra.EuclideanDomain.Basic` → `mathlib.Algebra.Order.Group.Unbundled.Abs`
- `mathlib.Algebra.Exact.Basic` → `mathlib.LinearAlgebra.DFinsupp`
- `mathlib.Algebra.FreeMonoid.Basic` → `mathlib.Algebra.Module.Equiv.Defs`

### Declarations

Name-map rows: 339,443; rows whose AnTT name was found in the
AnTT Mathlib (Rattle) source index: 332,529.

Mathlib declarations from the source index with a row in the name map:

| kind | declarations | in the map | rate |
|---|---:|---:|---:|
| theorem | 186,015 | 185,452 | 99.70% |
| definition | 33,706 | 33,295 | 98.78% |
| instance | 12,028 | 11,816 | 98.24% |
| structure | 3,453 | 3,444 | 99.74% |
| inductive | 239 | 238 | 99.58% |

Not counted: deprecated: 1,737, excluded modules: 4,176, private: 2,331.


