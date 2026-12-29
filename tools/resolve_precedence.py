#!/usr/bin/env python3
"""Resolve candidate regulatory conflicts under the SPEC-12 precedence rubric.

Takes an operating date and a knowledge cutoff, projects every recorded
provision under the SPEC-11 temporal rules, and resolves the registered (or
command-line asserted) conflicts. Unresolved is a reported outcome, never a
default winner. Writes no repository file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SURFACE = "reference/regulatory-surface.v1.json"
RESOLUTION = "bocg.regulatory-precedence-resolution/v1"
RUBRIC = "bocg.regulatory-precedence/v1"

IN_FORCE_EVENTS = {"issued", "effective", "reinstated"}
OUT_OF_FORCE_EVENTS = {"withdrawn", "suspended", "superseded", "expired"}


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def parse_day(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("ambiguous day: " + repr(value))
    return parsed


def load_surface():
    data = json.loads((ROOT / SURFACE).read_text(encoding="utf-8"))
    if data.get("precedence", {}).get("rubric") != RUBRIC:
        raise SystemExit("Surface does not carry the SPEC-12 precedence rubric; regenerate it.")
    body = dict(data)
    claimed = body.pop("surface_sha256")
    if hashlib.sha256(canonical(body)).hexdigest() != claimed:
        raise SystemExit("Published regulatory surface fails its own digest; regenerate it.")
    return data


def recorded_day(book, span):
    stamp = datetime.fromisoformat(book["sources"][book["spans"][span]["document"]]["recorded_at"])
    return stamp.date()


def project(pid, book, precedence, operating, cutoff):
    """Project one provision at the operating date under the knowledge cutoff."""
    rule = book["provisions"][pid]
    attributes = precedence["provisions"][pid]
    known = [span for span in rule["basis"] if recorded_day(book, span) <= cutoff]
    projection = {"legal_order": attributes["legal_order"], "rank": attributes["rank"],
                  "binding_force": attributes["binding_force"],
                  "known_basis_at_cutoff": len(known), "recorded_basis": len(rule["basis"])}
    if not known:
        projection.update(status="unknown_at_knowledge_cutoff", posterior_date=None)
        return projection
    events = []
    for lane in rule.get("timeline", []):
        for event in book["timelines"][lane]["events"]:
            if all(recorded_day(book, span) <= cutoff for span in event["basis"]):
                if parse_day(event["on"]) <= operating:
                    events.append(event)
    events.sort(key=lambda event: event["on"])
    state, entered_force = "recorded", None
    for event in events:
        if event["kind"] in IN_FORCE_EVENTS:
            state = "in_force"
            entered_force = parse_day(event["on"]) if entered_force is None else min(
                entered_force, parse_day(event["on"]))
        elif event["kind"] in OUT_OF_FORCE_EVENTS:
            state = "not_in_force"
    if state == "recorded":
        # No recorded issuer event; SPEC-11 forbids inferring commencement.
        projection["status"] = "recorded_without_event"
    else:
        projection["status"] = state
    if state in ("in_force", "recorded"):
        if entered_force is None:
            days = [parse_day(book["sources"][book["spans"][span]["document"]][key])
                    for span in known
                    for key in ("published_on", "edition_on")
                    if book["sources"][book["spans"][span]["document"]].get(key)]
            entered_force = min(days) if days else None
        projection["posterior_date"] = (
            entered_force.isoformat() if entered_force else None)
    else:
        projection["posterior_date"] = None
    return projection


def resolve(pair, entry, book, precedence, projections):
    """Apply the SPEC-12 rubric to one candidate conflict."""
    a, b = pair
    pa, pb = projections[a], projections[b]
    steps, notes, winner = ["temporal_projection"], [], None
    result = {"provisions": list(pair), "asserted_by": entry["id"] if entry else "command_line"}

    if "unknown_at_knowledge_cutoff" in (pa["status"], pb["status"]):
        result.update(outcome="unresolved",
                      reason="a provision is not knowable at the knowledge cutoff", steps=steps)
        return result
    if "not_in_force" in (pa["status"], pb["status"]):
        result.update(outcome="no_conflict_at_operating_date",
                      reason="a provision is not in force at the operating date", steps=steps)
        return result

    steps.append("harmonisation_test")
    if entry is not None and entry.get("interaction") == "comply_together":
        result.update(outcome="concurrent_application",
                      reason="the register records the provisions as compliable together", steps=steps)
        return result

    steps.append("explicit_override_test")
    for statement in book.get("overrides", []):
        if {statement["over"], statement["under"]} == {a, b}:
            steps.append("explicit_override")
            result.update(outcome="explicit_override", winner=statement["over"],
                          reason="a recorded LegalRuleML-style override prevails", steps=steps)
            return result

    oa, ob = pa["legal_order"], pb["legal_order"]
    if oa and ob and oa == ob:
        steps.append("within_legal_order")
        ladder = precedence["rank_ladders"][oa]
        ra = ladder.index(pa["rank"]) if pa["rank"] in ladder else None
        rb = ladder.index(pb["rank"]) if pb["rank"] in ladder else None
        if ra is not None and rb is not None and ra != rb:
            steps.append("lex_superior")
            result.update(outcome="lex_superior", winner=a if ra < rb else b,
                          reason="the higher-ranked rule prevails; a later lower-ranked "
                                 "rule never overrides a higher-ranked one", steps=steps)
            return result
        more_specific = entry.get("more_specific") if entry else None
        if more_specific in (a, b):
            steps.append("lex_specialis")
            result.update(outcome="lex_specialis", winner=more_specific,
                          reason="the register records the more specific rule", steps=steps)
            return result
        da, db = pa.get("posterior_date"), pb.get("posterior_date")
        if da and db and da != db:
            steps.append("lex_posterior")
            result.update(outcome="lex_posterior", winner=a if da > db else b,
                          reason="the later rule prevails among equals", steps=steps)
            return result
        result.update(outcome="unresolved",
                      reason="no rank separation, recorded specialisation or posterior "
                             "date resolves the pair", steps=steps)
        return result

    steps.append("across_legal_orders")
    for determination in book.get("deference", []):
        if {determination["home"], determination["host"]} == {oa, ob}:
            steps.append("deference")
            result.update(outcome="deference", winner=None,
                          reason=f"{determination['host']} defers to {determination['home']} "
                                 f"({determination['kind']}), to the recorded extent", steps=steps)
            return result
    result.update(outcome="both_regimes_apply", winner=None,
                  reason="no deference determination is recorded; neither regime is preferred",
                  steps=steps)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operating-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--knowledge-cutoff", required=True, help="YYYY-MM-DD")
    parser.add_argument("--conflict", action="append", default=[], metavar="A,B",
                        help="Provision pair asserted as a genuine conflict; repeatable")
    parser.add_argument("--output", type=Path, help="Write the report here instead of stdout")
    args = parser.parse_args()

    operating = parse_day(args.operating_date)
    cutoff = parse_day(args.knowledge_cutoff)
    data = load_surface()
    book, precedence = data["interpretations"], data["precedence"]
    projections = {pid: project(pid, book, precedence, operating, cutoff)
                   for pid in book["provisions"]}

    pairs, seen = [], set()
    for entry in book.get("conflicts", []):
        pair = tuple(entry["provisions"])
        pairs.append((pair, entry))
        seen.add(pair)
    for raw in args.conflict:
        pair = tuple(part.strip() for part in raw.split(","))
        if len(pair) != 2 or not all(pair):
            raise SystemExit("Conflict pairs are two comma-separated provision ids: " + repr(raw))
        for pid in pair:
            if pid not in book["provisions"]:
                raise SystemExit("Unknown provision id: " + repr(pid))
        pair = tuple(sorted(pair))
        if pair not in seen:
            seen.add(pair)
            pairs.append((pair, None))

    resolutions = [resolve(pair, entry, book, precedence, projections)
                  for pair, entry in pairs]
    outcomes = {}
    for row in resolutions:
        outcomes[row["outcome"]] = outcomes.get(row["outcome"], 0) + 1
    report = {
        "schema": RESOLUTION,
        "rubric": RUBRIC,
        "operating_date": operating.isoformat(),
        "knowledge_cutoff": cutoff.isoformat(),
        "provisions": projections,
        "resolutions": resolutions,
        "summary": {"conflicts": len(resolutions), "outcomes": outcomes,
                     "unresolved": outcomes.get("unresolved", 0)},
    }
    rendered = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
        print(json.dumps(report["summary"], sort_keys=True))
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
