import Physlib.Meta.TODO.Basic
import Physlib.Meta.Informal.Post
import Physlib.Meta.Informal.SemiFormal
/-!

# Duplicate TODO tags

Adapted from Physlib's `scripts/lint/required/check_dup_tags.lean`. Run by `../70-todo-tags`.

Every `TODO`, informal result and semiformal result carries a tag, which must be unique. Tags
are compared across PhyslibFrontier and Physlib together, so a PhyslibFrontier tag can't reuse
one of Physlib's. Only duplicates involving a tag in a file the change adds or modifies are
reported.

-/

open Lean System Meta Physlib Core

/-- The files the change adds or modifies. -/
def changedFiles : IO (Std.HashSet String) := do
  let path := (← IO.getEnv "CI_CHANGED_FILES").getD "/ci-input/changed-files.txt"
  let lines ← IO.FS.lines path
  return Std.HashSet.ofArray (lines.filter (!·.trimAscii.isEmpty))

/-- The source file of a module, relative to the root of the repository. -/
def moduleFile (module : Name) : String :=
  ((System.mkFilePath (module.components.map Name.toString)).addExtension "lean").toString

/-- The module declaring `name`, if any. -/
def moduleOf (env : Environment) (name : Name) : Name :=
  match env.getModuleIdxFor? name with
  | some idx => env.header.moduleNames[idx]!
  | none => .anonymous

/-- Every tag, with the module it comes from. -/
unsafe def allTags : CoreM (Array (String × Name)) := do
  let env ← getEnv
  let todos := (todoExtension.getState env).map fun x => (x.tag, x.fileName)
  -- Some informal results in Physlib's bundled libraries (QuantumInfo) have no tag that can be
  -- evaluated here. They are not in a changed file, so they are skipped rather than failing the run.
  let informal ← (← AllInformal).filterMapM fun c => do
    try
      return some (← Informal.getTag c, moduleOf env c.name)
    catch _ =>
      return none
  let semiformal := (wantedExtension.getState env).map fun x => (x.tag, x.fileName)
  return todos ++ informal ++ semiformal

unsafe def main (_ : List String) : IO UInt32 := do
  initSearchPath (← findSysroot)
  Lean.enableInitializersExecution
  let changed ← changedFiles
  let env ← importModules (loadExts := true) #[`PhyslibFrontier] {} 0
  let ctx : Core.Context := { fileName := "", options := {}, fileMap := default }
  let (tags, _) ← (allTags).toIO ctx { env }
  let mut failed := false
  for (tag, module) in tags do
    unless changed.contains (moduleFile module) do continue
    let others := tags.filter fun (t, m) => t == tag && m != module
    let sameModule := (tags.filter fun (t, m) => t == tag && m == module).size
    if others.isEmpty && sameModule ≤ 1 then continue
    failed := true
    let elsewhere := ", ".intercalate (others.map (moduleFile ·.2)).toList
    let place := if elsewhere.isEmpty then "this file" else elsewhere
    IO.println s!"  {moduleFile module}: tag `{tag}` is also used in {place}"
  if failed then
    IO.println "\x1b[1;31mDuplicate TODO tags found.\x1b[0m Give each TODO, informal and \
      semiformal result a tag that isn't used anywhere else in PhyslibFrontier or Physlib."
    return 1
  IO.println "\x1b[32mTODO tags: no duplicates in the changed files.\x1b[0m"
  return 0
