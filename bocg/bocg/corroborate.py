"""§6 CORROBORATION LEDGER: corroboration.csv init (from the anchor pool) + validation + summary."""
from __future__ import annotations

from pathlib import Path

from .matrix import cohen_kappa, mean_pairwise_cohen
from .util import BocgError, Workspace, read_csv, read_json, utc_now_iso, write_csv, write_json

LEDGER_COLUMNS = ["division_key", "anchor_type", "anchor_text", "source_url_or_doc", "checked_by", "checked_ts",
                  "status", "verified_value", "note"]
STATUSES = {"VERIFIED", "UNVERIFIED", "REFUTED", "PARTIAL"}
ANCHOR_TYPES = {"A1", "A2", "A3", "A4"}


def a4_anchor_text(row: dict) -> str:
    sp = row["seat_pool"]
    fn = "; ".join(sp.get("functions") or [])
    mid = sp.get("cost_per_seat_midpoint_median")
    return (f"SEAT: {fn} | cost_per_seat midpoint median {mid} | determinable_fraction median "
            f"{sp.get('determinable_fraction_median')} | {sp.get('terminality_count')} terminality tasks")


def expected_rows(mx: dict) -> list[dict]:
    """One ledger row per pooled anchor (A1–A3) plus one A4 row per division key. Deterministic order."""
    out = []
    for r in mx["rows"]:
        key = r["division_key"]
        for atype in ("A1", "A2", "A3"):
            for a in r["anchor_pool"][atype]:
                out.append({"division_key": key, "anchor_type": atype, "anchor_text": a["anchor_text"]})
        out.append({"division_key": key, "anchor_type": "A4", "anchor_text": a4_anchor_text(r)})
    return out


def init_ledger(ws: Workspace, ledger_path: Path, echo=print) -> int:
    """Create (or extend, idempotently) the ledger with UNVERIFIED rows for every pooled anchor."""
    mx = read_json(ws.matrix_json)
    existing: list[dict] = []
    if ledger_path.exists():
        cols, existing = read_csv(ledger_path)
        _check_columns(cols)
    have = {(e["division_key"], e["anchor_type"], e["anchor_text"]) for e in existing}
    added = 0
    rows = [dict(e) for e in existing]
    for exp in expected_rows(mx):
        k = (exp["division_key"], exp["anchor_type"], exp["anchor_text"])
        if k in have:
            continue
        rows.append({**exp, "source_url_or_doc": "", "checked_by": "", "checked_ts": "", "status": "UNVERIFIED",
                     "verified_value": "", "note": ""})
        added += 1
    rows.sort(key=lambda e: (e["division_key"], e["anchor_type"], e["anchor_text"]))
    write_csv(ledger_path, LEDGER_COLUMNS, [[e.get(c, "") for c in LEDGER_COLUMNS] for e in rows])
    echo(f"[corroborate] ledger {ledger_path}: {len(rows)} rows ({added} added, UNVERIFIED)")
    return added


def _check_columns(cols: list[str]) -> None:
    stripped = [c.strip() for c in cols]
    if stripped[:len(LEDGER_COLUMNS)] != LEDGER_COLUMNS:
        raise BocgError(f"ledger columns must be exactly {LEDGER_COLUMNS}; got {cols}")


def _partial_rationale(row: dict) -> str:
    dedicated = row.get("partial_defect_reason")
    if dedicated is not None and str(dedicated).strip():
        return str(dedicated).strip()
    if dedicated is not None:
        return ""
    return (row.get("note") or "").strip()


def _project_row(row: dict) -> dict:
    projected = dict(row)
    projected["binary_guardrail_pass"] = row.get("status") == "VERIFIED"
    if row.get("status") == "PARTIAL":
        projected["partial_defect_reason"] = _partial_rationale(row)
    return projected


def _reviewer_id(row: dict) -> str:
    return (row.get("checked_by") or "").strip()


def _inter_corroborator(ledger_rows: list[dict]) -> dict:
    by_item: dict[tuple[str, str, str], dict[str, bool]] = {}
    reviewers: set[str] = set()
    for row in ledger_rows:
        reviewer = _reviewer_id(row)
        if not reviewer:
            continue
        reviewers.add(reviewer)
        key = (row.get("division_key"), row.get("anchor_type"), row.get("anchor_text"))
        slot = by_item.setdefault(key, {})
        passed = row.get("status") == "VERIFIED"
        if reviewer in slot:
            slot[reviewer] = slot[reviewer] and passed
        else:
            slot[reviewer] = passed
    reviewer_list = sorted(reviewers)
    if len(reviewer_list) < 2:
        empty = {
            "kappa": None,
            "kappa_status": "INSUFFICIENT_RATERS",
            "perfect_trivial_agreement": False,
        }
        return {
            "pairwise_corroborator_cohen_kappa": {},
            "inter_corroborator_kappa": None,
            "inter_corroborator_kappa_status": "INSUFFICIENT_RATERS",
            "perfect_trivial_agreement": False,
            "calibration_warning": False,
            "n_reviewers": len(reviewer_list),
            "reviewers": reviewer_list,
            "inter_corroborator": empty,
        }
    pairwise = {}
    for i, left in enumerate(reviewer_list):
        for right in reviewer_list[i + 1:]:
            labels_a = []
            labels_b = []
            for mapping in by_item.values():
                if left in mapping and right in mapping:
                    labels_a.append(1 if mapping[left] else 0)
                    labels_b.append(1 if mapping[right] else 0)
            if not labels_a:
                pairwise[f"{left}|{right}"] = {
                    "kappa": None,
                    "kappa_status": "INSUFFICIENT_RATERS",
                    "perfect_trivial_agreement": False,
                    "n_items": 0,
                    "n_raters": 2,
                }
            else:
                pairwise[f"{left}|{right}"] = cohen_kappa(labels_a, labels_b)
    summary = mean_pairwise_cohen(pairwise)
    kappa = summary["kappa"]
    warning = kappa is not None and kappa < 0.4
    return {
        "pairwise_corroborator_cohen_kappa": pairwise,
        "inter_corroborator_kappa": kappa,
        "inter_corroborator_kappa_status": summary["kappa_status"],
        "perfect_trivial_agreement": summary["perfect_trivial_agreement"],
        "calibration_warning": warning,
        "n_reviewers": len(reviewer_list),
        "reviewers": reviewer_list,
        "inter_corroborator": summary,
    }


def _admission_split(row: dict | None, n_models: int) -> float:
    if not row or n_models <= 0:
        return 0.0
    return float(row.get("model_support") or 0) / float(n_models)


def _seat_cost(row: dict | None) -> float:
    if not row:
        return 0.0
    value = (row.get("seat_pool") or {}).get("addressable_seat_cost_median")
    return float(value) if value is not None else 0.0


def _active_review_queue(mx: dict, ledger_rows: list[dict], index: dict) -> list[dict]:
    rows_by_key = {r["division_key"]: r for r in mx.get("rows") or []}
    n_models = int(mx.get("n_models") or 0)
    items = []
    seen = set()
    for exp in expected_rows(mx):
        seen.add((exp["division_key"], exp["anchor_type"], exp["anchor_text"]))
    for key in index:
        seen.add(key)
    max_seat = max((_seat_cost(r) for r in rows_by_key.values()), default=0.0) or 1.0
    for division_key, anchor_type, anchor_text in sorted(seen):
        mx_row = rows_by_key.get(division_key)
        ledger = index.get((division_key, anchor_type, anchor_text), [])
        reviewers = {}
        for row in ledger:
            reviewer = _reviewer_id(row)
            if not reviewer:
                continue
            passed = row.get("status") == "VERIFIED"
            reviewers[reviewer] = reviewers.get(reviewer, True) and passed
        disagreement = 1 if len(set(reviewers.values())) > 1 else 0
        split = _admission_split(mx_row, n_models)
        uncertainty = 1.0 - abs(split - 0.5) * 2.0
        status = _worst(ledger) if ledger else "MISSING"
        seat = _seat_cost(mx_row)
        high_seat = seat / max_seat
        status_priority = 1 if status in ("PARTIAL", "UNVERIFIED", "MISSING") else 0
        items.append({
            "kind": "anchor",
            "division_key": division_key,
            "anchor_type": anchor_type,
            "anchor_text": anchor_text,
            "status": status,
            "binary_guardrail_pass": status == "VERIFIED",
            "reviewer_disagreement": bool(disagreement),
            "vendor_admission_split": round(split, 6),
            "admission_uncertainty": round(uncertainty, 6),
            "addressable_seat_cost_median": seat if mx_row else None,
            "priority": [
                disagreement,
                round(uncertainty, 6),
                status_priority,
                round(high_seat if status_priority else 0.0, 6),
            ],
        })
    for mx_row in mx.get("rows") or []:
        key = mx_row["division_key"]
        split = _admission_split(mx_row, n_models)
        uncertainty = 1.0 - abs(split - 0.5) * 2.0
        related = [item for item in items if item["division_key"] == key]
        disagreement = 1 if any(item["reviewer_disagreement"] for item in related) else 0
        status_priority = 1 if any(item["status"] in ("PARTIAL", "UNVERIFIED", "MISSING") for item in related) else 0
        seat = _seat_cost(mx_row)
        items.append({
            "kind": "division",
            "division_key": key,
            "anchor_type": None,
            "anchor_text": None,
            "status": None,
            "binary_guardrail_pass": all(item["binary_guardrail_pass"] for item in related) if related else False,
            "reviewer_disagreement": bool(disagreement),
            "vendor_admission_split": round(split, 6),
            "admission_uncertainty": round(uncertainty, 6),
            "addressable_seat_cost_median": seat,
            "priority": [
                disagreement,
                round(uncertainty, 6),
                status_priority,
                round((seat / max_seat) if status_priority else 0.0, 6),
            ],
        })
    items.sort(key=lambda item: (
        -item["priority"][0],
        -item["priority"][1],
        -item["priority"][2],
        -item["priority"][3],
        item["division_key"],
        item["kind"],
        item.get("anchor_type") or "",
        item.get("anchor_text") or "",
    ))
    for i, item in enumerate(items, 1):
        item["rank"] = i
    return items


def validate_ledger(mx: dict, ledger_rows: list[dict]) -> dict:
    """Return the corroboration summary (per division) and structural problems."""
    problems = []
    index: dict[tuple[str, str, str], list[dict]] = {}
    projections = []
    for i, e in enumerate(ledger_rows):
        projected = _project_row(e)
        projections.append(projected)
        e["binary_guardrail_pass"] = projected["binary_guardrail_pass"]
        if e.get("status") not in STATUSES:
            problems.append(f"row {i + 2}: invalid status {e.get('status')!r}")
        if e.get("anchor_type") not in ANCHOR_TYPES:
            problems.append(f"row {i + 2}: invalid anchor_type {e.get('anchor_type')!r}")
        if e.get("status") == "VERIFIED" and not (e.get("checked_by") or "").strip():
            problems.append(f"row {i + 2}: VERIFIED without checked_by")
        if e.get("status") == "PARTIAL" and not _partial_rationale(e):
            problems.append(f"row {i + 2}: PARTIAL without partial_defect_reason")
        index.setdefault((e["division_key"], e["anchor_type"], e["anchor_text"]), []).append(e)

    divisions = {}
    for r in mx["rows"]:
        key = r["division_key"]
        counts = {t: {s: 0 for s in sorted(STATUSES)} | {"MISSING": 0} for t in ("A1", "A2", "A3")}
        missing = []
        refuted_texts = []
        for atype in ("A1", "A2", "A3"):
            for a in r["anchor_pool"][atype]:
                rows = index.get((key, atype, a["anchor_text"]))
                if not rows:
                    counts[atype]["MISSING"] += 1
                    missing.append({"anchor_type": atype, "anchor_text": a["anchor_text"]})
                    continue
                st = _worst(rows)
                counts[atype][st] += 1
                if st == "REFUTED":
                    refuted_texts.append(a["anchor_text"])
        a4rows = index.get((key, "A4", a4_anchor_text(r)))
        a4_status = _worst(a4rows) if a4rows else "MISSING"
        if not a4rows:
            missing.append({"anchor_type": "A4", "anchor_text": a4_anchor_text(r)})
        verified_types = sum(1 for t in ("A1", "A2", "A3") if counts[t]["VERIFIED"] > 0)
        non_refuted_types = sum(1 for t in ("A1", "A2", "A3")
                                if (counts[t]["VERIFIED"] + counts[t]["UNVERIFIED"] + counts[t]["PARTIAL"]
                                    + counts[t]["MISSING"]) > 0)
        unverified = sum(counts[t]["UNVERIFIED"] + counts[t]["MISSING"] for t in counts) \
            + (1 if a4_status in ("UNVERIFIED", "MISSING") else 0)
        divisions[key] = {
            "counts": counts, "a4_status": a4_status,
            "anchors_verified": {"A1": counts["A1"]["VERIFIED"], "A2": counts["A2"]["VERIFIED"],
                                 "A3": counts["A3"]["VERIFIED"], "A4": a4_status == "VERIFIED"},
            "verified_types": verified_types,
            "non_refuted_types": non_refuted_types,
            # §6: REFUTED anchors removed; division drops below admission => REJECTED_POST_CORROBORATION
            "rejected_post_corroboration": non_refuted_types < 2 or a4_status == "REFUTED",
            # G6 publication condition
            "publishable": verified_types >= 2 and a4_status == "VERIFIED" and unverified == 0,
            "unverified_count": unverified,
            "refuted": refuted_texts,
            "missing_rows": missing,
        }
        binary_anchor_pass = True
        for atype in ("A1", "A2", "A3"):
            for a in r["anchor_pool"][atype]:
                arows = index.get((key, atype, a["anchor_text"])) or []
                if not arows or any(not row.get("binary_guardrail_pass") for row in arows):
                    binary_anchor_pass = False
        if a4_status != "VERIFIED":
            binary_anchor_pass = False
        divisions[key]["binary_guardrail_pass"] = binary_anchor_pass
    calibration = _inter_corroborator(ledger_rows)
    queue = _active_review_queue(mx, ledger_rows, index)
    return {
        "problems": problems,
        "divisions": divisions,
        "ledger_rows": len(ledger_rows),
        "ledger_projections": projections,
        "pairwise_corroborator_cohen_kappa": calibration["pairwise_corroborator_cohen_kappa"],
        "inter_corroborator_kappa": calibration["inter_corroborator_kappa"],
        "inter_corroborator_kappa_status": calibration["inter_corroborator_kappa_status"],
        "perfect_trivial_agreement": calibration["perfect_trivial_agreement"],
        "calibration_warning": calibration["calibration_warning"],
        "n_reviewers": calibration["n_reviewers"],
        "reviewers": calibration["reviewers"],
        "active_review_queue": queue,
        "kappa_status": calibration["inter_corroborator_kappa_status"],
    }


_ORDER = ["REFUTED", "UNVERIFIED", "PARTIAL", "VERIFIED"]


def _worst(rows: list[dict]) -> str:
    sts = [e.get("status", "UNVERIFIED") for e in rows]
    for s in _ORDER:
        if s in sts:
            return s
    return "UNVERIFIED"


def corroborate(ws: Workspace, ledger_path: Path, init: bool = False, echo=print) -> dict:
    ledger_path = Path(ledger_path)
    if init or not ledger_path.exists():
        init_ledger(ws, ledger_path, echo=echo)
    mx = read_json(ws.matrix_json)
    cols, rows = read_csv(ledger_path)
    _check_columns(cols)
    summary = validate_ledger(mx, rows)
    if ledger_path.resolve() != ws.corroboration_csv.resolve():
        ws.corroboration_csv.write_bytes(ledger_path.read_bytes())
    summary["ledger_source"] = str(ledger_path)
    summary["ts_utc"] = utc_now_iso()
    write_json(ws.corroboration_summary, summary)
    n_pub = sum(1 for d in summary["divisions"].values() if d["publishable"])
    echo(f"[corroborate] {len(rows)} rows; {n_pub}/{len(summary['divisions'])} divisions fully corroborated; "
         f"{len(summary['problems'])} structural problems")
    if summary["problems"]:
        raise BocgError("ledger problems: " + "; ".join(summary["problems"][:10]))
    return summary
