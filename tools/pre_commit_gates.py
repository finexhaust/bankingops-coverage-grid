#!/usr/bin/env python3
"""Pre-commit hook (#103): run the applicable registered gates on changed files.

Invoked by .pre-commit-config.yaml with the changed file names. The path
rules below select the applicable registered gates (and the builder --check
reconciliation runs for derived artifacts); the validators are imported from
tools/gate_conformance.py, so check-in, CI and release run the same code.
A rejection lists the gate ID, the invariant, at most the first 50 offending
item IDs and the total/checked/failed counts. Fails closed on unreadable
inputs, import errors, validator crashes and non-zero builder runs.
"""
from __future__ import annotations

import argparse
import py_compile
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gate_conformance as gc  # noqa: E402  (same validators, not reimplementations)

MAX_IDS = 50

# Files that no gate reads; a change here is not gated at check-in.
NONE_RULES = [
    r"^README\.md$", r"^CHANGELOG\.md$", r"^LICENSE$", r"^WORKED-SAMPLE\.md$",
    r"^COVERAGE-LEDGER-v1\.md$", r"^docs/", r"^\.github/", r"^\.pre-commit-config\.yaml$",
    r"^bocg/", r"^lat/", r"^integrations/(?!ficta-meridian/)",
]

# (path regex, gate IDs whose validators read the matched files).
GATE_RULES: list[tuple[str, list[str]]] = [
    (r"^cells/.*\.json$", ["S3-G1", "S3-G2", "S3-G5"]),
    (r"^specs/control-point-cell\.schema\.json$", ["S3-G1", "S7-G6"]),
    (r"^CONFORMANCE\.md$", ["S3-G4"]),
    (r"^tools/forbidden_cells(?:\.local)?\.txt$", ["S3-G3", "S9-G3", "S9-G4"]),
    (r"^specs/.*\.schema\.json$", ["S7-G6"]),
    (r"^specs/fixtures/", ["S7-G6"]),
    (r"^specs/SPEC-03", ["S3-G1", "S3-G2", "S3-G3", "S3-G5"]),
    (r"^specs/(?:SPEC-04|common-semantic-profile|operating-reference-contract)",
     ["S4-G1", "S4-G2", "S4-G3", "S4-G4", "S4-G6", "S10-G1", "S3-G3"]),
    (r"^reference/financial-work-context", ["S10-G1", "S4-G1"]),
    (r"^specs/SPEC-10", ["S10-G1"]),
    (r"^specs/(?:SPEC-05|insight-construction|institutional-speech-act|episode-surface)",
     ["S5-G1", "S5-G2", "S5-G3", "S5-G4", "S5-G5", "S5-G6", "S5-G7", "S5-G8", "S5-G9", "S5-G10"]),
    (r"^specs/rubrics/", ["S5-G4", "S5-G5", "S5-G10", "S7-G3"]),
    (r"^reference/business-calendars", ["S5-G6"]),
    (r"^reference/worked-samples/", ["S5-G6"]),
    (r"^specs/(?:SPEC-07|compliance-scenario|scenario-run-ledger|replayable-compliance-scenario)",
     ["S7-G1", "S7-G2", "S7-G3", "S7-G4", "S7-G5"]),
    (r"^specs/(?:SPEC-08|task-concepts)", ["S8-G1", "S8-G2", "S8-G3", "S8-G4", "S7-G6"]),
    (r"^reference/task-concepts", ["S8-G1", "S8-G2", "S8-G3", "S8-G4", "S7-G6"]),
    (r"^reference/task-concept-rulings", ["S8-G1", "S8-G3"]),
    (r"^specs/(?:SPEC-09|public-eval)", ["S9-G1", "S9-G2", "S9-G5", "S9-G6", "S3-G3", "S9-G3", "S9-G4"]),
    (r"^reference/public-eval", ["S9-G1", "S9-G2", "S9-G5", "S9-G6", "S3-G3", "S9-G4"]),
    (r"^integrations/ficta-meridian/", ["S9-G7"]),
    (r"^reference/check-inventory", ["CB-DIV"]),
    (r"^reference/division-coverage-", ["CB-DIV"]),
    (r"^live-run-[^/]+/corroboration\.csv$", ["CB-DIV"]),
    (r"^live-run-", ["S3-G5", "S7-G7"]),
    (r"^reference/taxonomy-source\.json$", ["S3-G5", "S7-G7"]),
    (r"^reference/operating-catalogue", ["S8-G1", "S8-G2"]),
    (r"^reference/release-snapshots/", ["CB-DIV", "S7-G2", "S7-G5"]),
    (r"^specs/SPEC-11|^reference/regulatory-surface", ["S7-G6"]),
    (r"^reference/", ["S7-G6", "CB-DIV"]),   # fail-closed default for the reference tree
]

# Derived artifacts reproduce through their builders (reconciliation checks).
BUILDER_RULES: list[tuple[str, list[str] | None]] = [
    (r"^reference/operating-catalogue|^tools/build_operating_catalogue\.py$",
     ["tools/build_operating_catalogue.py", "--check"]),
    (r"^reference/task-concepts|^tools/build_task_concepts\.py$",
     ["tools/build_task_concepts.py", "--check"]),
    (r"^reference/regulatory-surface|^tools/build_regulatory_surface\.py$",
     ["tools/build_regulatory_surface.py", "--check"]),
    (r"^reference/check-inventory|^reference/division-coverage-|^live-run-[^/]+/corroboration\.csv$|^tools/build_check_inventory\.py$",
     None),   # CB-DIV invariant I4 already runs this builder --check
]


def applicable(paths: list[str]) -> tuple[set[str], list[list[str]], bool]:
    """Gate IDs, builder commands and whether the aggregate run is required."""
    gates: set[str] = set()
    builders: list[list[str]] = []
    aggregate = False
    for raw in paths:
        relative = Path(raw).resolve().relative_to(ROOT).as_posix() \
            if Path(raw).is_absolute() else raw
        if any(re.match(rule, relative) for rule in NONE_RULES):
            continue
        if not (ROOT / relative).exists():
            continue   # deleted paths: the validators scan what remains
        if relative == "tools/gate_conformance.py":
            aggregate = True
        for pattern, command in BUILDER_RULES:
            if re.match(pattern, relative) and command is not None:
                if command not in builders:
                    builders.append(command)
        for pattern, gate_ids in GATE_RULES:
            if re.match(pattern, relative):
                gates.update(gate_ids)
    return gates, builders, aggregate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", help="changed files (pre-commit passes them)")
    args = parser.parse_args(argv)

    gates, builders, aggregate = applicable(args.files)
    if aggregate:
        # The gate suite itself changed: byte-compile it, then run everything.
        for script in ("tools/gate_conformance.py", "tools/gate_presence.py",
                       "tools/pr_corrections.py", "tools/pre_commit_gates.py"):
            if (ROOT / script).exists():
                try:
                    py_compile.compile(str(ROOT / script), doraise=True)
                except py_compile.PyCompileError as exc:
                    print(f"pre-commit gates: {script} does not byte-compile: {exc}")
                    return 1
    unknown = sorted(gates - {entry[0] for entry in gc.GATE_REGISTRY})
    if unknown:
        print(f"pre-commit gates: path rules name unknown gate IDs {unknown}")
        return 1

    total = len(gates) + len(builders) + (1 if aggregate else 0)
    checked = 0
    failure_lines: list[str] = []
    failed_units = 0
    for command in builders:
        checked += 1
        result = subprocess.run(
            [sys.executable, *command], cwd=ROOT, capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            detail = (result.stdout + result.stderr).strip().splitlines()
            failure_lines.append(
                f"builder {' '.join(command)}: {detail[-1][:200] if detail else 'no output'}"
            )
            failed_units += 1

    def report(gate_id: str, lines: list[str]) -> bool:
        checked_marker = len(gc.FAILURES)
        entry = gc.GATE_REGISTRY_BY_ID[gate_id]
        _, runners, attribution, _ = entry
        for runner in runners:
            try:
                runner()
            except Exception as exc:  # a crashing validator is a failure, never a pass
                gc.fail(f"{gate_id} validator {getattr(runner, '__name__', runner)} crashed: "
                        f"{type(exc).__name__}: {exc}")
        produced = gc.FAILURES[checked_marker:]
        if attribution == "filter":
            mine = [m for m in produced if m.startswith(f"{gate_id} ")]
        else:
            mine = [f"[{gate_id}] {m}" for m in produced]
        lines.extend(mine)
        return not mine

    gate_results = {gate_id: report(gate_id, failure_lines) for gate_id in sorted(gates)}
    checked += len(gate_results)
    failed_units += sum(1 for ok in gate_results.values() if not ok)
    if aggregate:
        result = subprocess.run(
            [sys.executable, "tools/gate_conformance.py"], cwd=ROOT,
            capture_output=True, text=True, check=False,
        )
        checked += 1
        if result.returncode != 0:
            failed_units += 1
            failure_lines.extend(
                line for line in (result.stdout + result.stderr).splitlines()
                if line.strip() and not line.startswith("CB-DIV evidence:")
            )

    if failure_lines:
        print("GATE FAILURES (pre-commit, validators from tools/gate_conformance.py):")
        shown = failure_lines[:MAX_IDS]
        for line in shown:
            print("  ", line)
        if len(failure_lines) > MAX_IDS:
            print(f"   ... ({len(failure_lines) - MAX_IDS} more; first {MAX_IDS} shown)")
        print(
            f"pre-commit gates: total={total} checked={checked} "
            f"failed={failed_units} offending={len(failure_lines)} "
            f"(first {min(len(failure_lines), MAX_IDS)} item IDs shown)"
        )
        return 1
    if total == 0:
        print("pre-commit gates: no applicable gates for the changed files")
    else:
        print(f"pre-commit gates: total={total} checked={checked} failed=0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
