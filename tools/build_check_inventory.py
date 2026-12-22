#!/usr/bin/env python3
"""Derive the per-division check inventory from the taxonomy run's corroboration ledger.

Every ledger row where a check was actually performed becomes a check with a
stable ID, a division key pinned to the current grid release and a layer.
Divisions with no checks, divisions covered only by four-eyes review and the
cheaper deterministic controls to investigate are reported separately.

    python3 tools/build_check_inventory.py           # write the committed artifacts
    python3 tools/build_check_inventory.py --check   # fail if any artifact is stale

Rules (mechanical, applied identically on every run):

- A ledger row is a check when checked_by is non-empty or status is not
  UNVERIFIED: someone or something performed a check and left a record of who.
  Rows with an empty checked_by and status UNVERIFIED were never checked.
- A check whose checked_by names a practitioner reviewer (the substring
  "practitioner", case-insensitive) is L5 four-eyes review, including rows
  co-credited to an agent: the human sign-off carries the control. Every other
  check names an agent executing a public-source corroboration, a deterministic
  control check, so it is L3. No current ledger row maps to L1 structure,
  L2 item reconciliation or L4 rubric.
- A check ID is chk-<division_key>-<anchor_type lowercase>-<12 hex>, where the
  hex is the first 12 characters of the SHA-256 over the check's identity
  (division key, anchor type, anchor text and cited source). The ID is stable
  across regeneration and independent of row order; editing what a check
  examines deliberately mints a new ID.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

from build_operating_catalogue import current_run
from build_release_manifest import canonical_json, sha256_bytes
from release_snapshots import load_release_artifact, load_release_manifest

ROOT = Path(__file__).resolve().parents[1]
INVENTORY_PATH = "reference/check-inventory.v1.json"
SUMMARY_PATH = "reference/division-coverage-summary.v1.json"
BACKLOG_PATH = "reference/division-coverage-backlog.v1.json"
LEDGER_NAME = "corroboration.csv"

LAYERS = ("L1", "L2", "L3", "L4", "L5")
LAYER_NAMES = {
    "L1": "structure",
    "L2": "item reconciliation",
    "L3": "control checks",
    "L4": "rubric",
    "L5": "four-eyes review",
}
CHECK_RULE = (
    "A ledger row is a check when checked_by is non-empty or status is not "
    "UNVERIFIED. Rows with an empty checked_by and status UNVERIFIED were "
    "never checked and are not checks."
)
LAYER_RULE = (
    "A check whose checked_by names a practitioner reviewer (case-insensitive "
    "substring 'practitioner') is L5 four-eyes review, including rows co-credited "
    "to an agent. Every other check names an agent executing a public-source "
    "corroboration, a deterministic control check, so it is L3. No current "
    "ledger row maps to L1, L2 or L4."
)
PRIORITISATION = (
    "four-eyes-only divisions ordered by four-eyes check count (descending), "
    "then division_key (ascending)"
)
# Cheaper deterministic controls to investigate for a division whose coverage
# is only four-eyes review, keyed by the anchor type of the reviewed rows.
CHEAPER_CONTROLS = {
    "A1": "check the cited provision against a public consolidated text of the named instrument",
    "A2": "extend the named-filing line-item check to the remaining segment rows",
    "A3": "test the market-size claim against the public source it names",
    "A4": "extend the A2 named-filing check to the seat cost ranges: compute compensation expense per employee from the filing each claim names and test range overlap",
}
ANCHOR_TYPES = ("A1", "A2", "A3", "A4")
CHECK_ID_PATTERN = re.compile(r"chk-([a-z0-9_]+)-(a[1-4])-([0-9a-f]{12})\Z")


def _reject_nonfinite(value: str) -> None:
    raise ValueError(f"nonfinite JSON constant is not permitted: {value}")


def _read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_nonfinite)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return value


def parse_ledger(root: Path = ROOT) -> list[dict]:
    """Read the taxonomy run's corroboration ledger strictly."""
    run_dir = current_run(root)
    ledger = root / run_dir / LEDGER_NAME
    with ledger.open(encoding="utf-8", newline="") as handle:
        rows = csv.DictReader(handle, strict=True)
        fields = rows.fieldnames or []
        required = {
            "division_key", "anchor_type", "anchor_text", "source_url_or_doc",
            "checked_by", "checked_ts", "status",
        }
        if len(fields) != len(set(fields)) or not required <= set(fields):
            raise ValueError("corroboration.csv has missing or duplicate header fields")
        parsed = []
        for index, row in enumerate(rows, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"corroboration.csv row {index} has the wrong field count")
            parsed.append(dict(row))
    if not parsed:
        raise ValueError("corroboration.csv contains no rows")
    return parsed


def pinned_release(root: Path = ROOT) -> tuple[str, str]:
    """The newest verified release snapshot tag and its manifest digest."""
    index = _read_json(root / "reference/release-snapshots/index.json")
    entries = index.get("releases")
    if not isinstance(entries, list) or not entries:
        raise ValueError("release snapshot index lists no releases")
    tags = [entry.get("tag") for entry in entries]
    if any(not isinstance(tag, str) for tag in tags):

        raise ValueError("release snapshot index entry has no tag")
    def version_key(tag: str) -> tuple[int, ...]:
        parts = tag.lstrip("v").split(".")
        if not all(part.isdigit() for part in parts):
            raise ValueError(f"release tag is not a semver pin: {tag}")
        return tuple(int(part) for part in parts)
    tag = max(tags, key=version_key)
    manifest = load_release_manifest(root, release_tag=tag)
    return tag, manifest["manifest_sha256"]


def pinned_division_keys(root: Path = ROOT, release_tag: str | None = None) -> list[str]:
    """Division keys of the pinned grid release, read from its verified snapshot."""
    if release_tag is None:
        release_tag, _ = pinned_release(root)
    catalogue = json.loads(
        load_release_artifact(root, "reference/operating-catalogue.v1.json", release_tag=release_tag)
    )
    keys = sorted(
        d["division_key"] for d in catalogue["definitions"] if d.get("kind") == "division"
    )
    if not keys or len(keys) != len(set(keys)):
        raise ValueError("pinned release catalogue has no unique division keys")
    return keys


def is_check(row: dict) -> bool:
    return bool(row["checked_by"].strip()) or row["status"] != "UNVERIFIED"


def check_layer(row: dict) -> str:
    """Layer of one ledger check under the documented mechanical rule."""
    checked_by = (row.get("checked_by") or "").strip()
    if not checked_by:
        # A performed check nobody can be attributed to cannot be layered.
        raise ValueError(
            f"ambiguous check for {row.get('division_key')!r}: status "
            f"{row.get('status')!r} but checked_by is empty"
        )
    return "L5" if "practitioner" in checked_by.lower() else "L3"


def check_id(row: dict) -> str:
    identity = [
        row["division_key"], row["anchor_type"], row["anchor_text"], row["source_url_or_doc"],
    ]
    digest = hashlib.sha256(canonical_json(identity)).hexdigest()[:12]
    return f"chk-{row['division_key']}-{row['anchor_type'].lower()}-{digest}"


def _ledger_binding(root: Path, rows: list[dict]) -> dict:
    run_dir = current_run(root)
    ledger = root / run_dir / LEDGER_NAME
    release_tag, manifest_sha256 = pinned_release(root)
    return {
        "run_dir": run_dir,
        "ledger_path": f"{run_dir}/{LEDGER_NAME}",
        "ledger_sha256": sha256_bytes(ledger.read_bytes()),
        "ledger_rows": len(rows),
        "release_tag": release_tag,
        "release_manifest_sha256": manifest_sha256,
    }


def build_inventory(root: Path = ROOT) -> dict:
    """The per-division check inventory derived from the ledger."""
    rows = parse_ledger(root)
    pinned = set(pinned_division_keys(root))
    checks = []
    for row in rows:
        if not is_check(row):
            continue
        division = row["division_key"]
        if division not in pinned:
            raise ValueError(f"ledger check names a division outside the pinned release: {division}")
        if row["anchor_type"] not in ANCHOR_TYPES:
            raise ValueError(f"ledger check has an unknown anchor type: {row['anchor_type']!r}")
        checks.append({
            "check_id": check_id(row),
            "division_key": division,
            "layer": check_layer(row),
            "anchor_type": row["anchor_type"],
            "status": row["status"],
            "checked_by": row["checked_by"],
            "checked_ts": row["checked_ts"],
        })
    checks.sort(key=lambda c: (c["division_key"], c["anchor_type"], c["check_id"]))
    ids = [c["check_id"] for c in checks]
    if len(ids) != len(set(ids)):
        raise ValueError("check identity collision: two ledger rows share a check ID")
    by_layer = {layer: 0 for layer in LAYERS}
    for check in checks:
        by_layer[check["layer"]] += 1
    return {
        "schema": "bocg.check-inventory/v1",
        "generated_from": _ledger_binding(root, rows),
        "check_rule": CHECK_RULE,
        "layer_rule": LAYER_RULE,
        "layer_names": dict(LAYER_NAMES),
        "counts": {
            "ledger_rows": len(rows),
            "checks": len(checks),
            "never_checked_rows": len(rows) - len(checks),
            "checks_by_layer": by_layer,
        },
        "checks": checks,
    }


def build_summary(inventory: dict, root: Path = ROOT) -> dict:
    """The reproducible division-by-layer matrix, reconciled to the inventory."""
    pinned = pinned_division_keys(root)
    by_division: dict[str, dict] = {}
    for check in inventory["checks"]:
        entry = by_division.setdefault(
            check["division_key"],
            {"division_key": check["division_key"], "layers": {layer: 0 for layer in LAYERS},
             "check_ids": [], "anchor_types": set()},
        )
        entry["layers"][check["layer"]] += 1
        entry["check_ids"].append(check["check_id"])
        entry["anchor_types"].add(check["anchor_type"])
    divisions = []
    zero_check = []
    counts = {
        "pinned_divisions": len(pinned),
        "zero_check_divisions": 0,
        "divisions_with_checks": 0,
        "four_eyes_only_divisions": 0,
        "automated_only_divisions": 0,
        "four_eyes_and_automated_divisions": 0,
        "total_checks": len(inventory["checks"]),
        "checks_by_layer": dict(inventory["counts"]["checks_by_layer"]),
    }
    for key in pinned:
        entry = by_division.get(key)
        if entry is None:
            zero_check.append(key)
            counts["zero_check_divisions"] += 1
            divisions.append({
                "division_key": key, "coverage": "zero_checks",
                "layers": {layer: 0 for layer in LAYERS}, "total_checks": 0,
                "review_coverage": 0, "automated_coverage": 0, "check_ids": [],
            })
            continue
        counts["divisions_with_checks"] += 1
        layers = entry["layers"]
        review = layers["L5"]
        automated = sum(layers[layer] for layer in LAYERS if layer != "L5")
        if review and automated:
            coverage = "four_eyes_and_automated"
            counts["four_eyes_and_automated_divisions"] += 1
        elif review:
            coverage = "four_eyes_only"
            counts["four_eyes_only_divisions"] += 1
        else:
            coverage = "automated_only"
            counts["automated_only_divisions"] += 1
        divisions.append({
            "division_key": key, "coverage": coverage, "layers": layers,
            "total_checks": review + automated, "review_coverage": review,
            "automated_coverage": automated, "check_ids": sorted(entry["check_ids"]),
        })
    return {
        "schema": "bocg.division-coverage-summary/v1",
        "generated_from": dict(inventory["generated_from"]),
        "check_inventory_path": INVENTORY_PATH,
        "check_rule": CHECK_RULE,
        "layer_rule": LAYER_RULE,
        "layers": list(LAYERS),
        "layer_names": dict(LAYER_NAMES),
        "counts": counts,
        "zero_check_divisions": zero_check,
        "divisions": divisions,
    }


def build_backlog(summary: dict, inventory: dict) -> dict:
    """Prioritised backlog of four-eyes-only divisions and cheaper controls."""
    by_division: dict[str, list[dict]] = {}
    for check in inventory["checks"]:
        if check["layer"] == "L5":
            by_division.setdefault(check["division_key"], []).append(check)
    entries = []
    selected = sorted(
        (
            division
            for division in summary["divisions"]
            if division["coverage"] == "four_eyes_only"
        ),
        key=lambda division: (-len(by_division.get(division["division_key"], [])),
                               division["division_key"]),
    )
    for division in selected:
        four_eyes = by_division[division["division_key"]]
        controls = sorted(
            {CHEAPER_CONTROLS[check["anchor_type"]] for check in four_eyes}
        )
        entries.append({
            "division_key": division["division_key"],
            "check_ids": sorted(check["check_id"] for check in four_eyes),
            "four_eyes_checks": len(four_eyes),
            "automated_coverage": division["automated_coverage"],
            "cheaper_controls_to_investigate": controls,
        })
    return {
        "schema": "bocg.division-coverage-backlog/v1",
        "generated_from": dict(summary["generated_from"]),
        "division_coverage_summary_path": SUMMARY_PATH,
        "prioritisation": PRIORITISATION,
        "counts": {
            "four_eyes_only_divisions": len(entries),
            "entries": len(entries),
        },
        "cheaper_control_candidates": dict(CHEAPER_CONTROLS),
        "entries": entries,
    }


def build_all(root: Path = ROOT) -> dict[str, dict]:
    inventory = build_inventory(root)
    summary = build_summary(inventory, root=root)
    backlog = build_backlog(summary, inventory)
    return {
        INVENTORY_PATH: inventory,
        SUMMARY_PATH: summary,
        BACKLOG_PATH: backlog,
    }


def render(value: dict) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    artifacts = build_all()
    stale = []
    for relative, value in artifacts.items():
        destination = ROOT / relative
        expected = render(value)
        if args.check:
            if not destination.exists() or destination.read_text(encoding="utf-8") != expected:
                stale.append(relative)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(expected, encoding="utf-8")
            print("Wrote", relative)
    if args.check:
        if stale:
            raise SystemExit(
                "check-inventory artifacts are stale; regenerate before release: "
                + ", ".join(stale)
            )
        inventory = artifacts[INVENTORY_PATH]
        summary = artifacts[SUMMARY_PATH]
        print(
            "Check inventory reproduces exactly "
            f"({inventory['counts']['checks']} checks across "
            f"{summary['counts']['pinned_divisions']} pinned divisions; "
            f"{summary['counts']['zero_check_divisions']} zero-check, "
            f"{summary['counts']['four_eyes_only_divisions']} four-eyes-only)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
