# Release changes

## Unreleased

- Financial-work context 0.3.0 (draft). Owner direction of 29 Dec 2026 recasts
  `corporate_actions` as a cross-cutting concern spanning equity, debt and
  corporate governance, not a standalone division. The 21 Dec 2026 owner-ruled
  area remains recorded under `superseded_rulings`. The concern maps onto
  existing current and historical divisions and links the six corporate-action
  control-point cells without changing their division keys. Proposed concerns
  `client_onboarding_kyc` and `reference_static_data` use the same concept and
  are labelled PROPOSED, not model consensus. A consumer placement stays on
  `division_key` and may tag `cross_cutting_concern` and `facet`. The frozen
  prompt, stored runs, matrix, tiers and anchors are unchanged.

## v0.8.8 - 2026-12-22

- SPEC-11 regulatory coverage by operating area. Every current BOCG area is
  bound to dated provision evidence; gaps stay recorded rather than filled
  from a neighbouring area. Artifacts:
  `specs/SPEC-11-regulatory-surface.md`,
  `specs/regulatory-surface.schema.json`,
  `reference/regulatory-surface.v1.json`,
  `reference/regulatory-interpretations.v1.json`. The release manifest pins
  the surface, its builder and those sources.
- CB-DIV check inventory (22 Dec). Every performed check in the ledger is
  tagged with a stable ID, a division key from the pinned v0.7.0 release and
  a layer (agent public-source checks L3, practitioner review L5): 136 checks
  across the 25 divisions, 129 L3 and 7 L5. No division is four-eyes-only, so
  the cheaper-control backlog is empty; 18 divisions carry automated coverage
  only and no four-eyes review. The CB-DIV gate in `tools/gate_conformance.py`
  fails closed on invalid mappings, inconsistent totals, missing evidence,
  unreadable inputs or timeouts, and emits run evidence binding the release
  pin, digests, status and duration. Artifacts:
  `reference/check-inventory.v1.json`,
  `reference/division-coverage-summary.v1.json`,
  `reference/division-coverage-backlog.v1.json`. The release manifest now
  pins those artifacts and `tools/build_check_inventory.py`, and refuses a
  stale inventory. Record: `docs/cb-div-record-2026-12-22.md`.
- Gates enforced at check-in and on every pull request to main (#103). The 41
  registered gate IDs in `tools/gate_conformance.py` (S3-G1..S5-G10, S7-G1..G7,
  S8-G1..G4, S9-G1..G7, S10-G1, CB-DIV) are individually runnable with
  `--only <ID>` and listed by `--list-gates`; the zero-argument aggregate run
  (validation, release) is unchanged. `.github/workflows/gates.yml` runs each
  registered gate as its own `gate/<ID>` check with no path filters, then
  `gate/presence` fails unless every registered gate has a green check run
  for the current head (missing, skipped, cancelled, neutral, stale or failed
  all fail) and `gate/pr-corrections` requires every CHANGES_REQUESTED review
  and resolved review thread to be mapped to a control ID and layer under
  'Corrections and layers' in the PR body. `.pre-commit-config.yaml` +
  `tools/pre_commit_gates.py` run the applicable registered gates on changed
  files at check-in (same validators), reporting gate ID, invariant, first 50
  item IDs and total/checked/failed counts. Overrides are named, off by
  default and single-run: PR-body declarations validated by `gate/presence`
  (reported OVERRIDDEN with attribution and reason, never PASS), plus the
  existing CB-DIV CLI flags. Branch protection for main is recorded in
  `docs/owner-settings.md`; drill evidence in
  `docs/gate-enforcement-record-2026-12-22.md`.
- BOCG generation hardening (#113, #114). Validator fingerprinting is
  embedded in `gates_report.json` and `grid.json`; saved runs can be
  rescored for gate and admission flips; G11 runs in-memory negative probes
  for gate integrity. Panel runs record `Assessment.valid`; `matrix.json`
  emits per-vendor pass^k and inter-vendor kappa; ledger rows project to
  fail-closed binary corroboration guardrails; coverage outputs surface the
  stability and kappa metrics.
- LAT G9 holdout budget, rotation and readout parity (#112). Holdout
  commitments track sequential gate uses, fail closed when the budget is
  exhausted or the readout config does not match, and reject promotion
  manifests that reuse a companion anchor set as the accept/reject gate.
- Against v0.8.7 the manifest grows from 392 to 401 artifacts, pinning the
  SPEC-11 surface and the CB-DIV inventory. G6 and G10 still fail. The
  October run remains the taxonomy source.

## v0.8.7 - 2026-11-30

- Publishes eight proposed regulatory coverage cells: corporate-action
  records, custody-position reconciliation, dividend entitlement, payment
  approval, redress scope, valuation input control, FINRA duplicate-trade
  report correction, and U.S. dividend-withholding rate control. Each cell
  remains PROPOSED. The citation set is agent-sourced and the regulatory
  mappings are provisional. The release manifest binds the eight cells and
  the accompanying proposal index, provisional citations and draft manifest.

- Financial-work context 0.2.0 (draft). `corporate_actions` is added as an area
  by owner ruling of 21 Dec 2026, marked `model_consensus: false`, with no
  snapshot binding. A consumer placement may now state the product its subject
  concerns. The matrix, tiers, anchors, control points and gates are unchanged.

- `tools/count_stored_run_mentions.py` counts where the stored responses of
  26 Aug, 19 Oct and 10 Nov mention a function: admitted division titles, seat
  functions, terminality tasks and rejected candidates. No model call. The
  `corporate_actions` ruling now cites that count. On 19 Oct, the current
  taxonomy source, no eligible model mentions corporate actions at any level.

- SPEC-01 section 11 proposes amendment v0.2 (draft, not in force): seat cost
  is recorded and no longer rejects a division, and every division lists its
  functions. Draft prompt at `specs/prompts/elicitation.v2-draft.txt`. Prompt
  `efd90b74`, its assets and every stored run are unchanged.

- A4 practitioner review of the `live-run-20261019` ledger (28 Nov). The owner
  judged the terminality tasks of seven areas as the named practitioner
  reviewer; an agent checked each claimed cost range against the filing it
  names. Three A4 rows are VERIFIED, three PARTIAL and one stays UNVERIFIED.
  `clearing_settlement_custody` and `repo_secfin_collateral` are the first
  fully corroborated areas. Ledger totals: 86 VERIFIED, 12 PARTIAL, 12
  REFUTED, 181 UNVERIFIED. G6 still fails for the other 23 areas. Record:
  `docs/corroboration-a4-review-2026-11-28.md`.
- A2 filing check of the `live-run-20261019` ledger (27 Nov). The 89 A2 segment
  rows cite six 10-K filings; an agent matched each printed line-item label.
  59 rows are VERIFIED, 5 PARTIAL (different printed form) and 25 remain
  UNVERIFIED where the segment tables could not be reached; no row is refuted
  on a failed retrieval. Ledger totals: 83 VERIFIED, 9 PARTIAL, 12 REFUTED,
  187 UNVERIFIED. Summary, grid and run summary are rebuilt from the ledger;
  the 4 Nov gate report is unchanged and G6 still fails. Record:
  `docs/corroboration-a2-filings-2026-11-27.md`.
- The 10 Nov live run is processed with owner approval
  (`live-run-20261110/processing-status.json`). Eligibility leaves two
  families (deepseek-v4.1-flash and gpt-6-astra); G1-G5 and G7-G9 pass, G6 and
  G10 fail. Aliases remain an unreviewed identity draft, so its 54 division
  keys are not comparable with the 25 areas of the taxonomy source, which stays
  `live-run-20261019`.

## v0.8.6 - 2026-11-22

- Worked-sample revision R3 is published. `WORKED-SAMPLE.md` records the
  withdrawal of R2 (which marked DTC open on 25 May 2026, a market holiday)
  and points at `reference/worked-samples/fm-pb-0417-r3.json`. S5-G6 checks
  the dated settlement and cutoff events of every published worked sample
  against the sourced, year-bound business calendars in
  `reference/business-calendars.v1.json`; the withdrawn R2 date stays in
  `specs/fixtures/worked-sample-r2-withdrawn.json` as a regression fixture.
  The insight-construction schema also supports partial temporal values and
  their ordering.
- The operating-unit-register contract moves to 1.1.0 and the operating
  references are regenerated. The register schema adds `role_holdings`,
  `reporting_relations` and `regulated_function_correspondences`; the
  synthetic fixture aligns with the new required collections and contract
  version.
- Episode surfaces validate against pinned taxonomy releases.
  `tools/episode_surface.py` resolves the exact tag and manifest digest
  through `tools/release_snapshots.py`, derives the taxonomy run from the
  pinned catalogue, and validates identifiers, membership, cell status and
  depth against verified artifacts of that release only. New surfaces name
  `taxonomy_run`; legacy v1 pins are preserved; `--current` is the explicit
  checkout-only mode. The v0.7.0 release joins the offline snapshot archive:
  its manifest is the published asset, all 150 manifest artifacts verified
  against release commit `06284f0`, with the validator-used subset retained.
  In pinned mode the concept-digest comparison applies to v2 release
  bindings (surfaces declaring `taxonomy_run`); the synthetic fixture's
  digest tracks the checkout and its manifest pin is illustrative.
- The release manifest states cell and concept review status: a CURATED cell
  keeps `control-point-cell`, PROPOSED becomes `proposed-control-point-cell`
  and RETIRED becomes `retired-control-point-cell`. All 18 cells currently
  record PROPOSED.
- Insight-construction and SPEC-07 contracts are aligned: the
  assertion-status vocabulary is enforced on ObservationAtoms, verdict and
  atom schema validation move together, and the SPEC-07 scenario and ledger
  schemas gate their fixtures.
- Task-concept rulings expose archived ruling survival: the concept builder
  reports archived rulings whose kind and label match a current concept, and
  the rulings history is pinned in the manifest.
- The public-eval observatory pins companion release-audit evidence (the
  cleanroom-eval companion stays at 2.1.3) and the Ficta Meridian observatory
  data syncs atomically through the common Meridian seed renderer.
- The November live run is recorded as unprocessed pending approval
  (`live-run-20261110/processing-status.json`).
- Gate and release hardening: the taxonomy-source run summary is gated
  against its gate report and ledger (#72), admission reads the
  post-corroboration tier in `grid.json` (#76), S3-G4 fails in both
  directions at the committed row count and S3-G3 scans the pinned set
  (#75), the gate success line states the pinned cell's status (#71), the
  pack generator relies on the consumer's release guard alone (#85), and the
  release workflow runs the conformance gates on the target commit before
  publishing under the finexhaust organisation identity.
- Gate conformance is restored after the R056-R068 decruft series deleted
  documents still pinned by the release manifest: the stale pin is removed,
  the synthetic fixtures follow the current schemas, and the v0.7.0 snapshot
  and digest-check scoping land as above.
- Against v0.8.5 the manifest grows from 349 to 374 artifacts; the snapshot
  archive contributes the v0.7.0 retained set as historical release
  evidence.

## v0.8.5 - 2026-11-19

- Re-pin the cleanroom-eval companion from 2.1.2 to **2.1.3** (GitHub Release
  v2.1.3, commit `3e27d59`). 2.1.3 changes no code path, no case and no grading
  rule: cleanroom-eval is now the only public BankingEnv repository, and the
  former `bankingenv` repository is archived and points to it. The dataset
  stays 3.1. `reference/cleanroom-eval-companion.v1.json`, the observatory
  version check in `tools/public_eval_observatory.py`, the regenerated
  `reference/public-eval-observatory.v1.json`, the Ficta Meridian fallback pin
  and seed, the Meridian README and the cross-product sync page move together.
  The four LLMAJ cases and their `paint_eligible: false` outcomes are
  unchanged; only the cleanroom fields and the observatory digest move.
- `WORKED-SAMPLE.md` is withdrawn (18 November): task FM-PB-0417-R2 marked DTC
  open on 25 May 2026 in its settlement calendar, which is wrong. The file now
  holds the withdrawal notice; revision R3 is unsealed and unpublished. The
  release manifest pins the notice in place of the v0.8.3 and v0.8.4 sample.

## v0.8.4 - 2026-11-18

- The release manifest now pins every recorded run and the worked sample.
  `tools/build_release_manifest.py` adds the evidence files of every
  `live-run-*` directory (the same suffix filter as the current run) as
  `generation-evidence`, and `WORKED-SAMPLE.md` as `documentation`. Roles
  already assigned (the current run's named artifacts, verified historical
  snapshots) are kept. Against v0.8.3 the manifest grows from 203 to 349
  artifacts: 86 from `live-run-20261110`, 39 from `live-run-20260826`, 20 from
  `live-run-public-eval-llmaj` and the worked sample; no existing entry is
  removed or changed. An empty lock file and a `.gitignore` stay outside it.
- The v0.8.3 release notes said its manifest pinned all artifacts; it did not
  include `live-run-20261110/` or `WORKED-SAMPLE.md`, which were fixed only by
  the tagged commit. v0.8.4 is the first release whose manifest covers them.
- New test `bocg/tests/test_release_manifest_coverage.py` checks that every
  tracked run evidence file and the worked sample are pinned with matching
  digests.
- No taxonomy, ledger or gate result changes; the cleanroom-eval companion pin
  stays at 2.1.2.

## v0.8.3 - 2026-11-18

- Add the 10 November 2026 live division-decomposition panel run under
  `live-run-20261110/` (#56): frozen prompt and schema, panel and provider
  model listings, every raw response, retry and attempt history, the
  generation receipt and normalised results, alongside the earlier runs. Of
  eight requested models, five produced three schema-valid responses (DeepSeek
  V4.1 Flash, Gemma 4 31B, GPT-6 Astra, Kimi K3, MiMo V2.6 Pro), Qwen 3.8 27B
  produced two, and DeepSeek Flash and GLM 5.3 produced none; failures are kept
  in the attempt history. Applying SPEC-01's order rule leaves only DeepSeek
  V4.1 Flash and GPT-6 Astra with three valid samples; Kimi K3 and Qwen 3.8 27B
  have two each, and the other four models have none. The run is recorded as
  evidence only: the catalogue,
  matrices, ledger and gate results are not rebuilt from it in this release,
  and G6 and G10 still fail (#45).
- Add `WORKED-SAMPLE.md` (#55): one demonstration finance-operations task shown
  in full (situation, document set, rubric, declared-answer fields and monetary
  effect) with its verifier outline. The answer key, reference answer and
  check values stay sealed. It is a sample, not a result, and its reviews are
  pending.
- The cleanroom-eval companion pin is unchanged at 2.1.2 (`v2.1.2`, commit
  `8bbf6e0`).

## v0.8.2 - 2026-11-10

- Re-pin the cleanroom-eval companion from 2.1.1 to **2.1.2** (GitHub Release
  v2.1.2, commit `8bbf6e0`). 2.1.2 changes no case and no grading rule: OpenAI
  endpoints receive `max_completion_tokens`, the free-run retry path reads
  `Retry-After` correctly, and a failed release-audit gate can no longer map to
  a pass state. The dataset stays 3.1. `reference/cleanroom-eval-companion.v1.json`,
  the observatory version check in `tools/public_eval_observatory.py`, the
  regenerated `reference/public-eval-observatory.v1.json` and the Ficta Meridian
  fallback pin and seed move together. The four LLMAJ cases and their
  `paint_eligible: false` outcomes are unchanged; only the cleanroom fields and
  the observatory digest move.

## v0.8.1 — 2026-11-07

- Re-pin the cleanroom-eval companion from 2.1.0 to **2.1.1** (GitHub Release
  v2.1.1, commit `74c5e3b`). 2.1.1 changes no code path and no case: it
  corrects `banking_v3.__version__`, which 2.1.0 shipped as "2.0.0", and the
  dataset stays 3.1. `reference/cleanroom-eval-companion.v1.json`, the
  observatory version check in `tools/public_eval_observatory.py`, the
  regenerated `reference/public-eval-observatory.v1.json` (S9-G6 passes) and
  the Ficta Meridian fallback pin and seed move together. The four LLMAJ cases
  and their `paint_eligible: false` outcomes are unchanged; only the cleanroom
  fields and the observatory digest move.
- Add a manually run release workflow (`.github/workflows/release.yml`) that
  tags a commit on main, builds and attaches `bocg-release-manifest.json`, and
  publishes the GitHub release. v0.8.1 is the first release cut with it.

## v0.8.0 — 2026-11-06

- Re-pin the cleanroom-eval companion from 1.2.0 to **2.1.0** (GitHub Release
  v2.1.0, commit `11f6640`, BankingEnv runtime 2.1 with document-grounded
  dataset 3.1). `reference/cleanroom-eval-companion.v1.json`, the observatory
  version check in `tools/public_eval_observatory.py`, the regenerated
  `reference/public-eval-observatory.v1.json` (S9-G6 passes) and the Ficta
  Meridian fallback pin and seed move together. The four LLMAJ cases and
  their `paint_eligible: false` outcomes are unchanged; only the cleanroom
  fields and the observatory digest move.
- SPEC-10 financial-work context 0.1.1 (PROPOSED): the display label of area
  `repo_secfin_collateral` reads "repo, securities finance and collateral"
  instead of the abbreviated "repo secfin collateral". The division key,
  reference ID, placement, domain links, snapshot bindings and every other
  area are unchanged; only the label, version and digests move.
- Corroboration ledger `live-run-20261019/corroboration.csv`: `claude-fable-5-1`
  (agent) checked the 31 A1 regulatory anchors of the six ISDA-adjacent areas against source (eCFR point-in-time
  2026-10-29, EU Publications Office Cellar OJ texts, FINRA, BIS, Cornell LII for 7 U.S.C.
  § 2). 24 VERIFIED, 4 PARTIAL, 3 REFUTED (17 CFR 23.494 does not exist; 17 CFR 1.33 does
  not govern swap dealer registration; MiFIR Art. 27 is reference data, not best
  execution). A subsequent OpenAI GPT-6 Astra Pro agent check against primary
  sources refuted nine additional occurrences of these incorrect citations and
  corrected two PARTIAL EMIR Article 39 notes without upgrading their status.
  Ledger totals: 24 VERIFIED, 4 PARTIAL, 12 REFUTED, 251 UNVERIFIED. Summary and
  grid rebuilt; no division is fully corroborated and G6 still fails (#45).
  The generation gate suite was executed on 2026-11-04; the report records
  G1–G5/G7–G9 PASS and G6/G10 FAIL after the companion G9 repair carries the
  recorded eligibility policy into replay and checks both matrix artifacts.
- Repair provenance validation: resolve historical overlays and scenario pins
  through verified offline snapshots of the published v0.6.2 and v0.6.3
  manifests. Check historical denominators and every identifier against the
  pinned release; reject control-point paint, malformed manifests, unknown
  pins and altered artifacts. Preserve the existing 42/1/41 overlay unchanged.
- Validate each cell history key against its named taxonomy matrix. Record the
  original `post_trade_settlement` binding explicitly as UNADMITTED; it was an
  erroneous historical binding, not a division retired by regeneration.
- Fix G9 replay to carry the frozen exclusions policy and verify both matrix
  CSV and JSON. The October matrix reproduces exactly; generation evidence,
  model eligibility and admission outcomes are unchanged.
- Add PROPOSED cell `cp_isda_curve_input_completeness` under `market_risk_management`:
  the ISDA standard curve set required by a scheduled risk batch is complete and
  sourced before the batch runs (ISDA CDS Standard Model; Basel Framework MAR31;
  BCBS d457). Gives the FinExhaust ISDA curve replay a published cell to pin
  (#44).
- Re-bind control-point cells to the 2026-10-19 taxonomy (`live-run-20261019`):
  - Eleven cells named division keys absent from the regenerated matrix
    (`collateral_margin_management`, `regulatory_transaction_reporting`,
    `client_lifecycle_kyc`); a twelfth carried the previously unadmitted
    `post_trade_settlement` binding. Each is re-bound to the nearest
    admitted key and keeps its prior binding in a new optional
    `division_key_history` field (key, run, date, reason).
  - Add SPEC-03 invariant S3-I7 ADMITTED_KEY_BOUND and gate S3-G5: a non-RETIRED
    cell must name a key in the matrix of the run selected by
    `reference/taxonomy-source.json`. Previously a stale key passed every gate
    because only CURATED cells are checked by the catalogue builder.
  - Update the derivatives documentation vocabulary gap and `docs/isda-overlap.md`
    for the regenerated taxonomy. No cell content, citation or status changed.
- Add SPEC-10 financial-work context 0.1.0 (PROPOSED): five parent domains,
  nine optional capability descriptors, 48 retained area keys across the two
  public taxonomy generations, source hashes and an optional consumer sidecar.
  Context is distinct from coverage; no task admission rule or new evidence
  promotion is introduced. Existing division/function/task/control-point IDs,
  public benchmark rulings and source catalogues remain unchanged.
- Extend common semantics to profile 0.5.0 and include the context artifacts,
  builder and source matrices in release manifests. No tests, gate suites,
  fresh model calls or independent adjudication were run for this extension.

## v0.7.0 — 2026-10-19

Recorded from the published v0.7.0 release notes; this entry was missing
from the changelog when v0.7.0 was tagged.

- Fresh 19 October 2026 generation (`live-run-20261019`) with frozen prompts,
  provider model listings and every response, retry and failure retained.
- 25 business areas, 48 role concepts, 180 task concepts. DeepSeek V4.1 Flash
  and Qwen 3.8 27B each supplied three valid samples. Only two of the required
  four independent vendors qualified, so G10 is not met. Kimi and MiMo had
  field-order violations, GLM had transport failures and OpenAI credit was
  exhausted. All 291 external anchor and seat-cost rows remained UNVERIFIED
  (G6). Aliases and task concepts are provisional, with no human review.
- An explicit eligible-model policy excludes failed or partial families from
  agreement denominators and seat pools while keeping every attempted-model
  column and receipt. Earlier evaluations and human rulings keep their
  historical bindings.
- The release manifest pins the release commit (`06284f0`) and all artifacts.
  No tests or gate suites were run for the release.

## v0.6.3 — 2026-10-17

- Meridian-facing public-eval observatory + cleanroom companion pin:
  - `reference/cleanroom-eval-companion.v1.json` pins cleanroom-eval **1.2.0**
    (`github_release_published` on `d01e56e35dd1…`).
  - `reference/public-eval-observatory.v1.json` projects LLMAJ live outcomes
    (Mercor / Rogo / BankerToolBench empty-intersection → `paint_eligible: false`)
    plus overlay paint rows for Lab consumers.
  - S9-G6 gate; `integrations/ficta-meridian/` Finexhaust apply pack
    (`apply-to-finexhaust.sh`, patched generator, Lab UI, footer version pin).
  - Catalogue / matrix / cells / task-concepts remain byte-compatible with v0.6.2.

## v0.6.2 — 2026-09-25

- SPEC-09 public-eval LLMAJ purity: front-loaded prereg + observable frozen prompt:
  - Lock prompt, rubric, inventory/catalogue digests, band weights, call settings
    and non-influence rules in `reference/public-eval-llmaj-prereg.v1.json`
    (`prereg_sha256` `dfcc901848f8…`).
  - Forbid owner-authored PENDING/PROPOSED `public_benchmark` rows and per-artifact
    prompt variants (would steer relative saturation or seller own coverage).
  - Live primary+sensitivity run under the locked prereg
    (`live-run-public-eval-llmaj/dfcc901848f8/`): four public_benchmark cards
    (Mercor Apex1 IB, Mercor Apex Agents, Rogo Big Finance Bench, Handshake
    BankerToolBench). Exact mapping-key intersection was empty on every card;
    ledger records four `paint_eligible: false` cases; no `public_benchmark`
    QUALIFIED paint promoted. Harvey LAB peer-shape L1 seed remains the only paint.

## v0.6.1 — 2026-09-25

- SPEC-09 public-eval surface overlay (correct paint scope):
  - Inventory is public peers / public rubrics-benchmarks-evals only; BOCG
    control-point citations and own rubrics do not paint saturation.
  - Likelihood-matched map (`L1`–`L3`) onto the SPEC-08 depth ladder; derived
    `division_rollup` for saturation vs voids (no presentation-standard artifact).
  - S9 gates; CONFORMANCE.md row 19; release-manifest binding.
- Catalogue, matrix, cells and task concepts remain byte-compatible with v0.6.0
  for evidence bindings; overlay is a supplement.

## v0.6.0 — 2026-09-24

- Add SPEC-08 task concepts and episode surface:
  - Group the released function and task definitions into concepts, one
    division at a time, with per-division provenance. `AUTO` divisions are
    machine-clustered by a deterministic, parameter-hashed method and are
    labelled as unread; `REVIEWED` divisions carry argued merges from
    `reference/task-concept-rulings.yaml` with a named reviewer, a date and a
    rationale per alias.
  - Rule `prime_brokerage_financing` REVIEWED: the released margin tasks split
    into compute-requirement and issue-and-collect concepts by terminal state,
    and nine composite role labels merge into one function concept (23
    aliases). The other 41 divisions stay AUTO.
  - Publish `reference/task-concepts.v1.json`, its schema, the rulings, the
    episode-surface schema, a synthetic surface fixture and the depth rule
    (`tools/episode_surface.py`): evidence depth is the deepest ratified
    touchpoint; candidates never raise it.
  - Add S8 gates and CI reproduction of the concept file; bind the new
    artifacts into the release manifest.
- The operating catalogue, coverage matrix, control-point cells and semantic
  profile are byte-identical to v0.5.0. Consumers pinned to an earlier release
  keep their evidence bindings.
- All changes remain above the SPEC-03 floor: definitions, schemas and rubrics
  only. No institution instance, corpus material or workflow claim is included.

## v0.5.0 — 2026-09-20

- Close ISDA regulatory overlap gaps (EPIC #6):
  - Add ISDA public standards (CDM, FpML, DSB UPI, ISO 20022) to SPEC-04.
  - Document in SPEC-04 that CDM/FpML model trade, event and legal agreement
    while the grid models division, function and control point, and that
    mappings are never identity assertions.
  - Extend mapping-policy usage notes so all declared standards, including the
    ISDA-adjacent entries, use only `close-match`, `related-match`,
    `narrower-than` or `schema-correspondence`.
  - Promote `derivatives_documentation_control` to `candidate_vocabulary_gaps`
    and record the non-normative derivatives trading documentation control
    candidate draft.
  - Author PROPOSED control-point cells for ISDA-native margin, reporting,
    confirmation, Determinations Committee and documentation controls, including
    a dedicated DC outcome-application cell under credit trading, four
    additional UMR/SIMM/CSA margin cells, and
    six reporting/confirmation cells (CFTC Part 43, EMIR REFIT UTI pairing,
    MiFIR Art. 26, OTC confirmation timeliness, portfolio reconciliation and
    reporting-error remediation).
  - Add SPEC-07 replayable compliance scenario contract and scenario run ledger
    schema (model release, manifest hash, scenario hash, verdict), plus the
    operational scenario schema, synthetic fixture, append-only row ledger and
    S7 conformance gates.
  - Add time and deadline semantics for SPEC-05 lifecycle states, including
    optional per-state `occurred_at` / `deadline_ref` / `calendar_ref`
    transitions alongside episode-level temporal anchors.
  - Publish G6 corroboration priority draft for ISDA-adjacent division keys and
    `docs/isda-overlap.md`.
  - Initialise the live-run corroboration ledger (1015 UNVERIFIED rows) so G6
    can be evaluated; keep the `glm-5.2` exclusion after an unsuccessful retry.
- Rebuild release manifest to bind new specs, schemas, cells and documentation.
- All changes remain above the SPEC-03 floor: definitions, schemas, rubrics and
  public citations only. No institution instances, corpus material or workflow
  claims are included.

## v0.4.0 — 2026-09-08

- Add operating reference contract 1.0.0: public division/function/task/control-point identifiers and a schema for private, dated operating-unit registers.
- Derive and verify the reference catalogue from existing matrix/cell bytes; preserve the grid's model-consensus and curation limits.
- Bind the new contract, schema and catalogue into the release manifest. Require catalogue reproduction before release.
- Include the canonical entity semantics and CI conftest repair already merged since v0.3.0.

The public release contains definitions only. It does not contain institutional desks, local settings, private evidence or a compliance attestation. Existing division keys and control-point cells are preserved.
