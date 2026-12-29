# Mode 4 — Build-instructions file (on request only)

When the user asks for "instructions for the AI on how to build the project"
(or similar), generate a single document that an implementing agent can follow
to actually build the system described by the distilled specs.

This is **generated on request**, not automatically after every distill/update.
It needs a distilled set: if there is none yet, say so and run Distill first.
Do not re-extract the sources for it.
It is derived entirely from the spec files — it adds no new requirements, only
reorganizes the specs into a build-oriented plan and points back to them.

## What it is (and isn't)

- It **is** an implementation playbook: what to build, in what order, with
  pointers into the spec files for the exact details.
- It is **not** a re-statement of every schema. Don't duplicate the specs —
  reference them (`see 05_TICKETING §6.4`). The implementer reads the spec
  file when they reach that step. This keeps it lean and keeps a single source
  of truth.

## Suggested structure

Adapt to the project; match the source language. Save as
`<distilled-folder>/BUILD_<PROJECT>.txt` (or a name the user prefers).

```
================================================================================
 <PROJECT> — IMPLEMENTATION GUIDE FOR THE AI
================================================================================
 Derived from the spec files in <distilled-folder>/. Build in the order below;
 open the cited spec file (NN §x) for exact schemas/fields/rules.
================================================================================

 0. CONTEXT & STACK
    - What the system is, target platform/runtime, top-level components.
    - Any stack assumptions the specs imply (cite them). If the stack is not
      specified anywhere, say so explicitly — do not invent it.
    - If the USER names a target stack (e.g. "build it in Unity / Flutter /
      Rails"), tailor the whole guide to it: map each module to that stack's
      idioms, and map each external integration (§6) to a concrete library/SDK
      for that stack. If the chosen stack is an unusual fit for the product
      (e.g. a game engine for a 2D content/social app), don't silently comply or
      silently object — follow the instruction but record the fit risk and any
      platform limits as stack-specific open questions in §8.

 1. BUILD ORDER (dependency-sorted)
    A short ordered list: data models -> networking/clients -> runtime systems
    -> UI -> integrations -> build/deploy -> tests. Each item links to the spec.

 2. DATA MODELS
    Entities to implement, each pointing at its canonical schema in the specs.
    (e.g. "Ticket -> 03_DATA_MODEL §4.1")

 3. APIs / NETWORKING
    Routes, methods, auth, request/response shapes -> cite the spec sections.

 4. RUNTIME SYSTEMS
    The behavioural/runtime pieces (loaders, factories, event systems, etc.).

 5. CROSS-CUTTING
    Localization, accessibility, profiles, versioning/caching — whatever the
    specs define as cross-cutting.

 6. INTEGRATIONS / EXTERNAL
    Third-party SDKs, external content pipelines, devices.

 7. BUILD, DEPLOY, TEST
    How it ships and how it is verified, per the specs.

 8. OPEN QUESTIONS
    Pull every PENDING conflict from 01's conflicts table here, so the
    implementer knows what is not yet settled and what hypothesis the specs
    assume meanwhile.
================================================================================
```

## Rules

- Every build step cites the spec file (and section) that defines its details —
  no orphan instructions.
- Carry forward unresolved conflicts into "OPEN QUESTIONS" so they are not
  silently implemented one way.
- Don't invent requirements, stacks, or libraries that the specs don't state. If
  something needed to build is genuinely unspecified, list it as an open
  question rather than guessing.
- Keep it an index-with-order, not a copy of the specs. Token efficiency still
  applies.
