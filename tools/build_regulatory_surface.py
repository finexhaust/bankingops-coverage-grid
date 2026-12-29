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
PRECEDENCE = "bocg.regulatory-precedence/v1"

# SPEC-12 rank ladders, ordered superior first. Rank describes the recorded
# basis document, never the ultimate instrument a provision summarises.
RANK_LADDERS = {
    "US": ["primary_legislation", "secondary_legislation", "sro_rule", "guidance"],
    "EU": ["eu_act", "guidance"],
    "international": ["international_standard", "guidance"],
    "private": ["contract"],
}

# SPEC-12 classification of every recorded source type, from the issuer's own
# markings captured at fetch time. "celex" derives the instrument force from
# the EUR-Lex CELEX document-type letter (R regulation, L directive). An
# issuer news release carries no marked class and stays unknown.
DOCUMENT_PRECEDENCE = {
    "US Code, 2024 edition": ("US", "primary_legislation", "statute"),
    "CFR annual edition": ("US", "secondary_legislation", "regulation"),
    "Federal Register 78 FR 17766": ("US", "guidance", "guidance"),
    "FINRA rulebook": ("US", "sro_rule", "sro_rule"),
    "Joint supervisory FAQs, original PDF": ("US", "guidance", "guidance"),
    "Board supervisory notice": ("US", "guidance", "guidance"),
    "Joint release": (None, None, None),
    "Joint release 2025-119": (None, None, None),
    "OFAC programme directory": ("US", "guidance", "guidance"),
    "Official Journal, original text": ("EU", "eu_act", "celex"),
    "EUR-Lex consolidated text": ("EU", "eu_act", "celex"),
    "ESMA interactive rulebook": ("EU", "eu_act", None),
    "BCBS standard": ("international", "international_standard", "standard"),
    "BCBS and IOSCO standard": ("international", "international_standard", "standard"),
    "ISDA documentation index": ("private", "contract", "contract_terms"),
    "DC rules index": ("private", "contract", "contract_terms"),
}


def document_precedence(doc):
    """(legal_order, rank, binding_force) of one recorded source document."""
    if doc["type"] not in DOCUMENT_PRECEDENCE:
        raise ValueError("Unranked regulatory source type: " + repr(doc["type"]))
    order, rank, force = DOCUMENT_PRECEDENCE[doc["type"]]
    if force == "celex":
        code = doc["url"].rsplit("CELEX:", 1)[-1][:6]
        force = {"R": "regulation", "L": "directive"}.get(code[5]) if len(code) == 6 else None
    return order, rank, force


def validate_precedence(book):
    """Check the SPEC-12 registers and return the source spans they commit."""
    def check(ok, message):
        if not ok:
            raise ValueError("Regulatory precedence: " + message)

    provisions, spans = set(book["provisions"]), set(book["spans"])
    evidence, ids = set(), set()

    def register(name, entries):
        for entry in entries:
            check(isinstance(entry, dict), f"{name} entry is not an object")
            check(bool(entry.get("id", "").strip()) and entry["id"] not in ids, "missing or repeated precedence id")
            ids.add(entry["id"])
            check(set(entry.get("basis", [])) <= spans and entry["note"].strip(),
                  f"detached basis or unexplained {name}")
            evidence.update(entry["basis"])
            yield entry

    for entry in register("override", book.get("overrides", [])):
        check(entry["over"] in provisions and entry["under"] in provisions and
              entry["over"] != entry["under"], "unknown or repeated override provision")
    for entry in register("deference", book.get("deference", [])):
        check(entry["kind"] in {"equivalence", "substituted_compliance", "recognition", "passporting"}
              and entry["home"].strip() and entry["host"].strip() and entry["home"] != entry["host"],
              "unsupported deference determination")
    for entry in register("conflict", book.get("conflicts", [])):
        pair = entry["provisions"]
        check(len(pair) == 2 and len(set(pair)) == 2 and set(pair) <= provisions, "invalid conflict pair")
        check(entry["interaction"] in {"genuine_conflict", "comply_together"}, "unsupported interaction")
        check(entry.get("more_specific") is None or entry["more_specific"] in pair, "detached specialisation")
    return evidence


def derive_precedence(book):
    """Project legal order, rank and binding force for every provision."""
    provisions = {}
    for pid, rule in book["provisions"].items():
        documents = sorted({book["spans"][span]["document"] for span in rule["basis"]})
        rows = [document_precedence(book["sources"][name]) for name in documents]
        orders = {order for order, _, _ in rows if order}
        legal_order = orders.pop() if len(orders) == 1 else "mixed" if orders else None
        ladder = RANK_LADDERS.get(legal_order, [])
        # A provision takes the most superior rank its own legal order's
        # recorded basis establishes; an unranked basis does not lower it.
        positions = [ladder.index(rank) for order, rank, _ in rows
                     if order == legal_order and rank in ladder]
        forces = {force for _, _, force in rows if force}
        provisions[pid] = {
            "legal_order": legal_order,
            "rank": ladder[min(positions)] if positions else None,
            "binding_force": forces.pop() if len(forces) == 1 else None,
            "basis_documents": documents,
        }
    return {"rubric": PRECEDENCE, "rank_ladders": RANK_LADDERS, "provisions": provisions,
            "counts": {"provisions": len(provisions),
                       "provisions_by_legal_order": dict(Counter(
                           v["legal_order"] or "unknown" for v in provisions.values())),
                       "provisions_by_rank": dict(Counter(
                           v["rank"] or "unknown" for v in provisions.values())),
                       "provisions_by_binding_force": dict(Counter(
                           v["binding_force"] or "unknown" for v in provisions.values())),
                       "overrides": len(book.get("overrides", [])),
                       "deference": len(book.get("deference", [])),
                       "conflicts": len(book.get("conflicts", []))}}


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


def validate_interpretations(book, areas, nodes):
    """Reconcile all candidates before exporting the dated public register."""
    from datetime import date, datetime
    from urllib.parse import urlsplit

    def check(ok, message):
        if not ok:
            raise ValueError("Regulatory interpretations: " + message)

    def day(value):
        parsed = date.fromisoformat(value)
        check(parsed.isoformat() == value, "ambiguous day")
        return parsed

    check(book["schema"] == "bocg.regulatory-interpretations/v1" and
          book["status"] == "candidate_only", "unexpected authority")
    check(set(areas) == set(book["areas"]), "current area population changed")
    sources, spans, rules = book["sources"], book["spans"], book["provisions"]
    used, evidence, timelines, covered = set(), set(), set(), {}
    for name, doc in sources.items():
        url = urlsplit(doc["url"])
        check(url.scheme == "https" and url.hostname and not url.username and not url.password,
              "non-public source locator")
        seen = datetime.fromisoformat(doc["recorded_at"])
        check(seen.tzinfo is not None and doc["bytes"] > 0 and len(bytes.fromhex(doc["sha256"])) == 32,
              "source commitment")
        for stamp in (doc["published_on"], doc["edition_on"]):
            check(stamp is None or day(stamp) <= seen.date(), "future source")
    for span in spans.values():
        doc = sources[span["document"]]
        check(0 <= span["start"] < span["end"] <= doc["bytes"] and
              len(bytes.fromhex(span["sha256"])) == 32, "invalid source span")
    check(set(sources) == {s["document"] for s in spans.values()}, "detached document")
    for key, area in book["areas"].items():
        refs = areas[key]["anchors"] + areas[key]["cells"]
        check(set(area["links"]) == set(refs) and area["question"].strip(), "missing local decision")
        ids = set()
        for ref, link in area["links"].items():
            record = nodes[ref]
            check(record["area"] == key and link["definition"] == hash_of(record), "changed reference")
            disposition = link["disposition"]
            check(disposition in {"mapped", "correction", "scope_only", "quarantined",
                                    "cell_review", "prior_proposal"}, "unknown disposition")
            check((record["status"] == "REFUTED") == (disposition == "quarantined") and
                  bool(record.get("obligation")) == (disposition == "prior_proposal"),
                  "changed evidential standing")
            check((record["kind"] == "cell") == (disposition in {"cell_review", "prior_proposal"}),
                  "wrong source kind")
            check(bool(link["rules"]) == (disposition not in {"quarantined", "prior_proposal"}) and
                  len(set(link["rules"])) == len(link["rules"]), "missing or repeated proposal")
            check(disposition not in {"quarantined", "scope_only", "correction"} or link["reason"].strip(),
                  "unexplained exception")
            ids.update(link["rules"])
            evidence.update(link["contrary"])
        check(ids and ids <= set(rules), "empty or detached interpretation")
        covered[key] = len(ids)
        used.update(ids)
    check(used == set(rules), "unallocated provision")
    for rule in rules.values():
        check(rule["mode"] in {"duty", "restriction", "scope", "guidance", "standard", "contract"}
              and rule["basis"] and rule["evidence"] and
              all(rule[k].strip() for k in ("provision", "trigger", "action", "actor", "timing", "discriminator")),
              "incomplete interpretation")
        evidence.update(rule["basis"])
        timelines.update(rule["timeline"])
    check(set(book["timelines"]) == timelines, "unallocated issuer series")
    for lane in book["timelines"].values():
        check(lane["issuer"] and lane["events"], "missing issuer or chronology")
        previous = None
        for event in lane["events"]:
            stamp = day(event["on"])
            check(previous is None or previous < stamp, "ambiguous event ordering")
            check(event["kind"] in {"announced", "issued", "effective", "scope_notice", "withdrawn",
                                    "suspended", "reinstated", "superseded", "expired"} and event["basis"],
                  "unsupported legal event")
            previous = stamp
            evidence.update(event["basis"])
    check(set(book["editions"]) == {k for v in rules.values() for k in v["basis"]}, "edition population")
    for k, row in book["editions"].items():
        old = row["previous"]
        check(k == row["basis"] and (old is None) == (row["comparison"] == "single_snapshot"),
              "invalid edition link")
        if old:
            check(row["comparison"] in {"same_section_text", "changed_section_text",
                                        "different_editions_review_required"}, "unsupported comparison")
            def issued(key):
                doc = sources[spans[key]["document"]]
                return day(doc["edition_on"] or doc["published_on"] or doc["recorded_at"][:10])
            check(issued(old) < issued(k), "backwards edition")
            evidence.add(old)
    check(evidence == set(spans), "missing or unused source location")
    validate_precedence(book)
    return {"interpreted_areas": len(covered), "area_provisions": sum(covered.values()),
            "provision_templates": len(rules), "source_documents": len(sources),
            "source_spans": len(spans), "version_pairs": sum(bool(r["previous"]) for r in book["editions"].values())}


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
        # An owner-ruled area has no generation, so it is neither current nor historical here.
        if area not in areas and desc["current_presence"] != "owner_ruled":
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
    interpretations = load("reference/regulatory-interpretations.v1.json")
    counts.update(validate_interpretations(interpretations, current, nodes))
    precedence = derive_precedence(interpretations)
    body = {"schema": SCHEMA, "interpretations": interpretations, "taxonomy": taxonomy, "all_grid_gates_pass": gates["all_pass"],
            "semantic_ceiling": "candidate_context", "institution_instances": False,
            "sources": sources, "areas": current, "historical": historical, "references": nodes,
            "catalogue": {k: catalogue[k] for k in ("jurisdictions", "regulators", "layers", "clocks",
                                                     "role_references", "operating_point_examples")},
            "citation_register": citations, "control_citations": sources_by_id,
            "unallocated_layers": sorted(set(catalogue["layers"]) - {o["layer_id"] for o in obligations.values()}),
            "unallocated_clocks": sorted(set(catalogue["clocks"]) - {o["clock_id"] for o in obligations.values()}),
            "counts": counts, "precedence": precedence}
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
