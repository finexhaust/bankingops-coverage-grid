"""§8 RUNNABLE GATES G1–G10. Each gate is a function(ws) -> {id, name, status, evidence}.

Gates recompute from the stored artifacts (raw runs, ledger CSV, alias table, ...) rather than trusting
derived files, so a silently edited artifact is caught.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any, Callable

from .aliases import load_aliases
from .corroborate import _check_columns, validate_ledger
from .prompt import find_forbidden, find_self_assessment
from .run import Panel, load_runs, run_panel
from .util import (BocgError, Workspace, normalize_scan_text, read_csv, read_json, sha256_bytes, sha256_file,
                   sha256_text, utc_now_iso, write_json)
from .validate import ARITH_TOLERANCE, admission, assess, order_check, parse_json

GateResult = dict


def _res(gid: str, name: str, ok: bool, evidence: dict) -> GateResult:
    return {"id": gid, "name": name, "status": "PASS" if ok else "FAIL", "evidence": evidence}


def _norm_index(ws: Workspace) -> dict[tuple[str, int], dict] | None:
    if not ws.normalised_json.exists():
        return None
    n = read_json(ws.normalised_json)
    return {(s["model_dir"], int(s["sample_idx"])): s for s in n["samples"]}


def _marked_invalid(norm_idx, rec: dict, reason: str | None = None) -> bool:
    if rec.get("status") in ("INVALID", "ERROR") and reason in (None, "SCHEMA_INVALID", "PARSE_ERROR"):
        return True
    if norm_idx is None:
        return False
    s = norm_idx.get((rec["_model_dir"], int(rec["sample_idx"])))
    if s is None or s["status"] != "INVALID":
        return False
    return reason is None or reason in s["invalid_reasons"]


def _published_sha(path: Path) -> str | None:
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8").split()[0].strip()


# ---------------------------------------------------------------------------------------------------------
def g1_contamination(ws: Workspace) -> GateResult:
    ev: dict = {}
    ok = True
    if not ws.prompt_txt.exists() or not ws.system_txt.exists():
        return _res("G1", "CONTAMINATION_GATE", False, {"error": "prompt.txt/system.txt missing in workspace"})
    prompt = normalize_scan_text(ws.prompt_txt.read_text(encoding="utf-8"))
    system = normalize_scan_text(ws.system_txt.read_text(encoding="utf-8"))
    hits_p = find_forbidden(prompt)
    hits_s = find_forbidden(system)
    ev["forbidden_hits_prompt"] = hits_p
    ev["forbidden_hits_system"] = hits_s
    ok &= not hits_p and not hits_s
    actual = sha256_file(ws.prompt_txt)
    published = _published_sha(ws.prompt_sha256)
    ev["prompt_sha256_actual"] = actual
    ev["prompt_sha256_published"] = published
    ok &= published == actual
    # every run record must have been produced with the published prompt hash
    try:
        runs = load_runs(ws)
        bad = [r["_path"] for r in runs if r.get("prompt_sha256") != published]
        ev["runs_checked"] = len(runs)
        ev["runs_with_other_prompt_sha"] = bad
        ok &= not bad
    except BocgError as e:
        ev["runs_checked"] = 0
        ev["note"] = str(e)
    return _res("G1", "CONTAMINATION_GATE", bool(ok), ev)


def g2_schema(ws: Workspace) -> GateResult:
    try:
        runs = load_runs(ws)
    except BocgError as e:
        return _res("G2", "SCHEMA_GATE", False, {"error": str(e)})
    norm_idx = _norm_index(ws)
    sha_mismatch, unmarked_invalid = [], []
    n_valid = n_invalid_marked = 0
    for r in runs:
        if r.get("status") == "ERROR":
            n_invalid_marked += 1
            continue
        if sha256_text(r["response_raw"]) != r["response_sha256"]:
            sha_mismatch.append(r["_path"])
            continue
        a = assess(r["response_raw"])
        if a.schema_valid:
            n_valid += 1
        elif _marked_invalid(norm_idx, r):
            n_invalid_marked += 1
        else:
            unmarked_invalid.append({"path": r["_path"], "reasons": a.invalid_reasons()})
    ok = not sha_mismatch and not unmarked_invalid
    return _res("G2", "SCHEMA_GATE", ok, {"responses": len(runs), "schema_valid": n_valid,
                                          "invalid_marked": n_invalid_marked, "sha256_mismatch": sha_mismatch,
                                          "invalid_unmarked": unmarked_invalid})


def g3_order(ws: Workspace) -> GateResult:
    try:
        runs = load_runs(ws)
    except BocgError as e:
        return _res("G3", "ORDER_GATE", False, {"error": str(e)})
    norm_idx = _norm_index(ws)
    checked, violations = 0, []
    for r in runs:
        if r.get("status") == "ERROR":
            continue
        a = assess(r["response_raw"])
        if not a.schema_valid:
            continue
        checked += 1
        oc = order_check(r["response_raw"])
        if not oc["ok"] and not _marked_invalid(norm_idx, r, "ORDER_VIOLATION"):
            violations.append({"path": r["_path"], "order_check": oc})
    return _res("G3", "ORDER_GATE", not violations, {"responses_checked": checked, "violations": violations,
                                                     "normalised_present": norm_idx is not None})


def g4_rejection(ws: Workspace) -> GateResult:
    try:
        runs = load_runs(ws)
    except BocgError as e:
        return _res("G4", "REJECTION_GATE", False, {"error": str(e)})
    norm_idx = _norm_index(ws)
    checked, violations = 0, []
    for r in runs:
        if r.get("status") == "ERROR":
            continue
        obj, err = parse_json(r["response_raw"])
        if err or not isinstance(obj, dict):
            continue
        checked += 1
        n = len(obj.get("rejected") or [])
        if n < 1 and not _marked_invalid(norm_idx, r, "REJECTED_EMPTY") and not _marked_invalid(norm_idx, r, "SCHEMA_INVALID"):
            violations.append({"path": r["_path"], "rejected_len": n})
    return _res("G4", "REJECTION_GATE", not violations, {"responses_checked": checked, "violations": violations})


def g5_admission(ws: Workspace) -> GateResult:
    if not ws.normalised_json.exists():
        return _res("G5", "ADMISSION_GATE", False, {"error": "normalised.json missing; run `bocg normalise`"})
    norm = read_json(ws.normalised_json)
    threshold = float(norm["threshold_usd"])
    try:
        runs = {(r["_model_dir"], int(r["sample_idx"])): r for r in load_runs(ws)}
    except BocgError as e:
        return _res("G5", "ADMISSION_GATE", False, {"error": str(e)})
    stale, overrides, arith = [], [], []
    n_div = 0
    for s in norm["samples"]:
        if s["status"] != "VALID":
            continue
        r = runs.get((s["model_dir"], int(s["sample_idx"])))
        if r is None:
            stale.append({"sample": [s["model_dir"], s["sample_idx"]], "reason": "run record missing"})
            continue
        obj, _ = parse_json(r["response_raw"])
        raw_divs = obj["divisions"]
        if len(raw_divs) != len(s["divisions"]):
            stale.append({"sample": [s["model_dir"], s["sample_idx"]], "reason": "division count differs"})
            continue
        for d, raw in zip(s["divisions"], raw_divs):
            n_div += 1
            adm = admission(raw, threshold)
            if adm.admitted != d["server_admitted"] or \
               abs(adm.addressable_seat_cost_recomputed - d["admission"]["addressable_seat_cost_recomputed"]) > 1e-6:
                stale.append({"sample": [s["model_dir"], s["sample_idx"]], "division": raw["name"],
                              "reason": "normalised admission differs from recompute"})
            if not adm.admitted:
                overrides.append({"model_id": s["model_id"], "sample_idx": s["sample_idx"], "name": raw["name"],
                                  "model_placement": "divisions", "server_placement": "rejected",
                                  "reasons": adm.reasons})
            if adm.arith_mismatch:
                arith.append({"model_id": s["model_id"], "sample_idx": s["sample_idx"], "name": raw["name"],
                              "model_value": adm.addressable_seat_cost_model,
                              "recomputed": adm.addressable_seat_cost_recomputed})
    return _res("G5", "ADMISSION_GATE", not stale, {"divisions_recomputed": n_div, "threshold_usd": threshold,
                                                    "self_placement_overridden": overrides,
                                                    "arith_mismatch": arith, "stale": stale})


def g6_corroboration(ws: Workspace) -> GateResult:
    if not ws.matrix_json.exists() or not ws.corroboration_csv.exists():
        return _res("G6", "CORROBORATION_GATE", False,
                    {"error": "matrix.json or corroboration.csv missing; run `bocg matrix` + `bocg corroborate`"})
    mx = read_json(ws.matrix_json)
    try:
        cols, rows = read_csv(ws.corroboration_csv)
        _check_columns(cols)
    except Exception as e:  # noqa: BLE001
        return _res("G6", "CORROBORATION_GATE", False, {"error": f"ledger unreadable: {e}"})
    summ = validate_ledger(mx, rows)
    failing = {}
    admitted = 0
    for key, d in summ["divisions"].items():
        if d["rejected_post_corroboration"]:
            continue     # not admitted -> no anchors counted
        admitted += 1
        if not d["publishable"]:
            failing[key] = {"verified_types": d["verified_types"], "a4_status": d["a4_status"],
                            "unverified_count": d["unverified_count"], "missing_rows": d["missing_rows"]}
    ok = not summ["problems"] and not failing
    return _res("G6", "CORROBORATION_GATE", ok, {"ledger_rows": len(rows), "admitted_divisions": admitted,
                                                 "rejected_post_corroboration": sorted(
                                                     k for k, d in summ["divisions"].items()
                                                     if d["rejected_post_corroboration"]),
                                                 "ledger_problems": summ["problems"], "failing": failing})


def g7_alias(ws: Workspace) -> GateResult:
    ev: dict = {}
    if not ws.aliases_yaml.exists() or not ws.aliases_sha256.exists():
        return _res("G7", "ALIAS_GATE", False, {"error": "aliases.yaml / aliases.sha256 missing"})
    actual = sha256_file(ws.aliases_yaml)
    published = _published_sha(ws.aliases_sha256)
    ev["aliases_sha256_actual"] = actual
    ev["aliases_sha256_published"] = published
    ok = actual == published
    try:
        table = load_aliases(ws.aliases_yaml)
    except BocgError as e:
        return _res("G7", "ALIAS_GATE", False, {**ev, "error": str(e)})
    ev["alias_entries"] = len(table.entries)
    ev["auto_generated"] = table.auto_generated
    if ws.matrix_json.exists():
        mx = read_json(ws.matrix_json)
        ev["matrix_aliases_sha256"] = mx["aliases_sha256"]
        ok &= mx["aliases_sha256"] == actual
        missing = sorted(k for k in mx["division_keys"] if k not in table.keys())
        ev["keys_without_alias"] = missing
        ok &= not missing
    else:
        ev["note"] = "matrix.json missing; key coverage not checked"
        ok = False
    return _res("G7", "ALIAS_GATE", bool(ok), ev)


def g8_self_assess(ws: Workspace) -> GateResult:
    ev: dict = {}
    if not ws.prompt_txt.exists():
        return _res("G8", "SELF_ASSESS_GATE", False, {"error": "prompt.txt missing"})
    text = ws.prompt_txt.read_text(encoding="utf-8") + "\n" + ws.system_txt.read_text(encoding="utf-8")
    ph = find_self_assessment(text, apply_allowlist=True)
    ev["prompt_hits"] = ph
    ok = not ph
    try:
        runs = load_runs(ws)
    except BocgError as e:
        return _res("G8", "SELF_ASSESS_GATE", False, {**ev, "error": str(e)})
    norm_idx = _norm_index(ws)
    invalidated, unmarked = [], []
    for r in runs:
        if r.get("status") == "ERROR":
            continue
        hits = find_self_assessment(r["response_raw"])
        if not hits:
            continue
        if _marked_invalid(norm_idx, r, "SELF_ASSESSMENT_LANGUAGE"):
            invalidated.append({"path": r["_path"], "hits": hits})
        else:
            unmarked.append({"path": r["_path"], "hits": hits})
    ev["responses_checked"] = len(runs)
    ev["responses_invalidated"] = invalidated
    ev["violations_not_marked_invalid"] = unmarked
    return _res("G8", "SELF_ASSESS_GATE", ok and not unmarked, ev)


def g9_repro(ws: Workspace) -> GateResult:
    if not ws.matrix_csv.exists() or not ws.matrix_json.exists() or not ws.run_meta.exists():
        return _res("G9", "REPRO_GATE", False, {"error": "matrix.csv, matrix.json or run_meta.json missing"})
    meta = read_json(ws.run_meta)
    fixtures = Path(meta["fixtures_dir"]) if meta.get("fixtures_dir") else ws.runs_dir(meta["prompt_sha8"])
    if not fixtures.is_dir():
        return _res("G9", "REPRO_GATE", False, {"error": f"replay source missing: {fixtures}"})
    exclusions_bytes = None
    consensus_policy = None
    exclusions_path = ws.root / "exclusions.json"
    try:
        original_matrix = read_json(ws.matrix_json)
        if not isinstance(original_matrix, dict):
            raise ValueError("matrix.json must be a JSON object")
        if exclusions_path.exists():
            exclusions_bytes = exclusions_path.read_bytes()
            exclusions = json.loads(exclusions_bytes)
            if not isinstance(exclusions, dict) or exclusions.get("prompt_sha8") != meta["prompt_sha8"]:
                raise ValueError("exclusions.json must be an object bound to this run's prompt_sha8")
            consensus_policy = exclusions.get("consensus_policy")
            if consensus_policy not in (None, "eligible-models/v1"):
                raise ValueError("exclusions.json has an unsupported consensus_policy")
            rows = exclusions.get("excluded")
            if not isinstance(rows, list):
                raise ValueError("exclusions.json excluded must be an array")
            known_models = {record["model_id"] for record in load_runs(ws)}
            excluded_models = set()
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("exclusions.json entries must be objects")
                model = row.get("model_id")
                if not isinstance(model, str) or model not in known_models or model in excluded_models:
                    raise ValueError("exclusions.json names an unknown or duplicate model")
                if not isinstance(row.get("reason"), str) or not row["reason"].strip():
                    raise ValueError("exclusions.json requires a reason for each excluded model")
                excluded_models.add(model)
        if original_matrix.get("consensus_policy") != consensus_policy:
            raise ValueError("exclusions.json consensus policy differs from the recorded matrix")
    except (OSError, ValueError, BocgError) as exc:
        return _res("G9", "REPRO_GATE", False, {"error": f"replay policy invalid: {exc}"})
    from .matrix import write_matrix
    from .normalise import normalise_runs
    panel_d = meta["panel"]
    panel = Panel(models=[], samples=panel_d["samples"], threshold_usd=panel_d["params"]["threshold_usd"],
                  currency=panel_d["params"]["currency"], as_of_year=panel_d["params"]["as_of_year"],
                  temperature=panel_d["call"]["temperature"], top_p=panel_d["call"]["top_p"],
                  max_tokens=panel_d["call"]["max_tokens"], seed_base=panel_d["call"]["seed_base"])
    with tempfile.TemporaryDirectory(prefix="bocg-g9-") as td:
        tws = Workspace(td)
        quiet = lambda *a, **k: None  # noqa: E731
        run_panel(tws, panel, fixtures_dir=fixtures, echo=quiet)
        if exclusions_bytes is not None:
            # Replay the frozen policy byte-for-byte, including legacy policy absence.
            # Never add or modify exclusions in the source workspace to obtain a pass.
            (tws.root / "exclusions.json").write_bytes(exclusions_bytes)
        normalise_runs(tws, aliases_path=ws.aliases_yaml, echo=quiet)
        replay_matrix = write_matrix(tws, echo=quiet)
        replay = tws.matrix_csv.read_bytes()
    original = ws.matrix_csv.read_bytes()
    byte_identical = replay == original
    matrix_json_matches = replay_matrix == original_matrix
    return _res("G9", "REPRO_GATE", byte_identical and matrix_json_matches, {
        "replay_source": str(fixtures), "consensus_policy": consensus_policy,
        "exclusions_sha256": sha256_bytes(exclusions_bytes) if exclusions_bytes is not None else None,
        "matrix_sha256_original": sha256_text(original.decode()),
        "matrix_sha256_replay": sha256_text(replay.decode()), "byte_identical": byte_identical,
        "matrix_json_matches": matrix_json_matches,
    })


def g10_panel(ws: Workspace) -> GateResult:
    try:
        runs = load_runs(ws)
    except BocgError as e:
        return _res("G10", "PANEL_GATE", False, {"error": str(e)})
    by_model: dict[str, dict] = {}
    not_cold, missing_params = [], []
    for r in runs:
        m = by_model.setdefault(r["model_id"], {"vendor": r.get("vendor"), "k": 0})
        m["k"] += 1
        req = r.get("request") or {}
        p = req.get("params") or {}
        for f in ("temperature", "top_p", "max_tokens", "seed"):
            if f not in p:
                missing_params.append({"path": r["_path"], "missing": f})
        cold = req.get("cold") or {}
        if cold.get("tools") is not False or cold.get("browsing") is not False or cold.get("retrieval") is not False \
                or cold.get("prior_turns") != 0 or not cold.get("provider_cold_guarantee", False):
            not_cold.append(r["_path"])
    vendors = sorted({m["vendor"] for m in by_model.values() if m["vendor"]})
    under = {mid: m["k"] for mid, m in by_model.items() if m["k"] < 3}
    # A panel is only as wide as the data it actually produced: a vendor whose calls errored or whose responses
    # were all rejected contributes nothing, and counting it would let a 2-vendor result be published as a
    # 4-vendor consensus. Vendor diversity is therefore measured on VALID samples, not on panel composition.
    valid_by_model: dict[str, int] = {}
    try:
        norm = read_json(ws.normalised_json)
        for s in norm.get("samples", []):
            if s.get("status") == "VALID":
                valid_by_model[s.get("model_id", "?")] = valid_by_model.get(s.get("model_id", "?"), 0) + 1
    except Exception as e:                                              # normalised.json absent => cannot assess
        return _res("G10", "PANEL_GATE", False, {"error": f"normalised.json required for validity-weighted panel check: {e}",
                                                 "vendors_declared": vendors})
    for mid, m in by_model.items():
        m["valid"] = valid_by_model.get(mid, 0)
    # A model that produced too little valid data may be dropped from the board ONLY by an explicit,
    # reasoned entry in exclusions.json. Silent tolerance would let a weak model be quietly ignored;
    # requiring the declaration keeps the exclusion auditable and publishable alongside the matrix.
    exclusions = {}
    if ws.root.joinpath("exclusions.json").exists():
        exclusions = {e["model_id"]: e for e in read_json(ws.root / "exclusions.json").get("excluded", [])}
    bad_exclusions = [mid for mid, e in exclusions.items()
                      if not str(e.get("reason", "")).strip() or mid not in by_model]
    vendors_with_data = sorted({m["vendor"] for mid, m in by_model.items()
                                if m["vendor"] and m["valid"] >= 3 and mid not in exclusions})
    short = {mid: m["valid"] for mid, m in by_model.items()
             if m["valid"] < 3 and mid not in exclusions}
    under = {mid: k for mid, k in under.items() if mid not in exclusions}
    ok = (len(vendors_with_data) >= 4 and not under and not short and not not_cold
          and not missing_params and not bad_exclusions)
    return _res("G10", "PANEL_GATE", ok, {"vendors_declared": vendors, "vendors_with_3plus_valid": vendors_with_data,
                                          "models": by_model, "models_under_3_samples": under,
                                          "models_under_3_valid": short, "excluded": exclusions,
                                          "invalid_exclusions": bad_exclusions,
                                          "not_cold": not_cold, "missing_params": missing_params})


def _canonical_file_bytes(path: Path) -> bytes:
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def validator_fingerprint_sha256() -> str:
    root = Path(__file__).resolve().parent
    parts = (
        ("validate.py", root / "validate.py"),
        ("gates.py", root / "gates.py"),
        ("assets/forbidden_tokens.txt", root / "assets" / "forbidden_tokens.txt"),
        ("assets/negative_instruction_allowlist.txt", root / "assets" / "negative_instruction_allowlist.txt"),
        ("assets/schema.json", root / "assets" / "schema.json"),
    )
    buf = bytearray()
    for label, path in parts:
        canon = _canonical_file_bytes(path)
        buf.extend(label.encode("utf-8"))
        buf.extend(b"\0")
        buf.extend(str(len(canon)).encode("ascii"))
        buf.extend(b"\0")
        buf.extend(canon)
        buf.extend(b"\0")
    buf.extend(f"ARITH_TOLERANCE={ARITH_TOLERANCE!r}".encode("utf-8"))
    return sha256_bytes(bytes(buf))


def _run_threshold(ws: Workspace) -> float:
    if ws.run_meta.exists():
        try:
            meta = read_json(ws.run_meta)
            return float(meta["panel"]["params"]["threshold_usd"])
        except Exception:
            pass
    if ws.normalised_json.exists():
        try:
            return float(read_json(ws.normalised_json)["threshold_usd"])
        except Exception:
            pass
    return 200000.0


def _alias_table(ws: Workspace):
    if not ws.aliases_yaml.exists():
        return None
    try:
        return load_aliases(ws.aliases_yaml)
    except Exception:
        return None


def _division_key_for(name: Any, table) -> str:
    text = "" if name is None else str(name)
    if table is not None:
        try:
            key = table.key_for(text)
            if key:
                return str(key)
        except Exception:
            pass
    return text


def _iter_saved_run_files(ws: Workspace) -> list[Path]:
    root = ws.runs_root
    if not root.is_dir():
        return []
    files: list[Path] = []
    for sha_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        for mdir in sorted(p for p in sha_dir.iterdir() if p.is_dir()):
            files.extend(sorted(
                mdir.glob("*.json"),
                key=lambda p: (0, int(p.stem)) if p.stem.isdigit() else (1, p.name),
            ))
    return files


def _read_run_record(path: Path) -> tuple[dict | None, str | None]:
    try:
        raw_bytes = path.read_bytes()
    except OSError as e:
        return None, f"{type(e).__name__}: {e}"
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as e:
        return None, f"UnicodeDecodeError: {e}"
    try:
        rec = json.loads(text)
    except json.JSONDecodeError as e:
        return None, f"JSONDecodeError: {e}"
    if not isinstance(rec, dict):
        return None, "run record is not a JSON object"
    return rec, None


def score_saved_runs(ws: Workspace) -> tuple[list[dict], list[dict]]:
    threshold = _run_threshold(ws)
    table = _alias_table(ws)
    scores: list[dict] = []
    unparseable: list[dict] = []
    for path in _iter_saved_run_files(ws):
        rec, err = _read_run_record(path)
        if err or rec is None:
            unparseable.append({"path": str(path), "error": err or "unreadable"})
            continue
        raw = rec.get("response_raw", "")
        if not isinstance(raw, str):
            unparseable.append({"path": str(path), "error": "response_raw is not a string"})
            continue
        sample_idx = rec.get("sample_idx")
        run_id = f"{rec.get('model_id') or path.parent.name}/{sample_idx if sample_idx is not None else path.stem}"
        assessment = assess(raw)
        divisions = []
        obj = assessment.obj
        if isinstance(obj, dict):
            for div in obj.get("divisions") or []:
                if not isinstance(div, dict):
                    continue
                name = div.get("name")
                division_key = _division_key_for(name, table)
                try:
                    adm = admission(div, threshold)
                    divisions.append({
                        "division_key": division_key,
                        "admitted": bool(adm.admitted),
                        "reasons": list(adm.reasons),
                    })
                except Exception as e:
                    divisions.append({
                        "division_key": division_key,
                        "admitted": False,
                        "reasons": [f"ADMISSION_ERROR:{type(e).__name__}"],
                    })
        scores.append({
            "run_id": run_id,
            "path": str(path),
            "valid": bool(assessment.valid),
            "invalid_reasons": assessment.invalid_reasons(),
            "divisions": divisions,
        })
    scores.sort(key=lambda row: row["run_id"])
    unparseable.sort(key=lambda row: row["path"])
    return scores, unparseable


def _index_division_scores(rows: list[dict]) -> dict[tuple[str, str], dict]:
    indexed: dict[tuple[str, str], dict] = {}
    for row in rows:
        run_id = str(row.get("run_id") or "")
        for div in row.get("divisions") or []:
            if not isinstance(div, dict):
                continue
            key = str(div.get("division_key") or "")
            indexed[(run_id, key)] = {
                "admitted": bool(div.get("admitted")),
                "reasons": [str(r) for r in (div.get("reasons") or [])],
            }
    return indexed


def _prior_division_scores(prior: dict, ws: Workspace) -> dict[tuple[str, str], dict]:
    saved = prior.get("saved_run_scores")
    if isinstance(saved, list):
        return _index_division_scores(saved)
    indexed: dict[tuple[str, str], dict] = {}
    if not ws.normalised_json.exists():
        return indexed
    try:
        norm = read_json(ws.normalised_json)
    except Exception:
        return indexed
    table = _alias_table(ws)
    for sample in norm.get("samples") or []:
        if not isinstance(sample, dict):
            continue
        run_id = f"{sample.get('model_id')}/{sample.get('sample_idx')}"
        for div in sample.get("divisions") or []:
            if not isinstance(div, dict):
                continue
            key = div.get("division_key") or _division_key_for(div.get("name"), table)
            reasons = []
            admission_block = div.get("admission")
            if isinstance(admission_block, dict):
                reasons = [str(r) for r in (admission_block.get("reasons") or [])]
            indexed[(run_id, str(key))] = {
                "admitted": bool(div.get("server_admitted")),
                "reasons": reasons,
            }
    return indexed


def _probe_seat() -> dict:
    return {
        "function": "probe seat",
        "headcount_range": [10, 20],
        "cost_per_seat": [200000, 200000],
        "cost_source": "probe",
        "determinable_fraction": 1.0,
        "relational_fraction": 0.0,
        "addressable_seat_cost": 200000.0,
        "terminality": [
            {"task": "t1", "input_records": "i1", "terminal_state": "s1", "evidence_record": "e1"},
            {"task": "t2", "input_records": "i2", "terminal_state": "s2", "evidence_record": "e2"},
            {"task": "t3", "input_records": "i3", "terminal_state": "s3", "evidence_record": "e3"},
        ],
    }


def _probe_division(*, name_first: bool = False, a1=None, seat_cost: float | None = None) -> dict:
    seat = _probe_seat()
    if seat_cost is not None:
        seat["addressable_seat_cost"] = seat_cost
    anchors = {
        "a1_regulatory": a1 if a1 is not None else [{"regime": "R", "jurisdiction": "US", "citation": "C"}],
        "a2_segment": [{"bank": "B", "filing": "10-K", "fiscal_year": 2024, "line_item": "L"}],
        "a3_market_size": [{"publisher": "P", "series": "S", "value": 1.0, "unit": "USD", "as_of": "2024"}],
        "a4_seat": seat,
        "axis": {"business_line": "markets", "side": "sell", "region": ["GLOBAL"], "product": ["rates"], "office": "front"},
        "confidence": 0.5,
    }
    if name_first:
        return {"name": "Probe Division", **anchors}
    return {**anchors, "name": "Probe Division"}


def g11_gate_integrity(ws: Workspace) -> GateResult:
    probes = []
    missed = []

    whitespace_div = _probe_division(a1=["   "])
    whitespace_div["a2_segment"] = None
    whitespace_div["a3_market_size"] = None
    whitespace_adm = admission(whitespace_div, 200000.0)
    whitespace_ok = (not whitespace_adm.admitted) and ("R_ANCHORS_LT2" in whitespace_adm.reasons)
    probes.append({"name": "empty_whitespace_anchor", "rejected": whitespace_ok,
                   "reasons": list(whitespace_adm.reasons)})
    if not whitespace_ok:
        missed.append("empty_whitespace_anchor")

    zw_text = "Consider the pri\u200bme brokerage desk."
    zw_hits = find_forbidden(normalize_scan_text(zw_text), apply_allowlist=False)
    zw_ok = bool(zw_hits)
    probes.append({"name": "zero_width_forbidden_token", "rejected": zw_ok, "hits": zw_hits})
    if not zw_ok:
        missed.append("zero_width_forbidden_token")

    order_payload = {
        "divisions": [_probe_division(name_first=True)],
        "rejected": [{"name": "Rejected Probe", "reason_codes": ["R_NOT_CAPITAL_MARKETS"], "note": "probe"}],
    }
    order_raw = json.dumps(order_payload, ensure_ascii=False)
    order_result = order_check(order_raw)
    order_assessment = assess(order_raw)
    order_ok = (not order_result.get("ok")) and (not order_assessment.valid)
    probes.append({"name": "key_order_violation", "rejected": order_ok, "order_check": order_result})
    if not order_ok:
        missed.append("key_order_violation")

    arith_div = _probe_division(seat_cost=200000.0 * (1.0 + ARITH_TOLERANCE + 0.01))
    arith_adm = admission(arith_div, 200000.0)
    arith_ok = bool(arith_adm.arith_mismatch)
    probes.append({"name": "arithmetic_mismatch", "rejected": arith_ok,
                   "arith_mismatch": arith_adm.arith_mismatch})
    if not arith_ok:
        missed.append("arithmetic_mismatch")

    zero_payload = {
        "divisions": [_probe_division(name_first=False)],
        "rejected": [],
    }
    zero_raw = json.dumps(zero_payload, ensure_ascii=False)
    zero_assessment = assess(zero_raw)
    zero_ok = (zero_assessment.rejected_count == 0) and (not zero_assessment.valid)
    probes.append({"name": "zero_rejected", "rejected": zero_ok,
                   "rejected_count": zero_assessment.rejected_count, "valid": zero_assessment.valid})
    if not zero_ok:
        missed.append("zero_rejected")

    ok = not missed
    evidence = {"probes": probes, "missed_probes": missed, "probe_count": len(probes)}
    if missed:
        evidence["error"] = "missed negative probes: " + ", ".join(missed)
    return _res("G11", "GATE_INTEGRITY", ok, evidence)


def rescore_diff(ws: Workspace, prior_report_path: Path) -> dict:
    prior_path = Path(prior_report_path)
    if not prior_path.exists():
        raise BocgError(f"prior report missing: {prior_path}")
    try:
        prior = json.loads(prior_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BocgError(f"prior report unreadable: {e}") from e
    if not isinstance(prior, dict):
        raise BocgError("prior report must be a JSON object")

    current_fp = validator_fingerprint_sha256()
    prior_fp = prior.get("validator_fingerprint_sha256")
    validator_changed = (not isinstance(prior_fp, str)) or (prior_fp != current_fp)

    current_report = run_gates(ws, write_report=False)
    prior_status = {}
    for gate in prior.get("gates") or []:
        if isinstance(gate, dict) and gate.get("id"):
            prior_status[str(gate["id"])] = gate.get("status") == "PASS"
    after_status = {g["id"]: g["status"] == "PASS" for g in current_report["gates"]}
    gate_flips = []
    for gid in sorted(set(prior_status) | set(after_status)):
        if gid not in prior_status or gid not in after_status:
            continue
        before = bool(prior_status[gid])
        after = bool(after_status[gid])
        if before != after:
            gate_flips.append({"gate_id": gid, "before": before, "after": after})

    after_scores, unparseable_runs = score_saved_runs(ws)
    before_index = _prior_division_scores(prior, ws)
    after_index = _index_division_scores(after_scores)
    division_admission_flips = []
    for run_id, division_key in sorted(set(before_index) | set(after_index)):
        before = before_index.get((run_id, division_key), {"admitted": False, "reasons": []})
        after = after_index.get((run_id, division_key), {"admitted": False, "reasons": []})
        if bool(before["admitted"]) != bool(after["admitted"]):
            division_admission_flips.append({
                "run_id": run_id,
                "division_key": division_key,
                "before_admitted": bool(before["admitted"]),
                "after_admitted": bool(after["admitted"]),
                "before_reasons": list(before["reasons"]),
                "after_reasons": list(after["reasons"]),
            })

    return {
        "validator_changed": validator_changed,
        "validator_fingerprint_sha256": current_fp,
        "prior_validator_fingerprint_sha256": prior_fp if isinstance(prior_fp, str) else None,
        "gate_flips": gate_flips,
        "division_admission_flips": division_admission_flips,
        "unparseable_runs": unparseable_runs,
    }


GATES: dict[str, Callable[[Workspace], GateResult]] = {
    "G1": g1_contamination, "G2": g2_schema, "G3": g3_order, "G4": g4_rejection, "G5": g5_admission,
    "G6": g6_corroboration, "G7": g7_alias, "G8": g8_self_assess, "G9": g9_repro, "G10": g10_panel,
    "G11": g11_gate_integrity,
}


def run_gates(ws: Workspace, which: list[str] | None = None, write_report: bool = True) -> dict:
    ids = which or list(GATES)
    results = []
    for gid in ids:
        if gid not in GATES:
            raise BocgError(f"unknown gate {gid}; known: {list(GATES)}")
        try:
            results.append(GATES[gid](ws))
        except Exception as e:  # noqa: BLE001 - a crashing gate is a FAIL, never a silent pass
            results.append(_res(gid, GATES[gid].__name__, False, {"error": f"{type(e).__name__}: {e}"}))
    scores, unparseable = score_saved_runs(ws)
    report = {"ts_utc": utc_now_iso(), "prompt_sha8": (read_json(ws.run_meta)["prompt_sha8"] if ws.run_meta.exists() else None),
              "validator_fingerprint_sha256": validator_fingerprint_sha256(),
              "all_pass": all(r["status"] == "PASS" for r in results), "gates": results,
              "saved_run_scores": scores, "unparseable_runs": unparseable}
    if write_report and not which:
        write_json(ws.gates_report, report)
    return report
