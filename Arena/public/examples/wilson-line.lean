/-!
Finite Wilson-line projection for the Spin(10) 10 sector.
Braun, He, Ovrut and Pantev, *The Exact MSSM Spectrum from String Theory*,
arXiv:hep-th/0512177v3, Eqs. (27)–(29).
https://arxiv.org/html/hep-th/0512177v3#S0.E27

Take the two published character decompositions as inputs. For their diagonal
ℤ₃ × ℤ₃ action, a pair contributes one copy of its observable multiplet exactly
when its two characters multiply to the trivial character. The calculation below
checks these finite multiplicities from the input tables.
-/

namespace WilsonLine

/-- `(a, b)` encodes the character `χ₁^a χ₂^b` in the paper's common basis. -/
abbrev Character := Fin 3 × Fin 3

/-- The character summands of the cohomology representation in Eq. (27). -/
def cohomologyCharacters : List Character :=
  [(0, 1), (0, 2), (1, 2), (2, 1)]

/-- The Wilson-line characters in the order of Eq. (28). -/
def wilsonLineCharacters : List Character := [
  (0, 2), -- Higgs doublet                 (1, 2,  3,  0)
  (2, 2), -- Color triplet                 (3, 1, -2, -2)
  (0, 1), -- Conjugate Higgs doublet       (1, 2̄, -3,  0)
  (1, 1)  -- Conjugate color triplet       (3̄, 1,  2,  2)
]

def hasTrivialProduct (left right : Character) : Bool :=
  (left.1 + right.1 == 0) && (left.2 + right.2 == 0)

def invariantMultiplicities (cohomology : List Character) : List Nat :=
  wilsonLineCharacters.map fun wilsonLine =>
    (cohomology.filter fun character => hasTrivialProduct character wilsonLine).length

/-- Eq. (29) has one copy of each doublet. Both triplet multiplicities are zero. -/
theorem publishedMultiplicities :
    invariantMultiplicities cohomologyCharacters = [1, 0, 1, 0] := by
  decide

/-- Adding `(1, 1)` supplies the inverse of `(2, 2)` alone among the triplets. -/
theorem inverseCharacterSensitivity :
    invariantMultiplicities ((1, 1) :: cohomologyCharacters) = [1, 1, 1, 0] := by
  decide

#eval invariantMultiplicities cohomologyCharacters
#eval invariantMultiplicities ((1, 1) :: cohomologyCharacters)

end WilsonLine
