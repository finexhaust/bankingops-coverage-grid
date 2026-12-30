#!/usr/bin/env python3
"""Re-fetch the cited regulatory sources and record staleness candidates.

Recency and staleness apply to the underlying regulatory sources, not to the
precedence rubric (SPEC-12). The tool re-fetches every source document
recorded in the interpretation register, compares the fetched bytes with the
stored SHA-256 commitment, and reports the documents that changed or could
not be reached as candidates for review. It never mutates the published
surface, the register or any repository file; use --output to write the
report somewhere outside the published artifacts. It is a command, not a
service: if it is scheduled, schedule it as a FinExhaust Prefect deployment
on the FinExhaust Prefect server (127.0.0.1:4201) only — never as a daemon
or systemd worker.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOK = "reference/regulatory-interpretations.v1.json"
REPORT = "bocg.regulatory-source-review/v1"
USER_AGENT = "BOCG-regulatory-source-check/1.0 (public reproducibility check)"
MAX_BYTES = 256 * 1024 * 1024


def fetch(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(MAX_BYTES + 1)


def check_document(name, doc, timeout, attempts):
    row = {"document": name, "url": doc["url"], "stored_sha256": doc["sha256"],
           "stored_bytes": doc["bytes"], "status": None, "fetched_sha256": None,
           "fetched_bytes": None, "error": None}
    for _ in range(attempts):
        try:
            body = fetch(doc["url"], timeout)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
            continue
        if len(body) > MAX_BYTES:
            row["error"] = "document exceeds the size limit"
            break
        row["fetched_sha256"] = hashlib.sha256(body).hexdigest()
        row["fetched_bytes"] = len(body)
        row["status"] = "matches" if (row["fetched_sha256"] == doc["sha256"]
                                     and row["fetched_bytes"] == doc["bytes"]) else "changed"
        row["error"] = None
        return row
    row["status"] = "unreachable"
    return row


def run_check(book, *, timeout, attempts, workers, documents=None, limit=None):
    selected = sorted(book["sources"])
    if documents:
        unknown = sorted(set(documents) - set(selected))
        if unknown:
            raise ValueError("Unknown source document: " + ", ".join(unknown))
        selected = [name for name in selected if name in set(documents)]
    if limit is not None:
        selected = selected[:limit]
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(check_document, name, book["sources"][name], timeout, attempts): name
                   for name in selected}
        for future in concurrent.futures.as_completed(futures):
            rows.append(future.result())
    rows.sort(key=lambda row: row["document"])
    candidates = sorted(row["document"] for row in rows
                         if row["status"] in {"changed", "unreachable"})
    return {
        "schema": REPORT,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "documents_checked": len(rows),
        "sources": rows,
        "candidates_for_review": candidates,
        "summary": {row["status"]: sum(1 for other in rows if other["status"] == row["status"])
                    for row in rows},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document", action="append", default=[], metavar="NAME",
                        help="Check only these source document ids; repeatable")
    parser.add_argument("--limit", type=int, help="Check at most this many documents")
    parser.add_argument("--timeout", type=float, default=30.0, help="Per-request timeout seconds")
    parser.add_argument("--attempts", type=int, default=2, help="Fetch attempts per document")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent fetches")
    parser.add_argument("--output", type=Path,
                        help="Write the JSON report here instead of stdout (never under reference/)")
    args = parser.parse_args(argv)

    book = json.loads((ROOT / BOOK).read_text(encoding="utf-8"))
    try:
        report = run_check(book, timeout=args.timeout, attempts=args.attempts,
                           workers=args.workers, documents=args.document or None, limit=args.limit)
    except ValueError as exc:
        raise SystemExit(str(exc))
    if args.output is not None:
        resolved = args.output.resolve()
        if resolved.is_relative_to(ROOT / "reference"):
            raise SystemExit("Refusing to write inside the published reference/ directory")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8")
        print(json.dumps({"candidates_for_review": report["candidates_for_review"],
                          "summary": report["summary"]}, sort_keys=True), file=sys.stderr)
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
