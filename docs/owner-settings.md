# Owner settings for main — 2026-12-22

Dated record (#103). The exact branch-protection configuration for `main` on
`finexhaust/bankingops-coverage-grid`, the API payload used to apply it, and
the verification. Applied after the enforcing PR was merged, so the required
check contexts already existed as green check runs on the merge commit.

## Settings

- **Require a pull request before merging.** One approving review;
  dismiss stale approvals (`dismiss_stale_reviews=true`) so a new push
  invalidates earlier approvals; the most recent push must be approved by
  someone other than the pusher (`require_last_push_approval=true`).
- **Require status checks to pass.** `strict=true` (the branch must be up to
  date with `main` before merging) and every context below, exactly as the
  check runs are named:
  - every registered gate: `gate/S3-G1` … `gate/S10-G1`, `gate/CB-DIV`
    (the full list is `python3 tools/gate_conformance.py --list-gates`)
  - `gate/presence`
  - `gate/pr-corrections`
  - `Operating reference catalogue reproduces`
  - `Task concepts reproduce`
  - `BOCG test suite`
  - `LAT test suite`
- **Include administrators** (`enforce_admins=true`): the rules apply to the
  owner too; no bypass.
- **Restrict who can push** to matching branches: nobody (no direct pushes —
  pull requests only, which is the default with required reviews).
- **Allow force pushes** (`allow_force_pushes=false`) and
  **allow deletions** (`allow_deletions=false`): both off.
- **Require linear history** is NOT set — the repository merges with merge
  commits.

## API payload

`PUT /repos/finexhaust/bankingops-coverage-grid/branches/main/protection`
(applied with `gh api`, admin token, after the merge):

```json
{
  "required_status_checks": {
    "strict": true,
    "contexts": [
      "gate/S3-G1", "gate/S3-G2", "gate/S3-G3", "gate/S3-G4", "gate/S3-G5",
      "gate/S4-G1", "gate/S4-G2", "gate/S4-G3", "gate/S4-G4", "gate/S4-G5",
      "gate/S4-G6",
      "gate/S5-G1", "gate/S5-G2", "gate/S5-G3", "gate/S5-G4", "gate/S5-G5",
      "gate/S5-G6", "gate/S5-G7", "gate/S5-G8", "gate/S5-G9", "gate/S5-G10",
      "gate/S7-G1", "gate/S7-G2", "gate/S7-G3", "gate/S7-G4", "gate/S7-G5",
      "gate/S7-G6", "gate/S7-G7",
      "gate/S8-G1", "gate/S8-G2", "gate/S8-G3", "gate/S8-G4",
      "gate/S9-G1", "gate/S9-G2", "gate/S9-G3", "gate/S9-G4", "gate/S9-G5",
      "gate/S9-G6", "gate/S9-G7",
      "gate/S10-G1", "gate/CB-DIV",
      "gate/presence", "gate/pr-corrections",
      "Operating reference catalogue reproduces",
      "Task concepts reproduce",
      "BOCG test suite",
      "LAT test suite"
    ]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "dismiss_stale_reviews": true,
    "require_last_push_approval": true
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_linear_history": false
}
```

## Application and verification

- Applied after the enforcing PR merged; the push event on the merge commit
  produced every context above as a green check run (this is what makes the
  required contexts resolvable).
- Verified with `GET /repos/finexhaust/bankingops-coverage-grid/branches/main/protection`;
  the recorded response is in `docs/gate-enforcement-record-2026-12-22.md`
  along with the merging-on-ref drill (a `gh pr merge` on a red PR is refused).
- Because every `gate/<ID>` context is required, a failed gate blocks merging
  even when `gate/presence` reports it OVERRIDDEN: an override records an
  accepted risk with attribution and reason, it never flips a red check to
  green and never lets a merge through on red.
