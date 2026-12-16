#!/usr/bin/env python3
"""Generate the area-first regulatory index. No institutional or benchmark input."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = "reference/regulatory-surface.v1.json"
SCHEMA = "bocg.regulatory-surface/v1"


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def hash_of(obj):
    return hashlib.sha256(obj if isinstance(obj, bytes) else canonical(obj)).hexdigest()


def index(rows, key):
    by_id = {key(row): row for row in rows}
    if len(by_id) != len(rows) or not all(by_id):
        raise ValueError("Duplicate or empty BOCG identifier")
    return by_id


def build(root=ROOT):
    sources = {}

    def read(path):
        target = root / path
        if target.resolve() != target or not target.is_relative_to(root):
            raise ValueError("Indirect catalogue source")
        data = target.read_bytes()
        sources[path] = hash_of(data)
        return data

    def load(path):
        return json.loads(read(path))

    taxonomy = load("reference/taxonomy-source.json")
    run = taxonomy["run_dir"]
    if not run.startswith("live-run-") or Path(run).name != run:
        raise ValueError("Invalid selected run")
    matrix = load(run + "/matrix.json")
    definitions = load("reference/operating-catalogue.v1.json")["definitions"]
    context = load("reference/financial-work-context.v1.json")
    catalogue = load("reference/regulatory-coverage-proposals.v0.json")
    citations = load(catalogue["citation_artifact"])["citations"]
    summary = load(run + "/corroboration_summary.json")["divisions"]
    gates = load(run + "/gates_report.json")
    ledger = list(csv.DictReader(io.StringIO(read(run + "/corroboration.csv").decode("utf-8-sig"))))
    anchors = index([x for x in ledger if x["anchor_type"] == "A1"],
                    lambda x: (x["division_key"], x["anchor_text"]))
    areas = index(matrix["rows"], lambda x: x["division_key"])
    retained = index(context["areas"], lambda x: x["division_key"])
    prior = index(definitions, lambda x: x["reference_id"])
    if (not areas or set(areas) != set(matrix["division_keys"]) or set(areas) != set(summary)
            or set(areas) != {x["division_key"] for x in definitions if x["kind"] == "division"}
            or not set(areas).issubset(retained)):
        raise ValueError("Operating and regulatory denominators differ")
    current, historical, nodes, sources_by_id = {}, {}, {}, {}
    for area, desc in sorted(retained.items()):
        if area not in areas:
            historical[area] = {"reference": desc["reference_id"], "presence": desc["current_presence"],
                                "definition": hash_of(desc)}
    # The direction matters. Start with every admitted area, even when it has
    # no cited control, known law, institutional match, task or usable evidence.
    for area, row in sorted(areas.items()):
        record = current[area] = {
            "reference": retained[area]["reference_id"], "label": retained[area]["label"],
            "tier": row["tier"], "corroborated": summary[area]["publishable"],
            "domains": sorted(x["reference_id"] for x in retained[area]["domain_links"]),
            "anchors": [], "cells": [], "tasks": [], "functions": [], "gaps": [],
        }
        for ref in row["anchor_pool"]["A1"]:
            evidence = anchors.pop((area, ref["anchor_text"]))
            anchor = ref["anchor"]
            key = "a1:" + hash_of([area, ref["anchor_text"]])
            if evidence["status"] not in {"VERIFIED", "PARTIAL", "REFUTED", "UNVERIFIED", "MISSING"}:
                raise ValueError("Unrecognised corroboration status")
            nodes[key] = {"kind": "anchor", "area": area, "source": hash_of(evidence),
                          "status": evidence["status"], "authority": evidence["source_url_or_doc"],
                          "recorded": evidence["checked_ts"], "disposition": "candidate" if
                          evidence["status"] == "VERIFIED" else "quarantined" if
                          evidence["status"] == "REFUTED" else "review", **anchor}
            record["anchors"].append(key)
        if not record["anchors"]:
            record["gaps"].append("no_regulatory_anchor")
    if anchors:
        raise ValueError("Detached corroboration row")
    for key, ref in sorted(prior.items()):
        if ref["kind"] in {"task", "function"}:
            current[ref["division_key"]][ref["kind"] + "s"].append(key)
    obligations = catalogue["obligations_by_cell"]
    for family in ("jurisdictions", "regulators", "layers", "clocks", "obligations_by_cell"):
        for item in catalogue[family].values():
            if set(item.get("citation_ids", [])) - set(citations):
                raise ValueError("Unknown citation in proposed coverage")
    for path in sorted((root / "cells").glob("*.json")):
        relative = path.relative_to(root).as_posix()
        cell = load(relative)
        key, area = cell["cell_id"], cell["division_key"]
        if key != path.stem or key in nodes or area not in current:
            raise ValueError("Unbound control point")
        current[area]["cells"].append(key)
        proposal = obligations.get(key)
        layer = clock = None
        if proposal:
            layer = catalogue["layers"][proposal["layer_id"]]
            if (proposal["proposed_cell_id"] != key or layer["regulator"] not in catalogue["regulators"]
                    or layer["jurisdiction"] not in catalogue["jurisdictions"]):
                raise ValueError("Unbound candidate layer")
            if proposal["clock_id"]:
                clock = catalogue["clocks"][proposal["clock_id"]]
                if clock["layer_id"] != proposal["layer_id"]:
                    raise ValueError("Clock belongs to a different layer")
        direct = []
        for citation in cell["citations"]:
            cid = "cite:" + hash_of(citation)
            sources_by_id[cid] = citation
            direct.append(cid)
        nodes[key] = {
            "kind": "cell", "area": area, "source": sources[relative], "status": cell["status"],
            "label": cell["control_point"], "direct_citations": direct,
            "obligation": proposal, "layer": layer, "clock": clock,
            "disposition": "candidate" if proposal else "needs_interpretation",
        }
    if set(obligations) - set(nodes):
        raise ValueError("Detached proposed obligations")
    for record in current.values():
        record["anchors"].sort()
        if not record["cells"]:
            record["gaps"].append("no_control_point")
        if not any(nodes[cell]["obligation"] for cell in record["cells"]):
            record["gaps"].append("no_mapped_obligation")
        if not any(nodes[key]["status"] == "VERIFIED" for key in record["anchors"]):
            record["gaps"].append("no_verified_anchor")
        record["gaps"].append("applicability_requires_governed_evidence")
    counts = {"areas": len(current), "historical_areas": len(historical), "anchors": sum(
        len(a["anchors"]) for a in current.values()), "cells": sum(len(a["cells"]) for a in current.values()),
        "tasks": sum(len(a["tasks"]) for a in current.values()), "functions": sum(
            len(a["functions"]) for a in current.values()), "proposals": len(obligations),
        "anchor_status": dict(Counter(n["status"] for n in nodes.values() if n["kind"] == "anchor")),
        "areas_with_cells": sum(bool(a["cells"]) for a in current.values()),
        "areas_with_proposals": sum("no_mapped_obligation" not in a["gaps"] for a in current.values())}
    body = {"schema": SCHEMA, "taxonomy": taxonomy, "all_grid_gates_pass": gates["all_pass"],
            "semantic_ceiling": "candidate_context", "institution_instances": False,
            "sources": sources, "areas": current, "historical": historical, "references": nodes,
            "catalogue": {k: catalogue[k] for k in ("jurisdictions", "regulators", "layers", "clocks",
                                                     "role_references", "operating_point_examples")},
            "citation_register": citations, "control_citations": sources_by_id,
            "unallocated_layers": sorted(set(catalogue["layers"]) - {o["layer_id"] for o in obligations.values()}),
            "unallocated_clocks": sorted(set(catalogue["clocks"]) - {o["clock_id"] for o in obligations.values()}),
            "counts": counts}
    return {**body, "surface_sha256": hash_of(body)}


def render(data):
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = build()
    if args.check:
        if (ROOT / OUTPUT).read_text() != render(data):
            raise SystemExit("Stale BOCG regulatory surface")
    else:
        (ROOT / OUTPUT).write_text(render(data), encoding="utf-8")
    print(json.dumps(data["counts"], sort_keys=True))
