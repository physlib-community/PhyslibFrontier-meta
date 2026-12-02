import Batteries.Tactic.Lint
import Batteries.Data.Array.Basic
import Physlib.Meta.Linters.DefsWithUnderscore
/-!

# Lean's environment linters on the changed files

Adapted from Physlib's `scripts/lint/required/runPhyslibLinters.lean`, a minimized version of
the Batteries script `runLinter`. Run by `../60-lean-linters`.

It runs every Batteries linter (`#lint`), including the slow ones, on the declarations of
`PhyslibFrontier` that are in files the change adds or modifies. These catch, for example,
definitions without doc-strings, `simp` lemmas that can never fire, unused arguments and
declaration names with underscores. Physlib's own `defsWithUnderscore` exemptions apply.

The differences from Physlib's script: only declarations in changed files are linted, and there
is no exemption list.

-/
open Lean Core Elab Command Batteries.Tactic.Lint
open System (FilePath)

/-- The files the change adds or modifies. -/
def changedFiles : IO (Std.HashSet String) := do
  let path := (← IO.getEnv "CI_CHANGED_FILES").getD "/ci-input/changed-files.txt"
  let lines ← IO.FS.lines path
  return Std.HashSet.ofArray (lines.filter (!·.trimAscii.isEmpty))

/-- The file path (as a string e.g. `PhyslibFrontier/Foo/Bar.lean`) of the module `mod`. -/
def moduleToFilePathString (mod : Name) : String :=
  ((System.mkFilePath (mod.toString.splitToList (· == '.'))).addExtension "lean").toString

/-- Run the Batteries linters on the declarations of `module` in changed files.
  Returns `true` if linting failed. -/
unsafe def runLinterOnModule (module : Name) (changed : Std.HashSet String) : IO Bool := do
  initSearchPath (← findSysroot)
  Lean.enableInitializersExecution
  let env ← importModules #[module, `Batteries.Tactic.Lint] {} (trustLevel := 1024) (loadExts := true)
  let ctx := { fileName := "", fileMap := default }
  let state := { env }
  Prod.fst <$> (CoreM.toIO · ctx state) do
    let env ← getEnv
    let decls ← getDeclsInPackage module.getRoot
    let decls := decls.filter fun n =>
      match env.getModuleIdxFor? n with
      | some idx => changed.contains (moduleToFilePathString env.header.moduleNames[idx]!)
      | none => false
    if decls.isEmpty then
      IO.println "No declarations in the changed files to lint."
      return false
    let linters ← getChecks (slow := true) (runAlways := none) (runOnly := none)
    -- The `defsWithUnderscore` linter also reports names that Physlib does not choose, such as
    -- the ones Lean generates for anonymous instances; see `Physlib.defsWithUnderscoreExempt`.
    let linters := linters.map fun l =>
      if l.name == `defsWithUnderscore then Physlib.withDefsWithUnderscoreExemptions l else l
    println! "Linting {decls.size} declarations with the linters {linters.map (·.name)}."
    let results ← lintCore decls linters
    let failed := results.any (!·.2.isEmpty)
    if failed then
      let fmtResults ←
        formatLinterResults results decls (groupByFilename := true) (useErrorFormat := true)
          s!"in the changed files of {module}" (runSlowLinters := true) .medium linters.size
      IO.print (← fmtResults.toString)
      return true
    else
      IO.println s!"\x1b[32mLean linters: no problems found in the changed files.\x1b[0m"
      return false

unsafe def main (_ : List String) : IO UInt32 := do
  let failed ← runLinterOnModule `PhyslibFrontier (← changedFiles)
  return if failed then 1 else 0
