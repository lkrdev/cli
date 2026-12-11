from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from itertools import combinations
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, quote, quote_plus, unquote, urlsplit

from pydantic import BaseModel, Field

from lkr.parse.curation import _parse_sql_table_name, _qualified_refs
from lkr.parse.dag import _build_chain, _collect_declarations, _qualify_field_ref
from lkr.parse.lookml import LookmlExplore, LookmlProject, LookmlView, parse_lookml
from lkr.parse.lookml_to_api import _resolve_project_name, parse_lookml_to_api
from lkr.parse.types import (
    ApiLookmlModelExplore,
    ApiLookmlModelExploreField,
    ApiLookmlModelExploreFieldMeasureFilters,
    LookmlToApiResult,
)

DEFAULT_TAG_PREFIXES: tuple[str, ...] = ("grouping:", "glossary:", "concept:")
DEFAULT_TIME_TAG_PREFIX: str = "time:"
DEFAULT_DATA_DICTIONARY_ID: str = (
    "marketplace_extension_data_dictionary::data-dictionary"
)

ALL_LINK_TYPES: tuple[str, ...] = (
    "parent_of",
    "grouping_link",
    "grouping_peer",
    "filtered_measure",
    "similar_measure",
    "equivalent_measure",
    "dimension_group",
    "date_measure",
    "sql_depends_on",
    "in_explore",
    "used_in_query",
)
DIRECT_LINK_TYPES: frozenset[str] = frozenset(
    {
        "filtered_measure",
        "similar_measure",
        "equivalent_measure",
        "grouping_peer",
        "dimension_group",
        "sql_depends_on",
    }
)

_SYMMETRIC_MEASURE_TYPES: dict[str, str] = {
    "sum_distinct": "sum",
    "average_distinct": "average",
    "median_distinct": "median",
    "percentile_distinct": "percentile",
}
_PREFERRED_TF_SUFFIXES = ("_date", "_time", "_month", "_week", "_quarter", "_year")
_TABLE_COL_RE = re.compile(
    r"\$\{\s*TABLE\s*\}\s*\.\s*(?:[`\"'\[]([^`\"'\]]+)[`\"'\]]|([a-zA-Z0-9_]+))",
    re.IGNORECASE,
)
_REF_TOKEN_RE = re.compile(r"\$\{\s*([^}]+?)\s*\}")
_SIMPLE_TABLE_RE = re.compile(r"^[A-Za-z0-9_.\-`\"'\[\]]+$")

__all__ = [
    "ALL_LINK_TYPES",
    "DEFAULT_DATA_DICTIONARY_ID",
    "DEFAULT_TAG_PREFIXES",
    "DEFAULT_TIME_TAG_PREFIX",
    "DIRECT_LINK_TYPES",
    "ExploreEntity",
    "ExploreQueryEntity",
    "FieldEntity",
    "GroupingEntity",
    "GroupingExploreProjection",
    "LookmlLinkEdge",
    "LookmlLinksEntities",
    "LookmlLinksResult",
    "LookmlSourceLink",
    "build_lookml_links",
    "parse_lookml_to_links",
]


class LookmlSourceLink(BaseModel):
    file: str
    line: int
    kind: Literal["extends", "base", "refinement"]
    lookml_link: str


class GroupingExploreProjection(BaseModel):
    explore_id: str
    fields: list[str] = Field(default_factory=list)
    aliased_fields: dict[str, str] = Field(default_factory=dict)
    hidden_fields: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    explore_url: str
    explore_query_ids: list[str] = Field(default_factory=list)


class GroupingEntity(BaseModel):
    id: str
    namespaces: list[str] = Field(default_factory=list)
    label: str
    path: list[str] = Field(default_factory=list)
    depth: int
    parent_id: str | None = None
    explores: dict[str, GroupingExploreProjection] = Field(default_factory=dict)


class ExploreEntity(BaseModel):
    id: str
    model: str
    explore: str
    label: str | None = None
    description: str | None = None
    hidden: bool = False
    lookml_link: str | None = None
    source_links: list[LookmlSourceLink] = Field(default_factory=list)
    explore_url: str
    data_dictionary_url: str | None = None


class ExploreQueryEntity(BaseModel):
    id: str
    model: str
    explore: str
    explore_id: str
    name: str
    label: str
    description: str | None = None
    dimensions: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    pivots: list[str] = Field(default_factory=list)
    filters: dict[str, str] = Field(default_factory=dict)
    limit: int | str | None = None
    sorts: list[dict[str, object]] = Field(default_factory=list)
    groupings: list[str] = Field(default_factory=list)
    lookml_link: str | None = None
    source_links: list[LookmlSourceLink] = Field(default_factory=list)
    explore_url: str


class FieldEntity(BaseModel):
    id: str
    category: str
    field_type: str
    model: str
    explore: str
    explore_id: str
    name: str
    view: str
    original_view: str
    canonical_field: str
    dimension_group: str | None = None
    label: str
    label_short: str
    description: str = ""
    hidden: bool = False
    filters: list[ApiLookmlModelExploreFieldMeasureFilters] = Field(default_factory=list)
    groupings: list[str] = Field(default_factory=list)
    lookml_link: str | None = None
    source_links: list[LookmlSourceLink] = Field(default_factory=list)
    explore_url: str
    data_dictionary_url: str | None = None


class LookmlLinkEdge(BaseModel):
    source: str
    target: str
    link_type: str
    scope: Literal["hierarchy", "same_explore", "cross_explore"]
    reason: str
    shared_groupings: list[str] | None = None
    depth: int | None = None


class LookmlLinksEntities(BaseModel):
    groupings: list[GroupingEntity] = Field(default_factory=list)
    explores: list[ExploreEntity] = Field(default_factory=list)
    explore_queries: list[ExploreQueryEntity] = Field(default_factory=list)
    fields: list[FieldEntity] = Field(default_factory=list)


class LookmlLinksResult(BaseModel):
    entities: LookmlLinksEntities = Field(default_factory=LookmlLinksEntities)
    links: list[LookmlLinkEdge] = Field(default_factory=list)


def _ide_lookml_link(project_name: str | None, file_path: str, line: int) -> str:
    return f"/projects/{quote(project_name or '', safe='')}/files/{quote(file_path.lstrip('/'), safe='/')}?line={line}&tab=file"


def _normalize_api_lookml_link(
    raw_link: str | None, project_name: str | None = None
) -> str | None:
    if not raw_link:
        return None
    parts = urlsplit(raw_link)
    if "/files/" not in parts.path:
        return raw_link
    prefix, rest = parts.path.split("/files/", 1)
    proj = project_name or unquote(prefix.removeprefix("/projects/"))
    line = parse_qs(parts.query).get("line", ["1"])[0]
    return _ide_lookml_link(proj, unquote(rest), int(line) if line.isdigit() else 1)


def _build_explore_url(
    model: str,
    explore: str,
    *,
    fields: Sequence[str] = (),
    pivots: Sequence[str] = (),
    filters: Mapping[str, str] | None = None,
    sorts: Sequence[Mapping[str, object]] = (),
    limit: int | str | None = None,
) -> str:
    base = f"/explore/{quote(model, safe='')}/{quote(explore, safe='')}"
    parts: list[str] = []
    if fields:
        parts.append(f"fields={','.join(quote(f, safe='.') for f in fields)}")
    if pivots:
        parts.append(f"pivots={','.join(quote(p, safe='.') for p in pivots)}")
    if filters:
        parts.extend(f"f[{quote(k, safe='.')}]={quote_plus(str(v))}" for k, v in filters.items())
    if sort_tokens := [
        f"{quote(str(s['field']), safe='.')}+desc" if s.get("desc") else quote(str(s["field"]), safe=".")
        for s in sorts
        if s.get("field")
    ]:
        parts.append(f"sorts={','.join(sort_tokens)}")
    if limit is not None and str(limit).strip():
        parts.append(f"limit={quote_plus(str(limit).strip())}")
    return f"{base}?{'&'.join(parts)}" if parts else base


def _data_dictionary_url(
    ext_id: str, model: str, explore: str, field: str | None = None
) -> str:
    base = f"/extensions/{quote(ext_id, safe=':-_.')}/models/{quote(model, safe='')}/explores/{quote(explore, safe='')}"
    return f"{base}/field/{quote(field, safe='.')}/pane/0" if field else base


def _simple_table_key(raw: str | None) -> str | None:
    expr = _parse_sql_table_name(raw).get("table_expr") if raw else None
    if not expr or not _SIMPLE_TABLE_RE.match(expr):
        return None
    parts = [p.strip("`\"'[] ") for p in expr.split(".") if p.strip("`\"'[] ")]
    return ".".join(parts).lower() if parts else None


def _is_date_or_time_field(f: ApiLookmlModelExploreField) -> bool:
    return not f.type.startswith("duration_") and (f.is_timeframe or f.type.startswith("date_"))


def _pick_primary_timeframe(fields: Sequence[ApiLookmlModelExploreField]) -> str:
    by_name = {f.name: f for f in fields}
    if dg := fields[0].dimension_group:
        for suf in _PREFERRED_TF_SUFFIXES:
            if (cand := f"{dg}{suf}") in by_name:
                return cand
    return next((f.name for f in fields if f.type != "date_raw"), fields[0].name)


def _resolve_source_links[T](
    chain: Sequence[tuple[str, T, dict[str, object]]],
    base_ids: set[int],
    ref_ids: set[int],
    project_name: str | None,
    fallback_link: str | None,
    *,
    section: str | None = None,
    item_name: str | None = None,
) -> tuple[str | None, list[LookmlSourceLink]]:
    out: list[LookmlSourceLink] = []
    seen: set[tuple[str, int]] = set()
    for fpath, obj, p_dict in chain:
        if not fpath or not isinstance(p_dict, dict):
            continue
        if section is None:
            raw_p = p_dict.get("$p")
        else:
            sec = p_dict.get(section)
            entry = sec.get(item_name) if isinstance(sec, dict) and item_name else None
            raw_p = entry.get("$p") if isinstance(entry, dict) else None
        if not isinstance(raw_p, (list, tuple)) or not raw_p or not isinstance(raw_p[0], (int, float, str)):
            continue
        line = int(raw_p[0]) + 1
        if (fpath, line) in seen:
            continue
        seen.add((fpath, line))
        oid = id(obj)
        kind: Literal["extends", "base", "refinement"] = (
            "refinement" if oid in ref_ids else "base" if oid in base_ids else "extends"
        )
        out.append(LookmlSourceLink(file=fpath, line=line, kind=kind, lookml_link=_ide_lookml_link(project_name, fpath, line)))
    eff = out[-1].lookml_link if out else _normalize_api_lookml_link(fallback_link, project_name)
    return eff, out


def _make_source_resolver[T: LookmlView | LookmlExplore](
    project: LookmlProject | None, kind_key: str, cls: type[T]
) -> Callable[[str, str | None, str | None, str | None, str | None], tuple[str | None, list[LookmlSourceLink]]]:
    base_decls, ref_decls = _collect_declarations(project, kind_key, cls) if project is not None else ({}, {})
    cache: dict[str, tuple[list[tuple[str, T, dict[str, object]]], set[int], set[int]]] = {}

    def _resolve(
        name: str, eff_proj: str | None, fallback: str | None, section: str | None = None, item_name: str | None = None
    ) -> tuple[str | None, list[LookmlSourceLink]]:
        if project is None:
            return _normalize_api_lookml_link(fallback, eff_proj), []
        if name not in cache:
            cache[name] = (
                _build_chain(name, base_decls, ref_decls),
                {id(o) for _, o, _ in base_decls.get(name, ())},
                {id(o) for _, o, _ in ref_decls.get(name, ())},
            )
        return _resolve_source_links(*cache[name], eff_proj, fallback, section=section, item_name=item_name)

    return _resolve


def _build_explore_table_keys(
    exp: ApiLookmlModelExplore, project: LookmlProject | None
) -> dict[str, str]:
    m_obj = (project.model or {}).get(exp.model_name) if project is not None else None
    model_views = m_obj.view if m_obj is not None and isinstance(m_obj.view, dict) else {}
    orig_by_alias: dict[str, str] = {exp.view_name: exp.view_name}
    for j in exp.joins:
        orig_by_alias[j.name] = j.from_ or j.name
    for f in (*exp.fields.dimensions, *exp.fields.measures):
        orig_by_alias.setdefault(f.view, f.original_view)
    explicit_tbl: dict[str, str | None] = {
        exp.view_name: exp.sql_table_name,
        **{j.name: j.sql_table_name for j in exp.joins},
    }
    def _view_table_key(raw: LookmlView | list[LookmlView] | None) -> str | None:
        views = raw if isinstance(raw, list) else ([raw] if isinstance(raw, LookmlView) else [])
        return next((k for vw in reversed(views) if (k := _simple_table_key(vw.sql_table_name))), None)

    return {
        alias: (
            _simple_table_key(explicit_tbl.get(alias))
            or _view_table_key(model_views.get(orig))
            or orig.lower()
        )
        for alias, orig in orig_by_alias.items()
    }


def _resolve_measure_targets(
    exp: ApiLookmlModelExplore, table_keys: dict[str, str]
) -> dict[str, tuple[str, str, tuple[tuple[str, str], ...], set[str]]]:
    """Return {measure_name: (base_type, canonical_target, canon_filters, resolved_views)}."""
    dim_sql: dict[str, tuple[str, str]] = {
        d.name: (d.view, (d.sql or "").strip()) for d in exp.fields.dimensions if d.sql
    }

    def _qual_table_col(field_name: str) -> str:
        v, col = field_name.split(".", 1)
        return f"{table_keys.get(v, v.lower())}.{col.lower()}"

    def _expand(sql_str: str, current_view: str, visited: frozenset[str]) -> tuple[str, set[str]]:
        used_views: set[str] = set()
        t_key = table_keys.get(current_view, current_view.lower())

        def _tbl_repl(m: re.Match[str]) -> str:
            used_views.add(current_view)
            return f"{t_key}.{(m.group(1) or m.group(2) or '').strip().lower()}"

        def _ref_repl(m: re.Match[str]) -> str:
            ref = m.group(1).strip().split("::", 1)[0].strip()
            upper = ref.upper()
            if upper in ("TABLE", "EXTENDED") or upper.endswith(".SQL_TABLE_NAME"):
                return m.group(0)
            q_ref = _qualify_field_ref(ref, current_view)
            if q_ref in visited:
                return q_ref.lower()
            if q_ref in dim_sql:
                sub_expr, sub_views = _expand(dim_sql[q_ref][1], dim_sql[q_ref][0], visited | {q_ref})
                used_views.update(sub_views)
                return f"({sub_expr})" if " " in sub_expr else sub_expr
            used_views.add(q_ref.split(".", 1)[0])
            return _qual_table_col(q_ref)

        expanded = _REF_TOKEN_RE.sub(_ref_repl, _TABLE_COL_RE.sub(_tbl_repl, sql_str.strip()))
        # Normalize symmetric PK refs emitted by lookml-to-api (e.g. `order_items.id`)
        if dm := re.match(rf"^{re.escape(current_view)}\.([a-zA-Z0-9_]+)$", expanded, re.IGNORECASE):
            used_views.add(current_view)
            expanded = f"{t_key}.{dm.group(1).lower()}"
        return " ".join(expanded.split()).lower(), used_views

    pk_targets: dict[str, set[str]] = {}
    for d in exp.fields.dimensions:
        if d.primary_key:
            expr = _expand(d.sql, d.view, frozenset({d.name}))[0] if d.sql else _qual_table_col(d.name)
            pk_targets.setdefault(d.view, set()).add(expr)

    out: dict[str, tuple[str, str, tuple[tuple[str, str], ...], set[str]]] = {}
    for m in exp.fields.measures:
        if m.type == "period_over_period":
            continue
        base_type = _SYMMETRIC_MEASURE_TYPES.get(m.type, m.type)
        canon_filters = tuple(
            sorted(
                (
                    _expand(dim_sql[flt.field][1], dim_sql[flt.field][0], frozenset({flt.field}))[0]
                    if flt.field in dim_sql
                    else _qual_table_col(flt.field),
                    " ".join(flt.condition.split()),
                )
                for flt in (m.filters or [])
            )
        )
        t_key = table_keys.get(m.view, m.view.lower())
        if base_type == "count" and not m.sql:
            target, resolved_views = f"{t_key}.*", {m.view}
        elif m.sql:
            target, resolved_views = _expand(m.sql, m.view, frozenset({m.name}))
            resolved_views = resolved_views or {m.view}
            if base_type == "count_distinct" and target in pk_targets.get(m.view, set()):
                base_type, target = "count", f"{t_key}.*"
        else:
            continue
        out[m.name] = (base_type, target, canon_filters, resolved_views)
    return out


def _parse_grouping_tags(tags: Sequence[str], tag_prefixes: Sequence[str]) -> list[tuple[str, str, list[str]]]:
    norm = [(p, p.lower(), p.rstrip(":")) for p in tag_prefixes if p]
    out: list[tuple[str, str, list[str]]] = []
    for raw in tags:
        low = raw.lower()
        for orig_p, low_p, ns in norm:
            if low.startswith(low_p):
                if segs := [s.strip() for s in raw[len(orig_p) :].split(":") if s.strip()]:
                    out.append((raw, ns, segs))
                break
    return out


def _strip_none(obj: object) -> object:
    if isinstance(obj, Mapping):
        return {k: _strip_none(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_strip_none(x) for x in obj]
    return obj


def build_lookml_links(
    api_result: LookmlToApiResult | Mapping[str, object],
    *,
    project: LookmlProject | None = None,
    tag_prefixes: Sequence[str] = DEFAULT_TAG_PREFIXES,
    time_tag_prefix: str = DEFAULT_TIME_TAG_PREFIX,
    no_direct_links: bool = False,
    include_link_types: Sequence[str] | None = None,
    exclude_link_types: Sequence[str] | None = None,
    include_data_dictionary: bool = False,
    data_dictionary_id: str = DEFAULT_DATA_DICTIONARY_ID,
    project_name: str | None = None,
) -> LookmlLinksResult:
    """Build Knowledge-Catalog-ready entities and direct links from compiled `lookml-to-api` explores."""
    inc_types = set(include_link_types) if include_link_types else None
    exc_types = set(exclude_link_types) if exclude_link_types else set()
    if unknown := ((inc_types or set()) | exc_types) - set(ALL_LINK_TYPES):
        raise ValueError(f"Unknown link type(s): {sorted(unknown)}. Valid link types: {list(ALL_LINK_TYPES)}")

    parsed_api = (
        api_result
        if isinstance(api_result, LookmlToApiResult)
        else LookmlToApiResult.model_validate(_strip_none(api_result))
    )
    resolved_project_name = project_name or (_resolve_project_name(project) if project is not None else None)
    resolve_view_src = _make_source_resolver(project, "view", LookmlView)
    resolve_exp_src = _make_source_resolver(project, "explore", LookmlExplore)

    groupings_by_id: dict[str, GroupingEntity] = {}
    grouping_members: dict[str, list[FieldEntity]] = {}
    explore_entities: list[ExploreEntity] = []
    query_entities: list[ExploreQueryEntity] = []
    field_entities: list[FieldEntity] = []
    field_by_id: dict[str, FieldEntity] = {}
    raw_links: list[LookmlLinkEdge] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(
        source: str,
        target: str,
        link_type: str,
        scope: Literal["hierarchy", "same_explore", "cross_explore"],
        reason: str,
        *,
        shared_groupings: list[str] | None = None,
        depth: int | None = None,
        symmetric: bool = False,
    ) -> None:
        if source == target:
            return
        if symmetric and source > target:
            source, target = target, source
        key = (source, target, link_type)
        if key not in seen_edges:
            seen_edges.add(key)
            raw_links.append(
                LookmlLinkEdge(
                    source=source,
                    target=target,
                    link_type=link_type,
                    scope=scope,
                    reason=reason,
                    shared_groupings=shared_groupings,
                    depth=depth,
                )
            )

    measures_by_target: dict[str, list[tuple[FieldEntity, str, tuple[tuple[str, str], ...]]]] = {}
    dg_primary_by_orig: dict[str, list[FieldEntity]] = {}
    queries_by_explore: dict[str, list[tuple[str, set[str]]]] = {}

    for exp_id, exp in parsed_api.lookml_model_explores.items():
        eff_proj = resolved_project_name or exp.project_name
        exp_link, exp_s_links = resolve_exp_src(exp.name, eff_proj, exp.lookml_link, None, None)
        explore_entities.append(
            ExploreEntity(
                id=exp_id,
                model=exp.model_name,
                explore=exp.name,
                label=exp.label,
                description=exp.description,
                hidden=exp.hidden,
                lookml_link=exp_link,
                source_links=exp_s_links,
                explore_url=_build_explore_url(exp.model_name, exp.name),
                data_dictionary_url=_data_dictionary_url(data_dictionary_id, exp.model_name, exp.name) if include_data_dictionary else None,
            )
        )

        exp_fields_by_name: dict[str, FieldEntity] = {}
        field_leaf_groupings: dict[str, list[str]] = {}
        api_fields_by_name: dict[str, ApiLookmlModelExploreField] = {}
        dg_fields: dict[str, list[ApiLookmlModelExploreField]] = {}
        standalone_time_by_view: dict[str, list[ApiLookmlModelExploreField]] = {}

        query_ref_names = {
            f_ref
            for tl in exp.turtle_looks
            for f_ref in (*tl.dimensions, *tl.measures, *tl.pivots, *tl.filters.keys())
        }
        exp_api_fields = [
            *exp.fields.dimensions,
            *exp.fields.measures,
            *(
                fp
                for fp in (*exp.fields.filters, *exp.fields.parameters)
                if _parse_grouping_tags(fp.tags, tag_prefixes) or fp.name in query_ref_names
            ),
        ]
        for api_f in exp_api_fields:
            api_fields_by_name[api_f.name] = api_f
            f_id = f"{exp_id}::{api_f.name}"
            sec = "dimension_group" if api_f.dimension_group else api_f.category
            short = (api_f.dimension_group or api_f.name).split(".", 1)[-1]
            eff_link, s_links = resolve_view_src(api_f.original_view, eff_proj, api_f.lookml_link, sec, short)

            grouping_ids_for_field: list[str] = []
            for raw_tag, ns, segments in _parse_grouping_tags(api_f.tags, tag_prefixes):
                for depth in range(1, len(segments) + 1):
                    sub = segments[:depth]
                    gid = ":".join(sub)
                    parent_id = ":".join(sub[:-1]) if depth > 1 else None
                    if gid not in groupings_by_id:
                        groupings_by_id[gid] = GroupingEntity(
                            id=gid, namespaces=[ns], label=sub[-1], path=sub, depth=depth, parent_id=parent_id
                        )
                    elif ns not in groupings_by_id[gid].namespaces:
                        groupings_by_id[gid].namespaces.append(ns)
                    if parent_id:
                        _add_edge(parent_id, gid, "parent_of", "hierarchy", "tag_hierarchy")
                    if gid not in grouping_ids_for_field:
                        grouping_ids_for_field.append(gid)
                leaf_gid = ":".join(segments)
                if leaf_gid not in field_leaf_groupings.setdefault(api_f.name, []):
                    field_leaf_groupings[api_f.name].append(leaf_gid)
                _add_edge(f_id, leaf_gid, "grouping_link", "same_explore", f"tag:{raw_tag}")

            fe = FieldEntity(
                id=f_id,
                category=api_f.category,
                field_type=api_f.type,
                model=exp.model_name,
                explore=exp.name,
                explore_id=exp_id,
                name=api_f.name,
                view=api_f.view,
                original_view=api_f.original_view,
                canonical_field=f"{api_f.original_view}.{api_f.name.split('.', 1)[-1]}",
                dimension_group=api_f.dimension_group,
                label=api_f.label,
                label_short=api_f.label_short,
                description=api_f.description or "",
                hidden=api_f.hidden,
                filters=list(api_f.filters or []),
                groupings=grouping_ids_for_field,
                lookml_link=eff_link,
                source_links=s_links,
                explore_url=(
                    _build_explore_url(exp.model_name, exp.name, filters={api_f.name: api_f.default_filter_value or ""})
                    if api_f.category in ("filter", "parameter")
                    else _build_explore_url(exp.model_name, exp.name, fields=[api_f.name])
                ),
                data_dictionary_url=_data_dictionary_url(data_dictionary_id, exp.model_name, exp.name, api_f.name) if include_data_dictionary else None,
            )
            field_entities.append(fe)
            field_by_id[f_id] = fe
            exp_fields_by_name[api_f.name] = fe
            _add_edge(f_id, exp_id, "in_explore", "same_explore", "explore_member")
            for gid in grouping_ids_for_field:
                grouping_members.setdefault(gid, []).append(fe)
            if api_f.category == "dimension":
                if api_f.dimension_group:
                    dg_fields.setdefault(api_f.dimension_group, []).append(api_f)
                elif _is_date_or_time_field(api_f):
                    standalone_time_by_view.setdefault(api_f.view, []).append(api_f)

        for api_f in exp_api_fields:
            f_id = exp_fields_by_name[api_f.name].id
            for expr in (api_f.sql, *(sc.condition for sc in (api_f.sql_case or ()))):
                for ref in _qualified_refs(expr, api_f.view):
                    if ref != api_f.name and ref in exp_fields_by_name:
                        _add_edge(f_id, exp_fields_by_name[ref].id, "sql_depends_on", "same_explore", "sql_ref")

        # ponytail: star from primary timeframe to siblings (O(K) instead of O(K^2)); switch to pairwise if callers need non-primary sibling edges directly.
        primary_tf_by_dg: dict[str, str] = {}
        time_targets_by_view: dict[str, list[str]] = {}
        for dg_name, members in dg_fields.items():
            primary_name = _pick_primary_timeframe(members)
            primary_tf_by_dg[dg_name] = primary_name
            primary_fe = exp_fields_by_name[primary_name]
            for m_f in members:
                if m_f.name != primary_name:
                    _add_edge(primary_fe.id, exp_fields_by_name[m_f.name].id, "dimension_group", "same_explore", f"dimension_group:{dg_name}", symmetric=True)
            if any(_is_date_or_time_field(m_f) for m_f in members):
                time_targets_by_view.setdefault(members[0].view, []).append(primary_name)
                dg_primary_by_orig.setdefault(f"{members[0].original_view}.{dg_name.split('.', 1)[-1]}", []).append(primary_fe)
        for v_alias, s_dims in standalone_time_by_view.items():
            time_targets_by_view.setdefault(v_alias, []).extend(d.name for d in s_dims)

        resolved_measures = _resolve_measure_targets(exp, _build_explore_table_keys(exp, project))

        def _resolve_time_target(
            raw_ref: str,
            views: Sequence[str],
            fields_map: Mapping[str, FieldEntity] = exp_fields_by_name,
            dg_map: Mapping[str, str] = primary_tf_by_dg,
        ) -> str | None:
            cleaned = raw_ref.strip()
            if not cleaned:
                return None
            cands = [cleaned] if "." in cleaned else [f"{v}.{cleaned}" for v in dict.fromkeys(views)]
            for cand in cands:
                if cand in fields_map:
                    return fields_map[cand].id
                if cand in dg_map:
                    return fields_map[dg_map[cand]].id
            return None

        time_prefix_low = time_tag_prefix.lower()
        for api_m in exp.fields.measures:
            m_fe = exp_fields_by_name[api_m.name]
            r_info = resolved_measures.get(api_m.name)
            resolved_views = r_info[3] if r_info is not None else {api_m.view}
            if r_info is not None:
                measures_by_target.setdefault(r_info[1], []).append((m_fe, r_info[0], r_info[2]))

            pop = api_m.period_over_period_params or {}
            if isinstance(pop_base := pop.get("based_on"), str) and pop_base in exp_fields_by_name:
                _add_edge(m_fe.id, exp_fields_by_name[pop_base].id, "similar_measure", "same_explore", "period_over_period:based_on", symmetric=True)

            cand_views = [api_m.view, *sorted(resolved_views - {api_m.view})]
            matched_date = False
            if time_tag_prefix:
                for raw_tag in api_m.tags:
                    if raw_tag.lower().startswith(time_prefix_low) and (
                        t_id := _resolve_time_target(raw_tag[len(time_tag_prefix) :], cand_views)
                    ):
                        _add_edge(m_fe.id, t_id, "date_measure", "same_explore", f"tag:{raw_tag}")
                        matched_date = True
            if (
                not matched_date
                and isinstance(pop_time := pop.get("based_on_time"), str)
                and (t_id := _resolve_time_target(pop_time, cand_views))
            ):
                _add_edge(m_fe.id, t_id, "date_measure", "same_explore", "period_over_period:based_on_time")
                matched_date = True
            if not matched_date:
                for flt in api_m.filters or []:
                    if (fa := api_fields_by_name.get(flt.field)) is not None and _is_date_or_time_field(fa):
                        _add_edge(m_fe.id, exp_fields_by_name[flt.field].id, "date_measure", "same_explore", "measure_date_filter")
                        matched_date = True
            if not matched_date:
                cand_dates = time_targets_by_view.get(api_m.view) or list(
                    dict.fromkeys(dt for rv in sorted(resolved_views - {api_m.view}) for dt in time_targets_by_view.get(rv, ()))
                )
                if len(cand_dates) == 1:
                    _add_edge(m_fe.id, exp_fields_by_name[cand_dates[0]].id, "date_measure", "same_explore", "default_single_view_time_dimension")

        exp_q_list: list[tuple[str, set[str]]] = []
        for tl in exp.turtle_looks:
            q_name = tl.name.removeprefix("turtle::")
            q_id = f"{exp_id}::query::{q_name}"
            q_link, q_s_links = resolve_exp_src(exp.name, eff_proj, tl.lookml_link, "query", q_name)
            ref_in_q = {*tl.dimensions, *tl.measures, *tl.pivots, *tl.filters.keys()}
            q_gids = sorted(
                {gid for f_ref in ref_in_q if f_ref in exp_fields_by_name for gid in exp_fields_by_name[f_ref].groupings},
                key=lambda g: (groupings_by_id[g].depth, g),
            )
            q_leaf_gids = list(
                dict.fromkeys(gid for f_ref in sorted(ref_in_q) for gid in field_leaf_groupings.get(f_ref, ()))
            )
            query_entities.append(
                ExploreQueryEntity(
                    id=q_id,
                    model=exp.model_name,
                    explore=exp.name,
                    explore_id=exp_id,
                    name=q_name,
                    label=tl.label,
                    description=tl.description,
                    dimensions=list(tl.dimensions),
                    measures=list(tl.measures),
                    pivots=list(tl.pivots),
                    filters=dict(tl.filters),
                    limit=tl.limit,
                    sorts=list(tl.sorts),
                    groupings=q_gids,
                    lookml_link=q_link,
                    source_links=q_s_links,
                    explore_url=_build_explore_url(
                        exp.model_name,
                        exp.name,
                        fields=list(dict.fromkeys([*tl.dimensions, *tl.measures])),
                        pivots=tl.pivots,
                        filters=tl.filters,
                        sorts=tl.sorts,
                        limit=tl.limit,
                    ),
                )
            )
            _add_edge(q_id, exp_id, "in_explore", "same_explore", "explore_query")
            for gid in q_leaf_gids:
                _add_edge(q_id, gid, "grouping_link", "same_explore", "explore_query_fields")
            exp_q_list.append((q_id, ref_in_q))
            for f_ref in sorted(ref_in_q):
                if f_ref in exp_fields_by_name:
                    _add_edge(exp_fields_by_name[f_ref].id, q_id, "used_in_query", "same_explore", "explore_query_field")
        queries_by_explore[exp_id] = exp_q_list

    for group in measures_by_target.values():
        for (fe_a, ta, fa), (fe_b, tb, fb) in combinations(group, 2):
            m_scope: Literal["same_explore", "cross_explore"] = "same_explore" if fe_a.explore_id == fe_b.explore_id else "cross_explore"
            ltype, reason = (
                ("similar_measure", "same_resolved_target_different_measure_type")
                if ta != tb
                else ("filtered_measure", "same_resolved_target_and_measure_type")
                if fa != fb
                else ("equivalent_measure", "same_resolved_target_type_and_filters")
            )
            _add_edge(fe_a.id, fe_b.id, ltype, m_scope, reason, symmetric=True)

    for primaries in dg_primary_by_orig.values():
        for fe_a, fe_b in combinations(primaries, 2):
            if fe_a.explore_id != fe_b.explore_id:
                _add_edge(fe_a.id, fe_b.id, "dimension_group", "cross_explore", "same_underlying_dimension_group", symmetric=True)

    pair_groupings: dict[tuple[str, str], set[str]] = {}
    for gid, grouping in groupings_by_id.items():
        members = grouping_members.get(gid, [])
        all_canon = sorted({m.canonical_field for m in members})
        by_exp: dict[str, list[FieldEntity]] = {}
        for m in members:
            by_exp.setdefault(m.explore_id, []).append(m)
        for exp_id, exp_members in sorted(by_exp.items()):
            ems = sorted(exp_members, key=lambda x: x.name)
            f_names = [m.name for m in ems]
            f_set = set(f_names)
            present_canon = {m.canonical_field for m in ems}
            selectable = [m.name for m in ems if m.category in ("dimension", "measure")]
            vis_selectable = [m.name for m in ems if m.category in ("dimension", "measure") and not m.hidden]
            grouping.explores[exp_id] = GroupingExploreProjection(
                explore_id=exp_id,
                fields=f_names,
                aliased_fields={m.canonical_field: m.name for m in ems if m.view != m.original_view},
                hidden_fields=[m.name for m in ems if m.hidden],
                missing_fields=[cf for cf in all_canon if cf not in present_canon],
                explore_url=_build_explore_url(ems[0].model, ems[0].explore, fields=vis_selectable or selectable),
                explore_query_ids=sorted(q_id for q_id, qf in queries_by_explore.get(exp_id, ()) if qf & f_set),
            )
        for fe_a, fe_b in combinations(members, 2):
            p_key = (fe_a.id, fe_b.id) if fe_a.id <= fe_b.id else (fe_b.id, fe_a.id)
            pair_groupings.setdefault(p_key, set()).add(gid)

    for (aid, bid), gids in pair_groupings.items():
        shared = sorted(gids, key=lambda g: (groupings_by_id[g].depth, g))
        p_scope: Literal["same_explore", "cross_explore"] = (
            "same_explore" if field_by_id[aid].explore_id == field_by_id[bid].explore_id else "cross_explore"
        )
        _add_edge(aid, bid, "grouping_peer", p_scope, "shared_grouping", shared_groupings=shared, depth=groupings_by_id[shared[-1]].depth, symmetric=True)

    sorted_groupings = sorted(groupings_by_id.values(), key=lambda g: (g.depth, g.id))
    return LookmlLinksResult(
        entities=LookmlLinksEntities(
            groupings=sorted_groupings,
            explores=explore_entities,
            explore_queries=query_entities,
            fields=field_entities,
        ),
        links=[
            e
            for e in raw_links
            if not (no_direct_links and e.link_type in DIRECT_LINK_TYPES)
            and (inc_types is None or e.link_type in inc_types)
            and e.link_type not in exc_types
        ],
    )


def parse_lookml_to_links(
    path: Path | str | None = None,
    file: Path | str | None = None,
    lookml: str | None = None,
    *,
    model: str | None = None,
    explore: str | None = None,
    exclude_hidden: bool = False,
    project: LookmlProject | None = None,
    manifest: Path | str | None = None,
    constants: dict[str, str] | None = None,
    tag_prefixes: Sequence[str] = DEFAULT_TAG_PREFIXES,
    time_tag_prefix: str = DEFAULT_TIME_TAG_PREFIX,
    no_direct_links: bool = False,
    include_link_types: Sequence[str] | None = None,
    exclude_link_types: Sequence[str] | None = None,
    include_data_dictionary: bool = False,
    data_dictionary_id: str = DEFAULT_DATA_DICTIONARY_ID,
    project_name: str | None = None,
) -> LookmlLinksResult:
    """Parse LookML via `parse_lookml_to_api` and build Knowledge-Catalog-ready entities & links."""
    proj = (
        project.with_defaults()
        if project is not None
        else parse_lookml(path=path, file=file, lookml=lookml, manifest=manifest, constants=constants).apply_defaults()
    )
    api_res = parse_lookml_to_api(project=proj, model=model, explore=explore, exclude_hidden=exclude_hidden)
    return build_lookml_links(
        api_res,
        project=proj,
        tag_prefixes=tag_prefixes,
        time_tag_prefix=time_tag_prefix,
        no_direct_links=no_direct_links,
        include_link_types=include_link_types,
        exclude_link_types=exclude_link_types,
        include_data_dictionary=include_data_dictionary,
        data_dictionary_id=data_dictionary_id,
        project_name=project_name,
    )
