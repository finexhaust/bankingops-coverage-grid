# bankingops — BankingOps Coverage Grid + Lineage Attestation Toolkit

Two artifacts: a reproducible way to derive a taxonomy of banking operational divisions from base-model
consensus (rather than from one person's assertion), and a toolkit that makes provenance claims about a
derived corpus machine-verifiable by a party who never sees the source material.

`live-run-20261019/` is the current regeneration: 25 business areas from two eligible model families, with every attempt retained. The four-vendor requirement is not met; this release is provisional. The earlier five-vendor run remains in `live-run-20260826/`.
It is **provisional** — the anchor-corroboration gate has not been satisfied. On 2026-11-04, `claude-fable-5-1` (agent) checked 31 regulatory (A1) anchors for the six ISDA-adjacent areas: 24 VERIFIED, 4 PARTIAL, 3 REFUTED. A subsequent OpenAI GPT-6 Astra Pro agent source check refuted nine further occurrences of the same incorrect citations. On 2026-11-27 an agent check of the six named 10-K filings resolved the A2 segment anchors: 59 VERIFIED, 5 PARTIAL and 25 still UNVERIFIED where the filing tables could not be reached. On 2026-11-28 a practitioner review of terminality tasks and a cost-range check against the named filings resolved the A4 seat rows of seven areas: 3 VERIFIED, 3 PARTIAL and 1 still UNVERIFIED. The ledger now contains 86 VERIFIED, 12 PARTIAL, 12 REFUTED and 181 UNVERIFIED rows. Two of the 25 areas are fully corroborated: `clearing_settlement_custody` and `repo_secfin_collateral`. The other 23 are not, so G6 still fails. See the [A2 filing check](docs/corroboration-a2-filings-2026-11-27.md) and the [A4 review](docs/corroboration-a4-review-2026-11-28.md).

Each performed ledger check is tagged with a stable ID, a division key from the pinned v0.7.0 release and a layer (agent public-source checks L3, practitioner review L5) in the [check inventory](reference/check-inventory.v1.json); the [coverage summary](reference/division-coverage-summary.v1.json) and [four-eyes-only backlog](reference/division-coverage-backlog.v1.json) are rebuilt from it (`python3 tools/build_check_inventory.py --check`). No division is four-eyes-only; 18 of 25 carry automated coverage only. The CB-DIV gate in `python3 tools/gate_conformance.py` fails closed on invalid mappings or totals and emits run evidence binding the release pin and digests. Record: [CB-DIV, 22 Dec](docs/cb-div-record-2026-12-22.md).

The grid is a model-consensus prior, not a validated map. `docs/downstream-evidence.md` records how its division keys
have been exercised by a preregistered downstream evaluation lane; those results are calibration evidence from a private
corpus (one institution, not released) and are not validation of the grid.
`docs/isda-overlap.md` records the ISDA regulatory overlap work and where the
provisional live run touches ISDA standards and governance processes. The note
does not claim validated consensus.

[Regulatory coverage by area](specs/SPEC-11-regulatory-surface.md) connects every current division to its A1 anchors, corroboration, control points and cited provisions. The [generated index](reference/regulatory-surface.v1.json) preserves open questions, including areas without a control point. Legal applicability requires a separate determination. [Regulatory precedence](specs/SPEC-12-regulatory-precedence.md) fixes how BOCG resolves a conflict between two recorded provisions at an operating date: harmonisation first, then deference across legal orders or lex superior, lex specialis, lex posterior within one — otherwise unresolved.

| Artifact | Spec | Package | CLI | Tests |
|---|---|---|---|---|
| **BankingOps Coverage Grid (BOCG)** — model-consensus taxonomy of capital-markets operational divisions, with an anchor ledger and runnable corroboration gates | `specs/SPEC-01-coverage-grid-elicitation.md` | `bocg/` | `bocg` | 280 passing |
| **Lineage Attestation Toolkit (LAT)** — span commitments, per-atom lineage classes, salted canaries, sealed holdout, buyer/examiner verification, runnable gates | `specs/SPEC-02-lineage-attestation.md` | `lat/` | `lat` | 70 passing |
| **Common semantic profile** — standards-backed meanings for existing division, function, control-point, evidence and coverage fields; explicitly stops above institution workflow | `specs/SPEC-04-common-semantic-profile.md` | `specs/common-semantic-profile.yaml` | `python3 tools/gate_conformance.py` | conformance gate |
| **Insight-construction profile** — portable Atom, Trace, Episode, institutional speech-act and adjudication definitions; definitions only, never institution instances | `specs/SPEC-05-insight-construction.md` | `specs/insight-construction-profile.yaml` | `python3 tools/gate_conformance.py` | lifecycle + rubric gates |
| **Release manifest** — content-addressed assertion of the exact public specs, semantic profile, cells and release-run artifacts consumed at runtime | `specs/bocg-release-manifest.schema.json` | release asset `bocg-release-manifest.json` | `python3 tools/build_release_manifest.py --tag <tag> --commit <sha> --output bocg-release-manifest.json` | self-hash + per-artifact hashes |
| **Task concepts + episode surface** — grouped function/task definitions with per-division provenance (machine-clustered AUTO or argued REVIEWED) and the instance-free shape that records how deep an Episode's ratified evidence binds to the grid | `specs/SPEC-08-task-concepts-and-episode-surface.md` | `reference/task-concepts.v1.json` + `reference/task-concept-rulings.yaml` + `specs/task-concepts.schema.json` + `specs/episode-surface.schema.json` | `python3 tools/build_task_concepts.py --check`; `python3 tools/episode_surface.py <surface.json>` | S8 gates |
| **Public-eval surface overlay** — likelihood-matched projection of public rubrics/benchmarks/evals onto the SPEC-08 depth ladder; front-loaded LLMAJ (frozen observable prompt + prereg) for `public_benchmark`; division roll-up of saturation vs admitted voids | `specs/SPEC-09-public-eval-surface-overlay.md` | `reference/public-eval-inventory.v1.yaml` + `reference/public-eval-surface-map.v1.json` + `reference/public-eval-llmaj-prereg.v1.json` + `reference/public-eval-llmaj-ledger.v1.json` + schemas + `specs/prompts/public-eval-llmaj-judge.v1.txt` + `specs/rubrics/public-eval-mapping.yaml` | `python3 tools/public_eval_overlay.py check`; `python3 tools/public_eval_llmaj.py check` | S9 gates |
| **Compliance scenario** — replayable, manifest-pinned contract that composes a control-point cell, terminality task, input state, oracle and expected verdict | `specs/SPEC-07-replayable-compliance-scenario.md` + `specs/SPEC-07-compliance-scenario.md` | `specs/replayable-compliance-scenario.schema.json` + `specs/compliance-scenario.schema.json` + `specs/fixtures/compliance-scenario-synthetic.json` | `python3 tools/gate_conformance.py` | S7 gate |

The benchmark that sits in the seller's own cell is the **PB-Ops Eval**; it is deliberately *not* referenced anywhere in the BOCG elicitation assets (invariant I2, gate G1).

## Current generation: v0.7.0

### Financial-work context (proposed extension)

[SPEC-10](specs/SPEC-10-financial-work-context.md) widens BOCG's reference model
with a shared institutional-finance root, five proposed domains, nine
optional capability descriptors and cross-cutting concerns. The [context catalogue](reference/financial-work-context.v1.json)
records corporate actions as an owner-ruled concern spanning existing
divisions, not as a standalone area, and retains all 48 distinct area keys
across the historical 42-area and current 25-area generations, including
historical-only M&A. It preserves each source binding; absence from a later
run never silently retires an area. The context is a model-assisted proposal
over public definitions, not an independently elicited or adjudicated result.
It contains no corpus or benchmark placement.
Run `python3 tools/build_financial_work_context.py --resolve ma_advisory`
to see the contextual parents and retained bindings. Contextual proximity does
not establish comparable task difficulty or coverage. No tests or model calls
are involved in building the context catalogue.

### Taxonomy generation

The [19 October run](live-run-20261019/README.md) uses current provider models,
retains transport and quota failures, and links the frozen prompts, model lists,
roles and seat-cost claims. Only two families meet the three-valid-sample rule;
G10 is not met. G6 is not met: the current ledger has 24 A1 anchors VERIFIED,
4 PARTIAL and 12 REFUTED, and 59 A2 filing anchors VERIFIED and 5 PARTIAL. The
other 101 A1 anchors, 25 A2 filings, all 36 A3 market-size claims and 19 A4
seat claims remain UNVERIFIED; 3 A4 seat claims are VERIFIED and 3 PARTIAL.
Aliases and task concepts have no human review. Public-eval overlays retain
historical catalogue bindings and do not describe this new release's coverage.
The generation gates were executed on 2026-11-04: G1–G5 and G7–G9 passed;
G6 and G10 failed. G9 now carries the recorded eligibility policy into replay
and reproduces both matrix artifacts. The [report](live-run-20261019/gates_report.json)
contains the executed evidence; passing software checks do not satisfy the
remaining generation gates. The authoritative content-addressed manifest is
the GitHub release asset; an embedded manifest cannot name its own future commit.

## Operating reference contract — v0.4.0

[ SPEC-06 ](specs/SPEC-06-operating-reference.md) adds a stable reference catalogue
and a schema for consumer-owned desk/business-unit registers. Public definitions
are derived from the existing grid; named units, configurations and evidence stay
with the consuming institution. The release manifest pins the contract, schema
and catalogue so downstream products can verify dependency upgrades.

## Task concepts and episode surface — v0.6.0

[ SPEC-08 ](specs/SPEC-08-task-concepts-and-episode-surface.md) groups the released
function and task labels into concepts one division at a time and states, per
division, whether the grouping was machine-clustered (`AUTO`, unread) or argued
under a named ruling (`REVIEWED`). In v0.6.0 one division is reviewed
(prime brokerage and client financing: two argued task merges and one argued
function merge, 23 aliases) and 41 are machine-clustered. The catalogue, matrix
and cells are unchanged. The episode surface is the consumer-owned shape for
recording which concepts, released tasks and control points one Episode touches
and how deep its ratified evidence goes; candidates never raise that depth.

## Public-eval surface overlay — SPEC-09

[ SPEC-09 ](specs/SPEC-09-public-eval-surface-overlay.md) supplements the grid with
a public rubric/benchmark/eval overlay likelihood-matched to the SPEC-08 depth
ladder. Only third-party public eval inventory classes paint; BOCG cell citations
and own rubrics do not. Capital-markets / IB public benches (Mercor APEX,
Rogo Big Finance Bench, Handshake BankerToolBench) are inventoried only;
`public_benchmark` paint requires front-loaded LLMAJ — an observable frozen
prompt and prereg pack (`reference/public-eval-llmaj-prereg.v1.json`) with
primary + sensitivity intersection-union — so neither relative public-eval
saturation nor seller own coverage can be steered. A derived division roll-up
reports saturation vs voids. Voids are admitted BOCG surface without painted
public-eval touch — not elicited competency gaps (I7). Presentation style is
left to consumers.

## Tags (for search)
BankingOps Coverage Grid, PB-Ops Eval, FinExhaust, BankingEnv, model consensus taxonomy, benchmark ceiling, frontier saturation, sealed holdout, rubric design, capital markets eval gap, seat-cost filter, terminality test, corroboration ledger, lineage attestation, span commitment, salted canary, pseudonymisation, clean room, buyer-counsel attestation, runnable gates, provenance manifest.

## Quickstart (Python ≥ 3.11)

```bash
pip install -e bocg -e lat pytest
(cd bocg && pytest -q) && (cd lat && pytest -q)
```

BOCG fixture-mode end-to-end (no API keys, no network):
```bash
cd bocg && F=tests/fixtures
bocg run --fixtures $F --panel $F/panel-fixtures.yaml -w work
bocg normalise --aliases $F/aliases.yaml -w work && bocg matrix -w work
bocg corroborate --ledger $F/corroboration_all_verified.csv -w work
bocg grid -w work && bocg coverage --own-cell $F/own_cell.json -w work
bocg gate all -w work && bocg bundle -w work
```
Live mode: copy `bocg/examples/panel.yaml`, set provider API keys in env, drop `--fixtures`. Run ALL models before any human reads any response (§4 ORDER); author `aliases.yaml` only after runs complete (§5.2).

LAT end-to-end on synthetic fixtures:
```bash
mkdir demo && cd demo && export LAT_VAULT_KEY_FILE=$PWD/vault.key
lat fixtures generate -w . --n-docs 12 --seed 1
lat vault init -w . && lat manifest build -w . && lat redact -w . --mode pseudonymise
lat lineage build -w . && lat ratios -w .
lat canary register -w . --package-id P001 --recipient buyer-acme && lat holdout commit -w .
lat package build -w . --package-id P001 --recipient buyer-acme     # runs gates G1–G9
lat verify --mode buyer --package pkg-P001                           # V1–V7, no vault needed
lat keygen --out examiner.key
lat verify --mode examiner --package pkg-P001 --vault vault --sample 50 --seed 7 --examiner-key examiner.key --gazetteers gazetteers
```
Point LAT at the real corpus by replacing `lat fixtures generate` with your own `docs/` + `gazetteers/`; import the existing BTC-anchored hash set with `lat manifest build --import-v0 <hashes.txt>`.

## Conformance gates: check-in, CI and release (#103)

The registered gates in `tools/gate_conformance.py` run in three places with
the same code: at check-in (pre-commit), on every push and pull request (CI),
and before publication (`tools/gate_conformance.py` on the target commit in
the Release workflow).

```bash
pip install 'jsonschema[format-nongpl]' PyYAML   # gate dependencies
python3 tools/gate_conformance.py                # all gates (validation, release)
python3 tools/gate_conformance.py --list-gates    # registered gate IDs, JSON
python3 tools/gate_conformance.py --only CB-DIV  # exactly these gates
```

Check-in enforcement (install once per checkout):

```bash
pip install pre-commit && pre-commit install
```

The hook (`tools/pre_commit_gates.py`, wired by `.pre-commit-config.yaml`)
runs the gates that apply to the changed files — e.g. `cells/*.json` runs the
S3 cell gates, `CONFORMANCE.md` runs S3-G4, the check inventory and coverage
summary run CB-DIV, `tools/gate_conformance.py` itself byte-compiles and runs
the aggregate. A rejection lists the gate ID, the invariant, up to 50
offending item IDs and the total/checked/failed counts.

In CI (`.github/workflows/gates.yml`, no path filters) every registered gate
runs as its own `gate/<ID>` check. `gate/presence` then fails unless every
registered gate has a green check run for the current head revision —
missing, skipped, cancelled, neutral, stale or failed results all fail.
`gate/pr-corrections` requires every CHANGES_REQUESTED review and resolved
review thread on a PR to be mapped to a control ID and a layer
(L1 structure, L2 reconciliation, L3 controls, L4 rubric, L5 human review)
under `## Corrections and layers` in the PR body:

```
## Corrections and layers

- review <REVIEW-ID>: control S3-G1, layer L1 structure
- thread <THREAD-ID>: control CB-DIV, layer L3 controls
```

A gate override is named, off by default and limited to one run: declare it
in the PR body under `## Overrides`, bound to one head revision — the gate
must still run and fail for that head; `gate/presence` then reports it as
OVERRIDDEN with attribution and reason, never as PASS, and it never covers a
missing, skipped, cancelled or neutral check. (For a local single execution,
CB-DIV keeps `--override-reason` + `--override-by`.)

```
## Overrides

- gate: S3-G1
  head: <full 40-character SHA the override applies to>
  by: <who accepted the risk>
  reason: <why>
```

The owner settings for `main` — required checks (every `gate/<ID>`,
`gate/presence`, `gate/pr-corrections`, the catalogue/concepts reproduction
jobs and both test suites), up-to-date branches, stale-approval dismissal,
last-push approval, administrators included, no bypass, direct pushes, force
pushes or deletion — are recorded with the exact API payload in
`docs/owner-settings.md`.

## Known deviations from spec (documented in each package README)
- BOCG: the frozen prompt's own negative instructions contain "under-served"; an explicit allowlist of those sentences is stripped before G1/G8 scanning (otherwise the spec's own prompt could never pass its own gate).
- LAT: OpenTimestamps anchoring is a stub (interface only, no network); canary "field-ordering" carrier not implemented (canonical JSON would erase it); NER is a rule/gazetteer baseline behind a pluggable `Detector` protocol.

## What LAT proves / does not prove
Proves: integrity vs anchored manifest, delta-only-at-committed-positions, per-atom lineage class + ratios, canary recipient recovery, holdout commitment. Does **not** prove: semantic safety of kept text, correctness of doctrine, or absence of re-identification via operational detail (flagged heuristically by the residual scan, never claimed).
