/-
  C2F dependency-set extractor (appended to the generated stub by claim-to-formal; do not edit the stub below it).

  Adapted from HeywoodGeblomi/proof-distance-lean `Extract.lean`:
    * `declConsts`  = constants of a declaration's type and value        (same as Extract.lean)
    * `closure`     = transitive closure over type+value                 (same as Extract.lean)
    * `directConsts`= Expr.getUsedConstants of the term                  (same as Extract.lean, but applied to
                      the theorem's STATEMENT (its type), because the stub's proof is `sorry` and carries no information)
    * axioms        = Lean.collectAxioms                                  (same as Extract.lean)
  Jaccard distance is computed on the Python side: d = 1 - |A∩B| / |A∪B|, exactly as in Extract.lean.
-/
section C2FDeps
open Lean Meta Elab Command

def c2fDeclConsts (env : Environment) (n : Name) : Array Name :=
  match env.find? n with
  | none => #[]
  | some ci =>
    let t := ci.type.getUsedConstants
    match ci.value? (allowOpaque := true) with
    | some v => t ++ v.getUsedConstants
    | none => t

partial def c2fClosure (env : Environment) (start : NameSet) : NameSet := Id.run do
  let mut seen : NameSet := {}
  let mut todo : Array Name := start.toList.toArray
  while todo.size > 0 do
    let n := todo.back!
    todo := todo.pop
    if seen.contains n then continue
    seen := seen.insert n
    for m in c2fDeclConsts env n do
      if !seen.contains m then todo := todo.push m
  return seen

def c2fJsonSet (s : NameSet) : Json :=
  Json.arr ((s.toList.map toString).toArray.qsort (· < ·) |>.map Json.str)

def c2fJsonArr (xs : Array String) : Json :=
  Json.arr (xs.qsort (· < ·) |>.map Json.str)

syntax (name := c2fDeps) "#c2f_deps " "[" ident,* "]" "[" str,* "]" : command

@[command_elab c2fDeps] def elabC2fDeps : CommandElab := fun stx => do
  let env ← getEnv
  let thms : Array Name := (stx[2].getSepArgs.map (·.getId))
  let prose : Array String := (stx[5].getSepArgs.map (fun s => (s.isStrLit?).getD ""))
  -- formal side: statement of every stub theorem
  let mut direct : NameSet := {}
  let mut axs : NameSet := {}
  let mut per : Array Json := #[]
  let mut missingThm : Array String := #[]
  for t in thms do
    match env.find? t with
    | none => missingThm := missingThm.push (toString t)
    | some ci =>
      let d := ci.type.getUsedConstants.foldl (·.insert ·) ({} : NameSet)
      direct := d.toList.foldl (·.insert ·) direct
      let a ← liftCoreM (collectAxioms t)
      axs := a.foldl (·.insert ·) axs
      per := per.push (Json.mkObj [("name", Json.str (toString t)), ("direct", c2fJsonSet d)])
  let isInst (n : Name) : Bool := (Meta.instanceExtension.getState env).instanceNames.contains n
  let directSem : NameSet := direct.toList.foldl (fun acc n => if isInst n then acc else acc.insert n) ({} : NameSet)
  let trans := c2fClosure env direct
  -- prose side: resolved constants named by the lexicon
  let mut pExist : NameSet := {}
  let mut pMissing : Array String := #[]
  for p in prose do
    let n := p.toName
    if env.contains n then pExist := pExist.insert n else pMissing := pMissing.push p
  let mut pAx : NameSet := {}
  for n in pExist.toList do
    let a ← liftCoreM (collectAxioms n)
    pAx := a.foldl (·.insert ·) pAx
  let pTrans := c2fClosure env pExist
  let out := Json.mkObj [
    ("lean_version", Json.str Lean.versionString),
    ("formal", Json.mkObj [
      ("theorems", Json.arr per), ("missing_theorems", c2fJsonArr missingThm),
      ("direct", c2fJsonSet direct), ("direct_semantic", c2fJsonSet directSem),
      ("transitive", c2fJsonSet trans), ("axioms", c2fJsonSet axs)]),
    ("prose", Json.mkObj [
      ("direct", c2fJsonSet pExist), ("missing_in_env", c2fJsonArr pMissing),
      ("transitive", c2fJsonSet pTrans), ("axioms", c2fJsonSet pAx)])]
  logInfo m!"C2F-DEPS-JSON-BEGIN\n{out.compress}\nC2F-DEPS-JSON-END"

end C2FDeps
