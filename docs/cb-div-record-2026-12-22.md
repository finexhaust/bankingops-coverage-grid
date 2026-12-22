# CB-DIV check inventory and division coverage - 22 December 2026

Scope: every check recorded in `live-run-20261019/corroboration.csv`, tagged
with a stable ID, a division key from the pinned grid release (v0.7.0) and a
layer. This record summarises the committed artifacts, the four-eyes-only
backlog and the drill evidence that the CB-DIV gate stops publication on
invalid inputs. It changes no elicitation prompt, raw response, alias, matrix,
taxonomy key or admission rule, and declares no release.

## Method

`tools/build_check_inventory.py` derives three committed artifacts from the
ledger of the taxonomy source run (`live-run-20261019`, 291 rows):

- `reference/check-inventory.v1.json` - one entry per performed check.
- `reference/division-coverage-summary.v1.json` - the division-by-layer matrix.
- `reference/division-coverage-backlog.v1.json` - the four-eyes-only backlog.

Mechanical rules, applied identically on every regeneration and recorded in
the artifacts themselves:

- **Check rule.** A ledger row is a check when `checked_by` is non-empty or
  `status` is not UNVERIFIED: someone or something performed a check and left
  a record of who. Rows with an empty `checked_by` and status UNVERIFIED were
  never checked. 136 of 291 rows are checks; 155 were never checked.
- **Layer rule.** A check whose `checked_by` names a practitioner reviewer
  (case-insensitive substring `practitioner`) is L5 four-eyes review, including
  rows co-credited to an agent: the human sign-off carries the control. Every
  other check names an agent executing a public-source corroboration, a
  deterministic control check, so it is L3. No current ledger row maps to
  L1 structure, L2 item reconciliation or L4 rubric.
- **Check ID.** `chk-<division_key>-<anchor_type>-<12 hex>`, where the hex is
  the first 12 characters of the SHA-256 over the check's identity (division
  key, anchor type, anchor text, cited source). Stable across regeneration,
  independent of row order; editing what a check examines mints a new ID.
- **Division keys** come from the pinned release v0.7.0 operating catalogue,
  read through its verified content-addressed snapshot, not from the working
  tree. The newest tag in `reference/release-snapshots/index.json` selects the
  release; today that is v0.7.0, the release that contains this run.

`--check` rebuilds all three artifacts in memory and fails on any byte of
drift, following the operating-catalogue and task-concepts builder pattern.

## Normal summary

136 checks across the 25 pinned divisions: 129 L3 control checks (89 A2
filing, 40 A1 regulatory) and 7 L5 four-eyes reviews (the 28 Nov practitioner
review of the A4 seat rows). Check outcomes: 86 VERIFIED, 26 UNVERIFIED (an
attempted check that did not resolve), 12 PARTIAL, 12 REFUTED.

- **Zero-check divisions: none.** Every division has at least one performed
  check. Zero-check divisions remain a reported, gate-validated category, so
  a future ledger that leaves a division untouched surfaces here rather than
  being silently absent.
- **Four-eyes-only divisions: none.** No division depends entirely on human
  review, so the prioritised backlog of L5-only divisions is empty. The
  exposure runs the other way: 18 of 25 divisions have automated coverage
  only and no four-eyes review at all.
- **Divisions with both review and automated coverage (7):**
  `buyside_trading_execution`, `clearing_settlement_custody`,
  `global_banking_financing`, `listed_derivatives_client_clearing`,
  `regulatory_reporting_conduct_compliance`, `repo_secfin_collateral`,
  `trade_lifecycle_operations`.
- **Automated-only divisions (18):** `buyside_portfolio_management`,
  `commodities_trading`, `credit_trading`, `dcm_origination`, `ecm_origination`,
  `em_trading`, `equities_trading`, `equity_derivatives_structured`,
  `fx_cross_asset_combined`, `fx_trading`,
  `global_financing_capital_markets`,
  `leveraged_finance_loan_capital_markets`, `market_risk_management`,
  `prime_brokerage_financing`, `rates_fx_combined`, `rates_trading`,
  `securitised_products`, `sellside_research`.

Review coverage and automated coverage are counted separately per division in
the summary, so `automated_only` never reads as reviewed and a four-eyes count
never masquerades as a deterministic control.

## Backlog

The four-eyes-only backlog is empty: no division's checks are all L5. The
cheaper deterministic controls stay listed in the backlog artifact so the
first division that becomes four-eyes-only inherits them concretely:

- A1: check the cited provision against a public consolidated text of the
  named instrument.
- A2: extend the named-filing line-item check to the remaining segment rows.
- A3: test the market-size claim against the public source it names.
- A4: extend the A2 named-filing check to the seat cost ranges - compute
  compensation expense per employee from the filing each claim names and test
  range overlap.

Where a cheaper control would improve coverage today is the mirror image of
the issue's question: the 18 automated-only divisions have no four-eyes review
of their own, and their A4 seat rows (18 of 25) and all 36 A3 market-size rows
were never checked by anyone.

## CB-DIV gate

`tools/gate_conformance.py` gained a CB-DIV gate (version `cb-div/1`) with six
numbered invariants, wired into `main()` so it runs during validation, before
publication and in CI (the same file the gates and release workflows execute):

- **I1** check identity and division mapping - stable unique IDs, required
  fields, division keys known to the pinned release; missing, ambiguous,
  duplicate and unknown entries are rejected.
- **I2** layer mapping - L1..L5 and equal to the documented mechanical rule.
- **I3** totals reconciliation - per-division ledger counts, the committed
  inventory, the summary counts block and the pinned 25-division partition
  must agree; zero-check divisions are distinguished from four-eyes-only.
- **I4** reproduction - the committed artifacts must reproduce from the ledger
  via the builder's `--check`, inside a 120-second timeout.
- **I5** backlog consistency - entries are exactly the four-eyes-only
  divisions, in the documented priority order, with their L5 check IDs, zero
  automated coverage and named cheaper controls.
- **I6** evidence binding - the committed artifacts must name the ledger
  digest, row count and pinned release tag and manifest digest they were built
  from.

Every failure line carries the gate ID, the invariant, at most the first 50
offending IDs, and total/checked/failed counts. On each execution the gate
prints a run-evidence line binding the grid release (tag + manifest digest),
the check-inventory digest, the gate version, status and duration; passing
`--evidence-out <path>` persists it as JSON. An override is off by default and
exists only as CLI flags (`--override-reason` with `--override-by`, both
required together): it applies to a single execution, the run is reported
OVERRIDDEN with attribution and reason, and a skipped or failed check is never
marked passed.

## Drill evidence

Each drill applied a temporary edit in a clean worktree, ran
`python3 tools/gate_conformance.py`, captured the output, then reverted the
edit and confirmed `python3 tools/build_check_inventory.py --check` reproduces
exactly. These outputs are what stop publication and turn the CI conformance
job (the SPEC-03 gates step; `gate/CB-DIV` once the check-in wiring lands) red.

One pre-existing, unrelated failure is present on `main` at `df2626e` and in
every drill output below (CI run 49930303744 on `main` shows the same line):
`schema fixture gate has no fixture mapping: specs/regulatory-surface.schema.json`.
CB-DIV is not its cause and does not touch it. The drill blocks below quote the
CB-DIV failure lines and omit that unrelated line; it appears in each run's full
output immediately before them.

### Drill 1 - unknown division key

Temporary edit: the first check's `division_key` changed to
`not_a_real_division` in `reference/check-inventory.v1.json`.

```text
CB-DIV evidence: gate=CB-DIV version=cb-div/1 release=v0.7.0 release_manifest_sha256=a301e598be8c7c9e53198bc2ae740057411ea7a1515658dfa3f2f99e43cba4a6 check_inventory_sha256=5f920771c59008e7b6c56f3e95fd61b399bb5e53b089e523f57a0ea81c7dcfb2 status=FAILED duration_ms=287 override=none
GATE FAILURES:
   CB-DIV I1 division_key not in pinned release v0.7.0: offending [chk-buyside_portfolio_management-a2-24b565f2518a (not_a_real_division)] total=136 checked=135 failed=1
   CB-DIV I1 check_id not derived from its own division and anchor: offending [chk-buyside_portfolio_management-a2-24b565f2518a (id does not match its own fields)] total=136 checked=135 failed=1
   CB-DIV I3 summary divisions do not reconcile with the source inventory: offending [buyside_portfolio_management (L-matrix L3: summary 4, inventory 3), buyside_portfolio_management (total_checks 4, inventory 3), buyside_portfolio_management (check_ids do not match the inventory), buyside_portfolio_management (review 0/automated 4 split wrong)] total=25 checked=21 failed=4
   CB-DIV I4 committed artifacts do not reproduce (check-inventory artifacts are stale; regenerate before release: reference/check-inventory.v1.json): offending [reference/check-inventory.v1.json, reference/division-coverage-summary.v1.json, reference/division-coverage-backlog.v1.json] total=3 checked=0 failed=3
```

Exit code 1; publication stops.

### Drill 2 - invalid layer

Temporary edit: the same check's `layer` changed to `L6`.

```text
CB-DIV evidence: gate=CB-DIV version=cb-div/1 release=v0.7.0 release_manifest_sha256=a301e598be8c7c9e53198bc2ae740057411ea7a1515658dfa3f2f99e43cba4a6 check_inventory_sha256=0ea243f7ca0cfc6fc9e3908053c79190b8e78d3cd2c6331122cbe708c36cd23c status=FAILED duration_ms=618 override=none
GATE FAILURES:
   CB-DIV I2 layer outside L1..L5: offending [chk-buyside_portfolio_management-a2-24b565f2518a (L6)] total=136 checked=135 failed=1
   CB-DIV I3 summary divisions do not reconcile with the source inventory: offending [buyside_portfolio_management (L-matrix L3: summary 4, inventory 3), buyside_portfolio_management (total_checks 4, inventory 3), buyside_portfolio_management (review 0/automated 4 split wrong)] total=25 checked=22 failed=3
   CB-DIV I4 committed artifacts do not reproduce (check-inventory artifacts are stale; regenerate before release: reference/check-inventory.v1.json): offending [reference/check-inventory.v1.json, reference/division-coverage-summary.v1.json, reference/division-coverage-backlog.v1.json] total=3 checked=0 failed=3
```

Exit code 1; publication stops.

### Drill 3 - mismatched total

Temporary edit: `counts.total_checks` lowered from 136 to 135 and one
division's (`credit_trading`) totals lowered by one in
`reference/division-coverage-summary.v1.json`.

```text
CB-DIV evidence: gate=CB-DIV version=cb-div/1 release=v0.7.0 release_manifest_sha256=a301e598be8c7c9e53198bc2ae740057411ea7a1515658dfa3f2f99e43cba4a6 check_inventory_sha256=a6d5adb5d7782e3aba5529e6d4450900e621269d453e8cc44fd80a19cf6737ce status=FAILED duration_ms=521 override=none
GATE FAILURES:
   CB-DIV I3 summary divisions do not reconcile with the source inventory: offending [credit_trading (summary 20, ledger 21)] total=25 checked=24 failed=1
   CB-DIV I3 summary totals do not reconcile with the source inventory: offending [counts.total_checks (summary 135, expected 136)] total=7 checked=6 failed=1
   CB-DIV I4 committed artifacts do not reproduce (check-inventory artifacts are stale; regenerate before release: reference/division-coverage-summary.v1.json): offending [reference/check-inventory.v1.json, reference/division-coverage-summary.v1.json, reference/division-coverage-backlog.v1.json] total=3 checked=0 failed=3
```

Exit code 1; publication stops.

### Override demonstration (temporary input, then reverted)

The same L6 edit, run with
`--override-reason "publication window must not slip while the layer mapping is repaired" --override-by "Paul Farrington (owner)" --evidence-out <scratch path>`:

```text
CB-DIV evidence: ... status=OVERRIDDEN duration_ms=471 override=OVERRIDDEN by Paul Farrington (owner): publication window must not slip while the layer mapping is repaired
CB-DIV OVERRIDDEN by Paul Farrington (owner): publication window must not slip while the layer mapping is repaired
    CB-DIV I2 layer outside L1..L5: offending [chk-buyside_portfolio_management-a2-24b565f2518a (L6)] total=136 checked=135 failed=1
    ...
CB-DIV failures were overridden for this run only; none is marked passed.
```

The persisted evidence JSON records `status: OVERRIDDEN` with the attribution
and reason and retains all three failures. The override is not a file, cannot
outlive the execution that named it, and the run is never reported PASSED.

## Verification

- `python3 tools/build_check_inventory.py` writes; `--check` reproduces
  exactly (136 checks across 25 pinned divisions; 0 zero-check, 0
  four-eyes-only).
- `python3 tools/gate_conformance.py` on this branch: CB-DIV passes (evidence
  line `status=PASSED`); the only GATE FAILURES line is the pre-existing
  `specs/regulatory-surface.schema.json` fixture-mapping failure that main
  already carries at `df2626e` (CI run 49930303744).
- `python3 -m py_compile tools/build_check_inventory.py tools/gate_conformance.py`.
- All temporary drill inputs were reverted; the worktree is clean.
- No tests or fixtures were added or changed.
