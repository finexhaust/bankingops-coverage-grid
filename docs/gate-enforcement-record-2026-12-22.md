# Gate enforcement record — 2026-12-22

Dated record (#103): local acceptance-drill outputs for the gate registry,
per-gate CI checks (`gate/<ID>`, `gate/presence`, `gate/pr-corrections`),
check-in enforcement and the single-run override. All drill inputs were
temporary and reverted; the tree is green afterwards. CI drill run
references (missing job, unmapped correction, override, merging on red) are
recorded on the enforcing pull request and in the issue-#103 comment, not
here, because they happened on throwaway branches after this record was
committed.

## Baseline

- `python3 tools/gate_conformance.py` on a clean tree at `org/main`
  (`1fc770f`): green, summary line unchanged by the registry refactor
  (byte-identical modulo the pre-existing nondeterministic
  `duration_ms=` field in the CB-DIV evidence line).
- `python3 tools/gate_conformance.py --list-gates`: 41 gates
  (S3-G1..S3-G5, S4-G1..S4-G6, S5-G1..S5-G10, S7-G1..S7-G7, S8-G1..S8-G4,
  S9-G1..S9-G7, S10-G1, CB-DIV), one JSON entry per gate with id and
  description.
- `python3 tools/gate_conformance.py --only CB-DIV` (and
  `--only S3-G1 S9-G3 S10-G1 S7-G6`): PASS, exit 0.
- `python3 tools/gate_conformance.py --only NOPE`: exit 2,
  `unknown gate(s) ['NOPE']`.

## Local drill 1 — a violating staged cell is rejected at check-in

Temporary input: `cells/cp_cftc_part43_realtime.json` citation 0 URL changed
to `not-a-url`, staged, then the hook ran
(`pre-commit run bocg-conformance-gates --files cells/cp_cftc_part43_realtime.json`):

```
bocg conformance gates (applicable to the changed files).......................Failed
- hook id: bocg-conformance-gates
- exit code: 1

GATE FAILURES (pre-commit, validators from tools/gate_conformance.py):
   S3-G1 cp_cftc_part43_realtime.json: schema: 'not-a-url' does not match '^https?://'
pre-commit gates: total=3 checked=3 failed=1 offending=1 (first 1 item IDs shown)
```

Input reverted (`git restore --source=HEAD --staged --worktree`); the hook
then passes on a clean tree (`README.md` only: "no applicable gates for the
changed files").

## Local drill 2 — per-gate attribution via --only

Same temporary violation, run through the registry directly:

```
$ python3 tools/gate_conformance.py --only S3-G1
gate S3-G1: FAILED (1 failure(s))
    S3-G1 cp_cftc_part43_realtime.json: schema: 'not-a-url' does not match '^https?://'
exit=1
$ python3 tools/gate_conformance.py --only S3-G2
gate S3-G2: PASS (1 failure(s) from this validator are attributed to other gate IDs)
exit=0
```

The shared `gate_cells` validator produces one failure line; `--only S3-G1`
fails, `--only S3-G2` passes, because each `gate/<ID>` check reports only its
own gate ID. Reverted afterwards; `--only S3-G1` PASS again.

## Local drill 3 — single-run override, OVERRIDDEN, never passed

Temporary input: `reference/division-coverage-summary.v1.json`
`counts.total_checks` 136 → 135, run with the existing CB-DIV CLI override:

```
$ python3 tools/gate_conformance.py --only CB-DIV \
    --override-reason "drill: demonstrate the single-run override" --override-by thefazzer
gate CB-DIV: OVERRIDDEN by thefazzer: drill: demonstrate the single-run override
    CB-DIV I3 summary totals do not reconcile with the source inventory: offending [counts.total_checks (summary 135, expected 136)] total=7 checked=6 failed=1
    CB-DIV I4 committed artifacts do not reproduce (check-inventory artifacts are stale; regenerate before release: reference/division-coverage-summary.v1.json): offending [reference/check-inventory.v1.json, reference/division-coverage-summary.v1.json, reference/division-coverage-backlog.v1.json] total=3 checked=0 failed=3
gate CB-DIV failures were overridden for this run only; none is marked passed.
exit=0
```

Without the flags the same run fails (`gate CB-DIV: FAILED (2 failure(s))`,
exit 1). Reverted; `--only CB-DIV` green again. The CI-facing generalization
is the PR-body `## Overrides` declaration validated by `gate/presence`
(single head revision, reported OVERRIDDEN with attribution and reason).

## CI drills

Run on throwaway branches against the enforcing PR; run URLs, check names
and conclusions are recorded on the PR and in the issue-#103 comment:

1. **Missing job** — one gate excluded from the workflow matrix on a drill
   branch; `gate/presence` must go red reporting the missing `gate/<ID>`.
2. **Unmapped correction** — a CHANGES_REQUESTED review posted on a drill PR
   by `github-actions[bot]` (temporary workflow, `gh pr review --request-changes`);
   `gate/pr-corrections` must go red listing the unmapped review.
3. **Override** — a drill PR whose tree fails one gate with a valid
   `## Overrides` declaration for that head; `gate/presence` must report the
   gate as OVERRIDDEN (never PASS) and otherwise pass.
4. **Merging on red** — after branch protection (see
   `docs/owner-settings.md`) a drill PR with a failing gate must be refused
   by `gh pr merge`.
