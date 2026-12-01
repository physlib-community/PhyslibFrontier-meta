const moduleSource = "https://github.com/leanprover-community/physlib/blob/ef0190f1b59a6504b8e4f7815a24fecbcce7f90c/Physlib/ClassicalMechanics/HarmonicOscillator/Basic.lean";
const conservationSource = `${moduleSource}#L570-L578`;
const buildCommand = "lake build Physlib.ClassicalMechanics.HarmonicOscillator.Basic";

export const goalDemo = {
  title: "Does an ideal harmonic oscillator conserve energy?",
  summary: "Explain Physlib’s existing Lean result for a classical harmonic oscillator. State the assumptions and show why the energy stays constant.",
  source: {
    title: "Constant energy in Physlib",
    url: conservationSource,
    statement: "For a smooth one-dimensional trajectory satisfying the oscillator’s equation of motion, the total energy at any time equals its value at time zero.",
  },
  discussion: {
    title: "Related harmonic oscillator documentation discussion",
    url: "https://github.com/leanprover-community/physlib/issues/738",
    note: "Physlib contributors discuss documentation for this module in issue #738.",
  },
  roadmap: {
    revision: 1,
    preparedBy: "Demo planning agent",
    approvedBy: "Mira (demo moderator)",
    note: "Locate the existing theorem, explain its assumptions and proof, then bring both explanations together for review.",
  },
  tasks: [
    {
      id: "locate-theorem",
      title: "Find the constant-energy theorem",
      summary: "Locate the exact Lean declaration and distinguish it from the zero-derivative lemma.",
      dependsOn: [],
      brief: `Read ${conservationSource} and identify the declaration that states total energy equals its value at time zero. Compare it with the zero-derivative lemma at ${moduleSource}#L554-L560. Return the fully qualified declaration name, source link, and conclusion. If you can build the pinned checkout locally, run ${buildCommand} and record the outcome. Keep the report local for review.`,
    },
    {
      id: "explain-assumptions",
      title: "Explain the assumptions",
      summary: "Explain smoothness and the equation of motion in plain English.",
      dependsOn: ["locate-theorem"],
      brief: `Read the theorem at ${conservationSource} and the Newton’s second law equivalence at ${moduleSource}#L526-L532. Explain what the one-dimensional trajectory, ContDiff ℝ ∞, and S.EquationOfMotion mean. Check that the explanation preserves the assumptions in the Lean statement. Return exact source links and keep the report local for review.`,
    },
    {
      id: "trace-energy-derivative",
      title: "Trace the energy derivative",
      summary: "Show how the equation of motion makes the time derivative of total energy vanish.",
      dependsOn: ["locate-theorem"],
      brief: `Read the energy definitions at ${moduleSource}#L195-L205, the derivative identity at ${moduleSource}#L305-L311, and the zero-derivative proof at ${moduleSource}#L554-L560. Explain how the force law and the equation of motion make the derivative vanish and how ${conservationSource} uses that result. Return the source links and keep the report local for review.`,
    },
    {
      id: "assemble-review",
      title: "Assemble the review packet",
      summary: "Combine the assumptions, proof explanation, and any recorded Lean check.",
      dependsOn: ["explain-assumptions", "trace-energy-derivative"],
      brief: `Use the completed task reports to summarize the result at ${conservationSource}. Include the declaration link, assumptions, and why the total energy is constant. If you have the pinned Physlib checkout, run ${buildCommand} and record the exact commit, toolchain, and outcome. State whether the command ran and which results still need independent checking. Keep the packet local for review.`,
    },
  ],
  reviewedTaskId: "locate-theorem",
  review: {
    attempt: "Identified ClassicalMechanics.HarmonicOscillator.energy_conservation_of_equationOfMotion' as the constant-energy theorem and linked the exact declaration.",
    artifactLabel: "Open the existing Lean declaration",
    artifactUrl: conservationSource,
    check: "Simulated module build passed",
    command: buildCommand,
    toolchain: "leanprover/lean4:v4.36.0",
    verdict: "Accepted in this demo for locating the correct result. The assumptions and proof still need their own explanations.",
  },
};
