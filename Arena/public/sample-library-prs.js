// A fixed, illustrative repository history. Its clock and PR numbers belong only
// to this fixture. Each local link opens the relevant evidence or working brief.
export const sampleLibraryThrough = "2026-12-01";
const rows = [
  [18, "2026-12-01", "orbit-enumerator", "merged", 76, "Check Higgs doublet and triplet multiplicities", "compactification", "status", "Particles"],
  [17, "2026-11-30", "mode-ledger", "open", 42, "Encode a lossless two-port beam splitter", "hom-coincidence", "1", "Optics"],
  [16, "2026-11-29", "spin-frame", "draft", 33, "Fix the sign convention for spinor rotations", "spinor-turn", "1", "QuantumMechanics"],
  [15, "2026-11-27", "trace-pencil", "open", 51, "Type the partial traces of a three-factor state", "amps", "1", "QuantumInfo"],
  [14, "2026-11-25", "spring-index", "merged", 28, "Check translation invariance of the triatomic spring matrix", "triatomic-modes", "1", "ClassicalMechanics"],
  [13, "2026-11-23", "bundle-sieve", "merged", 47, "Encode the Wilson-line characters in a common basis", "compactification", "1", "Particles"],
  [12, "2026-11-19", "packet-ledger", "draft", 36, "Expand the two-photon output polynomial", "hom-coincidence", "2", "Optics"],
  [11, "2026-11-15", "character-loom", "merged", 54, "Tabulate the nine character pairings", "compactification", "2", "Particles"],
  [10, "2026-11-09", "entropy-index", "open", 32, "Construct the pure-BC marginal test state", "amps", "2", "QuantumInfo"],
  [9, "2026-11-05", "trace-pencil", "merged", 22, "Add product-state reduction lemmas", "amps", "1", "QuantumInfo"],
  [8, "2026-11-01", "spin-frame", "merged", 18, "Define the diagonal spin rotation", "spinor-turn", "1", "QuantumMechanics"],
  [7, "2026-10-23", "mode-ledger", "merged", 41, "Represent two-mode Fock occupations", "hom-coincidence", "3", "Optics"],
  [6, "2026-10-12", "spring-index", "merged", 39, "Define mass-weighted vibrations for the free chain", "triatomic-modes", "2", "ClassicalMechanics"],
  [5, "2026-09-24", "bundle-sieve", "merged", 31, "Encode generator pairs modulo three", "compactification", "1", "Particles"],
  [4, "2026-09-06", "character-loom", "merged", 33, "Test conjugation of order-three characters", "compactification", "2", "Particles"],
];
export const sampleLibraryPRs = rows.map(([number, day, author, state, additions, title, ticket, section, folder]) => ({
  number, date: day + "T14:00:00Z", author, state, additions, title, folders: [folder],
  goalId: `preview-${ticket}`, url: `#roadmap/preview-${ticket}/${section}`,
}));
