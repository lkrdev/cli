import re
from collections.abc import Mapping, Sequence
from itertools import pairwise
from pathlib import Path
from urllib.parse import quote

import sqlglot
from pydantic import BaseModel
from sqlglot import exp
from sqlglot.errors import SqlglotError

from lkr.parse.constants import (
    _DAYS,
    BUILTIN_MAP_LAYERS,
    DEFAULT_ENUMS,
    DISTANCE_UNIT_FORMATS,
    ENUM_FILL_TYPES,
    LOWERCASE_TITLE_WORDS,
    NON_NUMERIC_MEASURE_TYPES,
    NUMERIC_DIMENSION_TYPES,
    RANGE_FILL_TYPES,
    SUGGESTABLE_TYPES,
    TIMEFRAME_INTERVALS,
    VALUE_FORMAT_MAP,
)
from lkr.parse.dag import (
    _as_list,
    _build_chain,
    _chain_root_pos,
    _collect_declarations,
    _expand_field_tokens,
    _extract_lookml_refs,
    _is_field_allowed_by_spec,
    _qualify_field_ref,
    _resolve_explore_base,
)
from lkr.parse.lookml import (
    DEFAULT_DURATION_INTERVALS,
    DEFAULT_TIMEFRAMES,
    LookmlAllowedValue,
    LookmlCaseWhen,
    LookmlDimension,
    LookmlDimensionGroup,
    LookmlExplore,
    LookmlFieldProperties,
    LookmlFilter,
    LookmlJoin,
    LookmlMapLayer,
    LookmlMeasure,
    LookmlModel,
    LookmlNamedValueFormat,
    LookmlParameter,
    LookmlProject,
    LookmlTest,
    LookmlTestAssert,
    LookmlView,
    _default_table_sql,
    parse_lookml,
)
from lkr.parse.types import (
    ApiLookmlModel,
    ApiLookmlModelExplore,
    ApiLookmlModelExploreAlias,
    ApiLookmlModelExploreField,
    ApiLookmlModelExploreFieldEnumeration,
    ApiLookmlModelExploreFieldMapLayer,
    ApiLookmlModelExploreFieldMeasureFilters,
    ApiLookmlModelExploreFieldset,
    ApiLookmlModelExploreFieldSqlCase,
    ApiLookmlModelExploreFieldTimeInterval,
    ApiLookmlModelExploreJoins,
    ApiLookmlModelExploreSet,
    ApiLookmlModelExploreTurtleLook,
    ApiLookmlModelNavExplore,
    LookmlToApiResult,
)

__all__ = [
    "ApiLookmlModel",
    "ApiLookmlModelExplore",
    "ApiLookmlModelExploreAlias",
    "ApiLookmlModelExploreField",
    "ApiLookmlModelExploreFieldEnumeration",
    "ApiLookmlModelExploreFieldMapLayer",
    "ApiLookmlModelExploreFieldMeasureFilters",
    "ApiLookmlModelExploreFieldSqlCase",
    "ApiLookmlModelExploreFieldTimeInterval",
    "ApiLookmlModelExploreFieldset",
    "ApiLookmlModelExploreJoins",
    "ApiLookmlModelExploreSet",
    "ApiLookmlModelExploreTurtleLook",
    "ApiLookmlModelNavExplore",
    "LookmlToApiResult",
    "lookml_to_all_lookml_models",
    "lookml_to_lookml_model_explore",
    "parse_lookml_to_api",
]


def _titleize(name: str) -> str:
    words = name.replace("_", " ").split(" ")
    out: list[str] = []
    for i, w in enumerate(words):
        low = w.lower()
        if i > 0 and low in LOWERCASE_TITLE_WORDS:
            out.append(low)
        elif low == "id":
            out.append("ID")
        else:
            out.append(w.capitalize())
    return " ".join(out)


def _lookml_link(project_name: str | None, file_path: str, line: int) -> str | None:
    if not file_path:
        return None
    proj = project_name or ""
    encoded = quote(file_path, safe="")
    return f"/projects/{proj}/files/{encoded}?line={line}"


def _resolve_project_name(project: LookmlProject) -> str | None:
    if project.manifest and project.manifest.project_name:
        return project.manifest.project_name
    if (
        isinstance(project.file, BaseModel)
        and isinstance(project.file.manifest, BaseModel)
        and project.file.manifest.project_name
    ):
        return project.file.manifest.project_name
    return None


def _ordered_model_explore_names(
    model_name: str,
    model_obj: LookmlModel,
    project: LookmlProject,
) -> list[str]:
    assembled = list((model_obj.explore or {}).keys())
    if not isinstance(project.file, BaseModel) or not isinstance(
        project.file.model, dict
    ):
        return assembled
    raw_model = project.file.model.get(model_name)
    own_keys = set(
        (raw_model.explore or {}).keys()
        if isinstance(raw_model, (LookmlModel, BaseModel))
        and getattr(raw_model, "explore", None)
        else ()
    )
    own = [k for k in assembled if k in own_keys]
    included = [k for k in reversed(assembled) if k not in own_keys]
    return [*included, *own]


def _extract_measure_filters(
    raw_filters: object,
    default_alias: str,
) -> list[ApiLookmlModelExploreFieldMeasureFilters] | None:
    if not raw_filters:
        return None
    out: list[ApiLookmlModelExploreFieldMeasureFilters] = []
    for item in raw_filters if isinstance(raw_filters, list) else [raw_filters]:
        d = item.model_dump(exclude_none=True) if isinstance(item, BaseModel) else item
        if not isinstance(d, dict):
            continue
        pairs = (
            [(d["field"], d["value"])]
            if "field" in d and "value" in d
            else [(k, v) for k, v in d.items() if not k.startswith("$")]
        )
        for k, v in pairs:
            fk = k[0] if isinstance(k, list) and k else k
            fv = v[0] if isinstance(v, list) and v else v
            out.append(
                ApiLookmlModelExploreFieldMeasureFilters(
                    field=_qualify_field_ref(str(fk), default_alias),
                    condition=str(fv),
                )
            )
    return out or None


def _build_tier_metadata(
    dim: LookmlDimension | LookmlMeasure,
) -> tuple[
    list[str] | None,
    list[ApiLookmlModelExploreFieldEnumeration] | None,
    list[ApiLookmlModelExploreFieldSqlCase] | None,
    str | None,
]:
    if dim.case is not None:
        whens = (
            dim.case.when
            if isinstance(dim.case.when, list)
            else ([dim.case.when] if dim.case.when else [])
        )
        raw_cases = [
            (w.label or "", (w.sql or "").lstrip(" "))
            for w in whens
            if isinstance(w, LookmlCaseWhen)
        ]
        if not raw_cases:
            return None, None, None, None
        else_val = str(dim.case.else_) if isinstance(dim.case.else_, str) else None
    else:
        raw_tiers = (
            getattr(dim, "tiers", None)
            or getattr(dim, "bins", None)
            or getattr(dim, "tier", None)
        )
        if not isinstance(raw_tiers, list) or not raw_tiers:
            return None, None, None, None
        try:
            nums = [float(x) for x in raw_tiers]
        except ValueError:
            return None, None, None, None
        style = (dim.style or "classic").lower()
        sql_expr = (dim.sql or f"${{TABLE}}.{dim.name_}").lstrip(" ")

        if style == "integer":
            ints = [int(x) for x in nums]
            raw_cases = [
                (f"Below {ints[0]}", f"{sql_expr} < {ints[0]}"),
                *(
                    (f"{lo}", f"{sql_expr} = {lo}")
                    if hi - lo == 1
                    else (
                        f"{lo} to {hi - 1}",
                        f"{sql_expr} >= {lo} AND {sql_expr} < {hi}",
                    )
                    for lo, hi in pairwise(ints)
                ),
                (f"{ints[-1]} or Above", f"{sql_expr} >= {ints[-1]}"),
            ]
            else_val = "Undefined"
        elif style == "relational":
            raw_cases = [
                (f"< {nums[0]}", f"{sql_expr} < {nums[0]}"),
                *(
                    (
                        f">= {lo} and < {hi}",
                        f"{sql_expr} >= {lo} AND {sql_expr} < {hi}",
                    )
                    for lo, hi in pairwise(nums)
                ),
                (f">= {nums[-1]}", f"{sql_expr} >= {nums[-1]}"),
            ]
            else_val = "Undefined"
        else:
            raw_cases = [
                (f"(-inf,{nums[0]})", f"{sql_expr} < {nums[0]}"),
                *(
                    (f"[{lo},{hi})", f"{sql_expr} >= {lo} AND {sql_expr} < {hi}")
                    for lo, hi in pairwise(nums)
                ),
                (f"[{nums[-1]},inf)", f"{sql_expr} >= {nums[-1]}"),
            ]
            if style == "classic":
                raw_cases = [(f"T{i:02d} {v}", c) for i, (v, c) in enumerate(raw_cases)]
                else_val = "TXX Undefined"
            else:
                else_val = "Undefined"

    cases = [
        *[
            ApiLookmlModelExploreFieldSqlCase(value=v, condition=c)
            for v, c in raw_cases
        ],
        *(
            [ApiLookmlModelExploreFieldSqlCase(value=else_val, condition="else")]
            if else_val is not None
            else []
        ),
    ]
    when_lines = [f"WHEN {c} THEN '{v}'" for v, c in raw_cases]
    else_part = f"ELSE '{else_val}'" if else_val is not None else ""
    tier_sql = "CASE\n" + "\n".join([*when_lines, else_part, "END"])
    suggestions = [c.value for c in cases]
    enums = [
        ApiLookmlModelExploreFieldEnumeration(label=c.value, value=c.value)
        for c in cases
    ]
    return suggestions, enums, cases, tier_sql


def _user_attribute_filter_types(category: str, ftype: str) -> list[str]:
    if category == "measure":
        if ftype in (
            "list",
            "percent_of_total",
            "percent_of_previous",
            "running_total",
        ):
            return []
        if ftype not in NON_NUMERIC_MEASURE_TYPES and (
            not ftype.startswith("date_") or ftype in NUMERIC_DIMENSION_TYPES
        ):
            return ["number", "advanced_filter_number"]
    if ftype in ("date_raw", "location"):
        return []
    if ftype in NUMERIC_DIMENSION_TYPES:
        return ["number", "advanced_filter_number"]
    if ftype in TIMEFRAME_INTERVALS:
        return ["datetime", "advanced_filter_datetime"]
    return ["string", "advanced_filter_string"]


def _resolve_field_source(
    chain: Sequence[tuple[str, LookmlView | LookmlExplore, dict[str, object]]],
    ftype: str,
    fname: str,
    fallback_file: str,
    fallback_line: int,
) -> tuple[int, int, str, int]:
    src_file = fallback_file
    src_line = fallback_line
    first_idx = 0
    first_line = fallback_line
    found = False
    for idx, (fpath, _, p_dict) in enumerate(chain):
        type_pos = p_dict.get(ftype, {})
        if isinstance(type_pos, dict) and fname in type_pos:
            f_pos = type_pos[fname]
            if isinstance(f_pos, dict) and "$p" in f_pos:
                raw_p = f_pos["$p"]
                if isinstance(raw_p, (list, tuple)) and raw_p:
                    src_file = fpath
                    src_line = int(raw_p[0]) + 1
                    if not found:
                        first_idx = idx
                        first_line = src_line
                        found = True
    return first_idx, first_line, src_file, src_line


def _find_primary_key_sql(view_obj: LookmlView, view_alias: str) -> str:
    for dname, dobj in (view_obj.dimension or {}).items():
        if dobj.primary_key:
            raw_sql = (dobj.sql or _default_table_sql(dname)).lstrip(" ")
            return re.sub(r"\$\{\s*TABLE\s*\}\.", f"{view_alias}.", raw_sql)
    return f"{view_alias}.id"


def _build_field(
    *,
    category: str,
    ftype: str,
    name: str,
    label: str,
    label_short: str,
    view_alias: str,
    view_label: str,
    original_view: str,
    explore_name: str,
    project_name: str | None,
    source_file: str,
    source_line: int,
    description: str | None = None,
    hidden: bool = False,
    primary_key: bool = False,
    sql: str | None = None,
    value_format: str | None = None,
    value_format_name: str | None = None,
    synonyms: list[str] | None = None,
    tags: list[str] | None = None,
    dimension_group: str | None = None,
    field_group_label: str | None = None,
    field_group_variant: str | None = None,
    map_layer_name: str | None = None,
    enumerations: list[ApiLookmlModelExploreFieldEnumeration] | None = None,
    suggestions: list[str] | None = None,
    sql_case: list[ApiLookmlModelExploreFieldSqlCase] | None = None,
    sql_distinct_key: str | None = None,
    required_joins: list[str] | None = None,
    required_fields: list[str] | None = None,
    filters: list[ApiLookmlModelExploreFieldMeasureFilters] | None = None,
    period_over_period_params: dict[str, object] | None = None,
    default_filter_value: str | None = None,
    has_allowed_values: bool = False,
    label_from_parameter: str | None = None,
    allow_fill: bool | None = None,
    can_filter_override: bool | None = None,
    suggestable_override: bool | None = None,
    suggest_dimension_override: str | None = None,
    suggest_explore_override: str | None = None,
    fiscal_month_offset: int = 0,
    week_start_day: str = "monday",
    model_named_value_formats: dict[str, LookmlNamedValueFormat] | None = None,
    model_map_layers: dict[str, LookmlMapLayer] | None = None,
) -> ApiLookmlModelExploreField:
    is_num = (
        category == "measure"
        and ftype not in NON_NUMERIC_MEASURE_TYPES
        and (not ftype.startswith("date_") or ftype in NUMERIC_DIMENSION_TYPES)
    ) or ftype in NUMERIC_DIMENSION_TYPES
    align = "right" if is_num else "left"
    sortable = not (category == "measure" and ftype == "list")
    default_can_filter = ftype not in (
        "date_raw",
        "list",
        "percent_of_total",
        "percent_of_previous",
        "running_total",
    )
    can_filter = (
        can_filter_override if can_filter_override is not None else default_can_filter
    )
    requires_refresh_on_sort = ftype in ("percent_of_previous", "running_total")
    fill_style = (
        None
        if allow_fill is False
        else (
            "range"
            if ftype in RANGE_FILL_TYPES
            else ("enumeration" if ftype in ENUM_FILL_TYPES or sql_case else None)
        )
    )
    ti_raw = TIMEFRAME_INTERVALS.get(ftype)
    time_interval = ApiLookmlModelExploreFieldTimeInterval(**ti_raw) if ti_raw else None
    is_timeframe = time_interval is not None
    is_fiscal = ftype.startswith("date_fiscal_")
    can_time_filter = category == "dimension" and bool(
        ti_raw
        and ti_raw["name"] in ("hour", "minute", "second", "millisecond", "microsecond")
    )

    eff_vfn = value_format_name
    nvf = (model_named_value_formats or {}).get(eff_vfn) if eff_vfn else None
    strict_vf = (
        bool(nvf.strict_value_format)
        if isinstance(nvf, LookmlNamedValueFormat)
        else False
    )
    eff_vf = (
        value_format
        or (nvf.value_format if isinstance(nvf, LookmlNamedValueFormat) else None)
        or (VALUE_FORMAT_MAP.get(eff_vfn) if eff_vfn else None)
        or (
            '#,##0"%"' if ftype in ("percent_of_total", "percent_of_previous") else None
        )
        or ("0" if ftype.startswith("duration_") else None)
    )

    eff_map_layer_key = map_layer_name or (
        "us_zipcode_tabulation_areas" if ftype == "zipcode" else None
    )
    custom_ml = (
        (model_map_layers or {}).get(eff_map_layer_key) if eff_map_layer_key else None
    )
    if isinstance(custom_ml, LookmlMapLayer) and eff_map_layer_key:
        map_layer = ApiLookmlModelExploreFieldMapLayer(
            extents_json_url=custom_ml.extents_json_url,
            feature_key=custom_ml.feature_key,
            format=custom_ml.format,
            max_zoom_level=custom_ml.max_zoom_level,
            min_zoom_level=custom_ml.min_zoom_level,
            name=eff_map_layer_key,
            projection=custom_ml.projection,
            property_key=custom_ml.property_key,
            property_label_key=custom_ml.property_label_key,
            url=custom_ml.url or custom_ml.file,
        )
    elif eff_map_layer_key and eff_map_layer_key in BUILTIN_MAP_LAYERS:
        map_layer = ApiLookmlModelExploreFieldMapLayer(
            **BUILTIN_MAP_LAYERS[eff_map_layer_key]
        )
    elif eff_map_layer_key:
        map_layer = ApiLookmlModelExploreFieldMapLayer(name=eff_map_layer_key)
    else:
        map_layer = None

    if enumerations is None and ftype in DEFAULT_ENUMS:
        if ftype in ("date_day_of_week", "date_day_of_week_index"):
            w_idx = next(
                (i for i, d in enumerate(_DAYS) if d.lower() == week_start_day), 0
            )
            rot_days = _DAYS[w_idx:] + _DAYS[:w_idx]
            enumerations = (
                [
                    ApiLookmlModelExploreFieldEnumeration(label=d, value=d)
                    for d in rot_days
                ]
                if ftype == "date_day_of_week"
                else [
                    ApiLookmlModelExploreFieldEnumeration(
                        label=f"{i} - {d}", value=str(i)
                    )
                    for i, d in enumerate(rot_days)
                ]
            )
        else:
            enumerations = [
                ApiLookmlModelExploreFieldEnumeration(**e) for e in DEFAULT_ENUMS[ftype]
            ]

    src_path = (
        f"{project_name}/{source_file}"
        if project_name and source_file
        else (source_file or None)
    )

    return ApiLookmlModelExploreField(
        align=align,
        can_filter=can_filter,
        category=category,
        default_filter_value=default_filter_value,
        description=description if description is not None else "",
        enumerations=enumerations,
        field_group_label=field_group_label,
        fill_style=fill_style,
        fiscal_month_offset=fiscal_month_offset,
        has_allowed_values=has_allowed_values,
        hidden=hidden,
        is_filter=category in ("filter", "parameter"),
        is_numeric=is_num,
        label=label,
        label_from_parameter=label_from_parameter,
        label_short=label_short,
        map_layer=map_layer,
        name=name,
        strict_value_format=strict_vf,
        requires_refresh_on_sort=requires_refresh_on_sort,
        sortable=sortable,
        suggestions=suggestions,
        synonyms=list(synonyms or []),
        tags=list(tags or []),
        type=ftype,
        user_attribute_filter_types=_user_attribute_filter_types(category, ftype),
        value_format=eff_vf,
        value_format_name=eff_vfn,
        view=view_alias,
        view_label=view_label,
        week_start_day=week_start_day,
        original_view=original_view,
        dimension_group=dimension_group,
        field_group_variant=field_group_variant,
        measure=category == "measure",
        parameter=category == "parameter",
        primary_key=primary_key,
        project_name=project_name,
        scope=name.split(".", 1)[0] if "." in name else view_alias,
        suggest_dimension=suggest_dimension_override or name,
        suggest_explore=suggest_explore_override or explore_name,
        suggestable=(
            suggestable_override
            if suggestable_override is not None
            else (
                bool(sql_case) or (ftype in SUGGESTABLE_TYPES and category != "measure")
            )
        ),
        is_fiscal=is_fiscal,
        is_timeframe=is_timeframe,
        can_time_filter=can_time_filter,
        time_interval=time_interval,
        lookml_link=_lookml_link(project_name, source_file, source_line),
        period_over_period_params=period_over_period_params,
        source_file=source_file or None,
        source_file_path=src_path,
        sql=sql.lstrip(" ") if isinstance(sql, str) else None,
        sql_case=sql_case,
        sql_distinct_key=sql_distinct_key.lstrip(" ") if isinstance(sql_distinct_key, str) else None,
        required_joins=list(required_joins) if required_joins else None,
        required_fields=list(required_fields) if required_fields else None,
        filters=filters,
    )


def _expand_view_for_explore(
    *,
    view_alias: str,
    original_view_name: str,
    view_obj: LookmlView,
    view_chain: list[tuple[str, LookmlView, dict[str, object]]],
    default_view_label: str,
    is_symmetric_join: bool,
    explore_name: str,
    explore_fields_spec: list[str] | None,
    join_fields_spec: list[str] | None,
    views_by_alias: dict[str, LookmlView],
    base_alias: str,
    project_name: str | None,
    model_obj: LookmlModel,
    exclude_hidden: bool = False,
) -> tuple[
    list[ApiLookmlModelExploreField],
    list[ApiLookmlModelExploreField],
    list[ApiLookmlModelExploreField],
    list[ApiLookmlModelExploreField],
    list[str],
    list[ApiLookmlModelExploreAlias],
]:
    dims: list[ApiLookmlModelExploreField] = []
    meas: list[ApiLookmlModelExploreField] = []
    filts: list[ApiLookmlModelExploreField] = []
    params: list[ApiLookmlModelExploreField] = []
    view_set_fields: list[str] = []
    aliases: list[ApiLookmlModelExploreAlias] = []

    fiscal_offset = (
        model_obj.fiscal_month_offset
        if model_obj.fiscal_month_offset is not None
        else 0
    )
    wk_start = (model_obj.week_start_day or "monday").lower()

    view_file, view_pos = _chain_root_pos(view_chain, original_view_name)
    view_line = int(view_pos[0]) + 1

    def _allowed(cands: set[str]) -> bool:
        return _is_field_allowed_by_spec(
            join_fields_spec, view_alias, cands, views_by_alias, view_alias
        ) and _is_field_allowed_by_spec(
            explore_fields_spec, view_alias, cands, views_by_alias, base_alias
        )

    def _record_aliases(
        raw: list[str] | str | None, full: str, pre: str = "", suf: str = ""
    ) -> None:
        aliases.extend(
            ApiLookmlModelExploreAlias(name=f"{pre}{a}{suf}", value=full)
            for a in (raw if isinstance(raw, list) else [raw])
            if a
        )

    decl_items: list[tuple[int, int, int, int, str, str, str, LookmlFieldProperties]] = []
    seq = 0
    field_dicts: tuple[tuple[str, Mapping[str, LookmlFieldProperties]], ...] = (
        ("dimension", view_obj.dimension or {}),
        ("dimension_group", view_obj.dimension_group or {}),
        ("measure", view_obj.measure or {}),
        ("filter", view_obj.filter if isinstance(view_obj.filter, dict) else {}),
        ("parameter", view_obj.parameter or {}),
    )
    for ftype, fdict in field_dicts:
        for fname, fobj in fdict.items():
            seq += 1
            c_idx, f_first_line, ffile, fline = _resolve_field_source(
                view_chain, ftype, fname, view_file, view_line
            )
            decl_items.append(
                (c_idx, f_first_line, seq, fline, ffile, ftype, fname, fobj)
            )

    decl_items.sort(key=lambda x: (x[0], x[1], x[2]))
    pk_sql = _find_primary_key_sql(view_obj, view_alias)

    for _, _, _, src_line, src_file, ftype, fname, fobj in decl_items:
        eff_view_label = getattr(fobj, "view_label", None) or default_view_label
        is_hidden = bool(
            fobj.hidden
            if getattr(fobj, "hidden", None) is not None
            else view_obj.fields_hidden_by_default
        )
        if exclude_hidden and is_hidden:
            continue
        raw_syn = getattr(fobj, "synonyms", None)
        f_synonyms = (
            [raw_syn]
            if isinstance(raw_syn, str)
            else (list(raw_syn) if isinstance(raw_syn, list) else None)
        )
        eff_sug_override = (
            fobj.suggestable
            if fobj.suggestable is not None
            else (False if view_obj.suggestions is False else None)
        )
        eff_sug_dim = (
            _qualify_field_ref(fobj.suggest_dimension, view_alias)
            if fobj.suggest_dimension
            else None
        )

        def _mk(
            *,
            category: str,
            ft: str,
            name: str,
            short: str,
            hidden: bool = is_hidden,
            sql: str | None = None,
            tags: list[str] | None = fobj.tags,
            synonyms: list[str] | None = f_synonyms,
            primary_key: bool = False,
            value_format: str | None = None,
            value_format_name: str | None = None,
            dimension_group: str | None = None,
            field_group_label: str | None = None,
            field_group_variant: str | None = None,
            map_layer_name: str | None = None,
            enumerations: list[ApiLookmlModelExploreFieldEnumeration] | None = None,
            suggestions: list[str] | None = None,
            sql_case: list[ApiLookmlModelExploreFieldSqlCase] | None = None,
            filters: list[ApiLookmlModelExploreFieldMeasureFilters] | None = None,
            period_over_period_params: dict[str, object] | None = None,
            default_filter_value: str | None = None,
            has_allowed_values: bool = False,
            can_filter_override: bool | None = None,
            _eff_view_label: str = eff_view_label,
            _src_file: str = src_file,
            _src_line: int = src_line,
            _fobj: LookmlFieldProperties = fobj,
            _eff_sug_override: bool | None = eff_sug_override,
            _eff_sug_dim: str | None = eff_sug_dim,
        ) -> ApiLookmlModelExploreField:
            return _build_field(
                category=category,
                ftype=ft,
                name=name,
                label=f"{_eff_view_label} {short}",
                label_short=short,
                view_alias=view_alias,
                view_label=_eff_view_label,
                original_view=original_view_name,
                explore_name=explore_name,
                project_name=project_name,
                source_file=_src_file,
                source_line=_src_line,
                description=_fobj.description,
                hidden=hidden,
                primary_key=primary_key,
                sql=sql,
                sql_distinct_key=_fobj.sql_distinct_key,
                required_joins=list(_fobj.required_joins) if _fobj.required_joins else None,
                required_fields=list(_fobj.required_fields) if _fobj.required_fields else None,
                value_format=value_format,
                value_format_name=value_format_name,
                synonyms=synonyms,
                tags=tags,
                dimension_group=dimension_group,
                field_group_label=field_group_label,
                field_group_variant=field_group_variant,
                map_layer_name=map_layer_name,
                enumerations=enumerations,
                suggestions=suggestions,
                sql_case=sql_case,
                filters=filters,
                period_over_period_params=period_over_period_params,
                default_filter_value=default_filter_value,
                has_allowed_values=has_allowed_values,
                label_from_parameter=_fobj.label_from_parameter,
                allow_fill=_fobj.allow_fill,
                can_filter_override=can_filter_override,
                suggestable_override=_eff_sug_override,
                suggest_dimension_override=_eff_sug_dim,
                suggest_explore_override=_fobj.suggest_explore,
                fiscal_month_offset=fiscal_offset,
                week_start_day=wk_start,
                model_named_value_formats=model_obj.named_value_format,
                model_map_layers=model_obj.map_layer,
            )

        if ftype == "dimension" and isinstance(fobj, LookmlDimension):
            if not _allowed({fname.lower()}):
                continue
            full_name = _qualify_field_ref(fname, view_alias)
            _record_aliases(fobj.alias, full_name)
            dim_type = (
                "tier" if fobj.type in ("tier", "bin") else (fobj.type or "string")
            )
            base_short = fobj.label or _titleize(fname.split(".", 1)[-1])
            if dim_type == "yesno":
                base_short = f"{base_short} (Yes / No)"

            if dim_type == "location":
                lat = (fobj.sql_latitude or "").lstrip(" ")
                lon = (fobj.sql_longitude or "").lstrip(" ")
                dims.append(
                    _mk(
                        category="dimension",
                        ft="location",
                        name=full_name,
                        short=base_short,
                        primary_key=bool(fobj.primary_key),
                        sql=f"Latitude:\n{lat}\n\nLongitude:\n{lon}",
                        value_format=fobj.value_format,
                        value_format_name=fobj.value_format_name,
                        field_group_label=fobj.group_label,
                        field_group_variant=fobj.group_item_label or base_short,
                        map_layer_name=fobj.map_layer_name,
                    )
                )
                if exclude_hidden:
                    view_set_fields.append(full_name)
                else:
                    view_set_fields.extend(
                        [
                            full_name,
                            f"{full_name}_bin_level",
                            f"{full_name}_latitude_min",
                            f"{full_name}_latitude_max",
                            f"{full_name}_longitude_min",
                            f"{full_name}_longitude_max",
                        ]
                    )
                    for suffix, m_type in (
                        ("latitude_min", "min"),
                        ("latitude_max", "max"),
                        ("longitude_min", "min"),
                        ("longitude_max", "max"),
                    ):
                        m_fname = f"{fname}_{suffix}"
                        m_full = _qualify_field_ref(m_fname, view_alias)
                        m_short = fobj.label or _titleize(m_fname.split(".", 1)[-1])
                        meas.append(
                            _mk(
                                category="measure",
                                ft=m_type,
                                name=m_full,
                                short=m_short,
                                hidden=True,
                                sql=m_full,
                                tags=None,
                                synonyms=None,
                                field_group_variant=m_short,
                            )
                        )
            else:
                sug, enums, cases, tier_sql = (
                    _build_tier_metadata(fobj)
                    if dim_type == "tier" or fobj.case is not None
                    else (
                        fobj.suggestions
                        if isinstance(fobj.suggestions, list)
                        else None,
                        None,
                        None,
                        None,
                    )
                )
                if tier_sql is not None:
                    eff_dim_sql = tier_sql
                elif dim_type.startswith("duration_") and (
                    fobj.sql_start is not None
                    or fobj.sql_end is not None
                    or fobj.sql is None
                ):
                    eff_dim_sql = (
                        f"Start:\n{(fobj.sql_start or '').lstrip(' ')}\n\n"
                        f"End:\n{(fobj.sql_end or '').lstrip(' ')}"
                    )
                elif fobj._sql_defaulted or fobj.sql is None:
                    eff_dim_sql = re.sub(
                        r"^\$\{\s*TABLE\s*\}\.",
                        f"{view_alias}.",
                        fobj.sql or _default_table_sql(fname),
                    )
                else:
                    eff_dim_sql = fobj.sql
                eff_vf = fobj.value_format or (
                    DISTANCE_UNIT_FORMATS.get(fobj.units)
                    if dim_type == "distance" and fobj.units
                    else None
                )
                dims.append(
                    _mk(
                        category="dimension",
                        ft=dim_type,
                        name=full_name,
                        short=base_short,
                        primary_key=bool(fobj.primary_key),
                        sql=eff_dim_sql,
                        value_format=eff_vf,
                        value_format_name=fobj.value_format_name,
                        field_group_label=fobj.group_label,
                        field_group_variant=fobj.group_item_label or base_short,
                        map_layer_name=fobj.map_layer_name,
                        enumerations=enums,
                        suggestions=sug,
                        sql_case=cases,
                        can_filter_override=fobj.can_filter,
                    )
                )
                view_set_fields.append(full_name)
                if dim_type == "tier" or (
                    fobj.case is not None and not fobj.alpha_sort
                ):
                    view_set_fields.append(f"{full_name}__sort_")

        elif ftype == "dimension_group" and isinstance(fobj, LookmlDimensionGroup):
            dg_type = fobj.type or "time"
            if dg_type == "duration":
                ivs = [
                    iv.removesuffix("s")
                    for iv in (fobj.intervals or DEFAULT_DURATION_INTERVALS)
                ]
                if not _allowed(
                    {fname.lower()} | {f"{iv}s_{fname}".lower() for iv in ivs}
                ):
                    continue
                dg_id = _qualify_field_ref(fname, view_alias)
                base_dg_title = fobj.label or _titleize(fname.split(".", 1)[-1])
                fg_label = fobj.group_label or f"Duration {base_dg_title}"
                dg_sql = (
                    f"Start:\n{(fobj.sql_start or '').lstrip(' ')}\n\n"
                    f"End:\n{(fobj.sql_end or '').lstrip(' ')}"
                )
                for iv in ivs:
                    tf_fname = f"{iv}s_{fname}"
                    if not _allowed({fname.lower(), tf_fname.lower()}):
                        continue
                    full_name = _qualify_field_ref(tf_fname, view_alias)
                    _record_aliases(fobj.alias, full_name, pre=f"{iv}s_")
                    tf_variant = _titleize(f"{iv}s")
                    dims.append(
                        _mk(
                            category="dimension",
                            ft=f"duration_{iv}",
                            name=full_name,
                            short=f"{tf_variant} {base_dg_title}",
                            hidden=is_hidden,
                            sql=dg_sql,
                            value_format=fobj.value_format,
                            value_format_name=fobj.value_format_name,
                            dimension_group=dg_id,
                            field_group_label=fg_label,
                            field_group_variant=tf_variant,
                            map_layer_name=fobj.map_layer_name,
                            can_filter_override=fobj.can_filter,
                        )
                    )
                    view_set_fields.append(full_name)
                continue

            tfs = list(fobj.timeframes or DEFAULT_TIMEFRAMES)
            if not _allowed(
                {fname.lower()}
                | {(fname if tf == "yesno" else f"{fname}_{tf}").lower() for tf in tfs}
            ):
                continue
            dg_id = _qualify_field_ref(fname, view_alias)
            base_dg_title = _titleize(fname.split(".", 1)[-1])
            fg_label = (
                fobj.group_label
                or fobj.label
                or (f"{base_dg_title} Date" if dg_type == "time" else base_dg_title)
            )
            for tf in tfs:
                if exclude_hidden and tf == "raw":
                    continue
                tf_fname = fname if tf == "yesno" else f"{fname}_{tf}"
                if not _allowed({fname.lower(), tf_fname.lower()}):
                    continue
                full_name = _qualify_field_ref(tf_fname, view_alias)
                _record_aliases(
                    fobj.alias, full_name, suf="" if tf == "yesno" else f"_{tf}"
                )
                tf_variant = "Yes / No" if tf == "yesno" else _titleize(tf)
                short_lbl = fobj.label or (
                    f"{base_dg_title} (Yes / No)"
                    if tf == "yesno"
                    else f"{base_dg_title} {tf_variant}"
                )
                tf_type = (
                    "yesno"
                    if tf == "yesno"
                    else (f"date_{tf}" if dg_type == "time" else f"{dg_type}_{tf}")
                )
                dims.append(
                    _mk(
                        category="dimension",
                        ft=tf_type,
                        name=full_name,
                        short=short_lbl,
                        hidden=is_hidden or tf == "raw",
                        sql=fobj.sql or _default_table_sql(fname),
                        value_format=fobj.value_format,
                        value_format_name=fobj.value_format_name,
                        dimension_group=dg_id,
                        field_group_label=fg_label,
                        field_group_variant=tf_variant,
                        map_layer_name=fobj.map_layer_name,
                        can_filter_override=fobj.can_filter,
                    )
                )
                view_set_fields.append(full_name)
                if tf == "day_of_week" and "day_of_week_index" not in tfs:
                    view_set_fields.append(
                        _qualify_field_ref(f"{fname}_day_of_week_index", view_alias)
                    )

        elif ftype == "measure" and isinstance(fobj, LookmlMeasure):
            raw_mtype = fobj.type or "string"
            if raw_mtype == "time":
                tfs = list(fobj.timeframes or DEFAULT_TIMEFRAMES)
                if not _allowed(
                    {fname.lower()}
                    | {
                        (fname if tf == "yesno" else f"{fname}_{tf}").lower()
                        for tf in tfs
                    }
                ):
                    continue
                base_m_title = _titleize(fname.split(".", 1)[-1])
                fg_label = fobj.group_label or fobj.label or f"{base_m_title} Date"
                m_filters = _extract_measure_filters(fobj.filters, view_alias)
                for tf in tfs:
                    if exclude_hidden and tf == "raw":
                        continue
                    tf_fname = fname if tf == "yesno" else f"{fname}_{tf}"
                    if not _allowed({fname.lower(), tf_fname.lower()}):
                        continue
                    m_full = _qualify_field_ref(tf_fname, view_alias)
                    _record_aliases(
                        fobj.alias, m_full, suf="" if tf == "yesno" else f"_{tf}"
                    )
                    tf_variant = "Yes / No" if tf == "yesno" else _titleize(tf)
                    short_lbl = fobj.label or (
                        f"{base_m_title} (Yes / No)"
                        if tf == "yesno"
                        else f"{base_m_title} {tf_variant}"
                    )
                    tf_type = "yesno" if tf == "yesno" else f"date_{tf}"
                    meas.append(
                        _mk(
                            category="measure",
                            ft=tf_type,
                            name=m_full,
                            short=short_lbl,
                            hidden=is_hidden or tf == "raw",
                            sql=fobj.sql or _default_table_sql(fname),
                            value_format=fobj.value_format,
                            value_format_name=fobj.value_format_name,
                            field_group_label=fg_label,
                            field_group_variant=tf_variant,
                            map_layer_name=fobj.map_layer_name,
                            filters=m_filters,
                            can_filter_override=fobj.can_filter,
                        )
                    )
                    view_set_fields.append(m_full)
                    if tf == "day_of_week" and "day_of_week_index" not in tfs:
                        view_set_fields.append(
                            _qualify_field_ref(f"{fname}_day_of_week_index", view_alias)
                        )
                continue

            if not _allowed({fname.lower()}):
                continue
            full_name = _qualify_field_ref(fname, view_alias)
            _record_aliases(fobj.alias, full_name)
            m_sug, m_enums, m_cases, m_tier_sql = (
                _build_tier_metadata(fobj)
                if fobj.case is not None
                else (
                    fobj.suggestions if isinstance(fobj.suggestions, list) else None,
                    None,
                    None,
                    None,
                )
            )
            eff_mtype = raw_mtype
            eff_sql = m_tier_sql if m_tier_sql is not None else fobj.sql
            if raw_mtype == "count" and is_symmetric_join:
                eff_mtype, eff_sql = "count_distinct", pk_sql
            elif is_symmetric_join and raw_mtype in (
                "sum",
                "average",
                "median",
                "percentile",
            ):
                eff_mtype = f"{raw_mtype}_distinct"
            elif raw_mtype == "list" and fobj.list_field:
                eff_sql = f"${{{fobj.list_field}::string}}"

            base_short = fobj.label or _titleize(fname.split(".", 1)[-1])
            if eff_mtype == "yesno":
                base_short = f"{base_short} (Yes / No)"
            pop_params: dict[str, object] | None = None
            if raw_mtype == "period_over_period":
                pop_params = {
                    k: v
                    for k, v in {
                        "based_on": _qualify_field_ref(fobj.based_on, view_alias) if fobj.based_on else None,
                        "based_on_time": _qualify_field_ref(fobj.based_on_time, view_alias) if fobj.based_on_time else None,
                        "period": fobj.period,
                        "kind": fobj.kind,
                        "value_to_date": fobj.value_to_date,
                    }.items()
                    if v is not None
                } or None

            meas.append(
                _mk(
                    category="measure",
                    ft=eff_mtype,
                    name=full_name,
                    short=base_short,
                    sql=eff_sql,
                    value_format=fobj.value_format,
                    value_format_name=fobj.value_format_name,
                    field_group_label=fobj.group_label,
                    field_group_variant=fobj.group_item_label or base_short,
                    map_layer_name=fobj.map_layer_name,
                    enumerations=m_enums,
                    suggestions=m_sug,
                    sql_case=m_cases,
                    filters=_extract_measure_filters(fobj.filters, view_alias),
                    period_over_period_params=pop_params,
                    can_filter_override=fobj.can_filter,
                )
            )
            view_set_fields.append(full_name)
            if fobj.case is not None and not fobj.alpha_sort:
                view_set_fields.append(f"{full_name}__sort_")

        elif ftype in ("filter", "parameter") and isinstance(
            fobj, (LookmlFilter, LookmlParameter)
        ):
            if not _allowed({fname.lower()}):
                continue
            full_name = _qualify_field_ref(fname, view_alias)
            _record_aliases(fobj.alias, full_name)
            base_short = fobj.label or _titleize(fname.split(".", 1)[-1])
            ptype = fobj.type or "string"
            esc = (
                (lambda v: v.replace("_", "^_"))
                if ptype in ("string", "unquoted")
                else (lambda v: v)
            )
            raw_avs = (
                fobj.allowed_value
                if isinstance(fobj, LookmlParameter)
                and isinstance(fobj.allowed_value, list)
                else (
                    [fobj.allowed_value]
                    if isinstance(fobj, LookmlParameter) and fobj.allowed_value
                    else []
                )
            )
            p_enums = [
                ApiLookmlModelExploreFieldEnumeration(
                    label=av.label if av.label is not None else av.value,
                    value=esc(av.value),
                )
                for av in raw_avs
                if isinstance(av, LookmlAllowedValue) and av.value is not None
            ]
            def_val = (
                esc(fobj.default_value) if fobj.default_value is not None else None
            )
            (filts if ftype == "filter" else params).append(
                _mk(
                    category=ftype,
                    ft=ptype,
                    name=full_name,
                    short=base_short,
                    sql=fobj.sql if isinstance(fobj, LookmlParameter) else None,
                    field_group_label=fobj.group_label,
                    field_group_variant=fobj.group_item_label or base_short,
                    default_filter_value=def_val,
                    has_allowed_values=bool(p_enums),
                    enumerations=p_enums or None,
                    suggestions=(
                        fobj.suggestions if isinstance(fobj.suggestions, list) else None
                    ),
                )
            )
            view_set_fields.append(full_name)

    return dims, meas, filts, params, view_set_fields, aliases


def _build_turtle_looks(
    exp_obj: LookmlExplore,
    exp_chain: list[tuple[str, LookmlExplore, dict[str, object]]],
    base_alias: str,
    project_name: str | None,
    fallback_file: str,
    fallback_line: int,
) -> list[ApiLookmlModelExploreTurtleLook]:
    raw_q = exp_obj.query
    if not raw_q:
        return []
    queries_dict = (
        raw_q
        if isinstance(raw_q, dict)
        else {
            str(q.get("$name", f"query_{i}")): q
            for i, q in enumerate(raw_q)
            if isinstance(q, dict)
        }
    )
    out: list[ApiLookmlModelExploreTurtleLook] = []
    for q_name, q_val in queries_dict.items():
        if not isinstance(q_val, dict):
            continue
        _, _, q_file, q_line = _resolve_field_source(
            exp_chain, "query", q_name, fallback_file, fallback_line
        )
        dims = [
            _qualify_field_ref(str(d), base_alias)
            for d in (q_val.get("dimensions") or [])
        ]
        meas = [
            _qualify_field_ref(str(m), base_alias)
            for m in (q_val.get("measures") or [])
        ]
        pivots = [
            _qualify_field_ref(str(p), base_alias) for p in (q_val.get("pivots") or [])
        ]
        filters_dict: dict[str, str] = {}
        raw_filters = q_val.get("filters") or []
        for f_item in raw_filters if isinstance(raw_filters, list) else [raw_filters]:
            if isinstance(f_item, dict):
                for fk, fv in f_item.items():
                    if not fk.startswith("$"):
                        filters_dict[_qualify_field_ref(str(fk), base_alias)] = str(fv)
        sorts_list: list[dict[str, object]] = []
        raw_sorts = q_val.get("sorts") or []
        for s_item in raw_sorts if isinstance(raw_sorts, list) else [raw_sorts]:
            if isinstance(s_item, dict):
                for sk, sv in s_item.items():
                    if not sk.startswith("$"):
                        sorts_list.append(
                            {
                                "field": _qualify_field_ref(str(sk), base_alias),
                                "desc": str(sv).lower() == "desc",
                            }
                        )
        lbl = q_val.get("label") or _titleize(q_name)
        can_turtle = len(dims) == 1 and len(meas) == 1 and not pivots
        out.append(
            ApiLookmlModelExploreTurtleLook(
                dimensions=dims,
                measures=meas,
                pivots=pivots,
                filters=filters_dict,
                limit=q_val.get("limit"),
                sorts=sorts_list,
                name=f"turtle::{q_name}",
                label=lbl,
                label_short=lbl,
                can_turtle=can_turtle,
                type="query",
                description=q_val.get("description"),
                lookml_link=_lookml_link(project_name, q_file, q_line),
            )
        )
    return out


def _find_duplicate_explore_fields(
    all_dims: list[ApiLookmlModelExploreField],
    all_meas: list[ApiLookmlModelExploreField],
    views_by_alias: dict[str, LookmlView],
) -> list[dict[str, object]]:
    dim_sql_map: dict[str, str] = {
        d.name: re.sub(r"\$\{\s*TABLE\s*\}\.", f"{d.view}.", (d.sql or "").strip())
        for d in all_dims
    }

    def _norm_sql(sql_str: str | None, view_alias: str) -> str:
        if not sql_str:
            return ""
        s = re.sub(r"\$\{\s*TABLE\s*\}\.", f"{view_alias}.", sql_str.strip())
        for _ in range(3):

            def _repl(m: re.Match[str]) -> str:
                ref = m.group(1).strip()
                if ref.upper() == "TABLE" or "::" in ref:
                    return m.group(0)
                q_ref = _qualify_field_ref(ref, view_alias)
                return dim_sql_map.get(q_ref, q_ref)

            next_s = re.sub(r"\$\{([^}]+)\}", _repl, s)
            if next_s == s:
                break
            s = next_s
        return " ".join(s.split())

    groups: dict[tuple[object, ...], list[ApiLookmlModelExploreField]] = {}
    for f in (*all_dims, *all_meas):
        if f.hidden and f.category == "measure" and f.sql == f.name:
            continue
        nsql = _norm_sql(f.sql, f.view)
        nfilts = tuple(
            sorted(
                (flt.field, " ".join(flt.condition.split()))
                for flt in (f.filters or [])
            )
        )
        ncase = tuple(
            (c.value, _norm_sql(c.condition, f.view)) for c in (f.sql_case or [])
        )
        if f.category == "measure":
            v_obj = views_by_alias.get(f.view)
            raw_m = (
                (v_obj.measure or {}).get(f.name.split(".", 1)[-1])
                if isinstance(v_obj, LookmlView)
                else None
            )
            pct = (
                str(raw_m.percentile)
                if raw_m and raw_m.percentile is not None
                else None
            )
            sig: tuple[object, ...] = (
                f.view,
                "measure",
                f.type,
                nsql,
                nfilts,
                ncase,
                pct,
            )
        else:
            if not nsql and not ncase:
                continue
            sig = (
                f.view,
                "dimension",
                f.type,
                nsql,
                nfilts,
                ncase,
                bool(f.dimension_group),
                f.suggestable,
                f.suggest_dimension if f.suggest_dimension != f.name else None,
                f.suggest_explore,
                f.map_layer.name if f.map_layer else None,
                f.value_format,
            )
        groups.setdefault(sig, []).append(f)

    errors: list[dict[str, object]] = []
    for sig, flds in groups.items():
        if len(flds) > 1:
            names = sorted(f.name for f in flds)
            view_alias, cat, ftype, nsql = sig[0], sig[1], sig[2], sig[3]
            errors.append(
                {
                    "type": "duplicate_field_logic",
                    "view": view_alias,
                    "category": cat,
                    "field_type": ftype,
                    "sql": nsql or None,
                    "fields": names,
                    "message": (
                        f"Duplicate {cat} logic on view '{view_alias}': "
                        f"{names} share identical logic (type='{ftype}', sql={nsql or None!r})."
                    ),
                }
            )
    return errors


_RAW_NUMBER_AGGS = {
    "PERCENTILE_CONT",
    "PERCENTILE_DISC",
    "APPROX_QUANTILES",
    "MEDIAN",
    "STDDEV",
    "STDDEV_SAMP",
    "STDDEV_POP",
    "VARIANCE",
    "VARIANCE_POP",
    "VAR_SAMP",
    "VAR_POP",
}


def _parse_lookml_sql_expr(sql_str: str) -> exp.Expr | None:
    s = re.sub(
        r"\{%-?\s*date_(?:start|end)\b.*?-?%\}",
        "CURRENT_TIMESTAMP()",
        sql_str,
        flags=re.IGNORECASE | re.DOTALL,
    )
    s = re.sub(r"\{%-?\s*parameter\b.*?-?%\}", "1", s, flags=re.IGNORECASE | re.DOTALL)
    s = re.sub(
        r"\{%-?\s*condition\b.*?-?%\}(.*?)\{%-?\s*endcondition\s*-?%\}",
        r"(\1 IS NOT NULL)",
        s,
        flags=re.IGNORECASE | re.DOTALL,
    )
    while re.search(r"\{%-?\s*if\b", s, flags=re.IGNORECASE):
        nxt = re.sub(
            r"\{%-?\s*if\b.*?-?%\}((?:(?!\{%-?\s*if\b).)*?)\{%-?\s*endif\s*-?%\}",
            lambda m: (
                f"COALESCE({re.sub(r'\{%-?\s*(?:els?if\b.*?|else)\s*-?%\}', ', ', body, flags=re.IGNORECASE | re.DOTALL)})"
                if re.search(
                    r"\{%-?\s*(?:els?if\b|else\b)",
                    body := m.group(1),
                    flags=re.IGNORECASE,
                )
                else body
            ),
            s,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if nxt == s:
            break
        s = nxt
    s = re.sub(r"\{%.*?%\}|\{\{.*?\}\}", " ", s, flags=re.DOTALL)
    s = re.sub(r"\$\{\s*TABLE\s*\}\.", "__tbl.", s)
    s = re.sub(r"\$\{\s*([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\s*\}", r"\1.\2", s)
    s = re.sub(r"\$\{\s*([a-zA-Z0-9_]+)\s*\}", r"__self.\1", s)
    for d in ("bigquery", None):
        try:
            return sqlglot.parse_one(f"SELECT {s}", read=d)
        except (SqlglotError, AttributeError):
            continue
    return None


def _has_mul_100(sql_str: str | None) -> bool:
    parsed = _parse_lookml_sql_expr(sql_str) if sql_str else None
    return bool(
        parsed
        and any(
            side is not None
            and isinstance(n := side.unnest(), exp.Literal)
            and n.is_number
            and float(n.this) == 100.0
            for m in parsed.find_all(exp.Mul)
            for side in (m.this, m.expression)
        )
    )


def _find_percent_scaling_errors(
    all_dims: list[ApiLookmlModelExploreField],
    all_meas: list[ApiLookmlModelExploreField],
    views_by_alias: dict[str, LookmlView],
) -> list[dict[str, object]]:
    scaled_dims = {
        f"{v_alias}.{d_name}"
        for v_alias, v_obj in views_by_alias.items()
        for d_name, d_obj in (v_obj.dimension or {}).items()
        if isinstance(d_obj, LookmlDimension) and _has_mul_100(d_obj.sql)
    } | {d.name for d in all_dims if _has_mul_100(d.sql)}
    return [
        {
            "type": "percent_scaled_value_format",
            "view": f.view,
            "field": f.name,
            "sql": f.sql.strip(),
            "value_format": vf,
            "message": (
                f"Field '{f.name}' pairs '* 100' scaling in sql={f.sql.strip()!r} with literal '%' "
                f"value_format={vf!r}; strip '* 100' and use value_format_name: percent_2 (or percent_1 / percent_0)."
            ),
        }
        for f in (*all_dims, *all_meas)
        if f.sql
        and re.search(r"""(?:"[^"]*%|'[^']*%|\\\%)""", vf := (f.value_format or ""))
        if _has_mul_100(f.sql)
        or any(
            _qualify_field_ref(r, f.view) in scaled_dims
            for r in re.findall(r"\$\{\s*([a-zA-Z0-9_.]+)\s*\}", f.sql)
            if r.upper() not in ("TABLE", "EXTENDED")
            and not r.endswith(".SQL_TABLE_NAME")
        )
    ]


def _find_raw_sql_aggregate_errors(
    all_meas: list[ApiLookmlModelExploreField],
) -> list[dict[str, object]]:
    errors: list[dict[str, object]] = []
    for f in all_meas:
        if f.type != "number" or not f.sql:
            continue
        parsed = _parse_lookml_sql_expr(f.sql)
        bad_fns = sorted(
            {
                name
                for fn in (parsed.find_all(exp.Func) if parsed else ())
                if (
                    name := (
                        fn.name if isinstance(fn, exp.Anonymous) else fn.sql_name()
                    ).upper()
                )
                in _RAW_NUMBER_AGGS
            }
        )
        if bad_fns:
            errors.append(
                {
                    "type": "raw_sql_aggregate",
                    "view": f.view,
                    "field": f.name,
                    "functions": bad_fns,
                    "sql": f.sql.strip(),
                    "message": (
                        f"Measure '{f.name}' (type='number') calls raw SQL aggregate(s) "
                        f"{bad_fns} in sql={f.sql.strip()!r}; use native type: percentile / "
                        "type: median or hidden symmetric-aggregate intermediate measures instead."
                    ),
                }
            )
    return errors


def _find_view_schema_and_ratio_errors(
    all_dims: list[ApiLookmlModelExploreField],
    views_by_alias: dict[str, LookmlView],
) -> list[dict[str, object]]:
    errors: list[dict[str, object]] = []
    dt_aliases = {va for va, vo in views_by_alias.items() if getattr(vo, "derived_table", None)}
    for v_alias, v_obj in sorted(views_by_alias.items()):
        decls: dict[str, list[str]] = {}
        dim_map = {
            dn: do for dn, do in (v_obj.dimension or {}).items() if isinstance(do, LookmlDimension)
        }
        for dn in dim_map:
            decls.setdefault(dn, []).append(f"dimension:{dn}")
        for dgn, dgo in (v_obj.dimension_group or {}).items():
            if not isinstance(dgo, LookmlDimensionGroup):
                continue
            if (dgo.type or "time") == "duration":
                for iv in dgo.intervals or DEFAULT_DURATION_INTERVALS:
                    decls.setdefault(f"{iv.removesuffix('s')}s_{dgn}", []).append(f"dimension_group:{dgn}")
            else:
                for tf in dgo.timeframes or DEFAULT_TIMEFRAMES:
                    decls.setdefault(dgn if tf == "yesno" else f"{dgn}_{tf}", []).append(f"dimension_group:{dgn}")
        for mn, mo in (v_obj.measure or {}).items():
            if not isinstance(mo, LookmlMeasure):
                continue
            if (mo.type or "string") == "time":
                for tf in mo.timeframes or DEFAULT_TIMEFRAMES:
                    decls.setdefault(mn if tf == "yesno" else f"{mn}_{tf}", []).append(f"measure:{mn}")
            else:
                decls.setdefault(mn, []).append(f"measure:{mn}")
        f_map = v_obj.filter if isinstance(v_obj.filter, dict) else {}
        for fln in f_map:
            decls.setdefault(str(fln), []).append(f"filter:{fln}")
        p_map = v_obj.parameter if isinstance(v_obj.parameter, dict) else {}
        for pn in p_map:
            decls.setdefault(str(pn), []).append(f"parameter:{pn}")
        for col_name, srcs in sorted(decls.items()):
            if len(srcs) > 1:
                errors.append(
                    {
                        "type": "field_name_collision",
                        "view": v_alias,
                        "field": f"{v_alias}.{col_name}",
                        "fields": sorted(srcs),
                        "message": (
                            f"Field name collision on view '{v_alias}': '{col_name}' is produced by "
                            f"{sorted(srcs)}; rename the dimension_group or trim timeframes: [...] in a refinement."
                        ),
                    }
                )
        pk_dims = sorted(dn for dn, do in dim_map.items() if do.primary_key)
        if len(pk_dims) > 1:
            errors.append(
                {
                    "type": "multiple_primary_keys",
                    "view": v_alias,
                    "field": f"{v_alias}.{pk_dims[0]}",
                    "fields": [f"{v_alias}.{p}" for p in pk_dims],
                    "message": (
                        f"View '{v_alias}' declares primary_key: yes on multiple dimensions {pk_dims}; "
                        "set primary_key: no on non-unique keys in .refinement.lkml."
                    ),
                }
            )
        for dn in pk_dims:
            if dn.endswith("_id") and (sk_cand := f"{dn[:-3]}_sk") in dim_map:
                errors.append(
                    {
                        "type": "scd2_natural_key_primary_key",
                        "view": v_alias,
                        "field": f"{v_alias}.{dn}",
                        "fields": [f"{v_alias}.{dn}", f"{v_alias}.{sk_cand}"],
                        "message": (
                            f"View '{v_alias}' marks natural key '{dn}' as primary_key: yes alongside surrogate key "
                            f"'{sk_cand}'; set primary_key: no on '{dn}' and primary_key: yes on '{sk_cand}' in .refinement.lkml."
                        ),
                    }
                )

    for d in all_dims:
        if d.dimension_group or d.sql_case:
            continue
        v_obj = views_by_alias.get(d.view)
        raw_d = (v_obj.dimension or {}).get(d.name.split(".", 1)[-1]) if v_obj else None
        if not isinstance(raw_d, LookmlDimension) or raw_d._sql_defaulted or not raw_d.sql:
            continue
        parsed = _parse_lookml_sql_expr(raw_d.sql)
        if parsed is None:
            continue
        top_aggs = sorted(
            {
                (ag.name if isinstance(ag, exp.Anonymous) else ag.sql_name()).upper()
                for ag in parsed.find_all(exp.AggFunc)
                if not isinstance(ag.parent, exp.Window) and not ag.find_ancestor(exp.Subquery)
            }
        )
        if top_aggs:
            errors.append(
                {
                    "type": "aggregate_in_dimension",
                    "view": d.view,
                    "field": d.name,
                    "functions": top_aggs,
                    "message": f"Dimension '{d.name}' calls aggregate function(s) {top_aggs} in sql={raw_d.sql.strip()!r}; convert to a measure.",
                }
            )
            continue
        div_pairs: list[tuple[exp.Expr, exp.Expr]] = []
        for node in parsed.walk():
            if node.find_ancestor(exp.Subquery):
                continue
            if isinstance(node, exp.Div) and node.this is not None and node.expression is not None:
                div_pairs.append((node.this, node.expression))
            elif isinstance(node, exp.Func):
                fn_u = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).upper()
                if fn_u in ("SAFE_DIVIDE", "IEEE_DIVIDE"):
                    args = list(node.expressions) if node.expressions else [x for x in (node.this, getattr(node, "expression", None)) if isinstance(x, exp.Expr)]
                    if len(args) >= 2:
                        div_pairs.append((args[0], args[1]))
        bad_views: set[str] = set()
        for num, den in div_pairs:
            num_cols = list(num.find_all(exp.Column))
            den_cols = list(den.find_all(exp.Column))
            if not num_cols or not den_cols:
                continue
            pair_views = {
                d.view if not c.table or c.table in ("__tbl", "__self") else c.table
                for c in (*num_cols, *den_cols)
                if c.table != "common_helpers" and c.name.upper() != "SQL_TABLE_NAME"
            }
            if len(pair_views & dt_aliases) >= 2 or (
                not d.hidden and ((pair_views & dt_aliases) or len(pair_views) >= 2)
            ):
                bad_views |= pair_views
        if bad_views:
            errors.append(
                {
                    "type": "cross_view_or_ndt_ratio_dimension",
                    "view": d.view,
                    "field": d.name,
                    "fields": sorted(bad_views),
                    "message": (
                        f"Dimension '{d.name}' computes a field-to-field ratio across derived/joined views "
                        f"{sorted(bad_views)} in sql={raw_d.sql.strip()!r}; model post-aggregation/cross-view ratios "
                        "as measure: { type: number ... tags: ['non_additive'] } or a table_calculation."
                    ),
                }
            )
    return errors


def _find_invalid_value_format_errors(
    all_dims: list[ApiLookmlModelExploreField],
    all_meas: list[ApiLookmlModelExploreField],
    model_obj: LookmlModel,
) -> list[dict[str, object]]:
    valid = set(VALUE_FORMAT_MAP) | set(model_obj.named_value_format or {})
    seen: set[str] = set()
    errors: list[dict[str, object]] = []
    for f in (*all_dims, *all_meas):
        target = f.dimension_group or f.name
        if not f.value_format_name or f.value_format_name in valid or target in seen:
            continue
        seen.add(target)
        errors.append(
            {
                "type": "invalid_value_format_name",
                "view": f.view,
                "field": target,
                "value_format_name": f.value_format_name,
                "message": (
                    f"Field '{target}' uses unknown value_format_name={f.value_format_name!r}; "
                    f"use a model named_value_format or built-in {sorted(VALUE_FORMAT_MAP)}."
                ),
            }
        )
    return errors


def _find_case_filter_errors(
    explore_name: str,
    all_dims: list[ApiLookmlModelExploreField],
    all_meas: list[ApiLookmlModelExploreField],
    turtle_looks: list[ApiLookmlModelExploreTurtleLook],
    explore_filters: list[dict[str, str]],
) -> list[dict[str, object]]:
    case_labels = {
        d.name: [c.value for c in d.sql_case]
        for d in all_dims
        if d.type == "string" and d.sql_case
    }
    if not case_labels:
        return []
    checks = [
        *((m.name, flt.field, flt.condition) for m in all_meas for flt in (m.filters or [])),
        *(
            (f"{explore_name}.query.{tl.name.removeprefix('turtle::')}", fk, fv)
            for tl in turtle_looks
            for fk, fv in (tl.filters or {}).items()
        ),
        *((explore_name, ef["name"], ef["value"]) for ef in explore_filters),
    ]
    errors: list[dict[str, object]] = []
    for owner, target, cond in checks:
        labels = case_labels.get(target)
        if not labels or not cond or "{{" in cond or "{%" in cond:
            continue
        bad: list[str] = []
        for part in re.split(r"(?<!\^),", cond):
            cands = {x for c in (part, part.strip()) if (x := c.removeprefix("-"))}
            if not cands or ({c.upper() for c in cands} & {"NULL", "EMPTY", "BLANK"}):
                continue
            rxs = [
                re.compile(
                    "".join(".*" if m == "%" else "." if m == "_" else re.escape(m[-1]) for m in re.findall(r"\^.|.", cand)),
                    re.DOTALL | re.IGNORECASE,
                )
                for cand in cands
            ]
            if not any(rx.fullmatch(lbl) for rx in rxs for lbl in labels):
                bad.append(part)
        if bad:
            errors.append(
                {
                    "type": "invalid_case_filter",
                    "field": owner,
                    "fields": [target, cond],
                    "message": (
                        f"Filter on '{owner}' targeting case dimension '{target}' ({cond!r}) has token(s) "
                        f"{bad} matching none of {labels}; escape literal commas as '^,' or filter on a yesno dimension."
                    ),
                }
            )
    return errors


def _find_inaccessible_view_ref_errors(
    explore_name: str,
    accessible_views: set[str],
    fields: tuple[ApiLookmlModelExploreField, ...],
    api_joins: list[ApiLookmlModelExploreJoins],
    views_by_alias: dict[str, LookmlView] | None = None,
    model_views: dict[str, LookmlView] | None = None,
    joined_orig_views: set[str] | None = None,
) -> list[dict[str, object]]:
    pairs = dict.fromkeys(
        (owner, ref)
        for owner, ref in (
            *(
                (f.dimension_group or f.name, r)
                for f in fields
                for r in (
                    *_extract_lookml_refs(f.sql),
                    *(flt.field for flt in (f.filters or [])),
                )
            ),
            *(
                (f"{explore_name}.join.{j.name}", r)
                for j in api_joins
                for r in (j.dependent_fields or [])
            ),
        )
        if "." in ref
    )
    errors: list[dict[str, object]] = [
        {
            "type": "inaccessible_view_ref",
            "view": v_ref,
            "field": owner,
            "fields": [ref],
            "message": (
                f"Inaccessible view '{v_ref}' referenced via '${{{ref}}}' in '{owner}' "
                f"on explore '{explore_name}'; join '{v_ref}' or exclude '{owner}' via fields."
            ),
        }
        for owner, ref in pairs
        for v_ref, _f_ref in (ref.split(".", 1),)
        if not v_ref.startswith("_") and v_ref not in accessible_views
    ]

    def _extends_ancestors(start: LookmlView) -> set[str]:
        anc: set[str] = set()
        stack = list(_as_list(getattr(start, "extends", None)))
        while stack:
            ext = stack.pop()
            if isinstance(ext, str) and ext not in anc:
                anc.add(ext)
                if (ev := (model_views or {}).get(ext)) is not None:
                    stack.extend(_as_list(getattr(ev, "extends", None)))
        return anc

    queue: list[tuple[str, LookmlView, set[str]]] = [
        (va, vo, _extends_ancestors(vo)) for va, vo in (views_by_alias or {}).items()
    ]
    seen_dt: set[int] = set()
    dt_base_ok = accessible_views | (joined_orig_views or set())
    while queue:
        v_alias, v_obj, anc = queue.pop()
        if id(v_obj) in seen_dt:
            continue
        seen_dt.add(id(v_obj))
        dt = getattr(v_obj, "derived_table", None)
        dt_sql = dt.get("sql") if isinstance(dt, dict) else getattr(dt, "sql", None)
        if not isinstance(dt_sql, str) or not dt_sql.strip():
            continue
        if re.search(r"\$\{\s*EXTENDED\s*\}", dt_sql, flags=re.IGNORECASE):
            for ext in _as_list(getattr(v_obj, "extends", None)):
                if isinstance(ext, str) and model_views and ext in model_views:
                    queue.append((ext, model_views[ext], anc))
        for ref in dict.fromkeys(_extract_lookml_refs(dt_sql)):
            if "." not in ref:
                continue
            v_ref, f_ref = ref.split(".", 1)
            if v_ref.startswith("_"):
                continue
            ok = (
                v_ref in dt_base_ok or v_ref in anc or v_ref == v_alias
                if f_ref == "SQL_TABLE_NAME"
                else v_ref in accessible_views
            )
            if not ok:
                errors.append(
                    {
                        "type": "inaccessible_view_ref",
                        "view": v_ref,
                        "field": f"{v_alias}.derived_table.sql",
                        "fields": [ref],
                        "message": (
                            f"Inaccessible view '{v_ref}' referenced via '${{{ref}}}' in '{v_alias}.derived_table.sql' "
                            f"on explore '{explore_name}'; join '{v_ref}' (or bare-join '_sdt_{v_ref} {{ from: {v_ref} }}') or extend '{v_ref}'."
                        ),
                    }
                )
    return errors


def _find_test_assert_field_errors(
    explore_name: str,
    base_alias: str,
    model_obj: LookmlModel,
) -> list[dict[str, object]]:
    errors: list[dict[str, object]] = []
    tests = model_obj.test if isinstance(model_obj.test, dict) else {}
    for t_name, raw_t in sorted(tests.items()):
        for t_obj in _as_list(raw_t):
            if not isinstance(t_obj, LookmlTest):
                continue
            es_val = t_obj.explore_source
            es = (
                es_val.get(explore_name)
                if isinstance(es_val, dict)
                else (es_val if getattr(es_val, "name_", None) == explore_name else None)
            )
            if es is None:
                continue
            declared: set[str] = set()
            es_cols = es.get("column") if isinstance(es, dict) else getattr(es, "column", None)
            es_derived = es.get("derived_column") if isinstance(es, dict) else getattr(es, "derived_column", None)
            for name, f_ref in (
                *((k, v.get("field") if isinstance(v, dict) else getattr(v, "field", None)) for k, v in (es_cols.items() if isinstance(es_cols, dict) else ())),
                *((k, None) for k in (es_derived or ())),
            ):
                low = name.strip().lower()
                declared.add(low)
                declared.update(
                    [f_ref.strip().lower()]
                    if isinstance(f_ref, str) and f_ref
                    else [f"{base_alias}.{low}".lower(), f"{explore_name}.{low}".lower()]
                )

            assert_items: list[tuple[str, LookmlTestAssert]] = (
                list(t_obj.assert_.items())
                if isinstance(t_obj.assert_, dict)
                else [
                    (getattr(a, "name_", None) or f"assert_{i}", a)
                    for i, a in enumerate(_as_list(t_obj.assert_))
                    if isinstance(a, LookmlTestAssert)
                ]
            )
            for a_name, a_obj in sorted(assert_items, key=lambda x: x[0]):
                expr = getattr(a_obj, "expression", None)
                if not isinstance(expr, str) or not expr:
                    continue
                stripped = re.sub(r'"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\'', " ", expr)
                missing = [
                    r
                    for r in dict.fromkeys(_extract_lookml_refs(stripped))
                    if r.strip().lower() not in declared
                ]
                if missing:
                    errors.append(
                        {
                            "type": "test_undeclared_assert_field",
                            "field": f"test.{t_name}.{a_name}",
                            "fields": missing,
                            "message": (
                                f"Test '{t_name}' assert '{a_name}' on explore '{explore_name}' references "
                                f"{missing} which must be declared as a column: or derived_column: in explore_source."
                            ),
                        }
                    )
    return errors


def _extract_raw_dt_tables(dt_sql: str) -> list[str]:
    s = re.sub(r"\$\{\s*EXTENDED\s*\}\s*\.\s*\*", "*", dt_sql, flags=re.IGNORECASE)
    s = re.sub(
        r"\(\s*\$\{\s*(?:[a-zA-Z0-9_]+\.SQL_TABLE_NAME|EXTENDED)\s*\}\s*\)|\$\{\s*(?:[a-zA-Z0-9_]+\.SQL_TABLE_NAME|EXTENDED)\s*\}",
        " __lkml_tbl ",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\{\{\s*(?:_table|_view\._name|[a-zA-Z0-9_]+\._name)\s*\}\}",
        "__lkml_alias",
        s,
    )
    s = re.sub(r"\{\{\s*[a-zA-Z0-9_.]+\._sql\s*\}\}", "__self.col", s)
    s = re.sub(
        r"\{%-?\s*date_(?:start|end)\b.*?-?%\}",
        "CURRENT_TIMESTAMP()",
        s,
        flags=re.IGNORECASE | re.DOTALL,
    )
    s = re.sub(r"\{%-?\s*parameter\b.*?-?%\}", "1", s, flags=re.IGNORECASE | re.DOTALL)
    s = re.sub(
        r"\{%-?\s*condition\b.*?-?%\}(.*?)\{%-?\s*endcondition\s*-?%\}",
        r"(\1 IS NOT NULL)",
        s,
        flags=re.IGNORECASE | re.DOTALL,
    )
    s = re.sub(r"\{%.*?%\}", " ", s, flags=re.DOTALL)
    s = re.sub(r"\{\{.*?\}\}", "1", s, flags=re.DOTALL)
    s = re.sub(r"\$\{\s*TABLE\s*\}\.", "__tbl.", s)
    s = re.sub(r"\$\{\s*([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\s*\}", r"\1.\2", s)
    s = re.sub(r"\$\{\s*([a-zA-Z0-9_]+)\s*\}", r"__self.\1", s)
    for d in ("bigquery", None):
        try:
            trees = [
                t
                for t in sqlglot.parse(s.strip().rstrip(";"), read=d)
                if t is not None
            ]
        except (SqlglotError, AttributeError):
            continue
        if not trees:
            continue
        raw: set[str] = set()
        for tree in trees:
            ctes = {
                c.alias_or_name.lower()
                for c in tree.find_all(exp.CTE)
                if c.alias_or_name
            }
            valid_aliases = {
                t.alias.lower()
                for t in tree.find_all(exp.Table)
                if t.alias and (t.name == "__lkml_tbl" or t.name.lower() in ctes)
            } | {"__lkml_alias", "__self", "__tbl"}
            for t in tree.find_all(exp.Table):
                if (
                    not t.name
                    or t.name == "__lkml_tbl"
                    or isinstance(t.this, exp.Func)
                    or (not t.db and not t.catalog and t.name.lower() in ctes)
                    or (not t.catalog and t.db and t.db.lower() in valid_aliases)
                ):
                    continue
                raw.add(".".join(p.name for p in t.parts if p.name))
        return sorted(raw)
    return []


def _find_raw_derived_table_errors(
    views_by_alias: dict[str, LookmlView],
    model_views: dict[str, LookmlView],
) -> list[dict[str, object]]:
    queue = list(views_by_alias.items())
    seen: set[int] = set()
    errors: list[dict[str, object]] = []
    while queue:
        v_alias, v_obj = queue.pop(0)
        if id(v_obj) in seen:
            continue
        seen.add(id(v_obj))
        dt = getattr(v_obj, "derived_table", None)
        dt_sql = getattr(dt, "sql", None) if dt else None
        if isinstance(dt_sql, str) and dt_sql.strip():
            if raw_tbls := _extract_raw_dt_tables(dt_sql):
                errors.append(
                    {
                        "type": "raw_derived_table_sql_table_name",
                        "view": v_alias,
                        "field": f"{v_alias}.derived_table.sql",
                        "fields": raw_tbls,
                        "message": (
                            f"Derived table '{v_alias}' references raw SQL table(s) {raw_tbls} in derived_table.sql; "
                            "use '${view_name.SQL_TABLE_NAME}' or '(${EXTENDED})' instead."
                        ),
                    }
                )
            if re.search(r"\$\{\s*EXTENDED\s*\}", dt_sql, flags=re.IGNORECASE):
                for ext in _as_list(getattr(v_obj, "extends", None)):
                    if isinstance(ext, str) and ext in model_views:
                        queue.append((ext, model_views[ext]))
        for sql_txt in (
            dt_sql,
            *(
                getattr(f_obj, "sql", None)
                for fdict in (
                    v_obj.dimension or {},
                    v_obj.dimension_group or {},
                    v_obj.measure or {},
                )
                for f_obj in fdict.values()
            ),
        ):
            if isinstance(sql_txt, str):
                for m in re.finditer(
                    r"\$\{\s*([a-zA-Z0-9_]+)\.SQL_TABLE_NAME\s*\}",
                    sql_txt,
                    flags=re.IGNORECASE,
                ):
                    if (ref_v := m.group(1)) in model_views:
                        queue.append((ref_v, model_views[ref_v]))
    return errors


def _extract_access_filter_fields(
    af_raw: object, default_alias: str
) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    items = (
        af_raw
        if isinstance(af_raw, list)
        else list(af_raw.values())
        if isinstance(af_raw, dict) and "field" not in af_raw
        else [af_raw]
    )
    for item in items:
        if not isinstance(item, dict):
            continue
        f_val = item.get("field")
        ua_val = item.get("user_attribute")
        if f_val:
            out.append(
                (_qualify_field_ref(str(f_val), default_alias), str(ua_val or ""))
            )
    return out


def _find_security_and_agg_table_errors(
    explore_name: str,
    exp_obj: LookmlExplore,
    exp_chain: list[tuple[str, LookmlExplore, dict[str, object]]],
    base_alias: str,
    join_entries: list[tuple[str, LookmlJoin, str, LookmlView]],
    views_by_alias: dict[str, LookmlView],
    model_obj: LookmlModel,
) -> list[dict[str, object]]:
    errors: list[dict[str, object]] = []

    # 1. Measure / derived-field grant propagation check
    for v_al, v_obj in sorted(views_by_alias.items()):
        dim_grants: dict[str, set[str]] = {}
        for d_name, d_obj in (v_obj.dimension or {}).items():
            if d_obj.required_access_grants:
                dim_grants[d_name] = set(d_obj.required_access_grants)
        for dg_name, dg_obj in (v_obj.dimension_group or {}).items():
            if dg_obj.required_access_grants:
                gset = set(dg_obj.required_access_grants)
                dim_grants[dg_name] = gset
                for tf in dg_obj.timeframes or DEFAULT_TIMEFRAMES:
                    dim_grants[f"{dg_name}_{tf}"] = gset

        for m_name, m_obj in sorted((v_obj.measure or {}).items()):
            m_grants = set(m_obj.required_access_grants or [])
            needed: set[str] = set()
            for ref in _extract_lookml_refs(m_obj.sql):
                rv, rf = ref.split(".", 1) if "." in ref else (v_al, ref)
                if rv == v_al and rf in dim_grants:
                    needed |= dim_grants[rf]
            missing_g = sorted(needed - m_grants)
            if missing_g:
                errors.append(
                    {
                        "type": "measure_missing_access_grants",
                        "field": f"{v_al}.{m_name}",
                        "fields": missing_g,
                        "message": (
                            f"Measure '{v_al}.{m_name}' references restricted field(s) on explore "
                            f"'{explore_name}' without required_access_grants {missing_g}."
                        ),
                    }
                )

    # 2. Aggregate table compatibility with `access_filter` & `"bq_masked"` Liquid dimensions
    from lkr.parse.user_attributes import LIQUID_USER_ATTR_RE

    af_pairs = _extract_access_filter_fields(exp_obj.access_filter, base_alias)
    af_fields = [f for f, _ in af_pairs]
    for agg_name, agg_obj in sorted((exp_obj.aggregate_table or {}).items()):
        q_dict: dict[str, object] = {}
        for q_src in (
            agg_obj.query,
            *(
                c_agg.query
                for _fp, c_exp, _pos in exp_chain
                if (c_agg := (getattr(c_exp, "aggregate_table", None) or {}).get(agg_name))
            ),
        ):
            if isinstance(q_src, list):
                q_dict.update(next((x for x in q_src if isinstance(x, dict)), {}))
            elif isinstance(q_src, dict):
                q_dict.update(q_src)
        raw_agg_dims = q_dict.get("dimensions")
        agg_dims = [
            _qualify_field_ref(str(d), base_alias)
            for d in (raw_agg_dims if isinstance(raw_agg_dims, list) else [])
        ]
        for af_f in af_fields:
            if af_f not in agg_dims:
                errors.append(
                    {
                        "type": "aggregate_table_missing_access_filter",
                        "field": f"{explore_name}.{agg_name}",
                        "fields": [af_f],
                        "message": (
                            f"Aggregate table '{agg_name}' on explore '{explore_name}' omits "
                            f"access_filter dimension '{af_f}' from query.dimensions, disabling Aggregate Awareness."
                        ),
                    }
                )
        for ad in agg_dims:
            av, afn = ad.split(".", 1)
            av_obj = views_by_alias.get(av)
            d_item = (av_obj.dimension or {}).get(afn) if av_obj else None
            if d_item and "bq_masked" in (d_item.tags or []):
                errors.append(
                    {
                        "type": "aggregate_table_masked_dimension",
                        "field": f"{explore_name}.{agg_name}",
                        "fields": [ad],
                        "message": (
                            f"Aggregate table '{agg_name}' on explore '{explore_name}' groups by "
                            f"masked Liquid dimension '{ad}', breaking shared Aggregate Awareness."
                        ),
                    }
                )

    # 3. Unpropagated Join RLS check: if a base explore for joined view `jv_name` has `access_filter`, verify join guard!
    view_has_base_rls: dict[str, list[str]] = {}
    for other_exp_name, raw_other in (model_obj.explore or {}).items():
        o_obj = raw_other[0] if isinstance(raw_other, list) else raw_other
        if not isinstance(o_obj, LookmlExplore):
            continue
        obv = o_obj.from_ or o_obj.view_name or other_exp_name
        o_afs = _extract_access_filter_fields(o_obj.access_filter, other_exp_name)
        for o_f, _ in o_afs:
            oa, ofn = o_f.split(".", 1)
            if oa == other_exp_name:
                view_has_base_rls.setdefault(obv, []).append(ofn)

    af_aliases = {f.split(".", 1)[0] for f in af_fields}
    for j_name, j_obj, jv_name, _jv in join_entries:
        if jv_name not in view_has_base_rls:
            continue
        has_af = j_name in af_aliases
        has_where = bool(
            exp_obj.sql_always_where
            and (f"${{{j_name}." in exp_obj.sql_always_where)
            and LIQUID_USER_ATTR_RE.search(exp_obj.sql_always_where)
        )
        has_on_guard = bool(
            j_obj.sql_on and LIQUID_USER_ATTR_RE.search(j_obj.sql_on)
        )
        if not (has_af or has_where or has_on_guard):
            errors.append(
                {
                    "type": "unpropagated_join_rls",
                    "field": f"{explore_name}.{j_name}",
                    "fields": view_has_base_rls[jv_name],
                    "message": (
                        f"Explore '{explore_name}' joins row-secured view '{jv_name}' (as '{j_name}') "
                        "without propagating its access_filter or sql_on RLS guard."
                    ),
                }
            )

    return errors


def _build_explore_from_assembled(
    model_name: str,
    model_obj: LookmlModel,
    explore_name: str,
    exp_obj: LookmlExplore,
    view_base_decls: dict[str, list[tuple[str, LookmlView, dict[str, object]]]],
    view_ref_decls: dict[str, list[tuple[str, LookmlView, dict[str, object]]]],
    exp_base_decls: dict[str, list[tuple[str, LookmlExplore, dict[str, object]]]],
    exp_ref_decls: dict[str, list[tuple[str, LookmlExplore, dict[str, object]]]],
    project_name: str | None,
    exclude_hidden: bool = False,
) -> ApiLookmlModelExplore:
    model_views: dict[str, LookmlView] = {}
    for k, v in (model_obj.view or {}).items():
        for view_obj in _as_list(v):
            if isinstance(view_obj, LookmlView):
                model_views[k] = view_obj
    exp_chain = _build_chain(explore_name, exp_base_decls, exp_ref_decls)
    base_view_name, base_alias, exp_file, exp_pos = _resolve_explore_base(
        explore_name, exp_obj, exp_chain, model_views
    )
    exp_line = int(exp_pos[0]) + 1 if exp_pos else 1

    views_by_alias: dict[str, LookmlView] = {}
    base_view = model_views.get(base_view_name)
    if isinstance(base_view, LookmlView):
        views_by_alias[base_alias] = base_view

    join_entries: list[tuple[str, LookmlJoin, str, LookmlView]] = []
    for j_name, j_obj in (exp_obj.join or {}).items():
        jv_name = j_obj.from_ or j_obj.view_name or j_name
        jv = model_views.get(jv_name)
        if isinstance(jv, LookmlView):
            views_by_alias[j_name] = jv
            join_entries.append((j_name, j_obj, jv_name, jv))

    all_dims: list[ApiLookmlModelExploreField] = []
    all_meas: list[ApiLookmlModelExploreField] = []
    all_filts: list[ApiLookmlModelExploreField] = []
    all_params: list[ApiLookmlModelExploreField] = []
    all_aliases: list[ApiLookmlModelExploreAlias] = []
    view_sets_by_alias: dict[str, list[str]] = {}

    if isinstance(base_view, LookmlView):
        b_chain = _build_chain(base_view_name, view_base_decls, view_ref_decls)
        b_vlabel = (
            exp_obj.view_label
            or base_view.view_label
            or base_view.label
            or _titleize(base_alias)
        )
        d, m, fl, pa, vset, al = _expand_view_for_explore(
            view_alias=base_alias,
            original_view_name=base_view_name,
            view_obj=base_view,
            view_chain=b_chain,
            default_view_label=b_vlabel,
            is_symmetric_join=False,
            explore_name=explore_name,
            explore_fields_spec=exp_obj.fields,
            join_fields_spec=None,
            views_by_alias=views_by_alias,
            base_alias=base_alias,
            project_name=project_name,
            model_obj=model_obj,
            exclude_hidden=exclude_hidden,
        )
        all_dims.extend(d)
        all_meas.extend(m)
        all_filts.extend(fl)
        all_params.extend(pa)
        all_aliases.extend(al)
        view_sets_by_alias[base_alias] = vset

    api_joins: list[ApiLookmlModelExploreJoins] = []
    join_errors: list[dict[str, object]] = []
    for j_name, j_obj, jv_name, jv in join_entries:
        j_chain = _build_chain(jv_name, view_base_decls, view_ref_decls)
        j_vlabel = j_obj.view_label or jv.view_label or jv.label or _titleize(j_name)
        rel = j_obj.relationship or ""
        is_sym = (rel or "many_to_one") != "one_to_one"
        if any(
            t and t.strip().lstrip("-").strip().upper() == "ALL_FIELDS*"
            for t in (j_obj.fields or [])
        ):
            join_errors.append(
                {
                    "type": "invalid_join_field_set",
                    "field": f"{j_name}.ALL_FIELDS*",
                    "message": f"join '{j_name}' cannot reference 'ALL_FIELDS*' in fields: [...] — move fields: [ALL_FIELDS*, ...] onto explore '{explore_name}'.",
                }
            )
        d, m, fl, pa, vset, al = _expand_view_for_explore(
            view_alias=j_name,
            original_view_name=jv_name,
            view_obj=jv,
            view_chain=j_chain,
            default_view_label=j_vlabel,
            is_symmetric_join=is_sym,
            explore_name=explore_name,
            explore_fields_spec=exp_obj.fields,
            join_fields_spec=j_obj.fields,
            views_by_alias=views_by_alias,
            base_alias=base_alias,
            project_name=project_name,
            model_obj=model_obj,
            exclude_hidden=exclude_hidden,
        )
        all_dims.extend(d)
        all_meas.extend(m)
        all_filts.extend(fl)
        all_params.extend(pa)
        all_aliases.extend(al)
        view_sets_by_alias[j_name] = vset

        dep_fields: list[str] = []
        for sql_snippet in (
            j_obj.sql_where,
            j_obj.sql_on,
            j_obj.sql,
            j_obj.sql_having,
            j_obj.foreign_key,
        ):
            for ref in _extract_lookml_refs(sql_snippet):
                dep_fields.append(_qualify_field_ref(ref, j_name))
            if (
                sql_snippet is j_obj.foreign_key
                and sql_snippet
                and not _extract_lookml_refs(sql_snippet)
            ):
                dep_fields.append(_qualify_field_ref(sql_snippet, base_alias))

        api_joins.append(
            ApiLookmlModelExploreJoins(
                dependent_fields=dep_fields,
                fields=j_obj.fields,
                foreign_key=j_obj.foreign_key,
                from_=j_obj.from_,
                outer_only=j_obj.outer_only,
                relationship=rel,
                required_joins=j_obj.required_joins,
                sql=j_obj.sql.lstrip(" ") if j_obj.sql else None,
                sql_foreign_key=j_obj.sql_foreign_key.lstrip(" ") if j_obj.sql_foreign_key else None,
                sql_on=j_obj.sql_on.lstrip(" ") if j_obj.sql_on else None,
                sql_table_name=j_obj.sql_table_name,
                sql_where=j_obj.sql_where.lstrip(" ") if j_obj.sql_where else None,
                type=j_obj.type,
                view_label=j_obj.view_label,
                name=j_name,
            )
        )

    for lst in (all_dims, all_meas, all_filts, all_params):
        lst.sort(key=lambda f: (f.view_label, f.label_short))
    all_aliases = sorted(
        {(a.name, a.value): a for a in all_aliases}.values(),
        key=lambda a: (a.name, a.value),
    )

    scopes = list(
        dict.fromkeys(
            [
                explore_name,
                *(f.scope for f in (*all_dims, *all_meas, *all_filts, *all_params)),
                base_alias,
                *(j_name for j_name, _, _, _ in join_entries),
            ]
        )
    )

    # Sets: user-defined sets on [joins..., base_view], then view sets [joins..., base_view], then ALL_FIELDS
    sets_list: list[ApiLookmlModelExploreSet] = []
    view_order_for_sets = [*(j_name for j_name, _, _, _ in join_entries), base_alias]
    all_fields_flat = [
        f
        for v_alias in (base_alias, *(j_name for j_name, _, _, _ in join_entries))
        for f in view_sets_by_alias.get(v_alias, [])
    ]
    for v_alias in view_order_for_sets:
        v_obj = views_by_alias.get(v_alias)
        if not v_obj or not v_obj.set:
            continue
        for s_name, s_obj in v_obj.set.items():
            toks = _expand_field_tokens(s_obj.fields, views_by_alias, v_alias)
            excl = {
                f
                for op, a, fn in toks
                if op == "-"
                for f in (
                    all_fields_flat
                    if (a, fn) == ("*", "*")
                    else view_sets_by_alias.get(a, [])
                    if fn == "*"
                    else [f"{a}.{fn}"]
                )
            }
            sets_list.append(
                ApiLookmlModelExploreSet(
                    name=f"{v_alias}.{s_name}",
                    value=list(
                        dict.fromkeys(
                            f
                            for op, a, fn in toks
                            if op == "+"
                            for f in (
                                all_fields_flat
                                if (a, fn) == ("*", "*")
                                else view_sets_by_alias.get(a, [])
                                if fn == "*"
                                else [f"{a}.{fn}"]
                            )
                            if f not in excl
                        )
                    ),
                )
            )
    for v_alias in view_order_for_sets:
        if v_alias in view_sets_by_alias:
            sets_list.append(
                ApiLookmlModelExploreSet(
                    name=v_alias,
                    value=view_sets_by_alias[v_alias],
                )
            )
    sets_list.append(ApiLookmlModelExploreSet(name="ALL_FIELDS", value=all_fields_flat))

    raw_tbl = exp_obj.sql_table_name or (
        base_view.sql_table_name if isinstance(base_view, LookmlView) else None
    )
    sql_table_name = f"{raw_tbl.strip()}  AS {base_alias}" if raw_tbl else None

    model_label = model_obj.label or _titleize(model_name)
    exp_label = (
        exp_obj.label
        or (base_view.label if isinstance(base_view, LookmlView) else None)
        or _titleize(explore_name)
    )

    turtle_looks = _build_turtle_looks(
        exp_obj, exp_chain, base_alias, project_name, exp_file, exp_line
    )

    cond_filters = [
        {"name": f.field, "value": f.condition}
        for f in (
            _extract_measure_filters(
                (exp_obj.conditionally_filter or {}).get("filters"), base_alias
            )
            or []
        )
    ]
    index_fields: list[str] = []
    if exp_obj.conditionally_filter:
        raw_unless = exp_obj.conditionally_filter.get("unless") or []
        unless_fields = [
            _qualify_field_ref(str(u), base_alias)
            for u in (raw_unless if isinstance(raw_unless, list) else [raw_unless])
            if u
        ]
        dims_by_name = {d.name: d for d in all_dims}
        for u_f in unless_fields:
            if u_f in dims_by_name or not any(
                d.dimension_group == u_f for d in all_dims
            ):
                index_fields.append(u_f)
        for ref_f in [*unless_fields, *(cf["name"] for cf in cond_filters)]:
            d_match = dims_by_name.get(ref_f)
            dg_id = d_match.dimension_group if d_match is not None else ref_f
            if dg_id:
                index_fields.extend(
                    sorted(
                        d.name
                        for d in all_dims
                        if d.dimension_group == dg_id and d.type != "date_raw"
                    )
                )
        index_fields = list(dict.fromkeys(index_fields))

    always_filters = [
        {"name": f.field, "value": f.condition}
        for f in (
            _extract_measure_filters(
                (exp_obj.always_filter or {}).get("filters"), base_alias
            )
            or []
        )
    ]
    dup_errors = [
        *join_errors,
        *_find_view_schema_and_ratio_errors(all_dims, views_by_alias),
        *_find_duplicate_explore_fields(all_dims, all_meas, views_by_alias),
        *_find_raw_sql_aggregate_errors(all_meas),
        *_find_percent_scaling_errors(all_dims, all_meas, views_by_alias),
        *_find_invalid_value_format_errors(all_dims, all_meas, model_obj),
        *_find_case_filter_errors(
            explore_name,
            all_dims,
            all_meas,
            turtle_looks,
            [*always_filters, *cond_filters],
        ),
        *_find_inaccessible_view_ref_errors(
            explore_name,
            {base_alias, *(exp_obj.join or {})},
            (*all_dims, *all_meas, *all_filts, *all_params),
            api_joins,
            views_by_alias=views_by_alias,
            model_views=model_views,
            joined_orig_views={base_view_name, *(jv_name for _, _, jv_name, _ in join_entries)},
        ),
        *_find_test_assert_field_errors(explore_name, base_alias, model_obj),
        *_find_raw_derived_table_errors(views_by_alias, model_views),
        *_find_security_and_agg_table_errors(
            explore_name,
            exp_obj,
            exp_chain,
            base_alias,
            join_entries,
            views_by_alias,
            model_obj,
        ),
    ]
    active_names = {f.name for f in (*all_dims, *all_meas, *all_filts, *all_params)}
    by_q_alias: dict[str, set[str]] = {}
    for a in all_aliases:
        by_q_alias.setdefault(
            _qualify_field_ref(a.name, a.value.split(".", 1)[0]), set()
        ).add(a.value)
    for qa, vals in sorted(by_q_alias.items()):
        if qa in active_names or len(vals) > 1:
            in_active = qa in active_names
            flds = sorted({qa, *vals} if in_active else vals)
            dup_errors.append(
                {
                    "type": "alias_collision",
                    "alias": qa,
                    "fields": flds,
                    "message": (
                        f"Alias '{qa}' on {sorted(vals)} collides with existing field '{qa}'."
                        if in_active
                        else f"Duplicate alias '{qa}' claimed by multiple fields: {flds}."
                    ),
                }
            )

    access_filter_pairs = _extract_access_filter_fields(
        exp_obj.access_filter, base_alias
    )
    api_access_filters: list[dict[str, object]] = [
        {"field": af_f, "user_attribute": af_ua} for af_f, af_ua in access_filter_pairs
    ]
    api_access_filter_fields = [af_f for af_f, _ in access_filter_pairs]

    return ApiLookmlModelExplore(
        id=f"{model_name}::{explore_name}",
        name=explore_name,
        description=exp_obj.description,
        scopes=scopes,
        connection_name=model_obj.connection,
        source_file=Path(exp_file).name if exp_file else f"{model_name}.model.lkml",
        model_name=model_name,
        view_name=base_alias,
        hidden=bool(exp_obj.hidden),
        sql_always_where=exp_obj.sql_always_where.lstrip(" ") if exp_obj.sql_always_where else None,
        sql_table_name=sql_table_name,
        explore_sql_table_name=exp_obj.sql_table_name.strip() if exp_obj.sql_table_name else None,
        access_filters=api_access_filters,
        access_filter_fields=api_access_filter_fields,
        aliases=all_aliases,
        always_filter=always_filters,
        conditionally_filter=cond_filters,
        index_fields=index_fields,
        sets=sets_list,
        tags=list(exp_obj.tags or []),
        errors=dup_errors or None,
        fields=ApiLookmlModelExploreFieldset(
            dimensions=all_dims,
            measures=all_meas,
            filters=all_filts,
            parameters=all_params,
        ),
        joins=api_joins,
        group_label=exp_obj.group_label or model_label,
        always_join=list(exp_obj.always_join or []),
        label=exp_label,
        project_name=project_name,
        title=exp_label,
        lookml_link=_lookml_link(project_name, exp_file, exp_line),
        turtle_looks=turtle_looks,
    )


def lookml_to_all_lookml_models(
    path: Path | str | None = None,
    file: Path | str | None = None,
    lookml: str | None = None,
    *,
    project: LookmlProject | None = None,
    model: str | None = None,
    exclude_hidden: bool = False,
    manifest: Path | str | None = None,
    constants: dict[str, str] | None = None,
) -> list[ApiLookmlModel]:
    """Generate the `all_lookml_models` SDK payload from LookML."""
    # Reads only manifest/model/explore nav metadata; skips with_defaults() deep-copy.
    proj = project or parse_lookml(
        path=path,
        file=file,
        lookml=lookml,
        manifest=manifest,
        constants=constants,
    )
    project_name = _resolve_project_name(proj)
    out: list[ApiLookmlModel] = []

    for m_name, m_obj in (proj.model or {}).items():
        if model and m_name != model:
            continue
        m_label = m_obj.label or _titleize(m_name)
        m_views = m_obj.view or {}
        nav_explores: list[ApiLookmlModelNavExplore] = []
        for e_name in _ordered_model_explore_names(m_name, m_obj, proj):
            e_obj = (m_obj.explore or {}).get(e_name)
            if not isinstance(e_obj, LookmlExplore):
                continue
            if exclude_hidden and e_obj.hidden:
                continue
            bv_name = e_obj.from_ or e_obj.view_name or e_name
            bv = m_views.get(bv_name)
            e_label = (
                e_obj.label
                or (bv.label if isinstance(bv, LookmlView) else None)
                or _titleize(e_name)
            )
            nav_explores.append(
                ApiLookmlModelNavExplore(
                    description=e_obj.description,
                    label=e_label,
                    hidden=bool(e_obj.hidden),
                    group_label=e_obj.group_label or m_label,
                    name=e_name,
                )
            )
        out.append(
            ApiLookmlModel(
                has_content=bool(nav_explores),
                label=m_label,
                name=m_name,
                project_name=project_name,
                unlimited_db_connections=False,
                allowed_db_connection_names=(
                    [m_obj.connection] if m_obj.connection else []
                ),
                explores=nav_explores,
            )
        )
    return out


def lookml_to_lookml_model_explore(
    model: str,
    explore: str,
    path: Path | str | None = None,
    file: Path | str | None = None,
    lookml: str | None = None,
    *,
    project: LookmlProject | None = None,
    exclude_hidden: bool = False,
    manifest: Path | str | None = None,
    constants: dict[str, str] | None = None,
) -> ApiLookmlModelExplore:
    """Generate the `lookml_model_explore` SDK payload for `<model>::<explore>` from LookML."""
    proj = (
        project.with_defaults()
        if project
        else parse_lookml(
            path=path,
            file=file,
            lookml=lookml,
            manifest=manifest,
            constants=constants,
        ).apply_defaults()
    )
    models = proj.model or {}
    m_obj = models.get(model)
    if m_obj is None and len(models) == 1 and "inline" in models:
        m_obj = models["inline"]
    if m_obj is None:
        raise ValueError(f"LookML model not found: {model}")

    exp_obj = (m_obj.explore or {}).get(explore)
    if exp_obj is None:
        raise ValueError(f"LookML explore '{explore}' not found in model '{model}'")
    if not isinstance(exp_obj, LookmlExplore):
        raise TypeError(f"LookML explore '{explore}' must be a LookmlExplore instance")

    view_base_decls, view_ref_decls = _collect_declarations(proj, "view", LookmlView)
    exp_base_decls, exp_ref_decls = _collect_declarations(
        proj, "explore", LookmlExplore
    )
    project_name = _resolve_project_name(proj)
    return _build_explore_from_assembled(
        model,
        m_obj,
        explore,
        exp_obj,
        view_base_decls,
        view_ref_decls,
        exp_base_decls,
        exp_ref_decls,
        project_name,
        exclude_hidden=exclude_hidden,
    )


def parse_lookml_to_api(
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
) -> LookmlToApiResult:
    """Parse LookML and build both `all_lookml_models` and `lookml_model_explores` API payloads."""
    proj = (
        project.with_defaults()
        if project
        else parse_lookml(
            path=path,
            file=file,
            lookml=lookml,
            manifest=manifest,
            constants=constants,
        ).apply_defaults()
    )
    all_models = lookml_to_all_lookml_models(
        project=proj, model=model, exclude_hidden=exclude_hidden
    )
    view_base_decls, view_ref_decls = _collect_declarations(proj, "view", LookmlView)
    exp_base_decls, exp_ref_decls = _collect_declarations(
        proj, "explore", LookmlExplore
    )
    project_name = _resolve_project_name(proj)

    explores_map: dict[str, ApiLookmlModelExplore] = {}
    for m_name, m_obj in (proj.model or {}).items():
        if model and m_name != model:
            continue
        for e_name in _ordered_model_explore_names(m_name, m_obj, proj):
            if explore and e_name != explore:
                continue
            e_obj = (m_obj.explore or {}).get(e_name)
            if not isinstance(e_obj, LookmlExplore):
                continue
            if exclude_hidden and e_obj.hidden:
                continue
            explores_map[f"{m_name}::{e_name}"] = _build_explore_from_assembled(
                m_name,
                m_obj,
                e_name,
                e_obj,
                view_base_decls,
                view_ref_decls,
                exp_base_decls,
                exp_ref_decls,
                project_name,
                exclude_hidden=exclude_hidden,
            )

    return LookmlToApiResult(
        all_lookml_models=all_models,
        lookml_model_explores=explores_map,
    )
