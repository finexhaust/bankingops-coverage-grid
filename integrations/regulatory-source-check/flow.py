"""Prefect flow: BOCG regulatory source staleness check.

Scheduling contract (SPEC-12): the source check is a command, not a service.
If it is scheduled at all, it must run as a FinExhaust Prefect deployment
against the FinExhaust Prefect server on 127.0.0.1:4201 — never as a
standalone daemon or systemd worker, and never against the Structric
Prefect server on :4200. The flow re-fetches the cited regulatory sources,
compares them with the stored hashes and records the changed or unreachable
documents as candidates for review. It never mutates the published surface.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from prefect import flow

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "tools" / "check_regulatory_sources.py"


@flow
def regulatory_source_check(output_dir: str) -> dict:
    """Run the source check and report the staleness candidates it records."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = target / f"regulatory-source-review-{stamp}.json"
    subprocess.run([sys.executable, str(CHECK), "--output", str(report)],
                   check=True, cwd=ROOT)
    body = json.loads(report.read_text(encoding="utf-8"))
    return {"report": str(report), "documents_checked": body["documents_checked"],
            "candidates_for_review": body["candidates_for_review"],
            "summary": body["summary"]}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} OUTPUT_DIR")
    print(json.dumps(regulatory_source_check(sys.argv[1]), indent=2, sort_keys=True))
