#!/usr/bin/env python3
"""Build the content-addressed manifest published with each BOCG release."""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "finexhaust/bankingops-coverage-grid"
SCHEMA_ID = "bankingops-coverage-grid.release-manifest.v1"
SEMANTIC_PROFILE = Path("specs/common-semantic-profile.yaml")
STATIC_ARTIFACTS = {
    "tools/release_snapshots.py": "release-snapshot-verifier",
    "reference/release-snapshots/README.md": "release-snapshot-provenance",
    "specs/SPEC-10-financial-work-context.md": "proposed-context-specification",
    "specs/financial-work-context.schema.json": "json-schema",
    "specs/financial-work-placement.schema.json": "json-schema",
    "reference/financial-work-context-proposals.v1.json": "proposed-context-definitions",
    "reference/financial-work-context.v1.json": "financial-work-context-catalogue",
    "tools/build_financial_work_context.py": "context-catalogue-builder",
    "CONFORMANCE.md": "conformance-record",
    "WORKED-SAMPLE.md": "documentation",
    "specs/SPEC-06-operating-reference.md": "normative-specification",
    "specs/operating-reference-contract.json": "operating-reference-contract",
    "specs/operating-unit-register.schema.json": "operating-unit-register-schema",
    "reference/operating-catalogue.v1.json": "operating-reference-catalogue",
    "specs/SPEC-01-coverage-grid-elicitation.md": "normative-specification",
    "specs/SPEC-03-control-point-cells.md": "normative-specification",
    "specs/SPEC-04-common-semantic-profile.md": "normative-specification",
    "specs/SPEC-05-insight-construction.md": "normative-specification",
    "specs/SPEC-07-replayable-compliance-scenario.md": "normative-specification",
    "specs/SPEC-07-compliance-scenario.md": "normative-specification",
    "specs/SPEC-07-scenario-run-ledger.md": "normative-specification",
    "specs/compliance-scenario.schema.json": "json-schema",
    "specs/scenario-run-ledger-rows.schema.json": "json-schema",
    "specs/control-point-cell.schema.json": "json-schema",
    "specs/common-semantic-profile.yaml": "semantic-profile",
    "specs/insight-construction-profile.yaml": "semantic-profile",
    "specs/insight-construction.schema.json": "json-schema",
    "specs/institutional-speech-act.schema.json": "json-schema",
    "specs/replayable-compliance-scenario.schema.json": "json-schema",
    "specs/scenario-run-ledger.schema.json": "json-schema",
    "specs/rubrics/episode-feasibility.yaml": "adjudication-rubric",
    "specs/rubrics/five-families.yaml": "adjudication-rubric",
    "specs/fixtures/worked-sample-r2-withdrawn.json": "conformance-fixture",
    "reference/business-calendars.v1.json": "business-calendar-reference",
    "reference/worked-samples/fm-pb-0417-r3.json": "dated-worked-sample",
    "specs/SPEC-08-task-concepts-and-episode-surface.md": "normative-specification",
    "specs/SPEC-09-public-eval-surface-overlay.md": "normative-specification",
    "specs/task-concepts.schema.json": "json-schema",
    "specs/episode-surface.schema.json": "json-schema",
    "specs/public-eval-surface-overlay.schema.json": "json-schema",
    "specs/public-eval-llmaj.schema.json": "json-schema",
    "specs/public-eval-llmaj-prereg.schema.json": "json-schema",
    "specs/rubrics/public-eval-mapping.yaml": "adjudication-rubric",
    "specs/prompts/public-eval-llmaj-judge.v1.txt": "llmaj-observable-prompt",
    "specs/fixtures/episode-surface-synthetic.json": "conformance-fixture",
    "specs/fixtures/public-eval-llmaj-synthetic.json": "conformance-fixture",
    "reference/task-concepts.v1.json": "task-concept-catalogue",
    "reference/task-concept-rulings.yaml": "task-concept-rulings",
    "reference/history/task-concept-rulings-v0.6.3.yaml": "historical-task-concept-rulings",
    "reference/public-eval-inventory.v1.yaml": "public-eval-inventory",
    "reference/public-eval-surface-map.v1.json": "public-eval-surface-overlay",
    "reference/public-eval-llmaj-ledger.v1.json": "public-eval-llmaj-ledger",
    "reference/public-eval-llmaj-prereg.v1.json": "public-eval-llmaj-prereg",
    "reference/public-eval-observatory.v1.json": "public-eval-observatory",
    "reference/cleanroom-eval-companion.v1.json": "cleanroom-eval-companion-pin",
    "reference/regulatory-interpretations.v1.json": "dated-regulatory-interpretations",
    "reference/regulatory-surface.v1.json": "area-regulatory-surface",
    "tools/build_regulatory_surface.py": "area-regulatory-surface-builder",
    "specs/SPEC-11-regulatory-surface.md": "normative-specification",
    "specs/SPEC-12-regulatory-precedence.md": "normative-specification",
    "specs/regulatory-surface.schema.json": "json-schema",
    "tools/resolve_precedence.py": "regulatory-precedence-resolver",
    "tools/check_regulatory_sources.py": "regulatory-source-checker",
    "integrations/regulatory-source-check/flow.py": "regulatory-source-check-flow",
    "integrations/regulatory-source-check/README.md": "regulatory-source-check-deployment-notes",
    "reference/check-inventory.v1.json": "division-check-inventory",
    "reference/division-coverage-summary.v1.json": "division-coverage-summary",
    "reference/division-coverage-backlog.v1.json": "division-coverage-backlog",
    "tools/build_check_inventory.py": "check-inventory-builder",
    "reference/regulatory-coverage-draft-manifest.v0.json": "proposed-regulatory-coverage-manifest",
    "reference/regulatory-coverage-proposals.v0.json": "proposed-regulatory-coverage-definitions",
    "reference/regulatory-coverage-citations.v0.json": "provisional-regulatory-citations",
    "specs/public-eval-observatory.schema.json": "json-schema",
    "specs/bocg-release-manifest.schema.json": "release-manifest-schema",
}
LIVE_RUN_GLOB = "live-run-*"
EVIDENCE_SUFFIXES = {".json", ".csv", ".yaml", ".txt", ".sha256", ".md"}
RUN_ARTIFACTS = {
    "RUN_SUMMARY.json": "run-summary",
    "aliases.yaml": "normalisation-aliases",
    "exclusions.json": "exclusion-ledger",
    "gates_report.json": "gate-report",
    "matrix.json": "coverage-matrix",
    "normalised.json": "normalised-grid",
}
# SPEC-03 S3-I6: only a CURATED cell is a released control point. The role of
# every other cell states its status, so a reader of the manifest can tell a
# practitioner-reviewed control point from an unreviewed or withdrawn one.
CELL_ROLES = {
    "CURATED": "control-point-cell",
    "PROPOSED": "proposed-control-point-cell",
    "RETIRED": "retired-control-point-cell",
}


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _profile_identity(profile_path: Path) -> tuple[str, str]:
    # Keep the release builder dependency-free. These two scalar keys are
    # deliberately required near the top of the canonical YAML profile.
    profile_id = version = None
    in_profile = False
    for raw_line in profile_path.read_text(encoding="utf-8").splitlines():
        if raw_line == "profile:":
            in_profile = True
            continue
        if in_profile and raw_line and not raw_line.startswith(" "):
            break
        if in_profile and raw_line.startswith("  id:"):
            profile_id = raw_line.split(":", 1)[1].strip()
        elif in_profile and raw_line.startswith("  version:"):
            version = raw_line.split(":", 1)[1].strip()
    if not profile_id or not version:
        raise ValueError("semantic profile id/version are not readable")
    return profile_id, version


def _evidence_files(root: Path, run_dir: str) -> list[str]:
    """Paths of a run directory's evidence files, relative to the root."""
    return [
        path.relative_to(root).as_posix()
        for path in sorted((root / run_dir).rglob("*"))
        if path.is_file() and path.suffix in EVIDENCE_SUFFIXES
    ]


def _cell_role(path: Path) -> str:
    """Manifest role of one cell file, from the status the cell itself states."""
    try:
        cell = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cell {path.name} is not readable: {exc}") from exc
    status = cell.get("status") if isinstance(cell, dict) else None
    if not isinstance(status, str) or status not in CELL_ROLES:
        raise ValueError(
            f"cell {path.name} has status {status!r}; expected one of {', '.join(CELL_ROLES)}"
        )
    return CELL_ROLES[status]


def _artifact(root: Path, relative: str, role: str) -> dict:
    path = root / relative
    body = path.read_bytes()
    media_type = mimetypes.guess_type(relative)[0] or "application/octet-stream"
    if relative.endswith((".yaml", ".yml")):
        media_type = "application/yaml"
    elif relative.endswith(".md"):
        media_type = "text/markdown"
    return {
        "path": relative,
        "role": role,
        "media_type": media_type,
        "size_bytes": len(body),
        "sha256": sha256_bytes(body),
    }


def build_manifest(
    *,
    tag: str,
    commit_sha: str,
    generated_at: str,
    root: Path = ROOT,
    run_dir: str | None = None,
) -> dict:
    if not tag:
        raise ValueError("release tag is required")
    if len(commit_sha) != 40 or any(c not in "0123456789abcdef" for c in commit_sha):
        raise ValueError("commit SHA must be 40 lowercase hexadecimal characters")
    try:
        parsed_time = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("generated-at must be an ISO 8601 timestamp") from exc
    if parsed_time.tzinfo is None:
        raise ValueError("generated-at must include a timezone")

    from build_operating_catalogue import build_catalogue, current_run, CATALOGUE_PATH
    run_dir = run_dir or current_run(root)
    if json.loads((root / CATALOGUE_PATH).read_text()) != build_catalogue(root, f"{run_dir}/matrix.json"):
        raise ValueError("operating catalogue is stale")
    from build_task_concepts import build_task_concepts, render as render_concepts, OUTPUT_PATH as CONCEPTS_PATH
    if (root / CONCEPTS_PATH).read_text(encoding="utf-8") != render_concepts(build_task_concepts(root)):
        raise ValueError("task concepts are stale")

    from build_regulatory_surface import build as build_surface, render as surface_json, OUTPUT as SURFACE
    surface = build_surface(root)
    if surface["taxonomy"]["run_dir"] != run_dir or (root / SURFACE).read_text(encoding="utf-8") != surface_json(surface):
        raise ValueError("area regulatory surface is stale or references another taxonomy")
    from build_check_inventory import build_all as build_check_inventory, render as render_inventory
    for relative, value in build_check_inventory(root).items():
        if (root / relative).read_text(encoding="utf-8") != render_inventory(value):
            raise ValueError("check inventory is stale")
    artifact_roles = dict(STATIC_ARTIFACTS)
    from release_snapshots import verified_archive_paths
    for relative in verified_archive_paths(root):
        artifact_roles[relative] = "historical-release-evidence"
    from build_financial_work_context import build_context, OUTPUT as CONTEXT_PATH
    context = build_context(root)
    if json.loads((root / CONTEXT_PATH).read_text()) != context:
        raise ValueError("financial-work context catalogue is stale")
    for source in context["sources"]:
        artifact_roles.setdefault(source["path"], "context-taxonomy-source")
    if (root / 'reference/taxonomy-source.json').exists():
        artifact_roles['reference/taxonomy-source.json'] = 'taxonomy-source'
    if (root / run_dir / 'generation-receipt.json').exists():
        # Preserve generation inputs, response attempts, exclusions and sources.
        for relative in _evidence_files(root, run_dir):
            artifact_roles[relative] = 'generation-evidence'
        for name in ('public-eval-surface-map.v1.json', 'public-eval-llmaj-ledger.v1.json',
                     'public-eval-llmaj-prereg.v1.json', 'public-eval-observatory.v1.json'):
            artifact_roles['reference/' + name] = 'historical-' + STATIC_ARTIFACTS['reference/' + name]
    artifact_roles.update(
        {f"{run_dir}/{name}": role for name, role in RUN_ARTIFACTS.items()}
    )
    # Every other recorded run is pinned too, so a release covers all the
    # evidence it ships, not only the run the taxonomy is built from. Roles
    # already assigned above (current run, verified historical snapshots) win.
    for run in sorted(p.name for p in root.glob(LIVE_RUN_GLOB) if p.is_dir()):
        for relative in _evidence_files(root, run):
            artifact_roles.setdefault(relative, 'generation-evidence')
    artifact_roles.update(
        {
            path.relative_to(root).as_posix(): _cell_role(path)
            for path in sorted((root / "cells").glob("*.json"))
        }
    )
    if set(surface["sources"]) - set(artifact_roles):
        raise ValueError("regulatory surface references unmanifested assets")
    artifacts = [
        _artifact(root, relative, artifact_roles[relative])
        for relative in sorted(artifact_roles)
    ]
    profile_path = root / SEMANTIC_PROFILE
    profile_id, profile_version = _profile_identity(profile_path)
    manifest = {
        "schema": SCHEMA_ID,
        "release": {
            "repository": REPOSITORY,
            "tag": tag,
            "commit_sha": commit_sha,
            "generated_at": parsed_time.astimezone(timezone.utc).isoformat().replace(
                "+00:00", "Z"
            ),
        },
        "semantic_profile": {
            "id": profile_id,
            "version": profile_version,
            "path": SEMANTIC_PROFILE.as_posix(),
            "sha256": sha256_bytes(profile_path.read_bytes()),
        },
        "artifacts": artifacts,
        "aggregate_sha256": sha256_bytes(canonical_json(artifacts)),
        "invariants": {
            "semantic_ceiling": "control_point",
            "occurrence_claims_permitted": False,
            "institution_specific_workflow_permitted": False,
            "mappings_are_identity": False,
        },
    }
    manifest["manifest_sha256"] = sha256_bytes(canonical_json(manifest))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True, dest="commit_sha")
    parser.add_argument(
        "--generated-at",
        default=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )
    parser.add_argument("--run-dir", help="Defaults to reference/taxonomy-source.json")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    manifest = build_manifest(
        tag=args.tag,
        commit_sha=args.commit_sha,
        generated_at=args.generated_at,
        run_dir=args.run_dir,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {args.output} ({len(manifest['artifacts'])} artifacts, "
        f"sha256 {manifest['manifest_sha256']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
