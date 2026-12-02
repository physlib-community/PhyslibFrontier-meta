export const previewRoadmaps = {
  "preview-amps": {
    "title": "The entropy step in the AMPS argument",
    "category": "Quantum information and gravity",
    "question": "For one finite-dimensional joint state on A, B, and C, does a strict decrease in radiation entropy when the outgoing packet B is added to early radiation A rule out a pure state on B and its interior partner C?",
    "evidence": "A Lean theorem deriving a contradiction from S(AB) < S(A) and S(BC) = 0. It uses the same B factor in both marginals and traces each mathematical input to the argument around Eq. (2.3).",
    "broad": "Do old black holes have firewalls?",
    "approach": "Isolate the finite-dimensional entropy step in AMPS §2. Factor the global state across A and BC when the BC marginal is pure, then apply strong subadditivity.",
    "alternative": "Use strong subadditivity and Araki–Lieb to bound S(A) − S(AB) + S(B) by 2 S(BC), then specialize the bound to a pure BC marginal.",
    "discussion": [
      "The entropy argument needs a specified tensor factorization and the same B in both reductions. Can we isolate that conditional statement before debating what it says about the horizon?",
      "Does the prompt require the same outgoing packet B in both entropy calculations? If we state that explicitly, we can try the inequality on one joint state. Otherwise the two marginals could describe different systems."
    ],
    "tasks": [
      {
        "title": "Represent the joint state and marginals",
        "depends": [],
        "output": "A Lean definition or existing library reference for the A, B, C factors and their reductions, with B identified across AB and BC."
      },
      {
        "title": "Locate the entropy inequalities",
        "depends": [],
        "output": "Checked signatures for strong subadditivity and entropy nonnegativity, with their finite-dimensional hypotheses."
      },
      {
        "title": "Prove the pure-marginal step",
        "depends": [1],
        "output": "A lemma deriving S(ABC) = S(A) when S(BC) = 0, via factorization across A and BC."
      },
      {
        "title": "Formalize the contradiction",
        "depends": [1, 2, 3],
        "output": "A compiling theorem in which the strict entropy drop and pure partner marginal are explicit assumptions."
      }
    ],
    "review": "Check that all entropies use reductions of one state. For a Bell pair on BC tensored with an independent A, confirm that BC is pure and that adding B increases S(A), so the strict-decrease premise fails.",
    "source": {
      "title": "Almheiri et al., Black Holes: Complementarity or Firewalls? (v4), §2 and Eq. (2.3)",
      "url": "https://arxiv.org/html/1207.3123v4"
    }
  },
  "preview-compactification": {
    "title": "Which Higgs modes survive the Wilson line?",
    "category": "String compactification",
    "question": "Given the two character decompositions in Braun et al., which observable multiplets in the Spin(10) 10 survive the joint ℤ₃ × ℤ₃ Wilson-line projection?",
    "evidence": "A finite Lean computation of invariant multiplicities from Eqs. (27) and (28). The expected output is one copy of each Higgs doublet and zero copies of either color triplet in this sector, as in Eq. (29).",
    "broad": "Can we derive the exact MSSM spectrum from heterotic string compactification?",
    "approach": "Treat the published cohomology and Wilson-line character tables as inputs. Encode each character by two exponents modulo 3 and retain tensor-product pairs whose sum is (0, 0).",
    "alternative": "Compute each multiplet's invariant multiplicity by averaging its tensor-product character over the nine group elements.",
    "discussion": [
      "Is the ticket asking us to derive the whole spectrum, or to check which states in the 10 survive the Wilson line? The second looks feasible with the tables in Eqs. (27) and (28). For the first, we’d also have to derive the cohomology.",
      "I’d narrow the prompt to the projection. Could the roadmap spell out how the two tables label the generators of ℤ₃ × ℤ₃? We need that convention to tell which characters cancel.",
      "Could we keep Eq. (29) out of the inputs? I’d trust the check if the doublet and triplet counts came from the first two tables and we only opened Eq. (29) to compare."
    ],
    "tasks": [
      {
        "title": "Transcribe the cohomology characters",
        "depends": [],
        "output": "A four-entry character table for H¹(X̃, ∧²Ṽ), with each exponent pair checked against Eq. (27)."
      },
      {
        "title": "Transcribe the Wilson-line action",
        "depends": [],
        "output": "A table of the two doublets and two color triplets, their character pairs and observable charges, using the charge normalization of Eq. (28)."
      },
      {
        "title": "Compute which multiplets survive",
        "depends": [1, 2],
        "output": "A reproducible multiplicity table with one for each doublet and zero for each color triplet, and a source-to-input mapping."
      }
    ],
    "review": "Check the four multiplicities against Eq. (29). As a sensitivity test, add the missing inverse character for one triplet to a copy of the cohomology table and check that the projection now retains that triplet.",
    "source": {
      "title": "Braun et al., The Exact MSSM Spectrum from String Theory (v3), Eqs. (27)–(29)",
      "url": "https://arxiv.org/html/hep-th/0512177v3"
    }
  },
  "preview-null-cone": {
    "title": "The affine clock on an expanding null cone",
    "category": "General relativity",
    "question": "On one expanding vacuum null generator, can we derive Chandrasekaran’s lower bound on the normalized affine clock between a regular initial cut and a fixed-area endpoint?",
    "evidence": "A Lean derivation of u* ≥ ρ_S(1 − ε) from Eq. (3.27) with ε ≤ v ≤ 1 and nonnegative integrated shear. It includes shear-free equality, with the expansion and affine-normalization assumptions explicit.",
    "broad": "Can we formalize the null-cone quantization and its finite-dimensional causal-diamond claim?",
    "approach": "Work with the classical focusing constraint in §3.2. Use v = ρ/ρ_S on the expanding segment, integrate the shear equation for the affine slope, and compare the resulting clock integral with the shear-free case.",
    "alternative": "Work directly in the affine parameter u. Establish when ρ is increasing from the initial data, then compare fixed-area crossing times on that regular interval.",
    "discussion": [
      "The affine slope can reach zero even with positive area, so v may fail as a coordinate. Can we check the clock on one expanding segment and state exactly where the change of variables is valid?"
    ],
    "tasks": [
      {
        "title": "State the expanding-segment assumptions",
        "depends": [],
        "output": "A one-generator setup with a regular initial cut at 0 < ε < 1, positive ρ_S, positive affine slope along the segment, and a nonnegative shear term."
      },
      {
        "title": "Integrate the focusing equation",
        "depends": [1],
        "output": "A Lean lemma for the affine slope pε exp(−Ξ(v)) from Eq. (3.26), with Ξ defined as the integrated shear term."
      },
      {
        "title": "Compare affine clock readings",
        "depends": [2],
        "output": "A Lean derivation of the clock integral and the fixed-endpoint lower bound, including equality when the shear term vanishes."
      },
      {
        "title": "Check coordinate and normalization limits",
        "depends": [1, 3],
        "output": "A check of invariance under u ↦ a u + b for a > 0, plus a statement of where the calculation stops if the affine slope vanishes."
      }
    ],
    "review": "Use the shear-free case to recover the bound as an equality. Check that the derivation assumes positive affine slope before changing variables, and verify the reciprocal scaling of the initial slope and the affine interval under u ↦ a u + b.",
    "source": {
      "title": "Chandrasekaran, An algebraic quantization of gravity from the null cone (v2), §3.2 and Eqs. (3.25f)–(3.27)",
      "url": "https://arxiv.org/html/2611.34924v2"
    }
  }
};
