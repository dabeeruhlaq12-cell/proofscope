/-
A small library with known axiom usage, for testing the ProofScope exporter.
`tests/test_lean_fixture.py` checks the export against the comments below.
-/

namespace Fixture

/-- A custom axiom. -/
axiom answer : Nat

/-- Uses only the custom axiom. -/
noncomputable def usesAnswer : Nat := answer + 1

/-- Classical logic: depends on `Classical.choice`, `propext` and `Quot.sound`. -/
theorem usesClassical (p : Prop) : p ∨ ¬p := Classical.em p

/-- Two steps away from both of the above. -/
theorem chain : usesAnswer = answer + 1 ∧ (True ∨ ¬True) := ⟨rfl, usesClassical True⟩

/-- `sorry` elaborates to the axiom `sorryAx`. -/
theorem usesSorry : 1 = 2 := sorry

/-- Structural recursion and `rfl`: no axioms. -/
def double : Nat → Nat
  | 0 => 0
  | n + 1 => double n + 2

theorem double_zero : double 0 = 0 := rfl

/-- An inductive predicate and a lemma about it. -/
inductive Even : Nat → Prop
  | zero : Even 0
  | step {n : Nat} : Even n → Even (n + 2)

theorem even_double (n : Nat) : Even (double n) := by
  induction n with
  | zero => exact Even.zero
  | succ n ih => exact Even.step ih

/-- `partial` definitions are implemented by an `unsafe` constant that calls itself. -/
partial def loop (n : Nat) : Nat := if n = 0 then 0 else loop (n - 1)

end Fixture
