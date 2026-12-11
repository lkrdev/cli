import copy
import re
from collections.abc import Sequence

from lkr.schema.dynamic_fields import build_dynamic_fields_schema
from lkr.schema.fields import (
    VisibleExploreFields,
    build_fields_schema,
    build_fill_fields_schema,
    build_pivots_schema,
    build_sorts_schema,
    build_subtotals_schema,
    extract_visible_explore_fields,
)
from lkr.schema.filter_expressions import (
    FILTER_EXPRESSION_DEFS,
    build_filters_schema,
    classify_filter_expression_ref,
    extract_enum_values,
)
from lkr.schema.kc import KcEntry, rerank_explores_with_kc

_COMPACT_FILTER_TYPES: dict[str, str] = {
    "#/$defs/StringFilterExpression": "string",
    "#/$defs/DateTimeFilterExpression": "datetime",
    "#/$defs/NumberFilterExpression": "number",
    "#/$defs/BooleanFilterExpression": "boolean",
    "#/$defs/LocationFilterExpression": "location",
}


def _unwrap_explore_data(
    model: str, explore: str, explore_data: dict[str, object]
) -> dict[str, object]:
    if isinstance(m := explore_data.get("lookml_model_explores"), dict):
        v = m.get(f"{model}::{explore}")
        cand = v if v is not None else next(iter(m.values()), {})
        return cand if isinstance(cand, dict) else {}
    return explore_data


def build_compact_explore_schema(
    model: str,
    explore: str,
    explore_data: dict[str, object],
) -> dict[str, object]:
    """Build a minimal query-authoring projection for `<model> <explore>`."""
    visible = extract_visible_explore_fields(
        _unwrap_explore_data(model, explore, explore_data)
    )
    filters_map: dict[str, object] = {}
    for is_param, items in (
        (False, visible.dimensions + visible.measures + visible.filters),
        (True, visible.parameters),
    ):
        for f in items:
            name = str(f["name"])
            allowed = extract_enum_values(f)
            if (is_param or bool(f.get("parameter"))) and (
                f.get("has_allowed_values") or allowed
            ):
                filters_map[name] = {"enum": allowed or []}
                continue
            short_type = _COMPACT_FILTER_TYPES.get(
                classify_filter_expression_ref(f), "string"
            )
            filters_map[name] = (
                {"type": short_type, "enum": allowed}
                if allowed and short_type != "boolean"
                else short_type
            )
    return {
        "model": model,
        "view": explore,
        "fields": visible.selectable_field_names,
        "filters": filters_map,
        "sorts": "<field> [asc|desc] [pivot_idx] | __UNSORTED__",
        "limit": "500",
    }


def build_query_body_schema(
    model: str,
    explore: str,
    explore_data: dict[str, object],
    base_query_def: dict[str, object] | None = None,
) -> dict[str, object]:
    """Build the strongly-typed `body` (`WriteQuery`) object schema for `<model> <explore>`."""
    visible = extract_visible_explore_fields(
        _unwrap_explore_data(model, explore, explore_data)
    )
    dim_names = visible.dimension_names
    measure_names = visible.measure_names

    raw_props_val = (base_query_def or {}).get("properties")
    raw_props = raw_props_val if isinstance(raw_props_val, dict) else {}
    body_props: dict[str, object] = {
        str(k): copy.deepcopy(v)
        for k, v in raw_props.items()
        if isinstance(v, dict) and not v.get("readOnly") and k != "client_id"
    }

    body_props["model"] = {
        "type": "string",
        "const": model,
        "default": model,
        "description": f"LookML Model name (pinned to '{model}')",
    }
    body_props["view"] = {
        "type": "string",
        "const": explore,
        "default": explore,
        "description": f"LookML Explore name (pinned to '{explore}')",
    }
    body_props["fields"] = build_fields_schema(dim_names, measure_names)
    body_props["pivots"] = build_pivots_schema(dim_names)
    body_props["fill_fields"] = build_fill_fields_schema(dim_names)
    body_props["subtotals"] = build_subtotals_schema(dim_names)
    body_props["sorts"] = build_sorts_schema(visible.selectable_field_names)
    body_props["filters"] = build_filters_schema(
        dimensions=visible.dimensions,
        measures=visible.measures,
        filters=visible.filters,
        parameters=visible.parameters,
    )
    body_props["limit"] = {
        "type": "string",
        "default": "500",
        "description": "Row limit (default 500). Set to -1 for unlimited results.",
    }
    body_props["dynamic_fields"] = build_dynamic_fields_schema(
        visible.selectable_field_names
    )

    return {
        "type": "object",
        "description": "inline query",
        "properties": body_props,
        "required": ["model", "view"],
        "additionalProperties": False,
    }


def build_explore_query_schema(
    model: str,
    explore: str,
    explore_data: dict[str, object],
    swagger_data: dict[str, object] | None = None,
) -> dict[str, object]:
    """Rewrite `run_inline_query` into a strongly typed JSON Schema for `<model> <explore>`."""
    if swagger_data is None:
        from lkr.codemode.type import _get_swagger_data

        swagger_data = _get_swagger_data()
    swagger = swagger_data
    paths_val = swagger.get("paths")
    run_path = (
        paths_val.get("/queries/run/{result_format}")
        if isinstance(paths_val, dict)
        else None
    )
    post_val = run_path.get("post") if isinstance(run_path, dict) else None
    op = post_val if isinstance(post_val, dict) else {}
    defs_val = swagger.get("definitions")
    q_def_val = defs_val.get("Query") if isinstance(defs_val, dict) else None
    query_def: dict[str, object] = (
        q_def_val if isinstance(q_def_val, dict) else {"properties": {}}
    )
    body_schema = build_query_body_schema(
        model, explore, explore_data, query_def
    )

    format_rows = [
        (fmt, fmt_desc)
        for fmt, fmt_desc in re.findall(
            r"^\|\s*([a-z0-9_]+)\s*\|\s*(.+?)\s*$",
            str(op.get("description") or ""),
            re.MULTILINE,
        )
        if fmt != "result_format"
    ]

    param_defaults: dict[str, object] = {
        "limit": 500,
        "apply_formatting": True,
        "apply_vis": True,
        "cache": True,
        "server_table_calcs": True,
        "generate_drill_links": False,
        "force_production": False,
        "cache_only": False,
        "rebuild_pdts": False,
    }
    top_props: dict[str, object] = {}
    required_top: list[str] = []
    params_val = op.get("parameters")
    for param in [
        p
        for p in (params_val if isinstance(params_val, list) else [])
        if isinstance(p, dict)
    ]:
        p_name = str(param["name"])
        if param.get("required"):
            required_top.append(p_name)
        if p_name == "body":
            body_with_desc = dict(body_schema)
            if "description" in param:
                body_with_desc["description"] = param["description"]
            top_props["body"] = body_with_desc
        else:
            p_schema: dict[str, object] = {"type": param.get("type", "string")}
            if "description" in param:
                p_schema["description"] = param["description"]
            if "format" in param:
                p_schema["format"] = param["format"]
            if p_name == "result_format" and format_rows:
                p_schema["enum"] = [fmt for fmt, _ in format_rows]
                p_schema["default"] = "json"
                fmt_summary = "; ".join(
                    f"{fmt}: {desc}" for fmt, desc in format_rows
                )
                p_schema["description"] = f"Format of result ({fmt_summary})"
            elif p_name in param_defaults:
                p_schema["default"] = param_defaults[p_name]
            top_props[p_name] = p_schema

    if not top_props:
        top_props = {
            "result_format": {"type": "string", "default": "json"},
            "body": body_schema,
            "limit": {"type": "integer", "default": 500},
        }
        required_top = ["result_format", "body"]

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": f"run_inline_query_{model}_{explore}",
        "description": f"Strongly typed run_inline_query schema for {model}::{explore}",
        "type": "object",
        "$defs": copy.deepcopy(FILTER_EXPRESSION_DEFS),
        "properties": top_props,
        "required": required_top,
    }


_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
    "in", "into", "is", "it", "list", "of", "on", "or", "show", "that",
    "the", "their", "to", "top", "what", "which", "with",
})


def _tokenize(text: str) -> list[str]:
    return [
        t
        for t in re.findall(r"[a-z0-9]+", text.lower())
        if len(t) > 1 and t not in _STOPWORDS
    ]


def normalize_explores_map(
    model: str,
    explores_data: dict[str, object] | list[dict[str, object]] | list[object],
) -> dict[str, dict[str, object]]:
    raw_map: dict[str, object] = (
        {str(i["name"]): i for i in explores_data if isinstance(i, dict) and i.get("name")}
        if isinstance(explores_data, list)
        else (
            lme
            if isinstance(lme := explores_data.get("lookml_model_explores"), dict)
            else explores_data
        )
    )
    return {
        str(k).split("::")[-1]: v
        for k, v in raw_map.items()
        if isinstance(v, dict)
        and not v.get("hidden")
        and ("::" not in str(k) or str(k).startswith(f"{model}::"))
    }


def _norm_ws(raw: object) -> str:
    return " ".join(str(raw or "").split())


def _str_list(raw: object) -> list[str]:
    return [str(x) for x in raw if x is not None] if isinstance(raw, list) else []


def _norm_filter_pairs(raw: object) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    if isinstance(raw, dict):
        pairs = [(str(k), _norm_ws(v)) for k, v in raw.items()]
    elif isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            k = entry.get("field") or entry.get("name")
            v = entry.get("condition") if "condition" in entry else entry.get("value")
            if k is not None:
                pairs.append((str(k), _norm_ws(v)))
    return tuple(sorted(pairs))


# ponytail: whitespace-normalized SQL string diff; upgrade to sqlglot canonical AST if cosmetic SQL diffs cause false collisions.
def _field_fingerprint(
    item: dict[str, object],
    exp_always_filter: tuple[tuple[str, str], ...],
    exp_sql_always_where: str,
) -> tuple[str, str, tuple[tuple[str, str], ...], tuple[tuple[str, str], ...], str]:
    return (
        str(item.get("type") or ""),
        _norm_ws(item.get("sql")),
        _norm_filter_pairs(item.get("filters")),
        exp_always_filter,
        exp_sql_always_where,
    )


def _canonical_terms(item: dict[str, object]) -> list[str]:
    raw_terms = [
        str(item.get("label_short") or item.get("label") or ""),
        str(item.get("name") or "").split(".", 1)[-1].replace("_", " "),
        *_str_list(item.get("synonyms")),
    ]
    return list(
        dict.fromkeys(
            norm
            for raw in raw_terms
            if (norm := " ".join(re.findall(r"[a-z0-9]+", raw.lower())))
        )
    )


def _detect_semantic_collisions(
    explores_by_name: dict[str, dict[str, object]],
    vis_by_exp: dict[str, VisibleExploreFields],
    exp_scores: dict[str, float],
    exp_field_scores: dict[str, dict[str, float]],
    ranked: list[str],
    q_tokens: set[str],
    kc_certified_explores: set[str] | None = None,
) -> list[dict[str, object]]:
    target_explores = (
        [e for e in ranked if exp_scores.get(e, 0.0) > 0] if q_tokens else ranked
    )
    top_score = exp_scores.get(ranked[0], 0.0) if ranked else 0.0
    kc_certs = kc_certified_explores or set()
    grouped: dict[
        str,
        dict[
            str,
            tuple[tuple[float, bool, str], tuple[object, ...], dict[str, object]],
        ],
    ] = {}

    for ename in target_explores:
        edata, vis = explores_by_name[ename], vis_by_exp[ename]
        explore_certified = ename in kc_certs or "certified" in {
            t.lower() for t in _str_list(edata.get("tags"))
        }
        exp_af_raw = edata.get("always_filter")
        exp_af_list = exp_af_raw if isinstance(exp_af_raw, list) else []
        exp_af_norm = _norm_filter_pairs(exp_af_raw)
        exp_saw = _norm_ws(edata.get("sql_always_where"))
        fields = (vis.dimensions + vis.measures) if q_tokens else vis.measures
        for item in fields:
            fname = str(item["name"])
            fscore = exp_field_scores[ename].get(fname, 0.0)
            if q_tokens and fscore <= 0.0:
                continue
            certified = explore_certified or "certified" in {
                t.lower() for t in _str_list(item.get("tags"))
            }
            fp = _field_fingerprint(item, exp_af_norm, exp_saw)
            candidate: dict[str, object] = {
                "explore": ename,
                "field": fname,
                "certified": certified,
                "type": str(item.get("type") or ""),
                "sql": _norm_ws(item.get("sql")),
                "filters": item.get("filters") if isinstance(item.get("filters"), list) else [],
                "always_filter": exp_af_list,
            }
            rank_key = (-fscore, not certified, fname)
            for term in _canonical_terms(item):
                if q_tokens and not (set(_tokenize(term)) & q_tokens):
                    continue
                by_exp = grouped.setdefault(term, {})
                prev = by_exp.get(ename)
                if prev is None or rank_key < prev[0]:
                    by_exp[ename] = (rank_key, fp, candidate)

    dedup: dict[
        frozenset[tuple[str, str]],
        tuple[tuple[int, int, str], dict[str, object]],
    ] = {}
    for term, by_exp in grouped.items():
        if len(by_exp) < 2 or len({v[1] for v in by_exp.values()}) < 2:
            continue
        candidates = sorted(
            (v[2] for v in by_exp.values()),
            key=lambda c: (
                not bool(c["certified"]),
                -exp_scores.get(str(c["explore"]), 0.0),
                str(c["explore"]),
                str(c["field"]),
            ),
        )
        cert_count = sum(1 for c in candidates if c["certified"])
        top_tied = (
            not q_tokens
            or sum(
                1
                for c in candidates
                if abs(exp_scores.get(str(c["explore"]), 0.0) - top_score) < 1e-9
            )
            >= 2
        )
        if cert_count >= 2:
            severity = "disambiguate"
            reason = f"{cert_count} certified explores define conflicting logic"
        elif cert_count == 1:
            severity = "warn"
            reason = "1 certified explore conflicts with uncertified shadow definition"
        elif top_tied:
            severity = "disambiguate"
            reason = (
                f"{len(candidates)} explores tie on score with conflicting logic"
                if q_tokens
                else f"{len(candidates)} explores define conflicting logic"
            )
        else:
            severity = "warn"
            reason = f"{len(candidates)} explores define conflicting logic outside top score tie band"

        cand_key = frozenset((str(c["explore"]), str(c["field"])) for c in candidates)
        overlap = len(set(_tokenize(term)) & q_tokens) if q_tokens else 0
        term_priority = (-overlap, -len(term), term)
        entry: dict[str, object] = {
            "term": term,
            "severity": severity,
            "reason": reason,
            "candidates": candidates,
        }
        prev_dedup = dedup.get(cand_key)
        if prev_dedup is None or term_priority < prev_dedup[0]:
            dedup[cand_key] = (term_priority, entry)

    return sorted(
        (v[1] for v in dedup.values()),
        key=lambda c: (0 if c["severity"] == "disambiguate" else 1, str(c["term"])),
    )


_TURTLE_LOOK_KEYS = (
    "name",
    "label",
    "description",
    "dimensions",
    "measures",
    "pivots",
    "filters",
    "sorts",
    "limit",
)


def _compact_turtle_look(raw: dict[str, object]) -> dict[str, object]:
    return {
        k: v
        for k in _TURTLE_LOOK_KEYS
        if (v := raw.get(k)) is not None and v not in ("", [], {})
    }


def _score_turtle_look(tl: dict[str, object], q_tokens: set[str]) -> float:
    if not q_tokens:
        return 0.0
    parts: list[str] = [
        str(tl.get("name") or "").replace("turtle::", " ").replace("_", " "),
        str(tl.get("label") or ""),
        str(tl.get("description") or ""),
        *[s.replace(".", " ").replace("_", " ") for s in _str_list(tl.get("dimensions"))],
        *[s.replace(".", " ").replace("_", " ") for s in _str_list(tl.get("measures"))],
        *[
            f"{fk.replace('.', ' ').replace('_', ' ')} {fv}"
            for fk, fv in _norm_filter_pairs(tl.get("filters"))
        ],
    ]
    return float(len(q_tokens & set(_tokenize(" ".join(parts)))))


def _turtle_look_fields(tls: list[dict[str, object]]) -> set[str]:
    pinned: set[str] = set()
    for tl in tls:
        for k in ("dimensions", "measures", "pivots"):
            pinned.update(_str_list(tl.get(k)))
        for fk, _ in _norm_filter_pairs(tl.get("filters")):
            pinned.add(fk)
        raw_sorts = tl.get("sorts")
        if isinstance(raw_sorts, list):
            for s in raw_sorts:
                if isinstance(s, str) and s.strip():
                    pinned.add(s.strip().split()[0])
                elif isinstance(s, dict) and isinstance(sf := s.get("field"), str) and sf:
                    pinned.add(sf)
    return pinned


def build_schema_context(
    model: str,
    explores_data: dict[str, object] | list[dict[str, object]] | list[object],
    prompt: str | None = None,
    top_explores: int = 3,
    max_fields_per_view: int = 35,
    max_quick_start_queries: int = 5,
    kc_entries: Sequence[KcEntry] | None = None,
) -> dict[str, object]:
    """Build a pruned LookML catalog with explore-scoped views, joins, quick starts, KC metadata, merge keys, and semantic collisions."""
    explores_by_name = normalize_explores_map(model, explores_data)
    q_tokens = set(_tokenize(prompt or ""))
    kc_matches = (
        rerank_explores_with_kc(model, explores_by_name, kc_entries) if kc_entries else {}
    )

    def _score_field(f: dict[str, object]) -> float:
        if not q_tokens:
            return 0.0
        blob = " ".join([
            str(f.get("name") or "").replace(".", " ").replace("_", " "),
            str(f.get("label") or ""),
            " ".join(_str_list(f.get("synonyms"))),
            str(f.get("description") or ""),
            " ".join(_str_list(f.get("tags"))),
            str(f.get("sql") or ""),
        ])
        return float(len(q_tokens & set(_tokenize(blob))))

    vis_by_exp = {e: extract_visible_explore_fields(d) for e, d in explores_by_name.items()}
    exp_scores: dict[str, float] = {}
    exp_field_scores: dict[str, dict[str, float]] = {}
    exp_turtle_looks: dict[str, list[dict[str, object]]] = {}
    for ename, edata in explores_by_name.items():
        vis = vis_by_exp[ename]
        fscores = {str(f["name"]): _score_field(f) for f in vis.dimensions + vis.measures}
        exp_field_scores[ename] = fscores
        top10 = sum(sorted(fscores.values(), reverse=True)[:10])
        bview = str(edata.get("view_name") or ename)
        b_tokens = set(_tokenize(f"{bview.replace('_', ' ')} {edata.get('label') or ''} {edata.get('description') or ''}"))
        raw_tls = edata.get("turtle_looks")
        scored_tls = [
            (_score_turtle_look(c, q_tokens), c)
            for tl in (raw_tls if isinstance(raw_tls, list) else [])
            if isinstance(tl, dict) and (c := _compact_turtle_look(tl))
        ]
        if scored_tls:
            if q_tokens:
                scored_tls.sort(key=lambda x: (-x[0], str(x[1].get("name") or "")))
            if max_quick_start_queries >= 0:
                scored_tls = scored_tls[:max_quick_start_queries]
        tl_boost = min(scored_tls[0][0], 2.0) if (q_tokens and scored_tls) else 0.0
        if scored_tls:
            exp_turtle_looks[ename] = [c for _, c in scored_tls]
        kc_boost = kc_matches[ename]["boost"] if ename in kc_matches else 0.0
        exp_scores[ename] = (
            top10
            + (2.0 if (q_tokens and (q_tokens & b_tokens)) else 0.0)
            + tl_boost
            + kc_boost
        )

    ranked = sorted(explores_by_name, key=lambda e: (-exp_scores.get(e, 0.0), e))
    if top_explores > 0 and len(ranked) > top_explores:
        selected, covered = [ranked[0]], set(exp_field_scores[ranked[0]])
        for cand in ranked[1:]:
            if len(selected) < top_explores and any(sc > 0 and fn not in covered for fn, sc in exp_field_scores[cand].items()):
                selected.append(cand)
                covered |= set(exp_field_scores[cand])
        selected = (selected + [c for c in ranked if c not in selected])[:top_explores]
    else:
        selected = ranked

    candidate_merge_keys: list[dict[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for i, e1 in enumerate(selected):
        for e2 in selected[i + 1 :]:
            for d1 in vis_by_exp[e1].dimensions:
                sql1 = _norm_ws(d1.get("sql"))
                t1 = str(d1.get("type") or "")
                for d2 in vis_by_exp[e2].dimensions:
                    n1, n2 = str(d1["name"]), str(d2["name"])
                    if (n1, n2) in seen_pairs:
                        continue
                    sql2 = _norm_ws(d2.get("sql"))
                    t2 = str(d2.get("type") or "")
                    if n1 == n2 or (sql1 and sql1 == sql2 and "${TABLE}" not in sql1) or (t1.startswith("date_") and t1 == t2):
                        seen_pairs.add((n1, n2))
                        candidate_merge_keys.append({"field_name": n1, "source_field_name": n2})

    def _prune_entries(
        entries: list[tuple[float, str, dict[str, object]]],
        pinned: set[str],
    ) -> list[tuple[float, str, dict[str, object]]]:
        if not (q_tokens and max_fields_per_view > 0 and len(entries) > max_fields_per_view):
            return entries
        ordered = sorted(entries, key=lambda x: (-x[0], x[1]))
        return ordered[:max_fields_per_view] + [
            e for e in ordered[max_fields_per_view:] if e[1] in pinned
        ]

    explores_out: dict[str, object] = {}
    for ename in selected:
        edata, vis = explores_by_name[ename], vis_by_exp[ename]
        raw_joins = edata.get("joins")
        forwarded_tls = exp_turtle_looks.get(ename, [])
        pinned_fields = _turtle_look_fields(forwarded_tls) if forwarded_tls else set()
        exp_views_raw: dict[str, dict[str, list[tuple[float, str, dict[str, object]]]]] = {}
        for kind, items in (("dimensions", vis.dimensions), ("measures", vis.measures)):
            for item in items:
                fname = str(item["name"])
                vname = fname.split(".", 1)[0]
                fmeta: dict[str, object] = {
                    "type": item.get("type") or "string",
                    "label": item.get("description") or item.get("label") or fname,
                }
                if item.get("synonyms"):
                    fmeta["synonyms"] = item["synonyms"]
                if f_tags := _str_list(item.get("tags")):
                    fmeta["tags"] = f_tags
                if sql_s := _norm_ws(item.get("sql")):
                    fmeta["sql"] = sql_s[:220]
                if item.get("filters"):
                    fmeta["filters"] = item["filters"]
                exp_views_raw.setdefault(vname, {"dimensions": [], "measures": []})[kind].append(
                    (exp_field_scores[ename].get(fname, 0.0), fname, fmeta)
                )

        exp_views_out = {
            vname: {
                kind: {fname: fmeta for _, fname, fmeta in _prune_entries(entries, pinned_fields)}
                for kind, entries in kinds.items()
            }
            for vname, kinds in sorted(exp_views_raw.items())
        }
        exp_entry: dict[str, object] = {
            "base_view": edata.get("view_name") or ename,
            "label": edata.get("label") or ename,
            "description": edata.get("description") or "",
            "views": exp_views_out,
            "joins": {
                str(j["name"]): {
                    "type": j.get("type") or "left_outer",
                    "relationship": j.get("relationship") or "many_to_one",
                    "sql_on": j.get("sql_on") or "",
                }
                for j in (raw_joins if isinstance(raw_joins, list) else [])
                if isinstance(j, dict) and isinstance(j.get("name"), str)
            },
        }
        if exp_tags := _str_list(edata.get("tags")):
            exp_entry["tags"] = exp_tags
        if isinstance(exp_af := edata.get("always_filter"), list) and exp_af:
            exp_entry["always_filter"] = exp_af
        if forwarded_tls:
            exp_entry["turtle_looks"] = forwarded_tls
        if kc_hit := kc_matches.get(ename):
            exp_entry["kc"] = {
                "certified": kc_hit["certified"],
                "glossary_terms": kc_hit["glossary_terms"],
                "entry_fqn": kc_hit["entry_fqn"],
            }
        explores_out[ename] = exp_entry

    kc_certified_explores = {e for e, m in kc_matches.items() if m["certified"]}
    semantic_collisions = _detect_semantic_collisions(
        explores_by_name,
        vis_by_exp,
        exp_scores,
        exp_field_scores,
        ranked,
        q_tokens,
        kc_certified_explores=kc_certified_explores,
    )

    return {
        "model": model,
        "explores": explores_out,
        "candidate_merge_keys": candidate_merge_keys,
        "semantic_collisions": semantic_collisions,
    }
