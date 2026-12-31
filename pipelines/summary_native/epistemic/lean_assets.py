"""Bundled Lean 4 package templates, flat-state transition kernel, and metatheory proofs."""

from __future__ import annotations

from collections.abc import Sequence

LEAN_TOOLCHAIN = "leanprover/lean4:v4.37.1\n"

LEAN_GITIGNORE = ".lake/\n"

LAKEFILE_TOML = """\
name = "epistemic"
version = "0.1.0"
defaultTargets = ["Epistemic"]

[[lean_lib]]
name = "Epistemic"
"""

EPISTEMIC_ROOT_LEAN = """\
import Epistemic.Schema
import Epistemic.Rules
import Epistemic.Metatheory
import Epistemic.History
"""

RULES_LEAN = """\
import Epistemic.Schema

namespace Epistemic

def setAssoc [BEq α] (xs : List (α × β)) (k : α) (v : β) : List (α × β) :=
  match xs with
  | [] => [(k, v)]
  | (k', v') :: rest =>
      if k' == k then (k, v) :: rest
      else (k', v') :: setAssoc rest k v

def getAssoc [BEq α] (xs : List (α × β)) (k : α) (default : β) : β :=
  match xs with
  | [] => default
  | (k', v') :: rest => if k' == k then v' else getAssoc rest k default

inductive KnowVia
  | initial
  | direct
  | revealedBy    (speaker : Actor)
  | speakWithDead (corpse : Actor)
  deriving DecidableEq, Repr

structure KnowRecord where
  actor   : Actor
  secret  : Secret
  chapter : Nat
  scene   : String
  via     : KnowVia
  deriving DecidableEq, Repr

structure DeceptionRecord where
  listener : Actor
  secret   : Secret
  speaker  : Actor
  chapter  : Nat
  scene    : String
  claim    : String
  deriving DecidableEq, Repr

structure EpistemicState where
  lifeMap    : List (Actor × LifeState)
  knowsList  : List KnowRecord
  deceptions : List DeceptionRecord
  deriving DecidableEq, Repr

def EpistemicState.life (st : EpistemicState) (a : Actor) : LifeState :=
  getAssoc st.lifeMap a .alive

def hasKnowRecord (xs : List KnowRecord) (a : Actor) (s : Secret) : Bool :=
  xs.any (fun r => r.actor == a && r.secret == s)

def EpistemicState.knows (st : EpistemicState) (a : Actor) (s : Secret) : Bool :=
  hasKnowRecord st.knowsList a s

def addKnowRecord (xs : List KnowRecord) (krec : KnowRecord) : List KnowRecord :=
  if hasKnowRecord xs krec.actor krec.secret then xs else krec :: xs

def isDead (l : LifeState) : Bool :=
  match l with
  | .dead  => true
  | .alive => false

inductive Violation
  | deadCannotAct            (who : Actor) (chapter : Nat) (scene : String)
  | alreadyDead              (target : Actor) (chapter : Nat) (scene : String)
  | notDeadForSpeakWithDead  (corpse : Actor) (chapter : Nat) (scene : String)
  | directDiscoveryForbidden (who : Actor) (secret : Secret) (chapter : Nat) (scene : String)
  | speakerDoesNotKnow       (speaker : Actor) (secret : Secret) (chapter : Nat) (scene : String)
  deriving DecidableEq, Repr

def step (st : EpistemicState) (ce : CitedEvent) : Except Violation EpistemicState :=
  match ce.event with
  | .died actor =>
      if isDead (st.life actor) then
        .error (.alreadyDead actor ce.chapter ce.scene)
      else
        .ok { st with lifeMap := setAssoc st.lifeMap actor .dead }

  | .discovered actor secret =>
      if isDead (st.life actor) then
        .error (.deadCannotAct actor ce.chapter ce.scene)
      else if !allowDirectDiscovery secret then
        .error (.directDiscoveryForbidden actor secret ce.chapter ce.scene)
      else
        let krec : KnowRecord :=
          { actor := actor, secret := secret, chapter := ce.chapter, scene := ce.scene, via := .direct }
        .ok { st with knowsList := addKnowRecord st.knowsList krec }

  | .revealed speaker listener secret =>
      if isDead (st.life speaker) then
        .error (.deadCannotAct speaker ce.chapter ce.scene)
      else if isDead (st.life listener) then
        .error (.deadCannotAct listener ce.chapter ce.scene)
      else if !st.knows speaker secret then
        .error (.speakerDoesNotKnow speaker secret ce.chapter ce.scene)
      else
        let krec : KnowRecord :=
          { actor := listener, secret := secret, chapter := ce.chapter, scene := ce.scene, via := .revealedBy speaker }
        .ok { st with knowsList := addKnowRecord st.knowsList krec }

  | .deceived speaker listener secret claim =>
      if isDead (st.life speaker) then
        .error (.deadCannotAct speaker ce.chapter ce.scene)
      else if isDead (st.life listener) then
        .error (.deadCannotAct listener ce.chapter ce.scene)
      else
        let drec : DeceptionRecord :=
          { listener := listener, secret := secret, speaker := speaker, chapter := ce.chapter, scene := ce.scene, claim := claim }
        .ok { st with deceptions := st.deceptions ++ [drec] }

  | .speakWithDead caster corpse secret =>
      if isDead (st.life caster) then
        .error (.deadCannotAct caster ce.chapter ce.scene)
      else if !isDead (st.life corpse) then
        .error (.notDeadForSpeakWithDead corpse ce.chapter ce.scene)
      else if !st.knows corpse secret then
        .error (.speakerDoesNotKnow corpse secret ce.chapter ce.scene)
      else
        let krec : KnowRecord :=
          { actor := caster, secret := secret, chapter := ce.chapter, scene := ce.scene, via := .speakWithDead corpse }
        .ok { st with knowsList := addKnowRecord st.knowsList krec }

def initialState : EpistemicState :=
  { lifeMap := []
    knowsList := initialKnowers.map (fun (a, s) =>
      { actor := a, secret := s, chapter := 0, scene := "initial", via := .initial })
    deceptions := [] }

def runHistory (init : EpistemicState) (es : List CitedEvent) : Except Violation EpistemicState :=
  es.foldlM step init

/-- Diagnostic runner: collects ALL violations across an event trace without short-circuiting. -/
def collectViolations (init : EpistemicState) (es : List CitedEvent) : List Violation × EpistemicState :=
  es.foldl (fun (vs, st) ce =>
    match step st ce with
    | .ok st'  => (vs, st')
    | .error v => (vs ++ [v], st)
  ) ([], init)

namespace JsonFmt

def hexDigit (n : Nat) : Char :=
  if n < 10 then Char.ofNat ('0'.toNat + n)
  else Char.ofNat ('a'.toNat + (n - 10))

def escapeStr (s : String) : String :=
  s.foldl (fun acc c =>
    if c == '"' then acc ++ "\\\\\\""
    else if c == '\\\\' then acc ++ "\\\\\\\\"
    else if c == '\\n' then acc ++ "\\\\n"
    else if c == '\\r' then acc ++ "\\\\r"
    else if c == '\\t' then acc ++ "\\\\t"
    else if c.toNat < 0x20 then
      let hi := hexDigit (c.toNat / 16)
      let lo := hexDigit (c.toNat % 16)
      ((acc ++ "\\\\u00").push hi).push lo
    else acc.push c
  ) ""

def q (s : String) : String := "\\"" ++ escapeStr s ++ "\\""

def violationToJson (v : Violation) : String :=
  match v with
  | .deadCannotAct who ch sc =>
      "{\\"kind\\":\\"deadCannotAct\\",\\"chapter\\":" ++ toString ch ++ ",\\"scene\\":" ++ q sc ++ ",\\"actor\\":" ++ q (reprStr who) ++ "}"
  | .alreadyDead target ch sc =>
      "{\\"kind\\":\\"alreadyDead\\",\\"chapter\\":" ++ toString ch ++ ",\\"scene\\":" ++ q sc ++ ",\\"target\\":" ++ q (reprStr target) ++ "}"
  | .notDeadForSpeakWithDead corpse ch sc =>
      "{\\"kind\\":\\"notDeadForSpeakWithDead\\",\\"chapter\\":" ++ toString ch ++ ",\\"scene\\":" ++ q sc ++ ",\\"corpse\\":" ++ q (reprStr corpse) ++ "}"
  | .directDiscoveryForbidden who secret ch sc =>
      "{\\"kind\\":\\"directDiscoveryForbidden\\",\\"chapter\\":" ++ toString ch ++ ",\\"scene\\":" ++ q sc ++ ",\\"actor\\":" ++ q (reprStr who) ++ ",\\"secret\\":" ++ q (reprStr secret) ++ "}"
  | .speakerDoesNotKnow speaker secret ch sc =>
      "{\\"kind\\":\\"speakerDoesNotKnow\\",\\"chapter\\":" ++ toString ch ++ ",\\"scene\\":" ++ q sc ++ ",\\"speaker\\":" ++ q (reprStr speaker) ++ ",\\"secret\\":" ++ q (reprStr secret) ++ "}"

end JsonFmt

def violationsToJson (vs : List Violation) : String :=
  "[" ++ String.intercalate "," (vs.map JsonFmt.violationToJson) ++ "]"

end Epistemic
"""

METATHEORY_LEAN = """\
import Epistemic.Rules

namespace Epistemic

/-!
# Rule-Engine Metatheory (Universally Quantified Safety Invariants)

Machine-checked safety theorems over arbitrary states `st` and arbitrary event
histories `es : List CitedEvent`, compiled with zero placeholder tactics.
-/

theorem getAssoc_setAssoc_ne [BEq α] [LawfulBEq α]
    (xs : List (α × β)) (k a : α) (v d : β) (h : a ≠ k) :
    getAssoc (setAssoc xs k v) a d = getAssoc xs a d := by
  induction xs with
  | nil =>
      simp [setAssoc, getAssoc, beq_iff_eq, Ne.symm h]
  | cons hd tl ih =>
      rcases hd with ⟨k', v'⟩
      by_cases hk : k' == k
      · have hkeq : k' = k := eq_of_beq hk
        subst hkeq
        simp [setAssoc, getAssoc, beq_iff_eq, Ne.symm h]
      · simp [setAssoc, hk, getAssoc]
        by_cases ha : k' == a
        · simp [ha]
        · simp [ha, ih]

theorem getAssoc_setAssoc_eq [BEq α] [LawfulBEq α]
    (xs : List (α × β)) (k : α) (v d : β) :
    getAssoc (setAssoc xs k v) k d = v := by
  induction xs with
  | nil =>
      simp [setAssoc, getAssoc]
  | cons hd tl ih =>
      rcases hd with ⟨k', v'⟩
      by_cases hk : k' == k
      · simp [setAssoc, hk, getAssoc]
      · simp [setAssoc, hk, getAssoc, ih]

theorem hasKnowRecord_addKnowRecord (xs : List KnowRecord) (krec : KnowRecord) (a : Actor) (s : Secret) :
    hasKnowRecord (addKnowRecord xs krec) a s =
      (hasKnowRecord xs a s || (krec.actor == a && krec.secret == s)) := by
  unfold addKnowRecord
  cases h : hasKnowRecord xs krec.actor krec.secret with
  | false =>
      simp only [Bool.false_eq_true, ↓reduceIte, hasKnowRecord, List.any_cons, Bool.or_comm]
  | true =>
      simp only [↓reduceIte]
      cases h1 : (krec.actor == a) <;> cases h2 : (krec.secret == s)
      · simp
      · simp
      · simp
      · have ha : krec.actor = a := eq_of_beq h1
        have hs : krec.secret = s := eq_of_beq h2
        rw [ha, hs] at h
        simp [h]

/-- Metatheorem 1 (Single-Step Irreversibility of Death):
    No legal transition in `step` can ever revive a dead actor. -/
theorem dead_is_irreversible_step (st st' : EpistemicState) (ce : CitedEvent) (a : Actor)
    (hstep : step st ce = .ok st') (hdead : st.life a = .dead) :
    st'.life a = .dead := by
  cases hev : ce.event with
  | died actor =>
      simp only [step, hev] at hstep
      split at hstep
      · cases hstep
      · cases hstep
        by_cases ha : a = actor
        · subst ha
          simp [EpistemicState.life, getAssoc_setAssoc_eq]
        · simpa [EpistemicState.life, getAssoc_setAssoc_ne st.lifeMap actor a .dead .alive ha] using hdead
  | discovered actor secret =>
      simp only [step, hev] at hstep
      repeat (split at hstep <;> try (cases hstep; try exact hdead))
  | revealed speaker listener secret =>
      simp only [step, hev] at hstep
      repeat (split at hstep <;> try (cases hstep; try exact hdead))
  | deceived speaker listener secret claim =>
      simp only [step, hev] at hstep
      repeat (split at hstep <;> try (cases hstep; try exact hdead))
  | speakWithDead caster corpse secret =>
      simp only [step, hev] at hstep
      repeat (split at hstep <;> try (cases hstep; try exact hdead))

/-- Metatheorem 2 (Arbitrary-Length History Irreversibility of Death):
    By structural induction over ANY event trace `es : List CitedEvent`, once an actor
    is dead, they remain dead at the end of any valid campaign history. -/
theorem dead_is_irreversible_history (st st' : EpistemicState) (es : List CitedEvent) (a : Actor)
    (hrun : runHistory st es = .ok st') (hdead : st.life a = .dead) :
    st'.life a = .dead := by
  induction es generalizing st with
  | nil =>
      simp [runHistory, List.foldlM, pure, Except.pure] at hrun
      subst hrun
      exact hdead
  | cons ce rest ih =>
      simp only [runHistory, List.foldlM] at hrun
      cases hstep : step st ce with
      | error v => simp [hstep, bind, Except.bind] at hrun
      | ok st1 =>
          simp [hstep, bind, Except.bind] at hrun
          exact ih st1 hrun (dead_is_irreversible_step st st1 ce a hstep hdead)

/-- Metatheorem 3 (Epistemic Soundness of `revealed`):
    No valid `revealed` transition can ever succeed when the speaker lacks the secret. -/
theorem reveal_requires_speaker_knowledge (st : EpistemicState) (ce : CitedEvent)
    (sp li : Actor) (s : Secret)
    (hev : ce.event = .revealed sp li s) (hunk : st.knows sp s = false) :
    (step st ce).isOk = false := by
  simp only [step, hev, hunk, Bool.not_false]
  repeat (first | rfl | (split <;> try rfl))

/-- Metatheorem 4 (Necromantic Epistemic Soundness of `speakWithDead`):
    `speakWithDead` fails whenever `corpse` is not dead or `corpse` lacks `secret`. -/
theorem speakWithDead_requires_dead_knower (st : EpistemicState) (ce : CitedEvent)
    (caster corpse : Actor) (s : Secret)
    (hev : ce.event = .speakWithDead caster corpse s)
    (hbad : st.life corpse ≠ .dead ∨ st.knows corpse s = false) :
    (step st ce).isOk = false := by
  rcases hbad with hnotdead | hunk
  · have hisdead : isDead (st.life corpse) = false := by
      cases hl : st.life corpse <;> simp_all [isDead]
    simp only [step, hev, hisdead, Bool.not_false]
    repeat (first | rfl | (split <;> try rfl))
  · simp only [step, hev, hunk, Bool.not_false]
    repeat (first | rfl | (split <;> try rfl))

/-- Companion lemma: `deceived` never modifies `knowsList` or grants true `knows` status. -/
theorem deceived_does_not_grant_knowledge (st st' : EpistemicState) (ce : CitedEvent)
    (sp li : Actor) (s : Secret) (claim : String)
    (hev : ce.event = .deceived sp li s claim) (hstep : step st ce = .ok st') :
    st'.knowsList = st.knowsList := by
  simp only [step, hev] at hstep
  split at hstep
  · cases hstep
  · split at hstep
    · cases hstep
    · cases hstep
      rfl

/-- Metatheorem 5 (Causal Chain Soundness for Undiscoverable Secrets):
    When `allowDirectDiscovery s = false`, `discovered` always fails, `deceived` never
    adds to `knowsList`, and any step transitioning `knows a s` from `false` to `true`
    must be either `revealed` from an existing knower or `speakWithDead` on a dead knower. -/
theorem undiscoverable_secret_requires_causal_chain
    (st : EpistemicState) (ce : CitedEvent) (a : Actor) (s : Secret)
    (hforbid : allowDirectDiscovery s = false) :
    (ce.event = .discovered a s → (step st ce).isOk = false) ∧
    (∀ st' sp li cl, ce.event = .deceived sp li s cl → step st ce = .ok st' → st'.knowsList = st.knowsList) ∧
    (∀ st', step st ce = .ok st' → st.knows a s = false → st'.knows a s = true →
      (∃ sp, ce.event = .revealed sp a s ∧ st.knows sp s = true) ∨
      (∃ corpse, ce.event = .speakWithDead a corpse s ∧ st.life corpse = .dead ∧ st.knows corpse s = true)) := by
  refine ⟨?_, ?_, ?_⟩
  · intro hev
    simp only [step, hev, hforbid, Bool.not_false]
    repeat (first | rfl | (split <;> try rfl))
  · intro st' sp li cl hev hstep
    exact deceived_does_not_grant_knowledge st st' ce sp li s cl hev hstep
  · intro st' hstep hbefore hafter
    cases hev : ce.event with
    | died actor =>
        simp only [step, hev] at hstep
        split at hstep
        · cases hstep
        · cases hstep
          simp [EpistemicState.knows] at hbefore hafter
          rw [hbefore] at hafter
          cases hafter
    | discovered actor secret =>
        simp only [step, hev] at hstep
        split at hstep
        · cases hstep
        · split at hstep
          · cases hstep
          · rename_i hnotdead hallows
            cases hstep
            simp only [EpistemicState.knows, hasKnowRecord_addKnowRecord] at hafter
            simp only [EpistemicState.knows] at hbefore
            rw [hbefore, Bool.false_or, Bool.and_eq_true] at hafter
            have hs : secret = s := eq_of_beq hafter.2
            rw [hs] at hallows
            simp [hforbid] at hallows
    | revealed speaker listener secret =>
        simp only [step, hev] at hstep
        split at hstep
        · cases hstep
        · split at hstep
          · cases hstep
          · split at hstep
            · cases hstep
            · rename_i hsp hli hknows
              cases hstep
              simp only [EpistemicState.knows, hasKnowRecord_addKnowRecord] at hafter
              simp only [EpistemicState.knows] at hbefore
              rw [hbefore, Bool.false_or, Bool.and_eq_true] at hafter
              have ha : listener = a := eq_of_beq hafter.1
              have hs : secret = s := eq_of_beq hafter.2
              rw [hs] at hknows
              have hknows_true : st.knows speaker s = true := by
                cases hk : st.knows speaker s <;> simp_all
              exact Or.inl ⟨speaker, by rw [ha, hs], hknows_true⟩
    | deceived speaker listener secret claim =>
        have hkl := deceived_does_not_grant_knowledge st st' ce speaker listener secret claim hev hstep
        simp only [EpistemicState.knows, hkl] at hafter
        simp only [EpistemicState.knows] at hbefore
        rw [hbefore] at hafter
        cases hafter
    | speakWithDead caster corpse secret =>
        simp only [step, hev] at hstep
        split at hstep
        · cases hstep
        · split at hstep
          · cases hstep
          · split at hstep
            · cases hstep
            · rename_i hca hco hknows
              cases hstep
              simp only [EpistemicState.knows, hasKnowRecord_addKnowRecord] at hafter
              simp only [EpistemicState.knows] at hbefore
              rw [hbefore, Bool.false_or, Bool.and_eq_true] at hafter
              have ha : caster = a := eq_of_beq hafter.1
              have hs : secret = s := eq_of_beq hafter.2
              rw [hs] at hknows
              have hdead : st.life corpse = .dead := by
                cases hl : st.life corpse <;> simp_all [isDead]
              have hknows_true : st.knows corpse s = true := by
                cases hk : st.knows corpse s <;> simp_all
              exact Or.inr ⟨corpse, by rw [ha, hs], hdead, hknows_true⟩

end Epistemic
"""


def render_history_lean(chapters: Sequence[int] = ()) -> str:
    """Render `Epistemic/History.lean` concatenating approved chapter lists in ascending order."""
    ordered = sorted(set(int(ch) for ch in chapters))
    imports = ["import Epistemic.Rules"]
    expr_parts: list[str] = []
    for ch in ordered:
        imports.append(f"import Epistemic.Chapters.Ch{ch:03d}")
        expr_parts.append(f"ch{ch:03d}Events")
    events_expr = " ++ ".join(expr_parts) if expr_parts else "[]"
    header = "\n".join(imports)
    return (
        f"{header}\n\n"
        "namespace Epistemic\n\n"
        "set_option maxRecDepth 50000\n\n"
        f"def allApprovedEvents : List CitedEvent := {events_expr}\n\n"
        "theorem history_consistent : (runHistory initialState allApprovedEvents).isOk = true := by\n"
        "  decide\n\n"
        "end Epistemic\n"
    )
