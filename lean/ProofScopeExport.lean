/-
Copyright 2026 Dabeer Ul Haq. Licensed under the Apache License, Version 2.0.

ProofScope exporter: writes the compiled environment of a Lean 4 project as
JSON Lines, for `proofscope ingest lean-export`.

Run it with the project's own toolchain, from the project's root:

    lake env lean --run path/to/ProofScopeExport.lean OUT.jsonl Mathlib [check-axioms=N]

The arguments after the output file are the root modules to import (any
number). With `check-axioms=N`, the exporter also writes Lean's own
`collectAxioms` answer (what `#print axioms` shows) for every N-th constant, so that
`proofscope check-axioms OUT.jsonl` can compare ProofScope's axiom closure with
Lean's.

For each constant, `refs` lists exactly the constants that
`Lean.CollectAxioms.collect` (behind `collectAxioms`) visits from it: the type and value of definitions,
theorems and opaque constants, the type of constructors and recursors, and the
type and constructors of inductive types. Axioms and the quotient primitives
have none. This keeps the axiom check exact.
-/
import Lean

open Lean

namespace ProofScope

def kindOf : ConstantInfo → String
  | .axiomInfo _ => "axiom"
  | .defnInfo _ => "definition"
  | .thmInfo _ => "theorem"
  | .opaqueInfo _ => "opaque"
  | .quotInfo _ => "quotient"
  | .inductInfo _ => "inductive"
  | .ctorInfo _ => "constructor"
  | .recInfo _ => "recursor"

/-- The constants `CollectAxioms.collect` visits from `ci`, without duplicates. -/
def refsOf (ci : ConstantInfo) : Array Name := Id.run do
  let raw : Array Name :=
    match ci with
    | .axiomInfo _ => #[]
    | .quotInfo _ => #[]
    | .defnInfo v => v.type.getUsedConstants ++ v.value.getUsedConstants
    | .thmInfo v => v.type.getUsedConstants ++ v.value.getUsedConstants
    | .opaqueInfo v => v.type.getUsedConstants ++ v.value.getUsedConstants
    | .ctorInfo v => v.type.getUsedConstants
    | .recInfo v => v.type.getUsedConstants
    | .inductInfo v => v.type.getUsedConstants ++ v.ctors.toArray
  let mut seen : NameSet := {}
  let mut out : Array Name := #[]
  for n in raw do
    unless seen.contains n do
      seen := seen.insert n
      out := out.push n
  return out

def str (n : Name) : Json := Json.str (n.toString (escape := false))

def namesJson (ns : Array Name) : Json := Json.arr (ns.map str)

/-- Lean's own answer, from the same function that `#print axioms` uses. -/
def leanAxioms (env : Environment) (c : Name) : IO (Array Name) := do
  let ctx : Core.Context := { fileName := "<proofscope>", fileMap := default }
  let (axioms, _) ← (collectAxioms c : CoreM (Array Name)).toIO ctx { env }
  return axioms

structure ExportConfig where
  out : String
  roots : Array Name
  checkEvery : Nat := 0

def parseArgs : List String → Except String ExportConfig
  | out :: rest => go { out, roots := #[] } rest
  | [] => .error usage
where
  usage := "usage: lean --run ProofScopeExport.lean OUT.jsonl MODULE... [check-axioms=N]"
  go (o : ExportConfig) : List String → Except String ExportConfig
    | [] => if o.roots.isEmpty then .error usage else .ok o
    | arg :: rest =>
      -- Options are written `check-axioms=N`, without dashes, because
      -- `lean --run` would read `--check-axioms` as an option of its own.
      if arg.startsWith "check-axioms=" then
        match (arg.drop "check-axioms=".length).toNat? with
        | some k => go { o with checkEvery := k } rest
        | none => .error s!"check-axioms expects a number, got {arg}"
      else
        go { o with roots := o.roots.push arg.toName } rest

/-- Write the export; returns the number of constants and of axiom checks. -/
def run (opts : ExportConfig) : IO (Nat × Nat) := do
  initSearchPath (← findSysroot)
  let env ← importModules (opts.roots.map fun m => { module := m }) {} (trustLevel := 1024)
  let header := env.header
  IO.FS.withFile opts.out .write fun h => do
    h.putStrLn (Json.mkObj [
      ("type", Json.str "meta"),
      ("lean_version", Json.str Lean.versionString),
      ("roots", namesJson opts.roots),
      ("modules", toJson header.moduleNames.size)
    ]).compress
    let mut constants := 0
    let mut checked := 0
    for i in [0:header.moduleNames.size] do
      let mod := header.moduleNames[i]!
      let data := header.moduleData[i]!
      h.putStrLn (Json.mkObj [
        ("type", Json.str "module"),
        ("name", str mod),
        ("imports", namesJson (data.imports.map (·.module)))
      ]).compress
      for name in data.constNames do
        let some ci := env.find? name | continue
        h.putStrLn (Json.mkObj [
          ("type", Json.str "constant"),
          ("name", str name),
          ("kind", Json.str (kindOf ci)),
          ("module", str mod),
          ("refs", namesJson (refsOf ci)),
          ("unsafe", Json.bool ci.isUnsafe),
          ("internal", Json.bool name.isInternal)
        ]).compress
        if opts.checkEvery > 0 && constants % opts.checkEvery == 0 then
          h.putStrLn (Json.mkObj [
            ("type", Json.str "axioms"),
            ("name", str name),
            ("axioms", namesJson (← leanAxioms env name))
          ]).compress
          checked := checked + 1
        constants := constants + 1
    return (constants, checked)

end ProofScope

def main (args : List String) : IO UInt32 := do
  match ProofScope.parseArgs args with
  | .error msg =>
    IO.eprintln msg
    return 2
  | .ok opts =>
    let (constants, checked) ← ProofScope.run opts
    IO.println s!"wrote {opts.out}: {constants} constants, {checked} axiom checks"
    return 0
