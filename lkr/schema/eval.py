"""Deterministic offline NL-to-Explore/field retrieval evaluation harness."""

import json
import os
import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

from lkr.schema.builder import build_schema_context
from lkr.schema.kc import KcEntry, parse_kc_entry
from lkr.schema.validator import validate_merge_query


def load_eval_cases(path: Path) -> list[dict[str, object]]:
    """Load golden evaluation cases from `.jsonl` or `.json`."""
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if path.suffix.lower() != ".jsonl":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            return [c for c in parsed if isinstance(c, dict)]
        if isinstance(parsed, dict):
            if isinstance(raw_cases := parsed.get("cases"), list):
                return [c for c in raw_cases if isinstance(c, dict)]
            return [parsed]
    cases: list[dict[str, object]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as e:
            raise ValueError(f"Line {lineno} in {path} is not valid JSON: {e}") from e
        if not isinstance(obj, dict):
            raise TypeError(f"Line {lineno} in {path} is not a JSON object")
        cases.append(obj)
    return cases


def _split_cmd(cmd: str) -> list[str]:
    tokens = shlex.split(cmd, posix=os.name != "nt")
    if os.name == "nt":
        return [
            t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"') else t
            for t in tokens
        ]
    return tokens


def _extract_context_fields(
    explores_out: dict[str, object], target_explores: list[str]
) -> set[str]:
    names = target_explores if target_explores else list(explores_out.keys())
    found: set[str] = set()
    for ename in names:
        exp_obj = explores_out.get(ename)
        if not isinstance(exp_obj, dict) or not isinstance(views := exp_obj.get("views"), dict):
            continue
        for vdata in views.values():
            if not isinstance(vdata, dict):
                continue
            for kind in ("dimensions", "measures"):
                if isinstance(bucket := vdata.get(kind), dict):
                    found.update(str(k) for k in bucket)
    return found


def _extract_query_explores_and_fields(query: dict[str, object]) -> tuple[set[str], set[str]]:
    explores: set[str] = set()
    fields: set[str] = set()
    raw_sqs = query.get("source_queries")
    subqueries = (
        [sq.get("query", sq) for sq in raw_sqs if isinstance(sq, dict)]
        if isinstance(raw_sqs, list)
        else [query]
    )
    for sub in subqueries:
        if not isinstance(sub, dict):
            continue
        body = sub.get("body") if isinstance(sub.get("body"), dict) else sub
        if not isinstance(body, dict):
            continue
        if isinstance(v := body.get("view"), str) and v:
            explores.add(v)
        if isinstance(flist := body.get("fields"), list):
            fields.update(str(f) for f in flist if isinstance(f, str))
        if isinstance(fmap := body.get("filters"), dict):
            fields.update(str(k) for k in fmap)
    return explores, fields


def _run_external_runner(
    argv: list[str],
    case: dict[str, object],
    context: dict[str, object],
    model: str,
    explores_data: dict[str, object] | list[object],
    expected_explores: list[str],
    expected_fields: list[str],
) -> dict[str, object]:
    try:
        proc = subprocess.run(
            argv,
            input=json.dumps({"case": case, "context": context}),
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=60,
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        return {"valid": False, "exact_match": False, "errors": [f"runner failed: {e}"]}
    if proc.returncode != 0:
        return {
            "valid": False,
            "exact_match": False,
            "errors": [proc.stderr.strip() or f"runner exited with code {proc.returncode}"],
        }
    try:
        cand = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        return {"valid": False, "exact_match": False, "errors": [f"invalid runner JSON: {e}"]}
    if not isinstance(cand, dict):
        return {"valid": False, "exact_match": False, "errors": ["runner output must be a JSON object"]}
    val = validate_merge_query(cand, model, explores_data)
    q_explores, q_fields = _extract_query_explores_and_fields(val.normalized_query or cand)
    exact = (
        val.valid
        and all(e in q_explores for e in expected_explores)
        and all(f in q_fields for f in expected_fields)
    )
    return {"valid": val.valid, "exact_match": exact, "errors": val.errors}


def run_schema_eval(
    cases: Sequence[dict[str, object]],
    explores_data: dict[str, object] | list[object],
    *,
    default_model: str | None = None,
    kc_entries: Sequence[KcEntry] | None = None,
    top_explores: int = 3,
    max_fields_per_view: int = 35,
    runner_cmd: str | None = None,
) -> dict[str, object]:
    """Score golden NL retrieval cases deterministically against `build_schema_context`."""
    runner_argv = _split_cmd(runner_cmd) if runner_cmd and runner_cmd.strip() else None
    top1_hits: list[float] = []
    exp_recalls: list[float] = []
    field_recalls: list[float] = []
    disambig_hits: list[float] = []
    runner_valids: list[float] = []
    runner_exacts: list[float] = []
    case_results: list[dict[str, object]] = []

    for idx, case in enumerate(cases):
        case_id = str(case.get("id") or f"case_{idx + 1}")
        prompt = str(case.get("prompt") or "")
        model = str(case.get("model") or default_model or "")
        if not model:
            raise ValueError(f"Case '{case_id}' missing 'model' (pass --model or set per-case model)")

        raw_exp = case.get("expected_explores")
        if isinstance(raw_exp, list):
            expected_explores = [str(e) for e in raw_exp if e]
        elif isinstance(shorthand := case.get("expected_explore"), str) and shorthand:
            expected_explores = [shorthand]
        else:
            expected_explores = []

        raw_fields = case.get("expected_fields")
        expected_fields = (
            [str(f) for f in raw_fields if f] if isinstance(raw_fields, list) else []
        )

        raw_case_kc = case.get("kc_entries")
        case_kc: Sequence[KcEntry] | None = (
            [parse_kc_entry(e) for e in raw_case_kc if isinstance(e, dict)]
            if isinstance(raw_case_kc, list)
            else kc_entries
        )

        ctx = build_schema_context(
            model,
            explores_data,
            prompt=prompt,
            top_explores=top_explores,
            max_fields_per_view=max_fields_per_view,
            kc_entries=case_kc,
        )
        explores_out = e_out if isinstance(e_out := ctx.get("explores"), dict) else {}
        returned_explores = list(explores_out.keys())
        collisions = cols if isinstance(cols := ctx.get("semantic_collisions"), list) else []
        actual_disambig = any(
            isinstance(c, dict) and c.get("severity") == "disambiguate" for c in collisions
        )

        exp_disambig = case.get("expect_disambiguation")
        top1_ok: bool | None = None
        if len(expected_explores) == 1 and exp_disambig is not True:
            top1_ok = bool(returned_explores) and returned_explores[0] == expected_explores[0]
            top1_hits.append(1.0 if top1_ok else 0.0)

        exp_recall_ok: bool | None = None
        if expected_explores:
            exp_recall_ok = all(e in returned_explores for e in expected_explores)
            exp_recalls.append(1.0 if exp_recall_ok else 0.0)

        field_recall_val: float | None = None
        missing_fields: list[str] = []
        if expected_fields:
            present = _extract_context_fields(explores_out, expected_explores)
            missing_fields = [f for f in expected_fields if f not in present]
            field_recall_val = (len(expected_fields) - len(missing_fields)) / len(expected_fields)
            field_recalls.append(field_recall_val)

        disambig_ok: bool | None = None
        if isinstance(exp_disambig, bool):
            disambig_ok = actual_disambig == exp_disambig
            disambig_hits.append(1.0 if disambig_ok else 0.0)

        row: dict[str, object] = {
            "id": case_id,
            "prompt": prompt,
            "returned_explores": returned_explores,
            "expected_explores": expected_explores,
            "explore_top1": top1_ok,
            "explore_recall": exp_recall_ok,
            "field_recall": field_recall_val,
            "missing_fields": missing_fields,
            "disambiguation_match": disambig_ok,
        }
        if runner_argv is not None:
            r_res = _run_external_runner(
                runner_argv,
                case,
                ctx,
                model,
                explores_data,
                expected_explores,
                expected_fields,
            )
            row["runner"] = r_res
            runner_valids.append(1.0 if r_res["valid"] else 0.0)
            runner_exacts.append(1.0 if r_res["exact_match"] else 0.0)
        case_results.append(row)

    def _avg(vals: list[float]) -> float | None:
        return round(sum(vals) / len(vals), 4) if vals else None

    metrics: dict[str, float | None] = {
        "explore_top1_accuracy": _avg(top1_hits),
        "explore_recall": _avg(exp_recalls),
        "field_recall": _avg(field_recalls),
        "disambiguation_accuracy": _avg(disambig_hits),
    }
    if runner_argv is not None:
        metrics["runner_valid_rate"] = _avg(runner_valids)
        metrics["runner_exact_match_rate"] = _avg(runner_exacts)

    return {
        "total_cases": len(case_results),
        "metrics": metrics,
        "cases": case_results,
    }


def format_eval_report(report: dict[str, object]) -> str:
    """Render a compact plain-text summary of eval metrics and failing cases."""
    metrics = m if isinstance(m := report.get("metrics"), dict) else {}
    cases = c if isinstance(c := report.get("cases"), list) else []
    lines = [f"Schema Eval ({report.get('total_cases', len(cases))} cases):"]
    for key, val in metrics.items():
        if isinstance(val, (int, float)):
            lines.append(f"  {key}: {val:.2%}")
    for row in cases:
        if not isinstance(row, dict):
            continue
        failures: list[str] = []
        if row.get("explore_top1") is False:
            failures.append(f"top1={row.get('returned_explores')}")
        if row.get("explore_recall") is False:
            failures.append(f"expected_explores={row.get('expected_explores')}")
        if isinstance(mf := row.get("missing_fields"), list) and mf:
            failures.append(f"missing_fields={mf}")
        if row.get("disambiguation_match") is False:
            failures.append("disambiguation_mismatch")
        if isinstance(rr := row.get("runner"), dict) and not rr.get("exact_match"):
            failures.append(f"runner={rr.get('errors') or 'mismatch'}")
        if failures:
            lines.append(f"  FAIL [{row.get('id')}]: " + "; ".join(failures))
    return "\n".join(lines)
