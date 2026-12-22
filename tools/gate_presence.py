#!/usr/bin/env python3
"""gate/presence (#103): every registered gate has a green check for this head.

Scopes to this workflow run's own check suite (a concurrent run for the same
head - a push run next to a pull-request run - can neither satisfy nor fail
presence) and fails unless every gate/<ID> from
tools/gate_conformance.py --list-gates has a completed check run with
conclusion success whose head_sha is the current head revision. Missing,
skipped, cancelled, neutral, stale (wrong head_sha) and failed results all
fail. The only way a failed gate does not fail presence is a named
single-run override declared in the PR body '## Overrides' section for
exactly this head: presence then reports that gate as OVERRIDDEN with
attribution and reason - never as PASS. An override never covers a missing,
skipped, cancelled or neutral check. Fails closed on any API error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gate_conformance  # noqa: E402  (same registry as the CI matrix)

GATE_JOB_PREFIX = "gate/"
# Matrix check runs can carry a "(<matrix value>)" suffix after a custom
# job name; normalise it away before comparing to gate/<ID>.
MATRIX_SUFFIX = re.compile(r"\s\([^()]*\)$")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
LAYERS = ("L1", "L2", "L3", "L4", "L5")
# The gate matrix job has completed when presence starts (needs), so an
# in-progress check run in presence's own suite can only be propagation
# lag; retry briefly before failing.
PROPAGATION_RETRIES = 5
PROPAGATION_DELAY_S = 15


def api_get(url: str, token: str) -> dict:
    """One GET against the GitHub API; any error is fatal (fail closed)."""
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        detail = getattr(exc, "code", None)
        raise SystemExit(
            f"gate/presence: GitHub API request failed ({detail or exc}); "
            "an unreadable answer is a failure, never a pass"
        )


def registered_gate_ids() -> list[str]:
    return [entry[0] for entry in gate_conformance.GATE_REGISTRY]


def fetch_suite_check_runs(api: str, repo: str, token: str, suite_id: int) -> list:
    """Every check run of this suite. The listing paginates; a missing page
    would look like a missing gate, so all pages are read or the run fails."""
    runs: list = []
    page = 1
    while page <= 20:
        answer = api_get(
            f"{api}/repos/{repo}/check-suites/{suite_id}/check-runs?per_page=100&page={page}",
            token,
        )
        batch = answer.get("check_runs") if isinstance(answer, dict) else None
        total = answer.get("total_count") if isinstance(answer, dict) else None
        if not isinstance(batch, list) or not isinstance(total, int):
            raise SystemExit("gate/presence: check-runs answer is unreadable")
        runs.extend(batch)
        if len(runs) >= total:
            return runs
        if not batch:
            raise SystemExit("gate/presence: the check-runs listing ended early")
        page += 1
    raise SystemExit("gate/presence: the check-runs listing did not converge")


def normalise_name(name: str) -> str:
    return MATRIX_SUFFIX.sub("", name)


def latest_check_runs(check_runs: list[dict]) -> dict[str, dict]:
    """Latest check run per normalised name for this head."""
    latest: dict[str, dict] = {}
    for run in check_runs:
        if not isinstance(run, dict):
            raise SystemExit("gate/presence: check-run answer is not an object")
        name = normalise_name(str(run.get("name") or ""))
        key = (run.get("started_at") or run.get("completed_at") or "")
        if name not in latest or key >= (
            latest[name].get("started_at") or latest[name].get("completed_at") or ""
        ):
            latest[name] = run
    return latest


def parse_overrides(body: str) -> list[dict]:
    """Parse the PR body '## Overrides' section (single-run declarations).

    Each entry binds one gate to one head revision:

        ## Overrides

        - gate: S3-G1
          head: <full 40-character SHA this override applies to>
          by: <who accepted the risk>
          reason: <why>
    """
    section = re.search(r"^##\s+Overrides\s*$", body, re.M)
    if not section:
        return []
    rest = body[section.end():]
    following = re.search(r"^##\s+", rest, re.M)
    if following:
        rest = rest[:following.start()]
    entries: list[dict] = []
    current: dict | None = None
    for line in rest.splitlines():
        match = re.match(r"^-\s*gate:\s*(\S+)\s*$", line)
        if match:
            if current is not None:
                entries.append(current)
            current = {"gate": match.group(1)}
            continue
        if current is None:
            continue
        field = re.match(r"^\s+(gate|head|by|reason):\s*(.*?)\s*$", line)
        if field:
            current[field.group(1)] = field.group(2)
    if current is not None:
        entries.append(current)
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--sha", default=os.environ.get("GITHUB_SHA"))
    parser.add_argument("--pr", default=os.environ.get("PR_NUMBER"))
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID"),
                        help="workflow run id; presence checks that run's own check suite")
    args = parser.parse_args(argv)

    token = os.environ.get("GH_TOKEN")
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not token:
        raise SystemExit("gate/presence: GH_TOKEN is required; no token, no pass")
    if not args.repo or "/" not in args.repo:
        raise SystemExit("gate/presence: --repo owner/name (or GITHUB_REPOSITORY) is required")
    if not args.sha or not HEX40.match(args.sha):
        raise SystemExit("gate/presence: --sha must be the current full 40-character head revision")
    if not args.run_id or not str(args.run_id).isdigit():
        raise SystemExit("gate/presence: --run-id (or GITHUB_RUN_ID) is required to scope to this run")

    gates = registered_gate_ids()
    # Only this run's own check suite: a concurrent run for the same head
    # (a push run next to a pull-request run) must not be able to satisfy
    # or fail presence with its own results.
    run = api_get(f"{api}/repos/{args.repo}/actions/runs/{args.run_id}", token)
    suite_id = run.get("check_suite_id") if isinstance(run, dict) else None
    if not isinstance(suite_id, int):
        raise SystemExit("gate/presence: the workflow run has no check suite id")
    # The workflow run's own head_sha is the authoritative current head: on
    # pull_request events the check runs attach to the PR head revision, not
    # to the merge SHA github.sha names.
    head = run.get("head_sha")
    if not isinstance(head, str) or not HEX40.match(head):
        raise SystemExit("gate/presence: the workflow run has no readable head_sha")
    if args.sha != head:
        print(f"gate/presence: note - {args.sha[:12]} was passed as the head, "
              f"but this run's head revision is {head[:12]}; using the run's head")
    by_name: dict[str, dict] = {}
    for attempt in range(PROPAGATION_RETRIES):
        check_runs = fetch_suite_check_runs(api, args.repo, token, suite_id)
        by_name = latest_check_runs(check_runs)
        pending = any(
            by_name.get(f"{GATE_JOB_PREFIX}{gate_id}", {}).get("status") not in (None, "completed")
            for gate_id in gates
        )
        if not pending or attempt == PROPAGATION_RETRIES - 1:
            break
        print(f"gate/presence: some gate checks are not completed yet; "
              f"retrying in {PROPAGATION_DELAY_S}s (attempt {attempt + 2}/{PROPAGATION_RETRIES})")
        time.sleep(PROPAGATION_DELAY_S)

    overrides: dict[str, dict] = {}
    if args.pr:
        pr = api_get(f"{api}/repos/{args.repo}/pulls/{args.pr}", token)
        body = pr.get("body") if isinstance(pr, dict) else None
        if not isinstance(body, str):
            body = ""
        for entry in parse_overrides(body):
            if (isinstance(entry.get("gate"), str) and entry["gate"] in gates
                    and isinstance(entry.get("head"), str) and HEX40.match(entry["head"])
                    and isinstance(entry.get("by"), str) and entry["by"].strip()
                    and isinstance(entry.get("reason"), str) and entry["reason"].strip()):
                overrides[entry["gate"]] = entry

    report: list[str] = []
    failed = 0
    overridden = 0
    for gate_id in gates:
        expected = f"{GATE_JOB_PREFIX}{gate_id}"
        run = by_name.get(expected)
        override = overrides.get(gate_id)
        if run is None:
            report.append(f"{expected}: FAIL (no check run for head {head[:12]})")
            failed += 1
            continue
        if run.get("head_sha") != head:
            report.append(
                f"{expected}: FAIL (stale: check run head_sha "
                f"{str(run.get('head_sha'))[:12]} is not this head)"
            )
            failed += 1
            continue
        if run.get("status") != "completed":
            report.append(f"{expected}: FAIL (status {run.get('status')!r}, not completed)")
            failed += 1
            continue
        conclusion = run.get("conclusion")
        if conclusion == "success":
            if override is not None and override.get("head") == head:
                report.append(
                    f"{expected}: PASS (declared override for this head is unused; "
                    "remove it from the PR body)"
                )
            else:
                report.append(f"{expected}: PASS")
            continue
        # The gate did not succeed. Only a failed-for-this-head run with a
        # valid single-run override may be reported OVERRIDDEN - never PASS.
        if conclusion == "failure" and override is not None and override.get("head") == head:
            report.append(
                f"{expected}: OVERRIDDEN by {override['by']}: {override['reason']} "
                "(failed check run for this head; overridden for this run only)"
            )
            overridden += 1
            continue
        report.append(f"{expected}: FAIL (conclusion {conclusion!r})")
        failed += 1

    for line in report:
        print(line)
    summary = (
        f"gate presence for {args.repo}@{head[:12]}: "
        f"total={len(gates)} checked={len(gates)} failed={failed} overridden={overridden}"
    )
    print(summary)
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        try:
            with open(step_summary, "a", encoding="utf-8") as handle:
                handle.write("## gate/presence\n```\n" + "\n".join([*report, summary]) + "\n```\n")
        except OSError:
            pass
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
