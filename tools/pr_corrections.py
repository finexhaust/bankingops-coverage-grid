#!/usr/bin/env python3
"""gate/pr-corrections (#103): every requested correction is mapped to a control.

For a pull request, every CHANGES_REQUESTED review and every resolved review
thread must be mapped in the PR body '## Corrections and layers' section to a
control ID (a registered gate ID or an explicit control identifier) and a
layer (L1 structure, L2 reconciliation, L3 controls, L4 rubric, L5 human
review). Failures list the gate ID, the first 50 offending review/thread IDs
and the total/checked/failed counts. GitHub does not distinguish threads
resolved by code from threads resolved by discussion, so every resolved
thread is required to be mapped (fail closed). No reviews and no resolved
threads is a pass: nothing to map. Fails closed on API errors.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gate_conformance  # noqa: E402  (registered gate IDs are valid controls)

GATE_ID = "gate/pr-corrections"
LAYERS = ("L1", "L2", "L3", "L4", "L5")
MAX_IDS = 50
CONTROL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
# - review <REVIEW-ID>: control <CONTROL>, layer <L1..L5> [description]
MAPPING_PATTERN = re.compile(
    r"^-\s*(?P<kind>review|thread)\s+(?P<item>\S+)\s*:\s*"
    r"control\s+(?P<control>\S+)\s*,\s*layer\s+(?P<layer>L[1-5])(?:\s|\s*$)"
)
THREADS_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      reviewThreads(first: 100) {
        nodes {
          id
          isResolved
        }
      }
    }
  }
}
"""


def _request(url: str, token: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=body, headers={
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
            f"{GATE_ID}: GitHub API request failed ({detail or exc}); "
            "an unreadable answer is a failure, never a pass"
        )


def _api(token: str, api: str, path: str) -> dict:
    return _request(f"{api}{path}", token)


def _graphql(token: str, api: str, repo: str, number: int) -> dict:
    owner, name = repo.split("/", 1)
    return _request(f"{api}/graphql", token, {
        "query": THREADS_QUERY,
        "variables": {"owner": owner, "name": name, "number": number},
    })


def fetch_items(token: str, api: str, repo: str, number: int) -> list[tuple[str, str]]:
    """(kind, id) for every CHANGES_REQUESTED review and resolved thread."""
    reviews = _api(token, api, f"/repos/{repo}/pulls/{number}/reviews")
    if not isinstance(reviews, list):
        raise SystemExit(f"{GATE_ID}: reviews answer is not a list")
    items: list[tuple[str, str]] = []
    for review in reviews:
        if not isinstance(review, dict):
            raise SystemExit(f"{GATE_ID}: review entry is not an object")
        if review.get("state") == "CHANGES_REQUESTED":
            items.append(("review", str(review.get("id"))))
    answer = _graphql(token, api, repo, number)
    try:
        threads = answer["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    except (KeyError, TypeError):
        raise SystemExit(f"{GATE_ID}: review threads could not be read ({answer.get('errors')})")
    for thread in threads or []:
        if isinstance(thread, dict) and thread.get("isResolved"):
            items.append(("thread", str(thread.get("id"))))
    return items


def parse_mappings(body: str) -> dict[str, tuple[str, str]]:
    """Mapped item IDs from the PR body 'Corrections and layers' section."""
    section = re.search(r"^##\s+Corrections and layers\s*$", body, re.M)
    if not section:
        return {}
    rest = body[section.end():]
    following = re.search(r"^##\s+", rest, re.M)
    if following:
        rest = rest[:following.start()]
    mappings: dict[str, tuple[str, str]] = {}
    for line in rest.splitlines():
        match = MAPPING_PATTERN.match(line)
        if match:
            mappings[match.group("item")] = (match.group("control"), match.group("layer"))
    return mappings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--pr", default=os.environ.get("PR_NUMBER"))
    parser.add_argument("--body-file", help="read the PR body from this file instead of the API")
    args = parser.parse_args(argv)

    token = os.environ.get("GH_TOKEN")
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not token:
        raise SystemExit(f"{GATE_ID}: GH_TOKEN is required; no token, no pass")
    if not args.repo or "/" not in args.repo:
        raise SystemExit(f"{GATE_ID}: --repo owner/name (or GITHUB_REPOSITORY) is required")
    if not args.pr or not str(args.pr).isdigit():
        raise SystemExit(f"{GATE_ID}: --pr <number> (or PR_NUMBER) is required")

    items = fetch_items(token, api, args.repo, int(args.pr))
    if args.body_file:
        try:
            body = Path(args.body_file).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise SystemExit(f"{GATE_ID}: --body-file is unreadable ({exc})")
    else:
        pr = _api(token, api, f"/repos/{args.repo}/pulls/{args.pr}")
        body = pr.get("body") if isinstance(pr, dict) else None
        if not isinstance(body, str):
            body = ""
    mappings = parse_mappings(body)

    known_gates = {entry[0] for entry in gate_conformance.GATE_REGISTRY}
    offending: list[str] = []
    for kind, item in items:
        mapping = mappings.get(item)
        if mapping is None:
            offending.append(f"{kind} {item} (no mapping)")
            continue
        control, layer = mapping
        if layer not in LAYERS or not CONTROL_PATTERN.match(control):
            offending.append(f"{kind} {item} (control {control!r} layer {layer!r})")
    # Controls should be registered gate IDs; other explicit identifiers are
    # allowed but reported so a typo cannot hide behind one.
    declared_only = sorted(
        {control for control, _ in mappings.values() if control not in known_gates}
    )

    total = len(items)
    checked = total - len(offending)
    failed = len(offending)
    print(f"{GATE_ID}: CHANGES_REQUESTED reviews and resolved review threads: "
          f"total={total} checked={checked} failed={failed}")
    for control in declared_only:
        print(f"  note: control {control!r} is not a registered gate ID "
              f"(explicit control identifier)")
    if offending:
        preview = ", ".join(offending[:MAX_IDS])
        extra = f" (+{len(offending) - MAX_IDS} more)" if len(offending) > MAX_IDS else ""
        print(f"{GATE_ID} unmapped or invalid corrections: offending [{preview}{extra}] "
              f"total={total} checked={checked} failed={failed}")
        print("Map every item under '## Corrections and layers' in the PR body as:")
        print("  - review <REVIEW-ID>: control <GATE-ID-or-control>, layer L3")
        print("  - thread <THREAD-ID>: control <GATE-ID-or-control>, layer L5")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
