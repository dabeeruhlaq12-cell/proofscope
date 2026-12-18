# File formats

## Graph (`*.graph.json`)

One JSON object. Every command except `ingest` and `check-axioms` reads it.

```json
{
  "format": "proofscope-graph",
  "version": 1,
  "meta": { "library": "Mathlib", "source": "lean-source", "granularity": "module", "...": "..." },
  "nodes": [
    { "id": "Mathlib.Algebra.Group.Defs", "kind": "module", "module": "Mathlib.Algebra.Group.Defs",
      "file": "Mathlib/Algebra/Group/Defs.lean", "line": 1 },
    { "id": "mul_inv_cancel", "kind": "theorem", "module": "Mathlib.Algebra.Group.Defs",
      "file": "Mathlib/Algebra/Group/Defs.lean", "line": 71, "attrs": { "deprecated": true } }
  ],
  "edges": [[0, 5], [0, 9]]
}
```

* `nodes[i].id` is unique. `kind` is free text; ProofScope gives meaning to
  `module`, `axiom`, `external` (a module outside the library that is read),
  `unknown` (referenced but never defined), and, for cycle classification,
  `inductive` and `constructor`.
* `edges` are pairs of node indices. `[u, v]` means *u depends on v*: u
  imports v, or u's statement or proof mentions v.
* `meta` records where the graph came from. Readers set `source`,
  `granularity` (`module` or `declaration`), `declarations` (`source-index`
  or `none`) and, when given, `revision` and `source_url` (a template with
  `{file}` and `{line}`, used for links).

In source-level graphs, declarations are nodes without edges, except that a
module has an edge to each axiom it declares. That makes module-level axiom
reachability computable: a module "uses" an axiom when it imports, directly or
transitively, a module that declares it.

## Lean export (`*.jsonl`)

Written by `lean/ProofScopeExport.lean`, one JSON object per line:

```json
{"type":"meta","lean_version":"4.19.0","roots":["Fixture"],"modules":412}
{"type":"module","name":"Fixture","imports":["Init"]}
{"type":"constant","name":"Fixture.usesAnswer","kind":"definition","module":"Fixture","refs":["HAdd.hAdd","Fixture.answer","..."],"unsafe":false,"internal":false}
{"type":"axioms","name":"Fixture.usesAnswer","axioms":["Fixture.answer"]}
```

`refs` are exactly the constants that `Lean.CollectAxioms.collect` visits from
the constant: type and value of definitions, theorems and opaque constants;
type of constructors and recursors; type and constructors of inductive types;
nothing for axioms and quotient primitives. `axioms` records are Lean's own
answer, written for every N-th constant with `--check-axioms N`.
