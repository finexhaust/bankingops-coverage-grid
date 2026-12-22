"""§5.3–5.7: agreement matrix, consensus tiers, axis vote, anchor pool, seat pool. Deterministic ordering."""
from __future__ import annotations

import math
from collections import Counter
from typing import Any

from .canon import canon_name
from .util import Workspace, median, read_json, write_csv, write_json

MATRIX_VERSION = "bocg.matrix.v1"
SUPPORT_CELL = 0.5
WILSON_Z_95 = 1.96


def _round6(value: float | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 6)


def wilson_ci_95(successes: int, n: int) -> dict:
    if n <= 0:
        return {"low": None, "high": None, "n": 0, "successes": 0, "rate": None}
    phat = successes / n
    z2 = WILSON_Z_95 * WILSON_Z_95
    denom = 1.0 + z2 / n
    center = (phat + z2 / (2.0 * n)) / denom
    margin = WILSON_Z_95 * math.sqrt((phat * (1.0 - phat) / n) + z2 / (4.0 * n * n)) / denom
    return {
        "low": _round6(max(0.0, center - margin)),
        "high": _round6(min(1.0, center + margin)),
        "n": n,
        "successes": successes,
        "rate": _round6(phat),
    }


def _kappa_payload(kappa: float | None, status: str, trivial: bool, extra: dict | None = None) -> dict:
    out = {
        "kappa": _round6(kappa) if kappa is not None else None,
        "kappa_status": status,
        "perfect_trivial_agreement": trivial,
    }
    if extra:
        out.update(extra)
    return out


def cohen_kappa(labels_a: list[int], labels_b: list[int]) -> dict:
    if len(labels_a) != len(labels_b):
        raise ValueError("Cohen kappa requires paired labels of equal length")
    n = len(labels_a)
    if n == 0:
        return _kappa_payload(None, "INSUFFICIENT_RATERS", False, {"n_items": 0, "n_raters": 2})
    p_observed = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    p_a1 = sum(labels_a) / n
    p_b1 = sum(labels_b) / n
    p_expected = p_a1 * p_b1 + (1.0 - p_a1) * (1.0 - p_b1)
    extra = {"n_items": n, "n_raters": 2, "p_observed": _round6(p_observed), "p_expected": _round6(p_expected)}
    if p_expected == 1.0:
        return _kappa_payload(None, "OK", True, extra)
    return _kappa_payload((p_observed - p_expected) / (1.0 - p_expected), "OK", False, extra)


def fleiss_kappa(ratings: list[list[int]]) -> dict:
    if not ratings:
        return _kappa_payload(None, "INSUFFICIENT_RATERS", False, {"n_items": 0, "n_raters": 0})
    n_raters = len(ratings[0])
    n_items = len(ratings)
    if n_raters < 2:
        return _kappa_payload(None, "INSUFFICIENT_RATERS", False, {"n_items": n_items, "n_raters": n_raters})
    categories = (0, 1)
    p_j = []
    for cat in categories:
        total = sum(row.count(cat) for row in ratings)
        p_j.append(total / (n_items * n_raters))
    p_expected = sum(p * p for p in p_j)
    p_i = []
    for row in ratings:
        sq = sum(row.count(cat) ** 2 for cat in categories)
        p_i.append((sq - n_raters) / (n_raters * (n_raters - 1)))
    p_bar = sum(p_i) / n_items
    extra = {"n_items": n_items, "n_raters": n_raters, "p_observed": _round6(p_bar), "p_expected": _round6(p_expected)}
    if p_expected == 1.0:
        return _kappa_payload(None, "OK", True, extra)
    return _kappa_payload((p_bar - p_expected) / (1.0 - p_expected), "OK", False, extra)


def mean_pairwise_cohen(pairwise: dict[str, dict]) -> dict:
    values = [row["kappa"] for row in pairwise.values() if row.get("kappa") is not None]
    trivial = bool(pairwise) and all(row.get("perfect_trivial_agreement") for row in pairwise.values())
    if not pairwise:
        return _kappa_payload(None, "INSUFFICIENT_RATERS", False)
    if not values:
        if trivial:
            return _kappa_payload(None, "OK", True)
        statuses = {row.get("kappa_status") for row in pairwise.values()}
        if statuses == {"INSUFFICIENT_RATERS"}:
            return _kappa_payload(None, "INSUFFICIENT_RATERS", False)
        return _kappa_payload(None, "OK", trivial)
    return _kappa_payload(sum(values) / len(values), "OK", False)


def _vendor_family(sample: dict, vendor_by_model: dict) -> str:
    vendor = sample.get("vendor") or vendor_by_model.get(sample["model_id"])
    return vendor or sample["model_id"]


def _vendor_reliability(samples: list[dict], vendor_by_model: dict, k_by_model: Counter,
                       matrix_keys: list[str]) -> dict:
    vendors = sorted({_vendor_family(s, vendor_by_model) for s in samples})
    models_by_vendor: dict[str, list[str]] = {v: [] for v in vendors}
    for model_id, vendor in vendor_by_model.items():
        family = vendor or model_id
        if family in models_by_vendor and model_id not in models_by_vendor[family]:
            models_by_vendor[family].append(model_id)
    for family in models_by_vendor:
        models_by_vendor[family] = sorted(models_by_vendor[family])

    k_by_vendor = {v: sum(k_by_model[m] for m in models_by_vendor[v]) for v in vendors}
    valid_by_vendor = Counter()
    candidate_keys = set(matrix_keys)
    admitted_by_vendor_key: dict[str, dict[str, int]] = {v: Counter() for v in vendors}
    for s in samples:
        family = _vendor_family(s, vendor_by_model)
        if s["status"] == "VALID":
            valid_by_vendor[family] += 1
            seen = set()
            for d in s.get("divisions") or []:
                key = d.get("division_key")
                if d.get("server_admitted") and key is not None and key not in seen:
                    seen.add(key)
                    candidate_keys.add(key)
                    admitted_by_vendor_key[family][key] += 1
        else:
            for d in s.get("divisions") or []:
                key = d.get("division_key")
                if key is not None:
                    candidate_keys.add(key)

    keys = sorted(candidate_keys)
    vendor_reliability = {}
    vendor_labels: dict[str, list[int]] = {}
    overall_successes = 0
    overall_n = 0
    for vendor in vendors:
        k = k_by_vendor[vendor]
        valid_n = valid_by_vendor[vendor]
        labels = []
        successes = 0
        for key in keys:
            admitted_n = admitted_by_vendor_key[vendor][key]
            rate = (admitted_n / k) if k else 0.0
            admitted = 1 if rate >= SUPPORT_CELL else 0
            labels.append(admitted)
            successes += admitted
        vendor_labels[vendor] = labels
        overall_successes += successes
        overall_n += len(keys)
        vendor_reliability[vendor] = {
            "k": k,
            "models": models_by_vendor[vendor],
            "vendor_validity_pass_hat_k": 1.0 if k > 0 and valid_n == k else 0.0,
            "mean_validity_rate": _round6((valid_n / k) if k else 0.0),
            "consensus_admission_rate": _round6((successes / len(keys)) if keys else 0.0),
            "consensus_admission_wilson_ci_95": wilson_ci_95(successes, len(keys)),
        }

    division_stability = {}
    for key in sorted(set(matrix_keys) | candidate_keys):
        pass_hat_hits = 0
        rates = []
        for vendor in vendors:
            k = k_by_vendor[vendor]
            admitted_n = admitted_by_vendor_key[vendor][key]
            rates.append((admitted_n / k) if k else 0.0)
            if k > 0 and admitted_n == k:
                pass_hat_hits += 1
        n_vendors = len(vendors)
        division_stability[key] = {
            "division_stability_pass_hat_k": _round6((pass_hat_hits / n_vendors) if n_vendors else 0.0),
            "division_stability_mean": _round6((sum(rates) / n_vendors) if n_vendors else 0.0),
        }

    pairwise = {}
    if len(vendors) >= 2 and keys:
        for i, left in enumerate(vendors):
            for right in vendors[i + 1:]:
                pairwise[f"{left}|{right}"] = cohen_kappa(vendor_labels[left], vendor_labels[right])
    elif len(vendors) < 2:
        pairwise_status = _kappa_payload(None, "INSUFFICIENT_RATERS", False, {"n_items": len(keys), "n_raters": len(vendors)})
    else:
        pairwise_status = _kappa_payload(None, "INSUFFICIENT_RATERS", False, {"n_items": 0, "n_raters": len(vendors)})

    if len(vendors) < 2:
        fleiss = _kappa_payload(None, "INSUFFICIENT_RATERS", False, {"n_items": len(keys), "n_raters": len(vendors)})
    elif not keys:
        fleiss = _kappa_payload(None, "INSUFFICIENT_RATERS", False, {"n_items": 0, "n_raters": len(vendors)})
    else:
        ratings = [[vendor_labels[v][i] for v in vendors] for i in range(len(keys))]
        fleiss = fleiss_kappa(ratings)

    if len(vendors) < 2 or not keys:
        pairwise_block = {}
        pairwise_meta = pairwise_status
    else:
        pairwise_block = pairwise
        pairwise_meta = mean_pairwise_cohen(pairwise)

    return {
        "vendor_reliability": vendor_reliability,
        "division_stability": division_stability,
        "candidate_division_keys": keys,
        "pairwise_vendor_cohen_kappa": pairwise_block,
        "pairwise_vendor_cohen_kappa_summary": pairwise_meta,
        "inter_vendor_fleiss_kappa": fleiss["kappa"],
        "inter_vendor_kappa_status": fleiss["kappa_status"],
        "inter_vendor_perfect_trivial_agreement": fleiss["perfect_trivial_agreement"],
        "inter_vendor_fleiss": fleiss,
        "overall_consensus_admission_rate": _round6((overall_successes / overall_n) if overall_n else 0.0),
        "overall_consensus_admission_wilson_ci_95": wilson_ci_95(overall_successes, overall_n),
    }


def anchor_citation_text(atype: str, a: dict) -> str:
    """The text that identifies an anchor for dedupe (§5.6) and for the corroboration ledger (§6)."""
    if atype == "A1":
        return f"{a.get('regime','')} | {a.get('jurisdiction','')} | {a.get('citation','')}"
    if atype == "A2":
        return f"{a.get('bank','')} | {a.get('filing','')} | FY{a.get('fiscal_year','')} | {a.get('line_item','')}"
    if atype == "A3":
        return (f"{a.get('publisher','')} | {a.get('series','')} | {a.get('value','')} {a.get('unit','')} | "
                f"as_of {a.get('as_of','')}")
    raise ValueError(atype)


def anchor_dedupe_key(atype: str, a: dict) -> tuple[str, str]:
    if atype == "A1":
        cit = a.get("citation", "")
    elif atype == "A2":
        cit = f"{a.get('bank','')} {a.get('filing','')} {a.get('fiscal_year','')} {a.get('line_item','')}"
    else:
        cit = f"{a.get('publisher','')} {a.get('series','')} {a.get('as_of','')}"
    return (atype, canon_name(cit))


def tiers(model_support: int, n_models: int) -> str:
    if n_models > 0 and model_support >= math.ceil(0.8 * n_models):
        return "STRONG"
    if n_models > 0 and model_support >= math.ceil(0.5 * n_models):
        return "MODERATE"
    return "WEAK"


def _vote_scalar(values: list[Any], tie_value: Any) -> Any:
    c = Counter(v for v in values if v is not None)
    if not c:
        return tie_value
    top = c.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return tie_value
    return top[0][0]


def _vote_list(lists: list[list[Any]], fallback: Any) -> list[Any]:
    n = len(lists)
    c: Counter = Counter()
    for lst in lists:
        for v in set(lst or []):
            c[v] += 1
    chosen = sorted(v for v, k in c.items() if k * 2 > n)   # strict majority; ties => fallback
    return chosen or [fallback]


def axis_vote(axes: list[dict]) -> dict:
    return {
        "business_line": _vote_scalar([a.get("business_line") for a in axes], "multi"),
        "side": _vote_scalar([a.get("side") for a in axes], "both"),
        "region": _vote_list([a.get("region") or [] for a in axes], "GLOBAL"),
        "product": _vote_list([a.get("product") or [] for a in axes], "multi"),
        "office": _vote_scalar([a.get("office") for a in axes], "multi"),
    }


def build_matrix(norm: dict) -> dict:
    samples = norm["samples"]
    # columns: model ids in deterministic (sorted) order; k = samples run per model (all statuses)
    k_by_model: Counter = Counter(s["model_id"] for s in samples)
    vendor_by_model = {s["model_id"]: s.get("vendor") for s in samples}
    models = sorted(k_by_model)
    excluded = set(norm.get("excluded_models", []))
    eligible = [m for m in models if m not in excluded]
    n_models = len(eligible)

    naming: dict[str, dict[str, set]] = {}          # key -> model -> {sample_idx}
    per_key: dict[str, dict[str, list]] = {}        # key -> {axes, anchors, seat...}
    for s in samples:
        if s["status"] != "VALID":
            continue
        seen_in_sample: set[str] = set()
        for d in s["divisions"]:
            key = d.get("division_key")
            if not d["server_admitted"] or key is None:
                continue
            naming.setdefault(key, {}).setdefault(s["model_id"], set()).add(s["sample_idx"])
            if s["model_id"] in excluded:
                continue
            pk = per_key.setdefault(key, {"axes": [], "a1": [], "a2": [], "a3": [], "seat_mid": [],
                                          "det_frac": [], "addr": [], "terminality": [], "names": [],
                                          "functions": []})
            pk["axes"].append(d["axis"])
            for atype, fld in (("A1", "a1_regulatory"), ("A2", "a2_segment"), ("A3", "a3_market_size")):
                for a in (d.get(fld) or []):
                    pk[atype.lower()].append(a)
            seat = d["a4_seat"]
            lo, hi = seat["cost_per_seat"]
            pk["seat_mid"].append((float(lo) + float(hi)) / 2.0)
            pk["det_frac"].append(float(seat["determinable_fraction"]))
            pk["addr"].append(float(d["admission"]["addressable_seat_cost_recomputed"]))
            pk["terminality"].extend(seat.get("terminality") or [])
            pk["functions"].append(seat.get("function"))
            if d["name"] not in pk["names"]:
                pk["names"].append(d["name"])
            seen_in_sample.add(key)

    keys = sorted(per_key)
    cells: dict[str, dict[str, float]] = {}
    rows = []
    for key in keys:
        cells[key] = {}
        for m in models:
            n = len(naming[key].get(m, ()))
            cells[key][m] = round(n / k_by_model[m], 6) if k_by_model[m] else 0.0
        support = sum(1 for m in eligible if cells[key][m] >= SUPPORT_CELL)
        pk = per_key[key]
        # §5.6 anchor pool: union deduped by (type, canon(citation))
        pool: dict[str, list[dict]] = {"A1": [], "A2": [], "A3": []}
        seen_anchor: set[tuple[str, str]] = set()
        for atype in ("A1", "A2", "A3"):
            for a in pk[atype.lower()]:
                dk = anchor_dedupe_key(atype, a)
                if dk in seen_anchor:
                    continue
                seen_anchor.add(dk)
                pool[atype].append({"anchor": a, "anchor_text": anchor_citation_text(atype, a), "dedupe": dk[1]})
            pool[atype].sort(key=lambda x: x["anchor_text"])
        # §5.7 seat pool
        tasks: dict[str, dict] = {}
        for t in pk["terminality"]:
            c = canon_name(t.get("task", ""))
            if c and c not in tasks:
                tasks[c] = {"canon": c, **t}
        seat_pool = {
            "cost_per_seat_midpoint_median": median(pk["seat_mid"]),
            "determinable_fraction_median": median(pk["det_frac"]),
            "addressable_seat_cost_median": median(pk["addr"]),
            "functions": sorted({f for f in pk["functions"] if f}),
            "terminality_tasks": [tasks[c] for c in sorted(tasks)],
            "terminality_count": len(tasks),
        }
        rows.append({
            "division_key": key,
            "names": sorted(pk["names"]),
            "cells": cells[key],
            "model_support": support,
            "tier": tiers(support, n_models),
            "axis": axis_vote(pk["axes"]),
            "anchor_pool": pool,
            "seat_pool": seat_pool,
            "n_samples": sum(len(v) for m, v in naming[key].items() if m in eligible),
        })

    reliability = _vendor_reliability(samples, vendor_by_model, k_by_model, keys)
    for row in rows:
        stab = reliability["division_stability"].get(row["division_key"], {})
        row["division_stability_pass_hat_k"] = stab.get("division_stability_pass_hat_k")
        row["division_stability_mean"] = stab.get("division_stability_mean")

    result = {"schema_version": MATRIX_VERSION, "prompt_sha8": norm["prompt_sha8"],
            "aliases_sha256": norm["aliases_sha256"], "threshold_usd": norm["threshold_usd"],
            "models": [{"model_id": m, "vendor": vendor_by_model.get(m), "k": k_by_model[m]} for m in models],
            "n_models": n_models,
            "tier_thresholds": {"STRONG": math.ceil(0.8 * n_models) if n_models else None,
                                "MODERATE": math.ceil(0.5 * n_models) if n_models else None},
            "division_keys": keys, "rows": rows}
    result.update(reliability)
    if "excluded_models" in norm:
        result.update(consensus_policy="eligible-models/v1", eligible_models=eligible,
                      excluded_models=sorted(excluded), attempted_n_models=len(models))
    return result


def matrix_csv_rows(mx: dict) -> tuple[list[str], list[list]]:
    models = [m["model_id"] for m in mx["models"]]
    header = ["division_key"] + models + ["model_support", "tier"]
    rows = []
    for r in mx["rows"]:
        rows.append([r["division_key"]] + [f"{r['cells'][m]:.4f}" for m in models] + [r["model_support"], r["tier"]])
    return header, rows


def write_matrix(ws: Workspace, echo=print) -> dict:
    norm = read_json(ws.normalised_json)
    mx = build_matrix(norm)
    header, rows = matrix_csv_rows(mx)
    write_csv(ws.matrix_csv, header, rows)
    write_json(ws.matrix_json, mx)
    echo(f"[matrix] {len(mx['rows'])} division keys x {mx['n_models']} models -> {ws.matrix_csv}")
    return mx
