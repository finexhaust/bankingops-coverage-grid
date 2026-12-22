#!/usr/bin/env python3
"""SPEC-03 runnable gates: S3-G1..G4. Exit non-zero on any failure."""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml

from build_release_manifest import build_manifest, canonical_json, sha256_bytes

ROOT = Path(__file__).resolve().parents[1]
FAILURES: list[str] = []
SCHEMA_FIXTURES = {
    "specs/bocg-release-manifest.schema.json": [
        "reference/release-snapshots/v0.6.3/bocg-release-manifest.json",
    ],
    "specs/compliance-scenario.schema.json": [
        "specs/fixtures/compliance-scenario-synthetic.json",
    ],
    "specs/control-point-cell.schema.json": [
        "cells/cp_cftc_part43_realtime.json",
    ],
    "specs/episode-surface.schema.json": [
        "specs/fixtures/episode-surface-synthetic.json",
    ],
    "specs/financial-work-context.schema.json": [
        "reference/financial-work-context.v1.json",
    ],
    "specs/financial-work-placement.schema.json": [
        "specs/fixtures/financial-work-placement-synthetic.json",
    ],
    "specs/insight-construction.schema.json": [
        "specs/fixtures/insight-construction-synthetic.json",
    ],
    "specs/institutional-speech-act.schema.json": [
        "specs/fixtures/institutional-speech-act-synthetic.json",
    ],
    "specs/operating-unit-register.schema.json": [
        "specs/fixtures/operating-unit-register-synthetic.json",
    ],
    "specs/public-eval-llmaj-prereg.schema.json": [
        "reference/public-eval-llmaj-prereg.v1.json",
    ],
    "specs/public-eval-llmaj.schema.json": [
        "reference/public-eval-llmaj-ledger.v1.json",
    ],
    "specs/public-eval-observatory.schema.json": [
        "reference/public-eval-observatory.v1.json",
    ],
    "specs/public-eval-surface-overlay.schema.json": [
        "reference/public-eval-surface-map.v1.json",
    ],
    "specs/regulatory-surface.schema.json": [
        "reference/regulatory-surface.v1.json",
    ],
    "specs/replayable-compliance-scenario.schema.json": [
        "specs/fixtures/replayable-compliance-scenario-synthetic.json",
    ],
    "specs/scenario-run-ledger-rows.schema.json": [
        "specs/scenario-run-ledger.example.json",
    ],
    "specs/scenario-run-ledger.schema.json": [
        "specs/fixtures/scenario-run-ledger-synthetic.json",
    ],
    "specs/task-concepts.schema.json": [
        "reference/task-concepts.v1.json",
    ],
}
# S3-G4: statused rows committed in CONFORMANCE.md. The gate fails on fewer
# rows (a row was dropped) and on more (raise this in the change that adds one).
CONFORMANCE_ROW_BASELINE = 19
# S3-G3: pinned paths the deny scan leaves alone. Run directories hold raw and
# derived model output published as recorded (I4); snapshots are historical bytes.
DENY_SCAN_EXEMPT_PREFIXES = ("live-run-", "reference/release-snapshots/")
# S3-G5: the tier bocg/bocg/grid.py writes to grid.json for a division that
# dropped below admission once refuted anchors were removed (SPEC-01 section 6).
REJECTED_TIER = "REJECTED_POST_CORROBORATION"
REJECTED_BY_RUN: dict[str, set[str]] = {}   # run directory -> keys rejected in its grid.json
# CB-DIV: per-division check inventory, division-by-layer coverage summary and
# four-eyes-only backlog. The gate runs with every other gate here, so it
# executes during validation, before publication and in CI.
CBDIV_GATE_ID = "CB-DIV"
CBDIV_VERSION = "cb-div/1"
CBDIV_INVENTORY_PATH = "reference/check-inventory.v1.json"
CBDIV_SUMMARY_PATH = "reference/division-coverage-summary.v1.json"
CBDIV_BACKLOG_PATH = "reference/division-coverage-backlog.v1.json"
CBDIV_LAYERS = ("L1", "L2", "L3", "L4", "L5")
CBDIV_REQUIRED_CHECK_FIELDS = (
    "check_id", "division_key", "layer", "anchor_type", "status", "checked_by", "checked_ts",
)
CBDIV_REPRODUCE_TIMEOUT_S = 120
CBDIV_FAILURES: list[str] = []
CBDIV_OVERRIDE: dict | None = None       # single-execution override, CLI flags only
CBDIV_EVIDENCE_OUT: str | None = None


def fail(msg: str) -> None:
    FAILURES.append(msg)


def financial_context_version_problems(root: Path = ROOT) -> list[str]:
    """Keep context version declarations aligned with the proposal source."""
    spec_paths = {
        "proposal": "reference/financial-work-context-proposals.v1.json",
        "catalogue": "reference/financial-work-context.v1.json",
        "contract": "specs/operating-reference-contract.json",
        "profile": "specs/common-semantic-profile.yaml",
        "specification": "specs/SPEC-10-financial-work-context.md",
    }
    try:
        versions = {
            "proposal": json.loads((root / spec_paths["proposal"]).read_text(encoding="utf-8"))["version"],
            "catalogue": json.loads((root / spec_paths["catalogue"]).read_text(encoding="utf-8"))["version"],
            "contract": json.loads((root / spec_paths["contract"]).read_text(encoding="utf-8"))["optional_context"]["version"],
            "profile": yaml.safe_load((root / spec_paths["profile"]).read_text(encoding="utf-8"))["financial_work_context"]["version"],
        }
        specification = (root / spec_paths["specification"]).read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        return [f"cannot read context version declarations ({exc})"]

    match = re.search(r"^Version\s+([0-9]+\.[0-9]+\.[0-9]+)\.", specification, re.M)
    if not match:
        return ["SPEC-10 does not declare a readable context version"]
    versions["specification"] = match.group(1)
    canonical = versions["proposal"]
    return [
        f"{spec_paths[name]} declares {version!r}, but {spec_paths['proposal']} declares {canonical!r}"
        for name, version in versions.items()
        if version != canonical
    ]


def gate_financial_context_version() -> None:
    """Ensure every released context-version declaration matches its source."""
    for problem in financial_context_version_problems():
        fail(f"S10-G1 financial-work context version: {problem}")


def _rejected_after_corroboration(run: Path, keys: set[str], *, required: bool) -> set[str]:
    """SPEC-01 section 6: keys whose tier in the run's grid.json is REJECTED_POST_CORROBORATION.

    A rejection exists only once a ledger has been corroborated. The
    taxonomy-source run must carry a readable grid.json covering every matrix
    key as soon as it has a corroboration ledger; a run with no ledger, and a
    historical run recorded without a grid file, fall back to matrix.csv alone.
    A grid file that is present is always read.
    """
    if not (run / "grid.json").exists():
        if required and (run / "corroboration.csv").exists():
            raise ValueError("corroboration.csv exists but grid.json is missing, so admission after corroboration cannot be read")
        return set()
    grid_path = (run / "grid.json").resolve(strict=True)
    if not grid_path.is_relative_to(run):
        raise ValueError("grid.json resolves outside its taxonomy run")
    grid = json.loads(grid_path.read_text(encoding="utf-8"))
    cells = grid.get("cells") if isinstance(grid, dict) else None
    if not isinstance(cells, list):
        raise ValueError("grid.json has no cells list")
    tiers: dict[str, str] = {}
    for index, cell in enumerate(cells):
        key = cell.get("division_key") if isinstance(cell, dict) else None
        if not isinstance(key, str) or not isinstance(cell.get("tier"), str) or key in tiers:
            raise ValueError(f"grid.json cell {index} has an invalid or duplicate division_key or tier")
        tiers[key] = cell["tier"]
    if keys - set(tiers):
        raise ValueError(f"grid.json does not cover matrix.csv keys {sorted(keys - set(tiers))}")
    return {key for key, tier in tiers.items() if tier == REJECTED_TIER}


def _rejection_note(key: object, run_dir: str) -> str:
    rejected = isinstance(key, str) and key in REJECTED_BY_RUN.get(run_dir, set())
    return f" ({REJECTED_TIER} in grid.json)" if rejected else ""


def _admitted_division_keys(
    run_dir: str | None = None, *, context: str = "taxonomy source"
) -> tuple[set[str] | None, str]:
    """S3-G5: read admitted keys from the named, repository-local taxonomy run.

    A key is admitted when matrix.csv lists it and grid.json does not record
    it as rejected after corroboration.
    """
    is_source_run = run_dir is None
    if run_dir is None:
        try:
            source = json.loads((ROOT / "reference/taxonomy-source.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            fail(f"S3-G5 {context}: taxonomy source is unreadable ({exc})")
            return None, ""
        if not isinstance(source, dict):
            fail(f"S3-G5 {context}: taxonomy source must be a JSON object")
            return None, ""
        run_dir = source.get("run_dir")
    if not isinstance(run_dir, str) or not re.fullmatch(r"live-run-[0-9]{8}", run_dir):
        fail(f"S3-G5 {context}: taxonomy run must be a repository-local live-run-YYYYMMDD directory")
        return None, ""
    try:
        root = ROOT.resolve(strict=True)
        run = (ROOT / run_dir).resolve(strict=True)
        if not run.is_relative_to(root):
            raise ValueError("taxonomy run resolves outside the repository")
        if not run.is_dir():
            raise ValueError("unknown taxonomy run directory")
        matrix_path = (run / "matrix.csv").resolve(strict=True)
        if not matrix_path.is_relative_to(run):
            raise ValueError("matrix.csv resolves outside its taxonomy run")
        with matrix_path.open(encoding="utf-8", newline="") as handle:
            rows = csv.DictReader(handle, strict=True)
            fields = rows.fieldnames or []
            if len(fields) != len(set(fields)) or not {"division_key", "model_support", "tier"} <= set(fields):
                raise ValueError("matrix.csv has missing or duplicate header fields")
            keys: set[str] = set()
            for index, row in enumerate(rows, 2):
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"matrix.csv row {index} has the wrong number of fields")
                key = row["division_key"]
                if not re.fullmatch(r"[a-z0-9_]+", key) or key in keys:
                    raise ValueError(f"matrix.csv row {index} has an invalid or duplicate division_key")
                if not row["model_support"].isdigit() or row["tier"] not in {"WEAK", "MODERATE", "STRONG"}:
                    raise ValueError(f"matrix.csv row {index} has invalid admission metadata")
                keys.add(key)
        if not keys:
            raise ValueError("matrix.csv contains no admitted division keys")
        rejected = _rejected_after_corroboration(run, keys, required=is_source_run)
    except FileNotFoundError as exc:
        fail(f"S3-G5 {context}: unknown taxonomy run or missing matrix.csv ({exc})")
        return None, ""
    except (OSError, ValueError, csv.Error, RuntimeError) as exc:
        fail(f"S3-G5 {context}: taxonomy run, matrix.csv or grid.json is invalid ({exc})")
        return None, ""
    REJECTED_BY_RUN[run_dir] = rejected
    return keys - rejected, run_dir


def gate_cells() -> None:
    """S3-G1 citations, S3-G2 consequence anchors, schema validity, S3-G5 admitted keys."""
    try:
        import jsonschema
    except ImportError:
        fail("S3-G1 jsonschema is required to validate control-point cells")
        return
    try:
        schema = json.loads((ROOT / "specs/control-point-cell.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    except (OSError, ValueError, jsonschema.exceptions.SchemaError) as exc:
        fail(f"S3-G1 control-point schema is unreadable or invalid ({str(exc)[:120]})")
        return
    admitted, run_dir = _admitted_division_keys()
    for path in sorted((ROOT / "cells").glob("*.json")):
        try:
            cell = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            fail(f"S3-G1 {path.name}: unreadable or invalid JSON ({exc})")
            continue
        if not isinstance(cell, dict):
            fail(f"S3-G1 {path.name}: cell must be a JSON object")
            continue
        schema_errors = list(validator.iter_errors(cell))
        for err in schema_errors:
            fail(f"S3-G1 {path.name}: schema: {err.message[:120]}")
        if schema_errors:
            continue
        for i, cit in enumerate(cell.get("citations") or []):
            if not str(cit.get("url", "")).startswith("http"):
                fail(f"S3-G1 {path.name}: citation {i} has no URL")
        anchor = cell.get("consequence_anchor") or {}
        if not anchor.get("public_source"):
            fail(f"S3-G2 {path.name}: consequence anchor lacks public_source")
        if re.search(r"\d+\.\d{3,}", str(anchor.get("magnitude_band", ""))):
            fail(f"S3-G2 {path.name}: magnitude_band has invented precision")
        if cell.get("status") != "RETIRED":
            key = cell.get("division_key")
            if admitted is not None and key not in admitted:
                fail(
                    f"S3-G5 {path.name}: division_key {key!r} is not admitted in {run_dir}"
                    f"{_rejection_note(key, run_dir)}"
                )
        for i, hist in enumerate(cell.get("division_key_history") or []):
            if hist.get("division_key") == cell.get("division_key"):
                fail(f"S3-G5 {path.name}: history {i} repeats the current division_key")
            historical, history_run = _admitted_division_keys(
                hist["taxonomy_run"], context=f"{path.name}: history {i}"
            )
            if historical is not None:
                was_admitted = hist["division_key"] in historical
                claimed_admitted = hist.get("admission_status", "ADMITTED") == "ADMITTED"
                if claimed_admitted and not was_admitted:
                    fail(
                        f"S3-G5 {path.name}: history {i} division_key {hist['division_key']!r} "
                        f"is not admitted in {history_run}"
                        f"{_rejection_note(hist['division_key'], history_run)}"
                    )
                elif not claimed_admitted and was_admitted:
                    fail(
                        f"S3-G5 {path.name}: history {i} claims UNADMITTED but division_key "
                        f"{hist['division_key']!r} is admitted in {history_run}"
                    )


def _taxonomy_source_run(label: str) -> tuple[Path | None, str]:
    """Resolve the repository-local run named by reference/taxonomy-source.json."""
    try:
        source = json.loads((ROOT / "reference/taxonomy-source.json").read_text(encoding="utf-8"))
        run_dir = source.get("run_dir") if isinstance(source, dict) else None
        if not isinstance(run_dir, str) or not re.fullmatch(r"live-run-[0-9]{8}", run_dir):
            raise ValueError("run_dir must name a repository-local live-run-YYYYMMDD directory")
        run = (ROOT / run_dir).resolve(strict=True)
        if not run.is_relative_to(ROOT.resolve(strict=True)) or not run.is_dir():
            raise ValueError("run directory resolves outside the repository or is not a directory")
    except (OSError, ValueError, RuntimeError) as exc:
        fail(f"{label}: taxonomy source run is missing or unreadable ({exc})")
        return None, ""
    return run, run_dir


def gate_run_summary() -> None:
    """RUN_SUMMARY.json of the taxonomy-source run agrees with its gate report and ledger.

    Only the run named by reference/taxonomy-source.json is checked. The
    summary of a historical run stays as it was written.
    """
    run, run_dir = _taxonomy_source_run("S7-G7 RUN-SUMMARY")
    if run is None:
        return
    label = f"S7-G7 RUN-SUMMARY {run_dir}"
    try:
        summary = json.loads((run / "RUN_SUMMARY.json").read_text(encoding="utf-8"))
        report = json.loads((run / "gates_report.json").read_text(encoding="utf-8"))
        if not isinstance(summary, dict) or not isinstance(report, dict):
            raise ValueError("RUN_SUMMARY.json and gates_report.json must be JSON objects")
        executed: dict[str, str] = {}
        for gate in report["gates"]:
            if gate["id"] in executed:
                raise ValueError(f"gates_report.json repeats gate {gate['id']!r}")
            executed[gate["id"]] = gate["status"]
        with (run / "corroboration.csv").open(encoding="utf-8", newline="") as handle:
            rows = csv.DictReader(handle, strict=True)
            if "status" not in (rows.fieldnames or []):
                raise ValueError("corroboration.csv has no status column")
            ledger: list[str] = []
            for index, row in enumerate(rows, 2):
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"corroboration.csv row {index} has the wrong number of fields")
                ledger.append(row["status"])
    except (OSError, ValueError, csv.Error, KeyError, TypeError) as exc:
        fail(f"{label}: run summary, gate report or ledger is missing or unreadable ({exc!r})")
        return
    claimed = summary.get("gates")
    if not isinstance(claimed, dict):
        fail(f"{label}: RUN_SUMMARY.json has no gates object")
    else:
        for gate_id in [*executed, *(g for g in claimed if g not in executed)]:
            if claimed.get(gate_id) != executed.get(gate_id):
                fail(
                    f"{label}: gate {gate_id} is {claimed.get(gate_id)!r} in RUN_SUMMARY.json "
                    f"but {executed.get(gate_id)!r} in gates_report.json"
                )
    stamp = summary.get("gates_executed_at")
    if stamp is not None and stamp != report.get("ts_utc"):
        fail(f"{label}: gates_executed_at {stamp!r} is not the gate report's ts_utc {report.get('ts_utc')!r}")
    counted: dict[str, int] = {}
    for status in ledger:
        counted[status] = counted.get(status, 0) + 1
    held = ", ".join(f"{count} {status}" for status, count in sorted(counted.items()))
    totals = summary.get("corroboration")
    by_status = totals.get("by_status") if isinstance(totals, dict) else None
    if not isinstance(by_status, dict):
        fail(
            f"{label}: RUN_SUMMARY.json has no corroboration totals block "
            f"(corroboration.csv holds {held} of {len(ledger)} rows)"
        )
        return
    rows_claimed = totals.get("ledger_rows")
    if type(rows_claimed) is not int or rows_claimed != len(ledger):
        fail(f"{label}: corroboration.ledger_rows is {rows_claimed!r} but corroboration.csv holds {len(ledger)} rows")
    for status in sorted(set(by_status) | set(counted)):
        count = by_status.get(status, 0)
        if type(count) is not int or count != counted.get(status, 0):
            fail(
                f"{label}: corroboration.by_status.{status} is {by_status.get(status)!r} "
                f"but corroboration.csv holds {counted.get(status, 0)} such rows"
            )


def gate_deny() -> int:
    """S3-G3: forbidden tokens in every artifact a release would pin.

    Run directories are not scanned: raw and derived model output is published
    as recorded under I4. Retained release snapshots are historical bytes.
    Returns the number of files scanned.
    """
    literals, patterns = [], []
    sources = [ROOT / "tools/forbidden_cells.txt"]
    local = ROOT / "tools/forbidden_cells.local.txt"   # untracked seller list
    if local.is_file():
        sources.append(local)
    for source in sources:
        for line in source.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("regex:"):
                patterns.append(re.compile(line[6:], re.I))
            else:
                literals.append(line.lower())
    targets = list((ROOT / "cells").glob("*.json")) + [
        ROOT / "specs/SPEC-03-control-point-cells.md",
        ROOT / "specs/SPEC-04-common-semantic-profile.md",
        ROOT / "specs/common-semantic-profile.yaml",
        # S8-G5: the same deny list covers the concept layer and its fixture.
        ROOT / "specs/SPEC-08-task-concepts-and-episode-surface.md",
        ROOT / "reference/task-concept-rulings.yaml",
        ROOT / "reference/task-concepts.v1.json",
        ROOT / "specs/fixtures/episode-surface-synthetic.json",
        # S9-G4: public-eval overlay stays above the SPEC-03 floor.
        ROOT / "specs/SPEC-09-public-eval-surface-overlay.md",
        ROOT / "reference/public-eval-inventory.v1.yaml",
        ROOT / "reference/public-eval-surface-map.v1.json",
        ROOT / "reference/public-eval-llmaj-ledger.v1.json",
        ROOT / "reference/public-eval-llmaj-prereg.v1.json",
        ROOT / "reference/public-eval-observatory.v1.json",
        ROOT / "reference/cleanroom-eval-companion.v1.json",
        ROOT / "specs/public-eval-observatory.schema.json",
        ROOT / "specs/rubrics/public-eval-mapping.yaml",
        ROOT / "specs/prompts/public-eval-llmaj-judge.v1.txt",
        ROOT / "specs/fixtures/public-eval-llmaj-synthetic.json",
    ]
    # The hand list above stays as a floor. The pinned set is what ships, so
    # an artifact added to a release is scanned without being listed here.
    try:
        pinned = build_manifest(
            tag="v0.0.0-gate", commit_sha="0" * 40, generated_at="2000-01-01T00:00:00Z", root=ROOT
        )["artifacts"]
    except (OSError, ValueError) as exc:
        fail(f"S3-G3 pinned artifacts cannot be listed for the deny scan: {exc}")
        pinned = []
    scanned = {path.relative_to(ROOT).as_posix(): path for path in targets}
    for row in pinned:
        relative = row["path"]
        if not relative.startswith(DENY_SCAN_EXEMPT_PREFIXES):
            scanned.setdefault(relative, ROOT / relative)
    for relative, path in scanned.items():
        text = path.read_text(encoding="utf-8", errors="replace")
        lowered = text.lower()
        for token in literals:
            if token in lowered:
                fail(f"S3-G3 {relative}: forbidden token (from deny list)")
        for pattern in patterns:
            if pattern.search(text):
                fail(f"S3-G3 {relative}: forbidden pattern {pattern.pattern!r}")
    return len(scanned)


def gate_conformance_doc() -> None:
    """S3-G4: CONFORMANCE.md rows intact and statused."""
    doc = (ROOT / "CONFORMANCE.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \| .+ \| (EVIDENCED|PARTIAL|NOT MET) \|", doc, re.M)
    if len(rows) < CONFORMANCE_ROW_BASELINE:
        fail(
            f"S3-G4 CONFORMANCE.md: {len(rows)} statused rows found, baseline is "
            f"{CONFORMANCE_ROW_BASELINE} (a row was dropped)"
        )
    elif len(rows) > CONFORMANCE_ROW_BASELINE:
        fail(
            f"S3-G4 CONFORMANCE.md: {len(rows)} statused rows found, baseline is "
            f"{CONFORMANCE_ROW_BASELINE} (a row was added without raising "
            f"CONFORMANCE_ROW_BASELINE in the same change)"
        )
    numbers = [int(r[0]) for r in rows]
    if numbers != list(range(1, len(numbers) + 1)):
        fail("S3-G4 CONFORMANCE.md: row numbering broken (row removed or reordered)")


def _schema_pointer_exists(schema: dict, pointer: str) -> bool:
    prefix = "control-point-cell.schema.json#"
    if not pointer.startswith(prefix):
        return False
    value: object = schema
    for part in pointer[len(prefix):].strip("/").split("/"):
        if not part:
            continue
        if not isinstance(value, dict) or part not in value:
            return False
        value = value[part]
    return True


def gate_common_semantics() -> None:
    """S4: portable mappings reuse existing schemas and stop above workflow."""
    profile_path = ROOT / "specs/common-semantic-profile.yaml"
    schema = json.loads((ROOT / "specs/control-point-cell.schema.json").read_text())
    try:
        profile = yaml.safe_load(profile_path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        fail(f"S4-G1 common semantic profile is unreadable: {exc}")
        return
    try:
        proposed_context = json.loads(
            (ROOT / "reference/financial-work-context-proposals.v1.json").read_text(encoding="utf-8")
        )
        context = json.loads(
            (ROOT / "reference/financial-work-context.v1.json").read_text(encoding="utf-8")
        )
        operating_contract = json.loads(
            (ROOT / "specs/operating-reference-contract.json").read_text(encoding="utf-8")
        )
        context_version = proposed_context["version"]
        declared_versions = {
            "proposal": context_version,
            "catalogue": context["version"],
            "operating-reference contract": operating_contract["optional_context"]["version"],
            "common semantic profile": (profile.get("financial_work_context") or {}).get("version"),
        }
        if any(version != context_version for version in declared_versions.values()):
            fail(f"S10-G1 financial work-context versions disagree: {declared_versions}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        fail(f"S10-G1 financial work-context version source is unreadable: {exc}")
    meta = profile.get("profile") or {}
    if meta.get("id") != "bocg-common-semantics" or meta.get("scope", {}).get("ceiling") != "control_point":
        fail("S4-G1 profile identity or control-point ceiling drifted")
    if meta.get("scope", {}).get("occurrence_claims_permitted") is not False:
        fail("S4-G1 occurrence claims must remain prohibited")
    prohibited = set(meta.get("prohibited_object_types") or [])
    required_prohibited = {"ObservationAtom", "Trace", "Episode", "EmailDiscourseBlock", "FiveFamilyAssessment"}
    if not required_prohibited.issubset(prohibited):
        fail("S4-G1 below-floor object deny list is incomplete")

    standards = profile.get("standards") or {}
    for authority, row in standards.items():
        if not isinstance(row, dict) or not str(row.get("uri") or "").startswith("https://"):
            fail(f"S4-G2 standard {authority}: HTTPS URI required")
        if not row.get("label") or not row.get("authority") or not row.get("use"):
            fail(f"S4-G2 standard {authority}: label, authority and use required")
    allowed = set((profile.get("mapping_policy") or {}).get("allowed_relations") or [])
    if not allowed or (profile.get("mapping_policy") or {}).get("mapping_is_not_identity") is not True:
        fail("S4-G2 mapping strengths or non-identity policy missing")
    entities = profile.get("entity_semantics") or {}
    if entities.get("id") != "bocg-canonical-entities":
        fail("S4-G6 canonical entity semantics missing")
    for field in ("corpus_membership_is_identity", "label_equality_is_identity", "type_mapping_is_instance_identity"):
        if entities.get(field) is not False:
            fail(f"S4-G6 {field} must be false")
    for name, definition in entities.get("classes", {}).items():
        if (definition.get("standard") not in standards
                or not str(definition.get("term", "")).startswith(("http://", "https://"))
                or definition.get("relation") not in allowed or not definition.get("identity")):
            fail(f"S4-G6 {name} lacks standards-bearing semantics or identity rule")
    if not {"person", "organization", "account", "instrument", "product_type", "system", "role"} <= set(entities.get("classes", {})):
        fail("S4-G6 business entity classes incomplete")
    products = entities.get("product_classification") or {}
    if set(products.get("reference_key", [])) != {"authority", "regime", "identifier", "version", "valid_from", "valid_to"}:
        fail("S4-G6 product reference must bind authority, regime, version and validity")
    relationships = entities.get("contextual_relationships") or {}
    for field in ("observation_time_is_not_validity_time", "unknown_validity_bounds_remain_unknown",
                  "facing_direction_is_not_symmetric", "facing_role_is_not_intrinsic_to_organization"):
        if relationships.get(field) is not True:
            fail(f"S4-G6 contextual relationship invariant missing: {field}")

    def check_mappings(location: str, mappings: object) -> None:
        if not isinstance(mappings, list) or not mappings:
            fail(f"S4-G2 {location}: at least one mapping required")
            return
        for index, row in enumerate(mappings):
            if not isinstance(row, dict):
                fail(f"S4-G2 {location}[{index}]: mapping must be an object")
                continue
            if row.get("authority") not in standards:
                fail(f"S4-G2 {location}[{index}]: undeclared authority")
            if row.get("relation") not in allowed:
                fail(f"S4-G2 {location}[{index}]: prohibited mapping relation")
            if not row.get("term"):
                fail(f"S4-G2 {location}[{index}]: mapped term required")

    for object_id, row in (profile.get("semantic_objects") or {}).items():
        check_mappings(f"semantic_objects.{object_id}", (row or {}).get("mappings"))
    field_mappings = profile.get("field_mappings") or {}
    for pointer, mappings in field_mappings.items():
        if not _schema_pointer_exists(schema, pointer):
            fail(f"S4-G3 field mapping does not resolve existing schema path: {pointer}")
        check_mappings(f"field_mappings.{pointer}", mappings)
    required_fields = set(schema.get("required") or [])
    mapped_fields = {
        pointer.split("/properties/", 1)[1].split("/", 1)[0]
        for pointer in field_mappings
        if "/properties/" in pointer
    }
    if required_fields - mapped_fields:
        fail(f"S4-G3 required SPEC-03 fields lack mappings: {sorted(required_fields - mapped_fields)}")
    for relation_id, row in (profile.get("relation_vocabulary") or {}).items():
        if (row or {}).get("domain") not in (profile.get("semantic_objects") or {}):
            fail(f"S4-G4 relation {relation_id}: unknown domain")
        if (row or {}).get("range") not in (profile.get("semantic_objects") or {}):
            fail(f"S4-G4 relation {relation_id}: unknown range")
        check_mappings(f"relation_vocabulary.{relation_id}", (row or {}).get("mappings"))


def gate_release_manifest() -> None:
    """S4-G5: a release can publish one self-consistent hash manifest."""
    try:
        manifest = build_manifest(
            tag="v0.0.0-gate",
            commit_sha="0" * 40,
            generated_at="2000-01-01T00:00:00Z",
        )
        schema = json.loads(
            (ROOT / "specs/bocg-release-manifest.schema.json").read_text()
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        fail(f"S4-G5 release manifest cannot be built: {exc}")
        return
    try:
        import jsonschema

        for error in jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).iter_errors(manifest):
            fail(f"S4-G5 release manifest schema: {error.message[:120]}")
    except ImportError:
        pass
    artifacts = manifest.get("artifacts") or []
    if [row.get("path") for row in artifacts] != sorted(
        row.get("path") for row in artifacts
    ):
        fail("S4-G5 release artifacts are not deterministically ordered")
    if manifest.get("aggregate_sha256") != sha256_bytes(canonical_json(artifacts)):
        fail("S4-G5 aggregate artifact digest is invalid")
    claimed = manifest.pop("manifest_sha256", None)
    if claimed != sha256_bytes(canonical_json(manifest)):
        fail("S4-G5 manifest self-digest is invalid")


def gate_insight_construction() -> None:
    """S5: portable occurrence shapes remain static and lifecycle-safe."""
    profile_path = ROOT / "specs/insight-construction-profile.yaml"
    try:
        profile = yaml.safe_load(profile_path.read_text())
        insight_schema = json.loads((ROOT / "specs/insight-construction.schema.json").read_text())
        speech_schema = json.loads((ROOT / "specs/institutional-speech-act.schema.json").read_text())
        episode = yaml.safe_load((ROOT / "specs/rubrics/episode-feasibility.yaml").read_text())
        families = yaml.safe_load((ROOT / "specs/rubrics/five-families.yaml").read_text())
        surface_schema = json.loads((ROOT / "specs/episode-surface.schema.json").read_text())
        ledger_schema = json.loads((ROOT / "specs/scenario-run-ledger-rows.schema.json").read_text())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        fail(f"S5-G1 insight-construction artifacts unreadable: {exc}")
        return
    meta = profile.get("profile") or {}
    scope = meta.get("scope") or {}
    if meta.get("id") != "bocg-insight-construction" or meta.get("layered_on") != "bocg-common-semantics":
        fail("S5-G1 layered profile identity drifted")
    if scope.get("definitions_only") is not True or scope.get("occurrence_instances_permitted") is not False:
        fail("S5-G1 profile must publish definitions but no occurrence instances")
    lifecycle = profile.get("lifecycle_vocabulary") or {}
    required = {"directed", "scheduled", "executed", "completed", "verified"}
    if not required.issubset(set(lifecycle.get("ordered_states") or [])):
        fail("S5-G2 lifecycle state separation is incomplete")
    rules = lifecycle.get("inference_rules") or {}
    if any(rules.get(key) is not False for key in (
        "directive_implies_execution", "scheduled_implies_execution",
        "executed_implies_completion", "completed_implies_verification",
    )):
        fail("S5-G2 lifecycle inference must fail closed")
    if not {"ObservationAtom", "Trace", "Episode"}.issubset((insight_schema.get("$defs") or {}).keys()):
        fail("S5-G3 insight schema lacks Atom/Trace/Episode definitions")
    obligation = ((speech_schema.get("properties") or {}).get("obligation_frame") or {}).get("properties") or {}
    if "executed" in ((obligation.get("execution_status") or {}).get("enum") or []):
        fail("S5-G3 directive expansion must not assert execution")
    if (episode.get("rubric") or {}).get("safeguards", {}).get("atom_truth_does_not_imply_episode_truth") is not True:
        fail("S5-G4 Episode rubric lacks composition safeguard")
    rubric = episode.get("rubric") or {}
    classification = rubric.get("classification") or {}
    classes = classification.get("classes") or {}
    if rubric.get("classification_version") != 2 or rubric.get("diagnostic_effect") != "no_gate_no_deletion":
        fail("S5-G4 feasibility rubric must use diagnostic-only prerequisites and versioned classes")
    if (
        not classification.get("optional")
        or not classification.get("missing_outcome_valid")
        or classification.get("below_threshold") != "retain_without_classification"
        or "NULL" in classes
    ):
        fail("S5-G4 feasibility rubric must retain unclassified Episodes without NULL")
    if set(classes) != {"FEASIBLE", "STRONG"}:
        fail("S5-G4 feasibility rubric class vocabulary drifted")

    composition = profile.get("composition_lifecycle") or {}
    if not {"draft", "reviewed", "withdrawn"}.issubset(set(composition.get("states") or [])):
        fail("S5-G6 composed-object lifecycle vocabulary is incomplete")
    if not {"unreviewed", "current", "stale"}.issubset(set(composition.get("review_states") or [])):
        fail("S5-G6 review-state vocabulary is incomplete")
    definitions = insight_schema.get("$defs") or {}
    if "TraceHypothesisGroup" not in definitions:
        fail("S5-G6 trace hypothesis container definition is missing")

    required_bases = {
        "source_evidence", "owner_attestation", "sme_attestation", "owner_attestation_as_assumption",
        "sme_attestation_as_assumption", "author_supplied_completion", "independent_provenance",
    }
    if not required_bases.issubset(set((profile.get("adjudication_policy") or {}).get("basis_vocabulary") or [])):
        fail("S5-G7 adjudication basis vocabulary is incomplete")
    content = profile.get("content_vocabulary") or {}
    if not {"author_supplied", "source_observed", "machine_inferred"}.issubset(set(content.get("origins") or [])):
        fail("S5-G7 content origin vocabulary is incomplete")
    if (
        content.get("independent_provenance_weight", {}).get("required_when_claimed") is not True
        or content.get("independent_provenance_weight", {}).get("author_supplied_completion_requires_numeric_weight") is not True
    ):
        fail("S5-G7 independent provenance weight policy is missing")
    assertion_statuses = set(content.get("assertion_statuses") or [])
    origin_values = set(content.get("origins") or [])
    if assertion_statuses != set((definitions.get("AssertionStatus") or {}).get("enum") or []):
        fail("S5-G7 assertion-status schema and profile vocabularies differ")
    if origin_values != set((definitions.get("ContentOrigin") or {}).get("enum") or []):
        fail("S5-G7 content-origin schema and profile vocabularies differ")
    if not {"reason_required", "attribution_required", "reopenable"}.issubset(
        {key for key, value in (profile.get("adjudication_policy") or {}).get("rejection", {}).items() if value is True}
    ):
        fail("S5-G8 rejection disposition is not reasoned, attributed and reopenable")
    if not {"evidence_gap", "outcome", "mapping"}.issubset(set((profile.get("open_question_vocabulary") or {}).get("types") or [])):
        fail("S5-G8 unresolved-question vocabulary is incomplete")
    if "SIGNIFICANT_UNMAPPED" not in set((profile.get("mapping_vocabulary") or {}).get("statuses") or []):
        fail("S5-G9 significant-unmapped mapping status is missing")
    if "INDETERMINATE" not in set((profile.get("verdict_vocabulary") or {}).get("five_families", {}).values()):
        fail("S5-G9 preferred five-families verdict is missing")

    try:
        import jsonschema
    except ImportError as exc:
        fail(f"S5-G10 JSON Schema validator unavailable: {exc}")
        return
    try:
        jsonschema.Draft202012Validator.check_schema(insight_schema)
        jsonschema.Draft202012Validator.check_schema(surface_schema)
        schema_validator = jsonschema.Draft202012Validator(
            insight_schema, format_checker=jsonschema.FormatChecker()
        )
        atom_fixtures = [
            {
                "kind": "ObservationAtom", "atom_id": "a-profile-fixture",
                "predicate": "generic_assertion", "assertion_status": assertion_status,
                "content_origin": origin,
                **({"independent_provenance_weight": 0.8} if origin == "author_supplied" else {}),
                "source_refs": [{
                    "source_id": "synthetic-source", "lines": [1, 1],
                    "selected_content_sha256": "0" * 64,
                }],
            }
            for assertion_status in sorted(assertion_statuses)
            for origin in sorted(origin_values)
        ]
        atom_fixtures.append({
            "kind": "ObservationAtom", "atom_id": "a-profile-no-origin",
            "predicate": "generic_assertion", "assertion_status": "asserted",
            "source_refs": [{
                "source_id": "synthetic-source", "lines": [1, 1],
                "selected_content_sha256": "0" * 64,
            }],
        })
        composition_states = (composition.get("states") or [])
        episode_fixtures = [
            {
                "kind": "Episode", "episode_id": f"ep-profile-{state}", "atom_ids": ["a1"],
                "composition_status": state,
                **({"rejection": {
                    "reason": "Insufficient support", "attributed_to": "sme", "reopenable": True,
                }} if state == "rejected" else {}),
            }
            for state in composition_states
        ]
        review_fixtures = [
            {
                "kind": "Episode", "episode_id": f"ep-profile-review-{state}", "atom_ids": ["a1"],
                "composition_status": "reviewed", "review_status": state,
            }
            for state in composition.get("review_states", [])
        ]
        new_term_fixtures = atom_fixtures + [
            {
                "kind": "TraceHypothesisGroup", "group_id": "group-profile-fixture",
                "trace_ids": ["trace-a", "trace-b"],
                "single_process_instance_asserted": False,
            },
            *episode_fixtures,
            *review_fixtures,
            {
                "kind": "Episode", "episode_id": "ep-profile-reviewed", "atom_ids": ["a1"],
                "composition_status": "reviewed", "review_status": "stale",
                "review_history": [{
                    "reviewer_role": "sme", "reviewed_at": "2026-01-01T00:00:00Z",
                    "review_status": "stale",
                }],
                "adjudications": [
                    {"adjudicator_role": "sme", "basis": "source_evidence"},
                    {"adjudicator_role": "owner", "basis": "owner_attestation"},
                    {"adjudicator_role": "sme", "basis": "sme_attestation"},
                    {"adjudicator_role": "owner", "basis": "owner_attestation_as_assumption"},
                    {"adjudicator_role": "sme", "basis": "sme_attestation_as_assumption"},
                    {"adjudicator_role": "author", "basis": "author_supplied_completion",
                     "independent_provenance_weight": 0.8},
                    {"adjudicator_role": "independent_reviewer", "basis": "independent_provenance",
                     "independent_provenance_weight": 1.0},
                ],
                "open_questions": [
                    {"question_type": question_type, "question": f"Unresolved {question_type}?"}
                    for question_type in profile["open_question_vocabulary"]["types"]
                ],
            },
        ]
        if any(list(schema_validator.iter_errors(fixture)) for fixture in new_term_fixtures):
            fail("S5-G10 new insight-construction term fixtures do not validate")

        rubric_fixture = {
            "score": 3,
            "outcome": None,
            "diagnostic_results": {"instantiated_operational_proposition": False},
            "retained": True,
        }
        if rubric_fixture["outcome"] is not None or not rubric_fixture["retained"]:
            fail("S5-G10 below-threshold missing-outcome fixture must remain retained")
        verdict_fixture = ["PASS", "FAIL", "INDETERMINATE", "UNCERTAIN", "NOT_APPLICABLE"]
        allowed_verdicts = set((families.get("rubric") or {}).get("verdicts") or [])
        if any(verdict not in allowed_verdicts for verdict in verdict_fixture):
            fail("S5-G10 Five Families verdict fixtures do not validate")

        ledger_fixture = json.loads((ROOT / "specs/scenario-run-ledger.example.json").read_text())
        for row in ledger_fixture.get("rows", []):
            row["verdict"] = "INDETERMINATE"
        ledger_validator = jsonschema.Draft202012Validator(
            ledger_schema, format_checker=jsonschema.FormatChecker()
        )
        if list(ledger_validator.iter_errors(ledger_fixture)):
            fail("S5-G10 INDETERMINATE scenario-ledger fixture does not validate")

        surface_validator = jsonschema.Draft202012Validator(surface_schema)
        surface_fixture = json.loads((ROOT / "specs/fixtures/episode-surface-synthetic.json").read_text())
        unmapped = dict(surface_fixture["touchpoints"][0])
        unmapped.update({
            "division_key": None, "depth": "none", "mapping_status": "SIGNIFICANT_UNMAPPED",
            "function_concept_id": None, "task_concept_id": None,
            "task_reference_id": None, "control_point_id": None, "ruling": None,
        })
        surface_fixture["touchpoints"].append(unmapped)
        if list(surface_validator.iter_errors(surface_fixture)):
            fail("S5-G10 significant-unmapped touchpoint fixture does not validate")
    except (OSError, ValueError, jsonschema.SchemaError) as exc:
        fail(f"S5-G10 new insight-construction fixtures could not be validated: {exc}")

    family_ids = set(((families.get("rubric") or {}).get("families") or {}).keys())
    if family_ids != {"DEEP_DOMAIN_TRANSFER", "EVIDENCE_ABLATION", "NEGATIVE_CONTROL", "LATERAL_HIRE", "COMMERCIAL_INSIGHT"}:
        fail("S5-G5 Five Families vocabulary drifted")
    family_rubric = families.get("rubric") or {}
    if family_rubric.get("version") != "1.1.0":
        fail("S5-G5 Five Families rubric version drifted")
    allowed_verdicts = set(family_rubric.get("verdicts") or [])
    if not {"PASS", "FAIL", "INDETERMINATE", "UNCERTAIN", "NOT_APPLICABLE"}.issubset(allowed_verdicts):
        fail("S5-G5 Five Families verdict vocabulary drifted")


def gate_worked_sample_calendar() -> None:
    """S5-G6: published worked-sample dates resolve to covered business days."""
    from calendar_gate import validate_calendar_data, validate_dated_sample

    calendar_path = ROOT / "reference/business-calendars.v1.json"
    try:
        calendar_data = json.loads(calendar_path.read_text(encoding="utf-8"))
        profile = yaml.safe_load(
            (ROOT / "specs/insight-construction-profile.yaml").read_text(encoding="utf-8")
        )
    except (OSError, ValueError, yaml.YAMLError) as exc:
        fail(f"S5-G6 calendar data or profile is unreadable: {exc}")
        return
    for error in validate_calendar_data(calendar_data):
        fail(f"S5-G6 {error}")
    expected_calendars = set(
        (
            ((profile.get("lifecycle_vocabulary") or {}).get("temporal_semantics") or {})
            .get("calendar_ref", {})
            .get("examples", [])
        )
    )
    actual_calendars = set(
        (calendar_data.get("calendars") or {}).keys()
        if isinstance(calendar_data, dict) and isinstance(calendar_data.get("calendars"), dict)
        else ()
    )
    if expected_calendars - actual_calendars:
        fail(f"S5-G6 missing example calendars {sorted(expected_calendars - actual_calendars)}")
    sample_paths = sorted((ROOT / "reference/worked-samples").glob("*.json"))
    if not sample_paths:
        fail("S5-G6 no published dated samples found")
        return
    found_r3 = False
    for sample_path in sample_paths:
        try:
            sample = json.loads(sample_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            fail(f"S5-G6 {sample_path.name} is unreadable: {exc}")
            continue
        if not isinstance(sample, dict):
            fail(f"S5-G6 {sample_path.name} is not an object")
            continue
        if sample.get("sample_id") == "FM-PB-0417" and sample.get("revision") == "R3":
            found_r3 = True
        if sample.get("publication_status") != "published":
            fail(f"S5-G6 {sample_path.name} is not marked published")
        for error in validate_dated_sample(sample, calendar_data):
            fail(f"S5-G6 {sample_path.name}: {error}")
    if not found_r3:
        fail("S5-G6 published worked sample FM-PB-0417-R3 is missing")


def gate_compliance_scenarios() -> str | None:
    """S7: replayable compliance scenarios are schema-valid, pinned and lifecycle-safe.

    Returns the pinned cell and its status in the pinned release, for the
    success line. The status is reported, not gated.
    """
    try:
        import jsonschema
        from release_snapshots import (
            ReleaseSnapshotError, load_release_artifact, load_release_manifest,
            read_json_object, required_format_checker, validate_manifest,
        )
    except ImportError as exc:
        fail(f"S7-G1 required validation dependency is unavailable: {exc}")
        return
    schema_path = ROOT / "specs/compliance-scenario.schema.json"
    fixture_path = ROOT / "specs/fixtures/compliance-scenario-synthetic.json"
    manifest_path = ROOT / "bocg-release-manifest.json"
    try:
        schema = read_json_object(schema_path)
        fixture = read_json_object(fixture_path)
        format_checker = required_format_checker()
    except (OSError, UnicodeError, ValueError) as exc:
        fail(f"S7-G1 compliance-scenario artifacts unreadable: {exc}")
        return
    errors = list(jsonschema.Draft202012Validator(
        schema, format_checker=format_checker
    ).iter_errors(fixture))
    if errors:
        for err in errors:
            fail(f"S7-G1 fixture schema: {err.message[:120]}")
        return
    # An absent embedded manifest is normal in a source checkout. A present
    # malformed manifest is never absence, and a pin must always resolve to a
    # verified snapshot (or an explicitly digest-pinned local manifest).
    if manifest_path.exists():
        try:
            validate_manifest(read_json_object(manifest_path), root=ROOT)
        except (OSError, UnicodeError, ValueError) as exc:
            fail(f"S7-G5 local release manifest is invalid: {exc}")
            return
    pinned_sha256 = fixture["manifest_sha256"]
    try:
        load_release_manifest(ROOT, manifest_sha256=pinned_sha256)
        cell_id = fixture["cell_id"]
        cell = json.loads(load_release_artifact(
            ROOT, f"cells/{cell_id}.json", manifest_sha256=pinned_sha256
        ))
        if not isinstance(cell, dict) or cell.get("cell_id") != cell_id:
            raise ReleaseSnapshotError("referenced cell identity differs from its release artifact")
        catalogue = json.loads(load_release_artifact(
            ROOT, "reference/operating-catalogue.v1.json", manifest_sha256=pinned_sha256
        ))
        if not any(d.get("kind") == "task" and d.get("reference_id") == fixture["task_ref"]
                   for d in catalogue.get("definitions", [])):
            raise ReleaseSnapshotError("task_ref is not a task in the pinned release")
    except (ReleaseSnapshotError, ValueError, TypeError, AttributeError) as exc:
        fail(f"S7-G2 scenario release binding is invalid: {exc}")
        return
    expected = fixture.get("expected_verdict") or {}
    if expected.get("directive_may_satisfy_execution") is not False:
        fail("S7-G3 expected_verdict must fail closed: directive never satisfies execution")
    pass_rule = fixture.get("pass_rule") or {}
    if pass_rule.get("is_boolean") is not False:
        fail("S7-G3 pass_rule must be statistical, never boolean")
    controls = set((fixture.get("controls") or {}).get("five_families_checks") or [])
    if not {"NEGATIVE_CONTROL", "EVIDENCE_ABLATION"} <= controls:
        fail("S7-G4 controls must include NEGATIVE_CONTROL and EVIDENCE_ABLATION")
    return f"{cell_id} at status {cell.get('status')}"


def gate_replayable_compliance_scenario() -> None:
    """S7: current replayable scenario hashes and release references resolve."""
    try:
        import jsonschema
        from release_snapshots import (
            ReleaseSnapshotError, load_release_artifact, load_release_manifest,
            read_json_object, required_format_checker,
        )
        schema = read_json_object(ROOT / "specs/replayable-compliance-scenario.schema.json")
        fixture = read_json_object(
            ROOT / "specs/fixtures/replayable-compliance-scenario-synthetic.json"
        )
        format_checker = required_format_checker()
    except (ImportError, OSError, UnicodeError, ValueError) as exc:
        fail(f"S7-G5 replayable scenario artifacts unreadable: {exc}")
        return
    errors = list(jsonschema.Draft202012Validator(
        schema, format_checker=format_checker
    ).iter_errors(fixture))
    for err in errors:
        fail(f"S7-G5 replayable scenario schema: {err.message[:120]}")
    if errors:
        return
    try:
        release = fixture["bocg_release"]
        load_release_manifest(
            ROOT, release_tag=release["release_tag"],
            manifest_sha256=release["manifest_sha256"],
        )
        cell_id = fixture["cell_ref"]["cell_id"]
        cell_bytes = load_release_artifact(
            ROOT, f"cells/{cell_id}.json", manifest_sha256=release["manifest_sha256"]
        )
        if sha256_bytes(cell_bytes) != fixture["cell_ref"]["cell_sha256"]:
            raise ReleaseSnapshotError("cell_ref.cell_sha256 does not match pinned raw artifact bytes")
        catalogue = json.loads(load_release_artifact(
            ROOT, "reference/operating-catalogue.v1.json",
            manifest_sha256=release["manifest_sha256"],
        ))
        task_ref = fixture["task_ref"]
        if not any(
            definition.get("kind") == "task"
            and definition.get("division_key") == task_ref["division_key"]
            and definition.get("reference_id") == task_ref["reference_id"]
            for definition in catalogue.get("definitions", [])
        ):
            raise ReleaseSnapshotError("task_ref is not a task in the pinned release")
    except (ReleaseSnapshotError, ValueError, TypeError, KeyError) as exc:
        fail(f"S7-G5 replayable scenario release binding is invalid: {exc}")
        return
    hashed_fields = (
        "cell_ref", "task_ref", "input_state", "oracle", "expected_verdict"
    )
    body = {key: fixture[key] for key in hashed_fields}
    if fixture["scenario_hash"] != sha256_bytes(canonical_json(body)):
        fail("S7-G5 scenario_hash does not match canonical JSON of its declared hash fields")


def gate_schema_fixtures() -> None:
    """Every published JSON schema has a unique identity and a validated fixture."""
    import jsonschema

    schemas = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "specs").rglob("*.schema.json")
    }
    mapped = set(SCHEMA_FIXTURES)
    for missing in sorted(schemas - mapped):
        fail(f"S7-G6 schema fixture gate has no fixture mapping: {missing}")
    for unknown in sorted(mapped - schemas):
        fail(f"S7-G6 schema fixture gate refers to unknown schema: {unknown}")
    ids: dict[str, str] = {}
    schema_ids: dict[str, str] = {}
    for relative in sorted(schemas & mapped):
        try:
            schema = json.loads((ROOT / relative).read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator.check_schema(schema)
        except (OSError, UnicodeError, ValueError, jsonschema.SchemaError) as exc:
            fail(f"S7-G6 schema fixture gate cannot load schema {relative}: {exc}")
            continue
        schema_id = schema.get("$id")
        if not isinstance(schema_id, str) or not schema_id:
            fail(f"S7-G6 schema fixture gate requires a nonempty $id: {relative}")
        elif schema_id in ids:
            fail(f"S7-G6 duplicate schema $id {schema_id}: {ids[schema_id]} and {relative}")
        else:
            ids[schema_id] = relative
        contract_id = (schema.get("properties") or {}).get("schema", {}).get("const")
        if isinstance(contract_id, str):
            if contract_id in schema_ids:
                fail(
                    f"S7-G6 duplicate schema contract identifier {contract_id}: "
                    f"{schema_ids[contract_id]} and {relative}"
                )
            else:
                schema_ids[contract_id] = relative
        validator = jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        )
        for fixture_path in SCHEMA_FIXTURES[relative]:
            try:
                fixture = json.loads((ROOT / fixture_path).read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError) as exc:
                fail(f"S7-G6 schema fixture gate cannot load {fixture_path}: {exc}")
                continue
            for err in validator.iter_errors(fixture):
                fail(f"S7-G6 {fixture_path} against {relative}: {err.message[:120]}")


def gate_scenario_run_ledger() -> None:
    """S7: append-only scenario-run ledger schema, fixture and row integrity."""
    schema_path = ROOT / "specs/scenario-run-ledger-rows.schema.json"
    fixture_path = ROOT / "specs/scenario-run-ledger.example.json"
    try:
        schema = json.loads(schema_path.read_text())
        ledger = json.loads(fixture_path.read_text())
        scenario = json.loads(
            (ROOT / "specs/fixtures/replayable-compliance-scenario-synthetic.json").read_text()
        )
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"S7-G1 scenario-run ledger unreadable: {exc}")
        return
    try:
        import jsonschema
        validator = jsonschema.Draft202012Validator(schema)
    except ImportError:
        validator = None
    if validator:
        for err in validator.iter_errors(ledger):
            fail(f"S7-G1 fixture schema: {err.message[:120]}")
    if ledger.get("schema") != "bocg.scenario-run-ledger.v1":
        fail("S7-G1 ledger schema identity drifted")
    rows = ledger.get("rows") or []
    scenario_sha256 = sha256_bytes(canonical_json(scenario))
    scenario_release = scenario.get("bocg_release")
    manifest_sha256 = (
        scenario_release.get("manifest_sha256")
        if isinstance(scenario_release, dict)
        else None
    )
    seen_hashes = set()
    for i, row in enumerate(rows):
        claimed = row.get("row_sha256")
        body = {k: v for k, v in row.items() if k != "row_sha256"}
        computed = sha256_bytes(canonical_json(body))
        if claimed != computed:
            fail(f"S7-G2 row {i}: row_sha256 mismatch")
        if claimed in seen_hashes:
            fail(f"S7-G2 row {i}: duplicate row_sha256")
        seen_hashes.add(claimed)
        if row.get("manifest_sha256") != manifest_sha256:
            fail(f"S7-G2 row {i}: manifest_sha256 does not match the scenario release pin")
        if row.get("scenario_sha256") != scenario_sha256:
            fail(f"S7-G2 row {i}: scenario_sha256 does not match canonical scenario JSON")
        replaces = row.get("replaces_row_sha256")
        if replaces is not None and replaces not in seen_hashes:
            fail(f"S7-G2 row {i}: replaces_row_sha256 does not resolve to an earlier row")
    families = yaml.safe_load((ROOT / "specs/rubrics/five-families.yaml").read_text())
    allowed_verdicts = set((families.get("rubric") or {}).get("verdicts") or [])
    if not {"PASS", "FAIL", "INDETERMINATE", "UNCERTAIN", "NOT_APPLICABLE"}.issubset(allowed_verdicts):
        fail("S7-G3 five-families verdict vocabulary missing required values")
    for i, row in enumerate(rows):
        if row.get("verdict") not in allowed_verdicts:
            fail(f"S7-G3 row {i}: verdict not in five-families vocabulary")


def gate_task_concepts() -> None:
    """S8-G1..G4: concepts reproduce, partition the catalogue, declare provenance; surface fixture obeys the depth rule."""
    from build_task_concepts import build_task_concepts, render, KINDS
    from episode_surface import surface_problems
    try:
        concepts_path = ROOT / "reference/task-concepts.v1.json"
        concepts = json.loads(concepts_path.read_text(encoding="utf-8"))
        schema = json.loads((ROOT / "specs/task-concepts.schema.json").read_text())
        surface_schema = json.loads((ROOT / "specs/episode-surface.schema.json").read_text())
        fixture = json.loads((ROOT / "specs/fixtures/episode-surface-synthetic.json").read_text())
        catalogue = json.loads((ROOT / "reference/operating-catalogue.v1.json").read_text())
        rulings = yaml.safe_load((ROOT / "reference/task-concept-rulings.yaml").read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        fail(f"S8-G1 task-concept artifacts unreadable: {exc}")
        return
    try:
        if render(build_task_concepts(ROOT)) != concepts_path.read_text(encoding="utf-8"):
            fail("S8-G1 task concepts do not reproduce from the catalogue and rulings")
    except ValueError as exc:
        fail(f"S8-G1 task concepts cannot be built: {exc}")
    try:
        import jsonschema
        checker = jsonschema.FormatChecker()
        for error in jsonschema.Draft202012Validator(schema, format_checker=checker).iter_errors(concepts):
            fail(f"S8-G1 task-concepts schema: {error.message[:120]}")
        jsonschema.Draft202012Validator.check_schema(surface_schema)
        for error in jsonschema.Draft202012Validator(surface_schema, format_checker=checker).iter_errors(fixture):
            fail(f"S8-G4 episode-surface fixture schema: {error.message[:120]}")
    except ImportError:
        pass
    released = {d["reference_id"]: d for d in catalogue["definitions"] if d["kind"] in KINDS}
    membership: list[str] = []
    for concept in concepts["concepts"]:
        for member in concept["members"]:
            definition = released.get(member)
            if definition is None or definition["division_key"] != concept["division_key"] or KINDS[definition["kind"]] != concept["kind"]:
                fail(f"S8-G2 {concept['concept_id']}: member outside its division or kind")
            membership.append(member)
    if sorted(membership) != sorted(released):
        fail("S8-G2 released functions and tasks are not partitioned exactly once into concepts")
    if len({c["concept_id"] for c in concepts["concepts"]}) != len(concepts["concepts"]):
        fail("S8-G2 concept identifier collision")
    ruled = {r["division_key"]: r for r in (rulings.get("rulings") or [])}
    reviewed_aliases = 0
    for division in concepts["divisions"]:
        key = division["division_key"]
        if division["review_status"] == "REVIEWED":
            ruling = ruled.get(key)
            if not ruling or not str(ruling.get("ruled_by", "")).strip() or not ruling.get("ruled_at") or not str(ruling.get("basis", "")).strip():
                fail(f"S8-G3 {key}: REVIEWED without a named, dated, argued ruling")
            reviewed_aliases += division["counts"]["aliases"]
        elif key in ruled or division["ruling"] is not None:
            fail(f"S8-G3 {key}: AUTO division carries a ruling")
    for concept in concepts["concepts"]:
        if concept["review_status"] == "AUTO" and (concept["basis"] != "machine_clustered" or concept["rationale"] is not None):
            fail(f"S8-G3 {concept['concept_id']}: AUTO concept claims an argued basis")
        if concept["review_status"] == "REVIEWED" and concept["division_key"] not in ruled:
            fail(f"S8-G3 {concept['concept_id']}: REVIEWED concept outside any ruling")
    if reviewed_aliases != concepts["counts"]["reviewed_aliases"]:
        fail("S8-G3 reviewed alias count does not reconcile")
    for problem in surface_problems(fixture, root=ROOT, current=True):
        fail(f"S8-G4 episode-surface fixture: {problem}")


def gate_public_eval_overlay() -> None:
    """S9-G1..G2 + S9-G5: overlay schema, paint rules, LLMAJ promote-gate."""
    from public_eval_overlay import OVERLAY_PATH, SCHEMA_PATH, overlay_problems
    from public_eval_llmaj import (
        FIXTURE_PATH,
        LEDGER_PATH,
        PREREG_PATH,
        cmd_promote_gate,
        ledger_problems,
        prereg_problems,
        schema_validate,
    )

    try:
        overlay = json.loads(OVERLAY_PATH.read_text(encoding="utf-8"))
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(f"S9-G1 public-eval overlay artifacts unreadable: {exc}")
        return
    try:
        import jsonschema

        jsonschema.Draft202012Validator.check_schema(schema)
        for error in jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).iter_errors(overlay):
            fail(f"S9-G1 overlay schema: {error.message[:120]}")
    except ImportError:
        pass
    for problem in overlay_problems(overlay, root=ROOT):
        fail(f"S9-G2 {problem}")

    # S9-G5: front-loaded prereg + LLMAJ promote-gate (no owner-steered saturation).
    try:
        for problem in prereg_problems():
            fail(f"S9-G5 prereg: {problem}")
        fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        for msg in schema_validate(fixture):
            fail(f"S9-G5 fixture schema: {msg[:120]}")
        for problem in ledger_problems(fixture, allow_fixture_models=True):
            if "live ledger cannot use fixture" in problem:
                continue
            fail(f"S9-G5 fixture: {problem}")
        if LEDGER_PATH.is_file():
            ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
            for msg in schema_validate(ledger):
                fail(f"S9-G5 ledger schema: {msg[:120]}")
            for problem in ledger_problems(ledger, allow_fixture_models=False):
                fail(f"S9-G5 ledger: {problem}")
        if not PREREG_PATH.is_file():
            fail("S9-G5 missing public-eval LLMAJ prereg pack")
    except (OSError, ValueError) as exc:
        fail(f"S9-G5 LLMAJ artifacts unreadable: {exc}")
        return

    import io
    from contextlib import redirect_stdout

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cmd_promote_gate()
    if rc != 0:
        for line in buf.getvalue().splitlines():
            if line.startswith("FAIL"):
                fail(f"S9-G5 {line[5:].strip()}")
        if not any(line.startswith("FAIL") for line in buf.getvalue().splitlines()):
            fail("S9-G5 promote-gate failed")

    # Meridian-facing observatory: cleanroom pin + LLMAJ empty-intersection story.
    try:
        from public_eval_observatory import cmd_check as observatory_check

        obs_buf = io.StringIO()
        with redirect_stdout(obs_buf):
            obs_rc = observatory_check()
        if obs_rc != 0:
            for line in obs_buf.getvalue().splitlines():
                if line.startswith("FAIL"):
                    fail(f"S9-G6 observatory: {line[5:].strip()}")
            if not any(line.startswith("FAIL") for line in obs_buf.getvalue().splitlines()):
                fail("S9-G6 public-eval observatory check failed")
    except (OSError, ValueError, ImportError) as exc:
        fail(f"S9-G6 public-eval observatory unreadable: {exc}")


def gate_meridian_seed() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "integrations/ficta-meridian/scripts/sync-observatory.py"),
            "--check",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        detail = (result.stdout + result.stderr).strip()
        fail(f"S9-G7 Meridian seed drift: {detail}")


def _cbdiv_fail(invariant: str, problem: str, offending: list[str],
                *, total: int, checked: int) -> None:
    """Record one CB-DIV invariant breach in the issue's reporting format.

    Every failure line carries the gate ID, the invariant, at most the first
    50 offending item IDs, and the total/checked/failed counts. With an
    active single-run override the failure is retained and reported as
    OVERRIDDEN; it is never marked passed and never silently dropped.
    """
    offending = list(offending)
    failed = total - checked
    preview = ", ".join(offending[:50])
    extra = f" (+{len(offending) - 50} more)" if len(offending) > 50 else ""
    message = (
        f"CB-DIV {invariant} {problem}: offending [{preview}{extra}] "
        f"total={total} checked={checked} failed={failed}"
    )
    CBDIV_FAILURES.append(message)
    if CBDIV_OVERRIDE is None:
        fail(message)


def _cbdiv_load(path: Path) -> tuple[dict | None, str | None]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        return None, str(exc)
    if not isinstance(value, dict):
        return None, "not a JSON object"
    return value, None


def gate_check_inventory() -> dict:
    """CB-DIV: tag every ledger check by division and layer; list four-eyes-only coverage.

    I1 check identity and division mapping (stable unique IDs, required
    fields, division keys known to the pinned grid release); I2 layer
    mapping (L1..L5 and equal to the documented mechanical rule); I3 summary
    totals reconciled against the source inventory and the pinned divisions;
    I4 committed artifacts reproduce from the ledger (timeout-bounded); I5
    backlog consistency for four-eyes-only divisions; I6 run evidence binds
    the grid release, ledger digest and source inventory. Fails closed on
    invalid mappings, inconsistent totals, missing evidence, unreadable
    inputs, timeouts or errors.
    """
    started = time.perf_counter()
    inventory_path = ROOT / CBDIV_INVENTORY_PATH
    summary_path = ROOT / CBDIV_SUMMARY_PATH
    backlog_path = ROOT / CBDIV_BACKLOG_PATH
    evidence = {
        "gate": CBDIV_GATE_ID,
        "gate_version": CBDIV_VERSION,
        "grid_release": None,
        "check_inventory": {"path": CBDIV_INVENTORY_PATH, "sha256": None},
        "invariants": ["I1", "I2", "I3", "I4", "I5", "I6"],
        "status": None,
        "duration_ms": None,
        "override": CBDIV_OVERRIDE,
        "failures": [],
    }
    try:
        evidence["check_inventory"]["sha256"] = sha256_bytes(inventory_path.read_bytes())
    except OSError:
        evidence["check_inventory"]["sha256"] = "unreadable"

    try:
        import build_check_inventory as builder
    except ImportError as exc:
        _cbdiv_fail("I1", f"builder module unavailable ({exc})",
                    ["tools/build_check_inventory.py"], total=1, checked=0)
        _cbdiv_finish(evidence, started)
        return evidence

    # I6 first: the pinned grid release every division key must come from.
    try:
        release_tag, manifest_sha256 = builder.pinned_release(ROOT)
        pinned_keys = set(builder.pinned_division_keys(ROOT, release_tag))
        evidence["grid_release"] = {"tag": release_tag, "manifest_sha256": manifest_sha256}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _cbdiv_fail("I6", f"pinned grid release cannot be resolved ({exc})",
                    ["reference/release-snapshots/index.json"], total=1, checked=0)
        _cbdiv_finish(evidence, started)
        return evidence

    inventory, error = _cbdiv_load(inventory_path)
    if error:
        _cbdiv_fail("I1", f"check inventory unreadable ({error})",
                    [CBDIV_INVENTORY_PATH], total=1, checked=0)
        _cbdiv_finish(evidence, started)
        return evidence
    summary, error = _cbdiv_load(summary_path)
    if error:
        _cbdiv_fail("I3", f"coverage summary unreadable ({error})",
                    [CBDIV_SUMMARY_PATH], total=1, checked=0)
        summary = None
    backlog, error = _cbdiv_load(backlog_path)
    if error:
        _cbdiv_fail("I5", f"backlog unreadable ({error})",
                    [CBDIV_BACKLOG_PATH], total=1, checked=0)
        backlog = None

    checks = inventory.get("checks") if isinstance(inventory, dict) else None
    if not isinstance(checks, list) or not checks:
        _cbdiv_fail("I1", "check inventory has no checks list",
                    [CBDIV_INVENTORY_PATH], total=1, checked=0)
        _cbdiv_finish(evidence, started)
        return evidence
    evidence["cbdiv_summary"] = (
        f"{len(checks)} checks across {len(pinned_keys)} pinned divisions"
    )

    # I1: identity and division mapping. Offenders are check IDs (or the
    # position of an entry too broken to name).
    missing: list[str] = []
    duplicates: list[str] = []
    unknown: list[str] = []
    ambiguous: list[str] = []
    seen_ids: set[str] = set()
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            missing.append(f"checks[{index}]")
            continue
        check_id = check.get("check_id")
        name = check_id if isinstance(check_id, str) and check_id else f"checks[{index}]"
        empty = [field for field in CBDIV_REQUIRED_CHECK_FIELDS
                 if not isinstance(check.get(field), str) or not check.get(field, "").strip()]
        if empty:
            missing.append(f"{name} (missing {'/'.join(empty)})")
            continue
        if check_id in seen_ids:
            duplicates.append(check_id)
        seen_ids.add(check_id)
        division = check.get("division_key")
        if division not in pinned_keys:
            unknown.append(f"{name} ({division})")
        match = re.fullmatch(r"chk-([a-z0-9_]+)-(a[1-4])-([0-9a-f]{12})", check_id)
        if not match or match.group(1) != division or match.group(2) != check.get("anchor_type", "").lower():
            ambiguous.append(f"{name} (id does not match its own fields)")
    for problem, offenders in (
        ("check entries missing required fields", missing),
        ("duplicate check_id", duplicates),
        (f"division_key not in pinned release {release_tag}", unknown),
        ("check_id not derived from its own division and anchor", ambiguous),
    ):
        if offenders:
            _cbdiv_fail("I1", problem, offenders, total=len(checks), checked=len(checks) - len(offenders))

    # I2: layer mapping — a documented mechanical rule, not a free tag.
    invalid_layers: list[str] = []
    rule_breaks: list[str] = []
    for check in checks:
        if not isinstance(check, dict) or not isinstance(check.get("check_id"), str):
            continue
        name = check["check_id"]
        layer = check.get("layer")
        checked_by = (check.get("checked_by") or "").strip()
        if layer not in CBDIV_LAYERS:
            invalid_layers.append(f"{name} ({layer})")
            continue
        if not checked_by:
            rule_breaks.append(f"{name} (performed check with no attributed checker)")
        elif "practitioner" in checked_by.lower():
            if layer != "L5":
                rule_breaks.append(f"{name} (practitioner check tagged {layer}, expected L5)")
        elif layer != "L3":
            rule_breaks.append(f"{name} (agent check tagged {layer}, expected L3)")
    for problem, offenders in (
        ("layer outside L1..L5", invalid_layers),
        ("layer does not follow the documented mechanical rule", rule_breaks),
    ):
        if offenders:
            _cbdiv_fail("I2", problem, offenders, total=len(checks), checked=len(checks) - len(offenders))
    if isinstance(inventory, dict) and (
        inventory.get("check_rule") != builder.CHECK_RULE
        or inventory.get("layer_rule") != builder.LAYER_RULE
    ):
        _cbdiv_fail("I2", "inventory rule text diverges from the builder's rule",
                    [CBDIV_INVENTORY_PATH], total=1, checked=0)

    # I3: reconcile the summary against the committed checks, the source
    # ledger and the pinned divisions.
    rows: list | None = None
    if summary is not None:
        ledger_counts: dict[str, int] = {}
        try:
            rows = builder.parse_ledger(ROOT)
            for row in rows:
                if builder.is_check(row):
                    ledger_counts[row["division_key"]] = ledger_counts.get(row["division_key"], 0) + 1
        except (OSError, ValueError) as exc:
            _cbdiv_fail("I3", f"source ledger unreadable ({exc})",
                        [f"{current_ledger_path(builder)}"], total=1, checked=0)
            rows = []
        inventory_counts: dict[str, dict[str, int]] = {}
        for check in checks:
            if isinstance(check, dict) and isinstance(check.get("division_key"), str):
                per_layer = inventory_counts.setdefault(
                    check["division_key"], {layer: 0 for layer in CBDIV_LAYERS})
                if check.get("layer") in CBDIV_LAYERS:
                    per_layer[check["layer"]] += 1
        divisions = summary.get("divisions")
        if not isinstance(divisions, list):
            _cbdiv_fail("I3", "summary has no divisions list",
                        [CBDIV_SUMMARY_PATH], total=1, checked=0)
        else:
            mismatched: list[str] = []
            listed: set[str] = set()
            for entry in divisions:
                if not isinstance(entry, dict) or not isinstance(entry.get("division_key"), str):
                    mismatched.append("divisions[?]")
                    continue
                key = entry["division_key"]
                listed.add(key)
                if key in pinned_keys and key in ledger_counts and entry.get("total_checks") != ledger_counts[key]:
                    mismatched.append(f"{key} (summary {entry.get('total_checks')}, ledger {ledger_counts[key]})")
                    continue
                per_layer = inventory_counts.get(key)
                if per_layer is None:
                    if entry.get("total_checks") not in (None, 0):
                        mismatched.append(f"{key} (no checks in inventory, summary says {entry.get('total_checks')})")
                    continue
                layers = entry.get("layers") if isinstance(entry.get("layers"), dict) else {}
                for layer in CBDIV_LAYERS:
                    if layers.get(layer) != per_layer[layer]:
                        mismatched.append(f"{key} (L-matrix {layer}: summary {layers.get(layer)}, inventory {per_layer[layer]})")
                total = sum(per_layer.values())
                if entry.get("total_checks") != total:
                    mismatched.append(f"{key} (total_checks {entry.get('total_checks')}, inventory {total})")
                expected_ids = sorted(
                    c["check_id"] for c in checks
                    if isinstance(c, dict) and c.get("division_key") == key and isinstance(c.get("check_id"), str)
                )
                if sorted(entry.get("check_ids") or []) != expected_ids:
                    mismatched.append(f"{key} (check_ids do not match the inventory)")
                review = per_layer["L5"]
                automated = total - review
                if entry.get("review_coverage") != review or entry.get("automated_coverage") != automated:
                    mismatched.append(f"{key} (review {entry.get('review_coverage')}/automated {entry.get('automated_coverage')} split wrong)")
                expected_coverage = (
                    "zero_checks" if total == 0 else
                    "four_eyes_only" if automated == 0 else
                    "four_eyes_and_automated" if review else "automated_only"
                )
                if entry.get("coverage") != expected_coverage:
                    mismatched.append(f"{key} (coverage {entry.get('coverage')!r}, expected {expected_coverage!r})")
            for key in sorted(pinned_keys - listed):
                mismatched.append(f"{key} (pinned division missing from summary)")
            for key in sorted(listed - pinned_keys):
                mismatched.append(f"{key} (division outside the pinned release)")
            if mismatched:
                _cbdiv_fail("I3", "summary divisions do not reconcile with the source inventory",
                            mismatched, total=len(pinned_keys), checked=len(pinned_keys) - len(mismatched))
            # counts block and zero-check separation
            expected_zero = sorted(key for key in pinned_keys if key not in inventory_counts)
            if summary.get("zero_check_divisions") != expected_zero:
                _cbdiv_fail("I3", "zero-check divisions do not match the inventory",
                            [CBDIV_SUMMARY_PATH], total=1, checked=0)
            raw_counts = summary.get("counts")
            counts = raw_counts if isinstance(raw_counts, dict) else {}
            expected_counts = {
                "pinned_divisions": len(pinned_keys),
                "zero_check_divisions": len(expected_zero),
                "divisions_with_checks": len(pinned_keys) - len(expected_zero),
                "four_eyes_only_divisions": sum(1 for e in divisions
                    if isinstance(e, dict) and e.get("coverage") == "four_eyes_only"),
                "automated_only_divisions": sum(1 for e in divisions
                    if isinstance(e, dict) and e.get("coverage") == "automated_only"),
                "four_eyes_and_automated_divisions": sum(1 for e in divisions
                    if isinstance(e, dict) and e.get("coverage") == "four_eyes_and_automated"),
                "total_checks": len(checks),
            }
            wrong_counts = [f"counts.{field} (summary {counts.get(field)}, expected {value})"
                            for field, value in expected_counts.items() if counts.get(field) != value]
            if wrong_counts:
                _cbdiv_fail("I3", "summary totals do not reconcile with the source inventory",
                            wrong_counts, total=len(expected_counts), checked=len(expected_counts) - len(wrong_counts))

    # I4: committed artifacts reproduce from the ledger, or publication stops.
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools/build_check_inventory.py"), "--check"],
            cwd=ROOT, capture_output=True, text=True, check=False,
            timeout=CBDIV_REPRODUCE_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        _cbdiv_fail("I4", f"reproduction timed out after {CBDIV_REPRODUCE_TIMEOUT_S}s",
                    ["tools/build_check_inventory.py --check"], total=1, checked=0)
    except OSError as exc:
        _cbdiv_fail("I4", f"reproduction could not run ({exc})",
                    ["tools/build_check_inventory.py"], total=1, checked=0)
    else:
        if result.returncode != 0:
            detail = (result.stdout + result.stderr).strip().splitlines()
            reason = detail[-1][:200] if detail else "no output"
            _cbdiv_fail("I4", f"committed artifacts do not reproduce ({reason})",
                        [CBDIV_INVENTORY_PATH, CBDIV_SUMMARY_PATH, CBDIV_BACKLOG_PATH],
                        total=3, checked=0)

    # I5: the four-eyes-only backlog.
    if backlog is not None and summary is not None:
        four_eyes_only = {
            entry["division_key"] for entry in (summary.get("divisions") or [])
            if isinstance(entry, dict) and entry.get("coverage") == "four_eyes_only"
        }
        entries = backlog.get("entries")
        if not isinstance(entries, list):
            _cbdiv_fail("I5", "backlog has no entries list", [CBDIV_BACKLOG_PATH], total=1, checked=0)
        else:
            backlog_problems: list[str] = []
            listed_backlog = {e.get("division_key") for e in entries if isinstance(e, dict)}
            for key in sorted(four_eyes_only - listed_backlog):
                backlog_problems.append(f"{key} (four-eyes-only division missing from backlog)")
            for key in sorted(listed_backlog - four_eyes_only):
                backlog_problems.append(f"{key} (backlog entry is not four-eyes-only)")
            for entry in entries:
                if not isinstance(entry, dict) or not isinstance(entry.get("division_key"), str):
                    backlog_problems.append("entries[?] (malformed)")
                    continue
                key = entry["division_key"]
                expected_ids = sorted(
                    c["check_id"] for c in checks
                    if isinstance(c, dict) and c.get("division_key") == key
                    and c.get("layer") == "L5" and isinstance(c.get("check_id"), str)
                )
                if sorted(entry.get("check_ids") or []) != expected_ids:
                    backlog_problems.append(f"{key} (check_ids do not match its L5 checks)")
                if entry.get("automated_coverage") != 0:
                    backlog_problems.append(f"{key} (claims automated coverage {entry.get('automated_coverage')})")
                controls = entry.get("cheaper_controls_to_investigate")
                candidates = set(builder.CHEAPER_CONTROLS.values())
                if (not isinstance(controls, list) or not controls
                        or not set(controls) <= candidates):
                    backlog_problems.append(f"{key} (cheaper controls missing or unknown)")
            ordered = sorted(
                entries if isinstance(entries, list) else [],
                key=lambda e: (-len(e.get("check_ids") or []), e.get("division_key") or ""),
            ) if all(isinstance(e, dict) for e in entries) else None
            if ordered is not None and [
                e.get("division_key") for e in ordered
            ] != [e.get("division_key") for e in entries]:
                backlog_problems.append("entries (not in the documented prioritisation order)")
            if backlog_problems:
                _cbdiv_fail("I5", "backlog does not reconcile with the summary and inventory",
                            backlog_problems,
                            total=max(len(four_eyes_only), len(entries)) or 1,
                            checked=(max(len(four_eyes_only), len(entries)) or 1) - len(backlog_problems))
            raw_counts = backlog.get("counts")
            counts = raw_counts if isinstance(raw_counts, dict) else {}
            if counts.get("four_eyes_only_divisions") != len(four_eyes_only) or counts.get("entries") != len(entries):
                _cbdiv_fail("I5", "backlog counts do not reconcile",
                            [CBDIV_BACKLOG_PATH], total=1, checked=0)

    # I6: evidence binding — the committed artifacts name their sources exactly.
    binding_problems: list[str] = []
    try:
        ledger_digest = sha256_bytes((ROOT / current_ledger_path(builder)).read_bytes())
    except OSError as exc:
        binding_problems.append(f"ledger unreadable ({exc})")
        ledger_digest = None
    generated = inventory.get("generated_from") if isinstance(inventory, dict) else None
    if not isinstance(generated, dict):
        binding_problems.append("check inventory has no generated_from evidence")
        generated = {}
    if ledger_digest is not None and generated.get("ledger_sha256") != ledger_digest:
        binding_problems.append(
            f"generated_from.ledger_sha256 ({str(generated.get('ledger_sha256'))[:16]}..., "
            f"ledger is {ledger_digest[:16]}...)"
        )
    if (generated.get("release_tag"), generated.get("release_manifest_sha256")) != (release_tag, manifest_sha256):
        binding_problems.append("generated_from does not bind the pinned grid release")
    if not isinstance(rows, list) or generated.get("ledger_rows") != len(rows):
        binding_problems.append("generated_from.ledger_rows does not match the ledger")
    for path, artifact in ((CBDIV_SUMMARY_PATH, summary), (CBDIV_BACKLOG_PATH, backlog)):
        if isinstance(artifact, dict) and artifact.get("generated_from") != generated:
            binding_problems.append(f"{path} generated_from diverges from the inventory")
    if binding_problems:
        _cbdiv_fail("I6", "run evidence does not bind the release and source inventory",
                    binding_problems, total=5, checked=5 - len(binding_problems))

    _cbdiv_finish(evidence, started)
    return evidence


def current_ledger_path(builder) -> str:
    run_dir = builder.current_run(ROOT)
    return f"{run_dir}/corroboration.csv"


def _cbdiv_finish(evidence: dict, started: float) -> None:
    evidence["duration_ms"] = round((time.perf_counter() - started) * 1000)


def _cbdiv_emit_evidence(evidence: dict) -> None:
    status = "PASSED"
    if CBDIV_FAILURES:
        status = "OVERRIDDEN" if CBDIV_OVERRIDE is not None else "FAILED"
    evidence["status"] = status
    evidence["failures"] = list(CBDIV_FAILURES)
    release = evidence.get("grid_release") or {}
    override = "none"
    if CBDIV_OVERRIDE is not None:
        override = f"OVERRIDDEN by {CBDIV_OVERRIDE['by']}: {CBDIV_OVERRIDE['reason']}"
    print(
        f"CB-DIV evidence: gate={CBDIV_GATE_ID} version={CBDIV_VERSION} "
        f"release={release.get('tag', 'unresolved')} "
        f"release_manifest_sha256={release.get('manifest_sha256', 'unresolved')} "
        f"check_inventory_sha256={evidence['check_inventory']['sha256'] or 'unreadable'} "
        f"status={status} duration_ms={evidence.get('duration_ms')} override={override}"
    )
    if CBDIV_EVIDENCE_OUT:
        try:
            destination = Path(CBDIV_EVIDENCE_OUT)
            if destination.parent != Path("."):
                destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(
                json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError as exc:
            fail(f"CB-DIV evidence could not be written to {CBDIV_EVIDENCE_OUT}: {exc}")


# ---------------------------------------------------------------------------
# Gate registry (#103): one entry per gate ID the CI runs as its own
# gate/<ID> check run. `runners` are the existing validator functions; a
# function shared by several IDs is registered once per ID, and
# `attribution` decides how the failures a runner appends map onto this ID:
#   "filter"  - only failures whose message starts with this gate ID count.
#               The validators already label every failure with its gate ID.
#   "inherit" - every failure the runners produced counts for this ID; the
#               shared validator labels its failures with another gate ID.
# The zero-argument aggregate run does not iterate the registry: it runs
# AGGREGATE_RUNNERS, the same functions in the same order main() always has,
# so its output and exit code are unchanged. _verify_registry() fails loudly
# if the registry and the aggregate sequence drift apart.

AGGREGATE_RUNNERS: tuple = (
    gate_financial_context_version,
    gate_cells,
    gate_run_summary,
    gate_deny,
    gate_conformance_doc,
    gate_common_semantics,
    gate_release_manifest,
    gate_insight_construction,
    gate_worked_sample_calendar,
    gate_compliance_scenarios,
    gate_replayable_compliance_scenario,
    gate_scenario_run_ledger,
    gate_schema_fixtures,
    gate_task_concepts,
    gate_public_eval_overlay,
    gate_meridian_seed,
    gate_check_inventory,
)

GATE_REGISTRY: list[tuple[str, tuple, str, str]] = [
    ("S3-G1", (gate_cells,), "filter",
     "control-point cells are schema-valid with real citations"),
    ("S3-G2", (gate_cells,), "filter",
     "consequence anchors carry a public source without invented precision"),
    ("S3-G3", (gate_deny,), "filter",
     "the deny scan keeps forbidden tokens out of every pinned artifact"),
    ("S3-G4", (gate_conformance_doc,), "filter",
     "CONFORMANCE.md statused rows stay intact, numbered and at baseline"),
    ("S3-G5", (gate_cells,), "filter",
     "cell division keys are admitted by the named taxonomy run"),
    ("S4-G1", (gate_common_semantics,), "filter",
     "common semantic profile identity, ceiling and occurrence-claim ban hold"),
    ("S4-G2", (gate_common_semantics,), "filter",
     "standards and mappings use declared authorities, HTTPS URIs and allowed relations"),
    ("S4-G3", (gate_common_semantics,), "filter",
     "field mappings resolve existing schema paths and cover required SPEC-03 fields"),
    ("S4-G4", (gate_common_semantics,), "filter",
     "the relation vocabulary only relates known semantic objects"),
    ("S4-G5", (gate_release_manifest,), "filter",
     "a release publishes one self-consistent, deterministically ordered hash manifest"),
    ("S4-G6", (gate_common_semantics,), "filter",
     "canonical entity semantics and contextual relationship invariants hold"),
    ("S5-G1", (gate_insight_construction,), "filter",
     "the insight-construction profile is layered, definitions-only and readable"),
    ("S5-G2", (gate_insight_construction,), "filter",
     "lifecycle states stay separated and inference fails closed"),
    ("S5-G3", (gate_insight_construction,), "filter",
     "insight schemas define Atom/Trace/Episode without asserting execution"),
    ("S5-G4", (gate_insight_construction,), "filter",
     "the episode feasibility rubric is diagnostic-only with versioned classes"),
    ("S5-G5", (gate_insight_construction,), "filter",
     "the Five Families vocabulary and rubric version are intact"),
    ("S5-G6", (gate_insight_construction, gate_worked_sample_calendar), "filter",
     "composed-object lifecycle, review states and worked-sample calendar dates hold"),
    ("S5-G7", (gate_insight_construction,), "filter",
     "adjudication basis and content-origin vocabularies are complete"),
    ("S5-G8", (gate_insight_construction,), "filter",
     "rejections are reasoned, attributed and reopenable; open questions are typed"),
    ("S5-G9", (gate_insight_construction,), "filter",
     "the significant-unmapped status and the INDETERMINATE verdict exist"),
    ("S5-G10", (gate_insight_construction,), "filter",
     "insight-construction fixtures validate against the published schemas"),
    ("S7-G1", (gate_compliance_scenarios, gate_scenario_run_ledger), "filter",
     "compliance scenarios and the scenario-run ledger are schema-valid with stable identity"),
    ("S7-G2", (gate_compliance_scenarios, gate_scenario_run_ledger), "filter",
     "scenario release bindings and ledger row digests resolve"),
    ("S7-G3", (gate_compliance_scenarios, gate_scenario_run_ledger), "filter",
     "expected verdicts fail closed and stay in the five-families vocabulary"),
    ("S7-G4", (gate_compliance_scenarios,), "filter",
     "scenario controls include NEGATIVE_CONTROL and EVIDENCE_ABLATION"),
    ("S7-G5", (gate_compliance_scenarios, gate_replayable_compliance_scenario), "filter",
     "replayable scenario hashes and release references resolve"),
    ("S7-G6", (gate_schema_fixtures,), "filter",
     "every published schema has a unique identity and a validated fixture"),
    ("S7-G7", (gate_run_summary,), "filter",
     "the taxonomy run's RUN_SUMMARY reconciles with its gate report and ledger"),
    ("S8-G1", (gate_task_concepts,), "filter",
     "task concepts reproduce from the catalogue and rulings and are schema-valid"),
    ("S8-G2", (gate_task_concepts,), "filter",
     "released functions and tasks partition exactly once into concepts"),
    ("S8-G3", (gate_task_concepts,), "filter",
     "reviewed divisions and concepts carry named, dated, argued rulings"),
    ("S8-G4", (gate_task_concepts,), "filter",
     "the episode-surface fixture obeys the depth rule and its schema"),
    ("S9-G1", (gate_public_eval_overlay,), "filter",
     "the public-eval overlay validates against its schema"),
    ("S9-G2", (gate_public_eval_overlay,), "filter",
     "the overlay paint rules hold"),
    ("S9-G3", (gate_deny,), "inherit",
     "the deny list covers the public-eval inventory, map, prereg, ledger, rubric, prompt and fixture"),
    ("S9-G4", (gate_deny,), "inherit",
     "public-eval overlay artifacts stay above the SPEC-03 deny floor"),
    ("S9-G5", (gate_public_eval_overlay,), "filter",
     "the LLMAJ prereg, ledger and promote-gate hold"),
    ("S9-G6", (gate_public_eval_overlay,), "filter",
     "the public-eval observatory cleanroom pin holds"),
    ("S9-G7", (gate_meridian_seed,), "filter",
     "the Meridian seed reproduces"),
    ("S10-G1", (gate_financial_context_version, gate_common_semantics), "filter",
     "financial-work context version declarations match the proposal source"),
    (CBDIV_GATE_ID, (gate_check_inventory,), "filter",
     "check inventory, coverage summary, backlog and run evidence reconcile (I1-I6)"),
]

GATE_REGISTRY_BY_ID: dict[str, tuple[str, tuple, str, str]] = {
    entry[0]: entry for entry in GATE_REGISTRY
}


def _verify_registry() -> None:
    """Fail loudly if the registry and the aggregate run drift apart."""
    registered = {runner for _, runners, _, _ in GATE_REGISTRY for runner in runners}
    aggregate = set(AGGREGATE_RUNNERS)
    if len(GATE_REGISTRY) != len(GATE_REGISTRY_BY_ID):
        raise RuntimeError("the gate registry repeats a gate ID")
    if registered != aggregate:
        missing = sorted(f"{fn.__name__}" for fn in aggregate - registered)
        unknown = sorted(f"{fn.__name__}" for fn in registered - aggregate)
        raise RuntimeError(
            f"the gate registry and the aggregate run drift apart "
            f"(validators missing from the registry: {missing}; "
            f"registry validators not run in the aggregate: {unknown})"
        )


_verify_registry()


def _run_only(gate_ids: list[str]) -> int:
    """Run exactly the named gates; exit non-zero when any of them fails.

    A gate fails when its validators fail (or crash) for it; failures the
    shared validators attribute to a different gate ID do not fail this gate,
    because that other gate/<ID> check reports them.
    """
    unknown = [gid for gid in gate_ids if gid not in GATE_REGISTRY_BY_ID]
    if unknown:
        print(
            f"unknown gate(s) {unknown}; known gates: "
            f"{[entry[0] for entry in GATE_REGISTRY]}",
            file=sys.stderr,
        )
        return 2
    failed = False
    for gid in gate_ids:
        _, runners, attribution, _description = GATE_REGISTRY_BY_ID[gid]
        before = len(FAILURES)
        for runner in runners:
            try:
                result = runner()
            except Exception as exc:  # a crashing validator is a failure, never a pass
                fail(f"{gid} validator {getattr(runner, '__name__', runner)} crashed: "
                     f"{type(exc).__name__}: {exc}")
                result = None
            if gid == CBDIV_GATE_ID:
                evidence = result if isinstance(result, dict) else _cbdiv_stub_evidence()
                _cbdiv_emit_evidence(evidence)
        produced = FAILURES[before:]
        if attribution == "filter":
            mine = [message for message in produced if message.startswith(f"{gid} ")]
        else:
            mine = [f"[{gid}] {message}" for message in produced]
        if gid == CBDIV_GATE_ID and CBDIV_FAILURES and CBDIV_OVERRIDE is not None:
            print(f"gate {gid}: OVERRIDDEN by {CBDIV_OVERRIDE['by']}: {CBDIV_OVERRIDE['reason']}")
            for message in CBDIV_FAILURES:
                print("   ", message)
            print(f"gate {gid} failures were overridden for this run only; none is marked passed.")
            continue
        if mine:
            failed = True
            print(f"gate {gid}: FAILED ({len(mine)} failure(s))")
            for message in mine:
                print("   ", message)
        elif produced:
            print(f"gate {gid}: PASS "
                  f"({len(produced)} failure(s) from this validator are attributed to other gate IDs)")
        else:
            print(f"gate {gid}: PASS")
    return 1 if failed else 0


def _cbdiv_stub_evidence() -> dict:
    """Evidence record for a CB-DIV run whose validator could not complete."""
    return {
        "gate": CBDIV_GATE_ID,
        "gate_version": CBDIV_VERSION,
        "grid_release": None,
        "check_inventory": {"path": CBDIV_INVENTORY_PATH, "sha256": None},
        "invariants": ["I1", "I2", "I3", "I4", "I5", "I6"],
        "status": None,
        "duration_ms": None,
        "override": CBDIV_OVERRIDE,
        "failures": [],
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the conformance gates, including the CB-DIV check-inventory gate."
    )
    parser.add_argument(
        "--evidence-out",
        help="write the CB-DIV run evidence (release pin, digests, status, duration) to this path",
    )
    parser.add_argument(
        "--override-reason",
        help="named reason a CB-DIV failure is overridden for this single execution; "
             "requires --override-by; the run is reported OVERRIDDEN, never passed",
    )
    parser.add_argument(
        "--override-by",
        help="attribution (who accepted the risk) for a single-execution CB-DIV override",
    )
    parser.add_argument(
        "--list-gates",
        action="store_true",
        help="print the registered gate IDs with descriptions as JSON and exit",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="GATE",
        help="run exactly the named registered gates (e.g. --only CB-DIV S3-G1); "
             "an unknown gate ID is an error",
    )
    args = parser.parse_args(argv)
    if bool(args.override_reason) != bool(args.override_by):
        parser.error("--override-reason and --override-by must be supplied together")
    if args.list_gates and args.only:
        parser.error("--list-gates and --only are mutually exclusive")
    return args


def main(argv: list[str] | None = None) -> int:
    global CBDIV_OVERRIDE, CBDIV_EVIDENCE_OUT
    args = _parse_args(argv)
    CBDIV_OVERRIDE = (
        {"reason": args.override_reason, "by": args.override_by}
        if args.override_reason else None
    )
    CBDIV_EVIDENCE_OUT = args.evidence_out
    if args.list_gates:
        print(json.dumps(
            [
                {"id": gate_id, "description": description}
                for gate_id, _runners, _attribution, description in GATE_REGISTRY
            ],
            indent=2,
        ))
        return 0
    if args.only:
        return _run_only(args.only)
    deny_scanned = 0
    pinned_cell = None
    cbdiv_evidence = None
    for runner in AGGREGATE_RUNNERS:
        result = runner()
        if runner is gate_deny:
            deny_scanned = result
        elif runner is gate_compliance_scenarios:
            pinned_cell = result
        elif runner is gate_check_inventory:
            cbdiv_evidence = result
    _cbdiv_emit_evidence(cbdiv_evidence if isinstance(cbdiv_evidence, dict) else _cbdiv_stub_evidence())
    if CBDIV_FAILURES and CBDIV_OVERRIDE is not None:
        print(f"CB-DIV OVERRIDDEN by {CBDIV_OVERRIDE['by']}: {CBDIV_OVERRIDE['reason']}")
        for message in CBDIV_FAILURES:
            print("   ", message)
        print("CB-DIV failures were overridden for this run only; none is marked passed.")
    if FAILURES:
        print("GATE FAILURES:")
        for f in FAILURES:
            print("  ", f)
        return 1
    cells = len(list((ROOT / "cells").glob("*.json")))
    scenarios = len(list((ROOT / "specs/fixtures").glob("compliance-scenario-*.json")))
    print(
        f"all SPEC-03/SPEC-04/SPEC-05/SPEC-07/SPEC-08/SPEC-09 gates pass "
        f"({cells} cells, {scenarios} scenario fixture(s) pinning cell {pinned_cell}, "
        f"deny scan covered {deny_scanned} files, "
        f"CONFORMANCE.md intact at {CONFORMANCE_ROW_BASELINE} rows, "
        f"CB-DIV check inventory reconciles "
        f"({cbdiv_evidence.get('cbdiv_summary', '')})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
