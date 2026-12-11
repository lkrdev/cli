from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, get_args

import typer
from pydantic import BaseModel, Field

from lkr.logger import logger
from lkr.parse.dag import _qualify_field_ref
from lkr.parse.types import (
    ApiLookmlModelExplore,
    ApiLookmlModelExploreField,
    LookmlToApiResult,
)

__all__ = [
    "SUPPORTED_DIALECTS",
    "MeepCompileResult",
    "MeepDialect",
    "MeepWarning",
    "compile_meep_explore",
    "map_looker_dialect",
    "meep_group",
]

meep_group = typer.Typer(
    name="meep",
    help="Multi-Explore Experience Pattern (MEEP) single-Explore LookML generator",
    no_args_is_help=True,
)

MeepDialect = Literal["bigquery_standard_sql", "snowflake", "databricks", "postgres", "alloydb", "mssql"]
_DIALECT_CHOICES: tuple[MeepDialect, ...] = get_args(MeepDialect)
SUPPORTED_DIALECTS: frozenset[str] = frozenset(_DIALECT_CHOICES)
_GITHUB_ISSUES_URL = "https://github.com/lkrdev/cli/issues/new"
_LOOKER_DIALECT_MAP: dict[str, MeepDialect] = {
    "bigquery_standard_sql": "bigquery_standard_sql",
    "bigquery": "bigquery_standard_sql",
    "bq": "bigquery_standard_sql",
    "google_bigquery": "bigquery_standard_sql",
    "snowflake": "snowflake",
    "databricks": "databricks",
    "spark": "databricks",
    "spark_3": "databricks",
    "postgres": "postgres",
    "postgres9_1": "postgres",
    "postgresql": "postgres",
    "google_cloud_postgres": "postgres",
    "azure_postgres": "postgres",
    "alloydb": "alloydb",
    "mssql": "mssql",
    "mssql_2008": "mssql",
    "mssql_2012": "mssql",
    "mssql_2016": "mssql",
    "mssql_2017": "mssql",
    "msazuresql": "mssql",
    "mssqldw": "mssql",
    "sqlserver": "mssql",
}

_MONOTONIC_TIMEFRAMES: tuple[str, ...] = (
    "time",
    "second",
    "minute",
    "hour",
    "date",
    "week",
    "month",
    "quarter",
    "year",
)
_CYCLIC_NUMBER_TIMEFRAMES: frozenset[str] = frozenset(
    {
        "day_of_week_index",
        "day_of_month",
        "day_of_year",
        "hour_of_day",
        "month_num",
        "fiscal_month_num",
        "week_of_year",
    }
)
_CYCLIC_TIMEFRAMES: frozenset[str] = _CYCLIC_NUMBER_TIMEFRAMES | {
    "day_of_week",
    "month_name",
    "quarter_of_year",
    "fiscal_quarter_of_year",
    "time_of_day",
}
_ADDITIVE_MEASURE_TYPES: frozenset[str] = frozenset({"count", "sum", "sum_distinct"})
_POST_SQL_MEASURE_TYPES: frozenset[str] = frozenset({"percent_of_total", "percent_of_previous", "running_total"})
_NUMERIC_TYPES: frozenset[str] = frozenset({"number", "int", "integer", "float", "double"})

_CYCLIC_SQL: dict[str, dict[str, str]] = {
    "bigquery_standard_sql": {
        "day_of_week": "FORMAT_TIMESTAMP('%A', {ts})",
        "day_of_week_index": "MOD(EXTRACT(DAYOFWEEK FROM {ts}) + 5, 7)",
        "day_of_month": "EXTRACT(DAY FROM {ts})",
        "day_of_year": "EXTRACT(DAYOFYEAR FROM {ts})",
        "hour_of_day": "EXTRACT(HOUR FROM {ts})",
        "month_name": "FORMAT_TIMESTAMP('%B', {ts})",
        "month_num": "EXTRACT(MONTH FROM {ts})",
        "fiscal_month_num": "EXTRACT(MONTH FROM {ts})",
        "quarter_of_year": "CONCAT('Q', CAST(EXTRACT(QUARTER FROM {ts}) AS STRING))",
        "fiscal_quarter_of_year": "CONCAT('Q', CAST(EXTRACT(QUARTER FROM {ts}) AS STRING))",
        "week_of_year": "EXTRACT(ISOWEEK FROM {ts})",
        "time_of_day": "FORMAT_TIMESTAMP('%H:%M', {ts})",
    },
    "snowflake": {
        "day_of_week": "DECODE(DAYOFWEEKISO({ts}), 1,'Monday',2,'Tuesday',3,'Wednesday',4,'Thursday',5,'Friday',6,'Saturday',7,'Sunday')",
        "day_of_week_index": "(DAYOFWEEKISO({ts}) - 1)",
        "day_of_month": "EXTRACT(DAY FROM {ts})",
        "day_of_year": "EXTRACT(DOY FROM {ts})",
        "hour_of_day": "EXTRACT(HOUR FROM {ts})",
        "month_name": "MONTHNAME({ts})",
        "month_num": "EXTRACT(MONTH FROM {ts})",
        "fiscal_month_num": "EXTRACT(MONTH FROM {ts})",
        "quarter_of_year": "CONCAT('Q', CAST(EXTRACT(QUARTER FROM {ts}) AS VARCHAR))",
        "fiscal_quarter_of_year": "CONCAT('Q', CAST(EXTRACT(QUARTER FROM {ts}) AS VARCHAR))",
        "week_of_year": "EXTRACT(WEEKISO FROM {ts})",
        "time_of_day": "TO_CHAR({ts}, 'HH24:MI')",
    },
    "databricks": {
        "day_of_week": "DATE_FORMAT({ts}, 'EEEE')",
        "day_of_week_index": "WEEKDAY({ts})",
        "day_of_month": "DAY({ts})",
        "day_of_year": "DAYOFYEAR({ts})",
        "hour_of_day": "HOUR({ts})",
        "month_name": "DATE_FORMAT({ts}, 'MMMM')",
        "month_num": "MONTH({ts})",
        "fiscal_month_num": "MONTH({ts})",
        "quarter_of_year": "CONCAT('Q', CAST(QUARTER({ts}) AS STRING))",
        "fiscal_quarter_of_year": "CONCAT('Q', CAST(QUARTER({ts}) AS STRING))",
        "week_of_year": "WEEKOFYEAR({ts})",
        "time_of_day": "DATE_FORMAT({ts}, 'HH:mm')",
    },
    "postgres": {
        "day_of_week": "TRIM(TO_CHAR({ts}, 'Day'))",
        "day_of_week_index": "(CAST(EXTRACT(ISODOW FROM {ts}) AS INTEGER) - 1)",
        "day_of_month": "CAST(EXTRACT(DAY FROM {ts}) AS INTEGER)",
        "day_of_year": "CAST(EXTRACT(DOY FROM {ts}) AS INTEGER)",
        "hour_of_day": "CAST(EXTRACT(HOUR FROM {ts}) AS INTEGER)",
        "month_name": "TRIM(TO_CHAR({ts}, 'Month'))",
        "month_num": "CAST(EXTRACT(MONTH FROM {ts}) AS INTEGER)",
        "fiscal_month_num": "CAST(EXTRACT(MONTH FROM {ts}) AS INTEGER)",
        "quarter_of_year": "'Q' || CAST(EXTRACT(QUARTER FROM {ts}) AS TEXT)",
        "fiscal_quarter_of_year": "'Q' || CAST(EXTRACT(QUARTER FROM {ts}) AS TEXT)",
        "week_of_year": "CAST(EXTRACT(WEEK FROM {ts}) AS INTEGER)",
        "time_of_day": "TO_CHAR({ts}, 'HH24:MI')",
    },
    "mssql": {
        "day_of_week": "DATENAME(dw, {ts})",
        "day_of_week_index": "((DATEDIFF(DAY, CAST('1900-01-01' AS DATE), CAST({ts} AS DATE)) % 7 + 7) % 7)",
        "day_of_month": "DATEPART(dd, {ts})",
        "day_of_year": "DATEPART(dy, {ts})",
        "hour_of_day": "DATEPART(hh, {ts})",
        "month_name": "DATENAME(month, {ts})",
        "month_num": "DATEPART(mm, {ts})",
        "fiscal_month_num": "DATEPART(mm, {ts})",
        "quarter_of_year": "CONCAT('Q', CAST(DATEPART(qq, {ts}) AS VARCHAR(1)))",
        "fiscal_quarter_of_year": "CONCAT('Q', CAST(DATEPART(qq, {ts}) AS VARCHAR(1)))",
        "week_of_year": "DATEPART(isowk, {ts})",
        "time_of_day": "CONVERT(VARCHAR(5), {ts}, 108)",
    },
}

_REF_RE = re.compile(r"\$\{\s*([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)?(?:::[a-zA-Z0-9_]+)?)\s*\}")
_LOCATION_SQL_RE = re.compile(r"Latitude:\s*(.*?)\s*Longitude:\s*(.*)", re.DOTALL | re.IGNORECASE)
_DURATION_SQL_RE = re.compile(r"Start:\s*(.*?)\s*End:\s*(.*)", re.DOTALL | re.IGNORECASE)
_FILTER_NUM_OP_RE = re.compile(r"^(<>|!=|>=|<=|>|<|=)\s*(-?\d+(?:\.\d+)?)$")
_FILTER_NUM_TO_RE = re.compile(r"^(-?\d+(?:\.\d+)?)?\s+to\s+(-?\d+(?:\.\d+)?)?$", re.IGNORECASE)
_FILTER_NUM_INTERVAL_RE = re.compile(
    r"^([\[\(])\s*(-?\d+(?:\.\d+)?|-?inf)?\s*,\s*(-?\d+(?:\.\d+)?|\+?inf)?\s*([\]\)])$",
    re.IGNORECASE,
)
_SQL_BLOCK_RE = re.compile(r"(?m)(^[ \t]*derived_table:\s*\{\n)?^([ \t]+sql(?:_[a-z_]+)?):(.*?);;", re.DOTALL)
_CTE_CLAUSE_STARTS: tuple[str, ...] = ("SELECT", "FROM ", "WHERE 1 = 1", "{% if _g > 0 %}GROUP BY")
_SQL_TOKEN_RE = re.compile(
    r"(\{\%(?:[^'\"%]|'(?:\\.|[^'])*'|\"(?:\\.|[^\"])*\"|%(?!\}))*\%\}"
    r"|\{\{(?:[^'\"}\n]|'(?:\\.|[^'])*'|\"(?:\\.|[^\"])*\"|\}(?!\}))*\}\}"
    r"|'(?:\\.|''|[^'])*'"
    r'|"(?:\\.|""|[^"])*"'
    r"|`[^`]*`"
    r"|/\*[\s\S]*?\*/)"
    r"|(?:--[^\n]*|\s)+",
)


def _minify_sql_body(body: str) -> str:
    """Collapse a LookML SQL+Liquid body onto one line while stripping `--` comments safely."""

    def _repl(m: re.Match[str]) -> str:
        tok = m.group(1)
        if tok is None:
            return " "
        if tok.startswith("/*"):
            return re.sub(r"\s+", " ", tok)
        if tok.startswith(("{%", "{{")):
            return tok.replace("\r", " ").replace("\n", " ")
        return tok

    return _SQL_TOKEN_RE.sub(_repl, body).strip()


def _minify_cte_sql(body: str, indent: str) -> str:
    """Keep CTE SQL clauses (SELECT/FROM/WHERE/GROUP BY) readable while collapsing Liquid runs."""
    chunks: list[list[str]] = [[]]
    for raw_line in body.splitlines():
        if raw_line.lstrip().startswith(_CTE_CLAUSE_STARTS) and chunks[-1]:
            chunks.append([raw_line])
        else:
            chunks[-1].append(raw_line)
    parts = [s for ch in chunks if (s := _minify_sql_body("\n".join(ch)))]
    return f"\n{indent}".join(parts)


def _collapse_sql_blocks(lookml: str) -> str:
    """Trim non-CTE SQL blocks (`sql_on:`, dimension `sql:`) to one line and collapse Liquid runs in CTEs."""

    def _repl(m: re.Match[str]) -> str:
        dt_hdr, param, body = m.group(1) or "", m.group(2), m.group(3)
        if dt_hdr:
            indent = " " * (len(param) - len(param.lstrip()) + 2)
            return f"{dt_hdr}{param}: {_minify_cte_sql(body, indent)} ;;"
        return f"{param}: {_minify_sql_body(body)} ;;"

    return _SQL_BLOCK_RE.sub(_repl, lookml)


class MeepWarning(BaseModel):
    code: str
    message: str
    explore: str | None = None
    field: str | None = None


class MeepCompileResult(BaseModel):
    explore_name: str
    model_name: str
    dialect: str
    connection_name: str | None = None
    lookml: str
    stream_count: int = 0
    dimension_count: int = 0
    measure_count: int = 0
    date_timeframes: list[str] = Field(default_factory=list)
    warnings: list[MeepWarning] = Field(default_factory=list)


@dataclass(slots=True)
class _DimSource:
    explore_name: str
    sql_expr: str
    lat_expr: str | None = None
    lng_expr: str | None = None
    dep_joins: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _CommonDim:
    slug: str
    label: str
    group_label: str | None = None
    description: str | None = None
    description_locked: bool = False
    field_type: str = "string"
    value_format: str | None = None
    value_format_name: str | None = None
    map_layer_name: str | None = None
    contextual_filter: bool = False
    sources: list[str] = field(default_factory=list)
    by_explore: dict[str, _DimSource] = field(default_factory=dict)


@dataclass(slots=True)
class _StreamMeasure:
    name: str
    fqfn: str
    label: str
    group_label: str | None
    description: str | None
    outer_type: str
    inner_sql: str
    value_format: str | None = None
    value_format_name: str | None = None
    dep_joins: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _JoinSpec:
    name: str
    from_view: str
    join_type: str
    relationship: str
    raw_sql: str | None = None
    sql_on: str | None = None
    sql_where: str | None = None
    sql_table_name: str | None = None
    dep_joins: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _FilterParam:
    name: str
    kind: Literal["filter", "parameter"]
    label: str
    group_label: str | None
    description: str | None
    field_type: str
    default_value: str | None = None
    allowed_values: list[tuple[str, str]] = field(default_factory=list)


@dataclass(slots=True)
class _StreamAccessFilter:
    filter_name: str
    sql_expr: str
    dep_joins: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _Stream:
    stream_id: str
    view_name: str
    view_label: str
    explore_name: str
    base_view_name: str
    base_view_alias: str
    base_sql_table_name: str | None = None
    is_spine: bool = False
    timeline_group: str | None = None
    timeline_raw_sql: str | None = None
    timeline_dep_joins: list[str] = field(default_factory=list)
    joins: list[_JoinSpec] = field(default_factory=list)
    always_joins: list[str] = field(default_factory=list)
    sql_always_where: str | None = None
    access_filters: list[_StreamAccessFilter] = field(default_factory=list)
    sa_pk_hashes: list[tuple[str, str]] = field(default_factory=list)
    dim_slugs: list[str] = field(default_factory=list)
    measures: list[_StreamMeasure] = field(default_factory=list)


def _slugify(text: str) -> str:
    s = re.sub(r"_+", "_", re.sub(r"[^a-z0-9_]+", "_", text.lower())).strip("_")
    return "field" if not s else (f"f_{s}" if s[0].isdigit() else s)


def _quote_lkr_str(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _sql_quote(val: str) -> str:
    return "'" + val.replace("'", "''") + "'"


def _str_type(dialect: str) -> str:
    return {"snowflake": "VARCHAR", "postgres": "TEXT", "mssql": "NVARCHAR(MAX)"}.get(dialect, "STRING")


def map_looker_dialect(raw_dialect: str) -> MeepDialect:
    """Map a Looker dialect name (e.g. `alloydb`, `google_cloud_postgres`, `bigquery`) to a supported MEEP dialect."""
    key = raw_dialect.strip().lower()
    if mapped := _LOOKER_DIALECT_MAP.get(key):
        return mapped
    raise ValueError(
        f"Unsupported dialect '{raw_dialect}'. Supported: {', '.join(_DIALECT_CHOICES)}. "
        f"Please open an issue at {_GITHUB_ISSUES_URL} for maintainers to add support."
    )


def _resolve_field_label(f: ApiLookmlModelExploreField, explore_tags: Sequence[str]) -> str:
    prefix = f"meep-l:{f.name}="
    for tag in explore_tags:
        if tag.startswith(prefix):
            return tag[len(prefix) :].strip()
    for tag in f.tags:
        if tag.startswith("meep-l:"):
            return tag[len("meep-l:") :].strip()
        if tag == "meep-l":
            return f.label_short or f.label or f.name
    if (f.name == "count" or f.name.endswith(".count") or f.label_short == "Count") and f.label:
        return f.label
    return f.label_short or f.label or f.name


def _resolve_group_label(f: ApiLookmlModelExploreField) -> str | None:
    for tag in f.tags:
        if tag.startswith("meep-gl:"):
            return tag[len("meep-gl:") :].strip() or None
        if tag.startswith("meep-viewgroup"):
            return f.view_label or f.view or None
    return f.field_group_label.strip() if f.field_group_label else None


def _resolve_description(f: ApiLookmlModelExploreField) -> tuple[str | None, bool]:
    desc: str | None = f.description or None
    locked = False
    for tag in f.tags:
        if tag == "meep-d":
            locked = True
        elif tag.startswith("meep-d:"):
            desc, locked = tag[len("meep-d:") :].strip(), True
    return desc, locked


def _extract_timeframe_name(f: ApiLookmlModelExploreField) -> str:
    clean_name = f.name.split(".", 1)[-1]
    clean_dg = (f.dimension_group or "").split(".", 1)[-1]
    if clean_dg and clean_name.startswith(f"{clean_dg}_"):
        return clean_name[len(clean_dg) + 1 :]
    return re.sub(r"^(?:date|time)_", "", f.type)


def _is_time_dim(f: ApiLookmlModelExploreField) -> bool:
    if f.type.startswith("duration_"):
        return False
    return bool(
        f.is_timeframe
        or f.type.startswith(("date_", "time_"))
        or f.type in ("date", "time", "datetime")
    )


def _dialect_cast_ts(expr: str, dialect: str) -> str:
    ts_type = {"snowflake": "TIMESTAMP_NTZ", "mssql": "DATETIME2"}.get(dialect, "TIMESTAMP")
    return f"CAST({expr} AS {ts_type})"


def _dialect_trunc_ts(ts_expr: str, grain: str, dialect: str) -> str:
    if dialect == "bigquery_standard_sql":
        return f"TIMESTAMP_TRUNC({ts_expr}, {grain})"
    if dialect == "mssql":
        # Compatible with SQL Server 2008-2022 + Azure SQL (no DATETRUNC); 1900-01-01 is a Monday (DATEFIRST-safe)
        return (
            "{% case _dt_grain %}"
            f'{{% when "SECOND" %}}CONVERT(DATETIME2, CONVERT(VARCHAR(19), {ts_expr}, 120), 120)'
            f"{{% when \"MINUTE\" %}}CONVERT(DATETIME2, CONVERT(VARCHAR(16), {ts_expr}, 120) + ':00', 120)"
            f"{{% when \"HOUR\" %}}CONVERT(DATETIME2, CONVERT(VARCHAR(13), {ts_expr}, 120) + ':00:00', 120)"
            f'{{% when "DAY" %}}CAST(CAST({ts_expr} AS DATE) AS DATETIME2)'
            f"{{% when \"WEEK(MONDAY)\" %}}CAST(DATEADD(DAY, -((DATEDIFF(DAY, CAST('1900-01-01' AS DATE), CAST({ts_expr} AS DATE)) % 7 + 7) % 7), CAST({ts_expr} AS DATE)) AS DATETIME2)"
            f"{{% when \"MONTH\" %}}CONVERT(DATETIME2, CONVERT(VARCHAR(7), {ts_expr}, 120) + '-01 00:00:00', 120)"
            f'{{% when "QUARTER" %}}CAST(DATEFROMPARTS(YEAR({ts_expr}), ((DATEPART(QUARTER, {ts_expr}) - 1) * 3) + 1, 1) AS DATETIME2)'
            f"{{% else %}}CONVERT(DATETIME2, CONVERT(VARCHAR(4), {ts_expr}, 120) + '-01-01 00:00:00', 120)"
            "{% endcase %}"
        )
    unit = "week" if grain.startswith("WEEK") else grain.lower()
    return f"DATE_TRUNC('{unit}', {ts_expr})"


def _dialect_extract_cyclic(ts_expr: str, timeframe: str, dialect: str) -> str:
    tmpl = _CYCLIC_SQL.get(dialect, _CYCLIC_SQL["postgres"]).get(timeframe)
    return tmpl.format(ts=ts_expr) if tmpl else f"CAST({ts_expr} AS {_str_type(dialect)})"


def _dialect_duration_sql(start_expr: str, end_expr: str, unit: str, dialect: str) -> str:
    u = unit.upper()
    if dialect == "bigquery_standard_sql":
        if u in ("YEAR", "QUARTER", "MONTH", "WEEK", "DAY"):
            return f"DATE_DIFF(CAST({end_expr} AS DATE), CAST({start_expr} AS DATE), {u})"
        return f"TIMESTAMP_DIFF(CAST({end_expr} AS TIMESTAMP), CAST({start_expr} AS TIMESTAMP), {u})"
    if dialect == "snowflake":
        return f"DATEDIFF('{u.lower()}', {start_expr}, {end_expr})"
    if dialect == "databricks":
        return f"TIMESTAMPDIFF({u}, {start_expr}, {end_expr})"
    if dialect == "mssql":
        return f"DATEDIFF({u}, {start_expr}, {end_expr})"
    secs = f"EXTRACT(EPOCH FROM (CAST({end_expr} AS TIMESTAMP) - CAST({start_expr} AS TIMESTAMP)))"
    div = {
        "SECOND": "1",
        "MINUTE": "60",
        "HOUR": "3600",
        "DAY": "86400",
        "WEEK": "604800",
        "MONTH": "2629746",
        "QUARTER": "7889238",
        "YEAR": "31556952",
    }.get(u, "86400")
    return f"FLOOR(({secs}) / {div})"


def _dialect_any_value(expr: str, dialect: str) -> str:
    # ponytail: MIN() works on Postgres <16 and MSSQL; ANY_VALUE works on BQ/Snowflake/Databricks
    return f"MIN({expr})" if dialect in ("postgres", "mssql") else f"ANY_VALUE({expr})"


def _dialect_pk_window(dialect: str) -> str:
    if dialect == "mssql":
        return "ROW_NUMBER() OVER (ORDER BY (SELECT NULL))"
    return "ROW_NUMBER() OVER (ORDER BY 1)" if dialect in ("snowflake", "databricks") else "ROW_NUMBER() OVER ()"


def _dialect_null_safe_eq(lhs: str, rhs: str, dialect: str, *, is_timestamp: bool = False) -> str:
    if dialect == "bigquery_standard_sql":
        if is_timestamp:
            return f"COALESCE({lhs}, TIMESTAMP '0001-01-01 00:00:00 UTC') = COALESCE({rhs}, TIMESTAMP '0001-01-01 00:00:00 UTC')"
        return f"COALESCE(CAST({lhs} AS STRING), '__MEEP_NULL__') = COALESCE(CAST({rhs} AS STRING), '__MEEP_NULL__')"
    if dialect == "mssql":
        # Compatible with SQL Server <2022 + Azure SQL (IS NOT DISTINCT FROM requires SQL Server 2022+)
        if is_timestamp:
            return f"COALESCE({lhs}, CAST('0001-01-01 00:00:00' AS DATETIME2)) = COALESCE({rhs}, CAST('0001-01-01 00:00:00' AS DATETIME2))"
        return f"COALESCE(CAST({lhs} AS NVARCHAR(4000)), '__MEEP_NULL__') = COALESCE(CAST({rhs} AS NVARCHAR(4000)), '__MEEP_NULL__')"
    return f"{lhs} IS NOT DISTINCT FROM {rhs}"


def _dialect_string_agg_distinct(expr: str, dialect: str) -> str:
    if dialect == "snowflake":
        return f"LISTAGG(DISTINCT CAST({expr} AS VARCHAR), '|,|')"
    if dialect == "databricks":
        return f"CONCAT_WS('|,|', COLLECT_SET(CAST({expr} AS STRING)))"
    if dialect == "mssql":
        # ponytail: T-SQL STRING_AGG (2017+/Azure SQL) has no DISTINCT modifier; dedup requires a subquery
        return f"STRING_AGG(CAST({expr} AS NVARCHAR(MAX)), '|,|')"
    return f"STRING_AGG(DISTINCT CAST({expr} AS {_str_type(dialect)}), '|,|')"


def _dialect_sa_pk_hash(eff_pk: str, dialect: str) -> str:
    key_str = f"CAST({eff_pk} AS {_str_type(dialect)})"
    if dialect == "bigquery_standard_sql":
        # Mirrors Looker's BigQuery Standard SQL symmetric-aggregate 92-bit MD5 hash
        hi = f"CAST(CAST(CONCAT('0x', SUBSTR(TO_HEX(MD5({key_str})), 1, 15)) AS INT64) AS NUMERIC) * 4294967296"
        lo = f"CAST(CAST(CONCAT('0x', SUBSTR(TO_HEX(MD5({key_str})), 16, 8)) AS INT64) AS NUMERIC)"
        return f"(({hi} + {lo}) * 0.000000001)"
    if dialect == "snowflake":
        return (
            f"(CAST(TO_NUMBER(SUBSTR(MD5({key_str}), 1, 15), 'XXXXXXXXXXXXXXX') AS NUMBER(38, 0)) * 4294967296"
            f" + CAST(TO_NUMBER(SUBSTR(MD5({key_str}), 16, 8), 'XXXXXXXX') AS NUMBER(38, 0)))"
        )
    if dialect == "databricks":
        return (
            f"(CAST(CONV(SUBSTR(MD5({key_str}), 1, 15), 16, 10) AS DECIMAL(38, 0)) * 4294967296"
            f" + CAST(CONV(SUBSTR(MD5({key_str}), 16, 8), 16, 10) AS DECIMAL(38, 0)))"
        )
    if dialect == "mssql":
        # Mirrors Looker's MSSQL symmetric-aggregate HASHBYTES MD5 formula
        return (
            f"(CAST(ABS(CONVERT(BIGINT, SUBSTRING(HASHBYTES('MD5', CONVERT(VARCHAR(64), {eff_pk})), 9, 8))) AS DECIMAL(38, 0)) * CAST(1.0e8 AS DECIMAL(38, 9))"
            f" + CAST(ABS(CONVERT(BIGINT, SUBSTRING(HASHBYTES('MD5', CONVERT(VARCHAR(64), {eff_pk})), 1, 8))) AS DECIMAL(38, 0)))"
        )
    return (
        f"(CAST(('x' || SUBSTR(MD5({key_str}), 1, 15))::bit(60)::bigint AS NUMERIC) * 4294967296"
        f" + CAST(('x' || SUBSTR(MD5({key_str}), 16, 8))::bit(32)::bigint AS NUMERIC))"
    )


def _dialect_sum_distinct(
    sql_exp: str,
    pk_expr: str,
    dialect: str,
    *,
    condition: str | None = None,
    precision: int = 6,
    coalesce_zero: bool = True,
    pk_hash_registry: dict[str, str] | None = None,
) -> str:
    eff_exp = f"CASE WHEN ({condition}) THEN ({sql_exp}) ELSE NULL END" if condition else sql_exp
    eff_pk = f"CASE WHEN ({condition}) THEN ({pk_expr}) ELSE NULL END" if condition else pk_expr
    uniq_sql = _dialect_sa_pk_hash(eff_pk, dialect)
    if pk_hash_registry is not None and '"' not in uniq_sql:
        var = pk_hash_registry.setdefault(uniq_sql, f"_sa_pk_{len(pk_hash_registry)}")
        uniq = f"{{{{ {var} }}}}"
    else:
        uniq = uniq_sql
    if dialect == "bigquery_standard_sql":
        mult = 10 ** (precision - 9)
        raw = f"((SUM(DISTINCT (CAST(ROUND(COALESCE({eff_exp}, 0) * ({mult} * 1.0), 9) AS NUMERIC) + {uniq})) - SUM(DISTINCT {uniq})) / ({mult} * 1.0))"
        out = f"CAST({raw} AS FLOAT64)"
        return f"COALESCE({out}, 0)" if coalesce_zero else out
    mult = 10**precision
    num_t = {"snowflake": "NUMBER(38, 0)", "databricks": "DECIMAL(38, 0)", "mssql": "DECIMAL(38, 0)"}.get(dialect, "NUMERIC")
    raw = f"((SUM(DISTINCT (CAST(FLOOR(COALESCE({eff_exp}, 0) * ({mult} * 1.0)) AS {num_t}) + {uniq})) - SUM(DISTINCT {uniq})) / ({mult} * 1.0))"
    return f"COALESCE({raw}, 0)" if coalesce_zero else raw


def _dialect_avg_distinct(
    sql_exp: str,
    pk_expr: str,
    dialect: str,
    *,
    condition: str | None = None,
    pk_hash_registry: dict[str, str] | None = None,
) -> str:
    sum_part = _dialect_sum_distinct(
        sql_exp, pk_expr, dialect, condition=condition, coalesce_zero=False, pk_hash_registry=pk_hash_registry
    )
    prefix = f"({condition}) AND " if condition else ""
    cnt = f"COUNT(DISTINCT CASE WHEN {prefix}({sql_exp}) IS NOT NULL THEN ({pk_expr}) ELSE NULL END)"
    flt = {"bigquery_standard_sql": "FLOAT64", "mssql": "FLOAT"}.get(dialect, "DOUBLE PRECISION")
    return f"(({sum_part}) / NULLIF(CAST({cnt} AS {flt}), 0.0))"


def _compile_looker_filter_to_sql(col_sql: str, condition: str, field_type: str) -> str:
    raw = condition.strip()
    if not raw:
        return "1 = 1"
    ftype = field_type.lower()
    if ftype == "yesno":
        return {
            "yes": f"({col_sql})",
            "true": f"({col_sql})",
            "1": f"({col_sql})",
            "no": f"(NOT ({col_sql}))",
            "false": f"(NOT ({col_sql}))",
            "0": f"(NOT ({col_sql}))",
            "null": f"({col_sql}) IS NULL",
            "-null": f"({col_sql}) IS NOT NULL",
            "not null": f"({col_sql}) IS NOT NULL",
        }.get(raw.lower(), f"({col_sql})")

    is_num = ftype in _NUMERIC_TYPES or ftype.startswith("duration_")
    pos: list[str] = []
    neg: list[str] = []
    for part in (p.strip() for p in raw.split(",") if p.strip()):
        is_neg = part.upper().startswith("NOT ") or (
            part.startswith("-") and not (is_num and len(part) > 1 and part[1].isdigit())
        )
        tok = part[4:].strip() if part.upper().startswith("NOT ") else (part[1:].strip() if is_neg else part)
        up = tok.upper()
        if up == "NULL":
            (neg if is_neg else pos).append(f"({col_sql}) IS {'NOT ' if is_neg else ''}NULL")
            continue
        if up == "EMPTY":
            (neg if is_neg else pos).append(
                f"(({col_sql}) IS NOT NULL AND ({col_sql}) != '')"
                if is_neg
                else f"(({col_sql}) IS NULL OR ({col_sql}) = '')"
            )
            continue
        if is_num:
            if m := _FILTER_NUM_OP_RE.match(tok):
                op, num = m.groups()
                if op in ("!=", "<>"):
                    neg.append(f"(({col_sql}) != {num} OR ({col_sql}) IS NULL)")
                    continue
                clause = f"({col_sql}) {op} {num}"
            elif m := _FILTER_NUM_TO_RE.match(tok):
                bounds = [b for b in (f"({col_sql}) >= {m.group(1)}" if m.group(1) else "", f"({col_sql}) <= {m.group(2)}" if m.group(2) else "") if b]
                clause = f"({' AND '.join(bounds)})" if bounds else "1 = 1"
            elif m := _FILTER_NUM_INTERVAL_RE.match(tok):
                lb, lo, hi, rb = m.groups()
                bounds = [
                    b
                    for b in (
                        f"({col_sql}) {'>=' if lb == '[' else '>'} {lo}" if lo and "inf" not in lo.lower() else "",
                        f"({col_sql}) {'<=' if rb == ']' else '<'} {hi}" if hi and "inf" not in hi.lower() else "",
                    )
                    if b
                ]
                clause = f"({' AND '.join(bounds)})" if bounds else "1 = 1"
            else:
                clause = f"({col_sql}) = {tok}"
        else:
            unesc = tok.replace("^_", "_").replace("^%", "%")
            is_like = ("%" in tok and "^%" not in tok) or ("_" in tok and "^_" not in tok)
            clause = f"({col_sql}) {'LIKE' if is_like else '='} {_sql_quote(tok if is_like else unesc)}"
        (neg if is_neg else pos).append(f"(NOT ({clause}) OR ({col_sql}) IS NULL)" if is_neg else clause)

    combined = [*(["(" + " OR ".join(pos) + ")"] if pos else []), *(["(" + " AND ".join(neg) + ")"] if neg else [])]
    return " AND ".join(combined) if combined else "1 = 1"


class _ExploreSqlResolver:
    """Resolves `${TABLE}` / `${view.field}` references and symmetric-aggregate fanout inside one explore."""

    def __init__(
        self,
        explore: ApiLookmlModelExplore,
        dialect: str,
        param_name_map: Mapping[str, str],
    ) -> None:
        self.dialect = dialect
        self.param_name_map = param_name_map
        self.pk_hash_registry: dict[str, str] = {}
        self.base_alias = explore.view_name or explore.name
        self.view_alias_set: set[str] = {self.base_alias, *(j.name for j in explore.joins)}
        self.field_map: dict[str, ApiLookmlModelExploreField] = {}
        self.pk_by_view: dict[str, str] = {}

        for f in (
            *explore.fields.dimensions,
            *explore.fields.measures,
            *explore.fields.filters,
            *explore.fields.parameters,
        ):
            self.field_map[f.name] = f
            if f.primary_key:
                self.pk_by_view[f.scope or f.view or f.name.split(".", 1)[0]] = f.name

        self.joins: list[_JoinSpec] = []
        self.join_by_name: dict[str, _JoinSpec] = {}
        self.always_joins: list[str] = list(explore.always_join)

        for j in explore.joins:
            deps: set[str] = set(j.required_joins or [])
            raw_sql: str | None = None
            sql_on: str | None = None
            if j.sql:
                raw_sql, r_deps = self.resolve_expr(j.sql, default_view=j.name)
                deps.update(r_deps)
            elif j.sql_on:
                sql_on, on_deps = self.resolve_expr(j.sql_on, default_view=j.name)
                deps.update(on_deps)
            elif j.sql_foreign_key:
                fk_sql, fk_deps = self.resolve_expr(j.sql_foreign_key, default_view=self.base_alias)
                deps.update(fk_deps)
                if pk_name := self.pk_by_view.get(j.name):
                    pk_sql, _ = self.resolve_field_sql(pk_name)
                    sql_on = f"({fk_sql}) = ({pk_sql})"
            elif j.foreign_key:
                fk_sql, fk_deps = self.resolve_field_sql(_qualify_field_ref(j.foreign_key, self.base_alias))
                deps.update(fk_deps)
                if pk_name := self.pk_by_view.get(j.name):
                    pk_sql, _ = self.resolve_field_sql(pk_name)
                    sql_on = f"({fk_sql}) = ({pk_sql})"

            sql_where: str | None = None
            if j.sql_where:
                sql_where, w_deps = self.resolve_expr(j.sql_where, default_view=j.name)
                deps.update(w_deps)

            deps.discard(j.name)
            deps.discard(self.base_alias)
            spec = _JoinSpec(
                name=j.name,
                from_view=j.from_ or j.name,
                join_type=j.type or "left_outer",
                relationship=j.relationship or "many_to_one",
                raw_sql=raw_sql,
                sql_on=sql_on,
                sql_where=sql_where,
                sql_table_name=j.sql_table_name.strip() if j.sql_table_name else None,
                dep_joins=sorted(d for d in deps if d in self.view_alias_set and d != self.base_alias),
            )
            self.joins.append(spec)
            self.join_by_name[j.name] = spec

        # Mirror Looker's symmetric-aggregate fanout rules
        self.always_fanned_views: set[str] = set()
        self.fanout_triggers: dict[str, set[str]] = {}
        m2m = {j.name for j in self.joins if j.relationship == "many_to_many"}
        o2m = {j.name for j in self.joins if j.relationship == "one_to_many"}
        if o2m or m2m:
            self.fanout_triggers[self.base_alias] = o2m | m2m
        for j in self.joins:
            if j.relationship in ("many_to_one", "many_to_many"):
                self.always_fanned_views.add(j.name)
            elif j.relationship == "one_to_one":
                if any(p in self.always_fanned_views for p in (j.dep_joins or [self.base_alias])):
                    self.always_fanned_views.add(j.name)
                elif o2m or m2m:
                    self.fanout_triggers[j.name] = o2m | m2m
            elif j.relationship == "one_to_many" and (other := (o2m - {j.name}) | m2m):
                self.fanout_triggers[j.name] = other

    def pk_sql_for_view(self, view_alias: str) -> str | None:
        pk_name = self.pk_by_view.get(view_alias)
        return self.resolve_field_sql(pk_name)[0] if pk_name else None

    def _rewrite_param_liquid(self, expr: str) -> str:
        if not self.param_name_map or ("{%" not in expr and "{{" not in expr):
            return expr
        out = expr
        for src_name, meep_name in self.param_name_map.items():
            short = src_name.split(".", 1)[-1]
            out = re.sub(
                rf"(\{{%\s*(?:parameter|condition)\s+)(?:{re.escape(src_name)}|{re.escape(short)})(\s*%\}})",
                rf"\1meep_common.{meep_name}\2",
                out,
            )
            out = re.sub(
                rf"(\{{\{{\s*)(?:{re.escape(src_name)}|{re.escape(short)})(\._parameter_value\s*\}}\}})",
                rf"\1meep_common.{meep_name}\2",
                out,
            )
        return out

    def resolve_expr(
        self, raw_sql: str, *, default_view: str, visited: frozenset[str] = frozenset()
    ) -> tuple[str, set[str]]:
        deps: set[str] = {default_view} if default_view != self.base_alias and default_view in self.view_alias_set else set()

        def _sub(match: re.Match[str]) -> str:
            tok = match.group(1).split("::", 1)[0]
            if tok == "TABLE":
                return default_view
            if tok.endswith(".SQL_TABLE_NAME"):
                return match.group(0)
            full_ref = _qualify_field_ref(tok, default_view)
            ref_view = full_ref.split(".", 1)[0]
            if ref_view != self.base_alias and ref_view in self.view_alias_set:
                deps.add(ref_view)
            if full_ref in visited or full_ref not in self.field_map:
                return full_ref
            resolved, sub_deps = self.resolve_field_sql(full_ref, visited=visited | {full_ref})
            deps.update(sub_deps)
            return f"({resolved})"

        resolved = self._rewrite_param_liquid(_REF_RE.sub(_sub, raw_sql.strip()))
        # Strip SQL `--` line comments even in multi-line mode so trailing comments never swallow `AS alias,`
        return (_minify_sql_body(resolved) if "--" in resolved else resolved), deps

    def _field_deps(self, f: ApiLookmlModelExploreField, scope: str) -> set[str]:
        deps: set[str] = {scope} if scope != self.base_alias and scope in self.view_alias_set else set()
        for rj in f.required_joins or ():
            if rj != self.base_alias and rj in self.view_alias_set:
                deps.add(rj)
        for rf in f.required_fields or ():
            rv = rf.split(".", 1)[0] if "." in rf else scope
            if rv != self.base_alias and rv in self.view_alias_set:
                deps.add(rv)
        return deps

    def resolve_field_sql(
        self, full_name: str, *, visited: frozenset[str] = frozenset()
    ) -> tuple[str, set[str]]:
        f = self.field_map.get(full_name)
        if not f:
            v = full_name.split(".", 1)[0]
            return full_name, ({v} if v != self.base_alias and v in self.view_alias_set else set())

        scope = f.scope or f.view or full_name.split(".", 1)[0]
        deps = self._field_deps(f, scope)

        if f.sql_case:
            whens: list[str] = []
            else_expr = "NULL"
            for item in f.sql_case:
                cond = item.condition.strip()
                if not cond or cond.lower() == "else":
                    else_expr = _sql_quote(item.value)
                else:
                    r_cond, c_deps = self.resolve_expr(cond, default_view=scope, visited=visited | {full_name})
                    deps.update(c_deps)
                    whens.append(f"WHEN {r_cond} THEN {_sql_quote(item.value)}")
            if whens:
                return f"CASE {' '.join(whens)} ELSE {else_expr} END", deps

        raw_sql = (f.sql or "").strip()
        if f.type.startswith("duration_") and (m := _DURATION_SQL_RE.match(raw_sql)):
            s_expr, s_deps = self.resolve_expr(m.group(1), default_view=scope, visited=visited | {full_name})
            e_expr, e_deps = self.resolve_expr(m.group(2), default_view=scope, visited=visited | {full_name})
            return _dialect_duration_sql(s_expr, e_expr, f.type[len("duration_") :], self.dialect), deps | s_deps | e_deps

        if not raw_sql:
            return f"{scope}.{full_name.split('.', 1)[-1]}", deps
        expr, sub_deps = self.resolve_expr(raw_sql, default_view=scope, visited=visited | {full_name})
        return expr, deps | sub_deps

    def resolve_location_sql(self, full_name: str) -> tuple[str, str, set[str]] | None:
        f = self.field_map.get(full_name)
        if not f or not (m := _LOCATION_SQL_RE.match((f.sql or "").strip())):
            return None
        scope = f.scope or f.view or full_name.split(".", 1)[0]
        lat, lat_d = self.resolve_expr(m.group(1), default_view=scope, visited=frozenset({full_name}))
        lng, lng_d = self.resolve_expr(m.group(2), default_view=scope, visited=frozenset({full_name}))
        deps = lat_d | lng_d | ({scope} if scope != self.base_alias and scope in self.view_alias_set else set())
        return lat, lng, deps

    def compile_measure_sql(
        self,
        msr: ApiLookmlModelExploreField,
        *,
        warnings: list[MeepWarning],
        explore_name: str,
        visited: frozenset[str] = frozenset(),
    ) -> tuple[str, set[str]]:
        scope = msr.scope or msr.view or msr.name.split(".", 1)[0]
        mtype = (msr.type or "count").lower()
        deps = self._field_deps(msr, scope)

        filter_conds: list[str] = []
        for mf in msr.filters or []:
            full_ff = _qualify_field_ref(mf.field, scope)
            ff_meta = self.field_map.get(full_ff)
            ff_sql, ff_deps = self.resolve_field_sql(full_ff)
            deps.update(ff_deps)
            filter_conds.append(_compile_looker_filter_to_sql(ff_sql, mf.condition, ff_meta.type if ff_meta else "string"))
        cond_sql = " AND ".join(filter_conds) if filter_conds else None

        if mtype in ("number", "yesno", "string"):
            def _sub_msr(match: re.Match[str]) -> str:
                tok = match.group(1).split("::", 1)[0]
                if tok == "TABLE":
                    return scope
                full_ref = _qualify_field_ref(tok, scope)
                target = self.field_map.get(full_ref)
                if target and target.category == "measure" and full_ref not in visited:
                    sub_sql, sub_deps = self.compile_measure_sql(
                        target, warnings=warnings, explore_name=explore_name, visited=visited | {msr.name}
                    )
                    deps.update(sub_deps)
                    return f"({sub_sql})"
                sub_sql, sub_deps = self.resolve_field_sql(full_ref, visited=visited | {msr.name})
                deps.update(sub_deps)
                return f"({sub_sql})"

            return self._rewrite_param_liquid(_REF_RE.sub(_sub_msr, (msr.sql or "").strip())), deps

        val_expr: str | None = None
        if msr.sql and msr.sql.strip():
            val_expr, v_deps = self.resolve_expr(msr.sql, default_view=scope, visited=visited | {msr.name})
            deps.update(v_deps)

        pk_expr = self.pk_sql_for_view(scope)
        if msr.sql_distinct_key and msr.sql_distinct_key.strip():
            dk_expr, dk_deps = self.resolve_expr(msr.sql_distinct_key, default_view=scope, visited=visited | {msr.name})
            deps.update(dk_deps)
            pk_expr = dk_expr
        always_fanned = scope in self.always_fanned_views or mtype in (
            "sum_distinct",
            "average_distinct",
            "median_distinct",
            "percentile_distinct",
        )
        cond_triggers = sorted(self.fanout_triggers.get(scope, set()))

        def _wrap(target: str) -> str:
            return f"CASE WHEN ({cond_sql}) THEN ({target}) ELSE NULL END" if cond_sql else target

        def _non_fanned() -> str:
            if mtype == "count":
                if scope != self.base_alias and pk_expr:
                    return f"COUNT(CASE WHEN ({cond_sql}) THEN ({pk_expr}) ELSE NULL END)" if cond_sql else f"COUNT({pk_expr})"
                return f"COUNT(CASE WHEN ({cond_sql}) THEN 1 ELSE NULL END)" if cond_sql else "COUNT(*)"
            if mtype == "count_distinct":
                return f"COUNT(DISTINCT {_wrap(val_expr or pk_expr or f'{scope}.id')})"
            if mtype in ("sum", "sum_distinct"):
                return f"COALESCE(SUM({_wrap(val_expr or '0')}), 0)"
            if mtype in ("average", "average_distinct"):
                return f"AVG({_wrap(val_expr or '0')})"
            if mtype in ("min", "max"):
                return f"{mtype.upper()}({_wrap(val_expr or 'NULL')})"
            if mtype == "list":
                return _dialect_string_agg_distinct(_wrap(val_expr or "NULL"), self.dialect)
            if mtype in ("median", "median_distinct"):
                inner = _wrap(val_expr or "NULL")
                return (
                    f"APPROX_QUANTILES({inner}, 2)[OFFSET(1)]"
                    if self.dialect == "bigquery_standard_sql"
                    else f"PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY {inner})"
                )
            return f"SUM({val_expr or 'NULL'})"

        def _fanned() -> str:
            if mtype in ("count_distinct", "min", "max", "list"):
                return _non_fanned()
            if not pk_expr:
                warnings.append(
                    MeepWarning(
                        code="missing_primary_key_symmetric_aggregate",
                        explore=explore_name,
                        field=msr.name,
                        message=(
                            f"View '{scope}' in explore '{explore_name}' is fanned out for measure "
                            f"'{msr.name}' ({mtype}) but has no primary_key; falling back to non-symmetric aggregate."
                        ),
                    )
                )
                return _non_fanned()
            if mtype == "count":
                return f"COUNT(DISTINCT {_wrap(pk_expr)})"
            if mtype in ("sum", "sum_distinct"):
                return _dialect_sum_distinct(
                    val_expr or "0", pk_expr, self.dialect, condition=cond_sql, pk_hash_registry=self.pk_hash_registry
                )
            if mtype in ("average", "average_distinct"):
                return _dialect_avg_distinct(
                    val_expr or "0", pk_expr, self.dialect, condition=cond_sql, pk_hash_registry=self.pk_hash_registry
                )
            return _non_fanned()

        if mtype in ("count_distinct", "min", "max", "list"):
            return _non_fanned(), deps
        if always_fanned:
            return _fanned(), deps
        if cond_triggers:
            trig = " or ".join(f"_need_{_slugify(t)}" for t in cond_triggers)
            return f"{{% if {trig} %}} {_fanned()} {{% else %}} {_non_fanned()} {{% endif %}}", deps
        return _non_fanned(), deps


def _expand_transitive_joins(initial: set[str], join_by_name: Mapping[str, _JoinSpec]) -> list[str]:
    seen, stack = set(initial), list(initial)
    while stack:
        if spec := join_by_name.get(stack.pop()):
            for dep in spec.dep_joins:
                if dep not in seen and dep in join_by_name:
                    seen.add(dep)
                    stack.append(dep)
    return sorted(seen)


def _outer_measure_type(source_type: str) -> str:
    low = source_type.lower()
    if low in _ADDITIVE_MEASURE_TYPES:
        return "sum"
    return "min" if low == "min" else "max"


def _liquid_coalesce(sources: Sequence[str], col_expr: str, null_expr: str = "NULL") -> str:
    if len(sources) == 1:
        return f"{'${TABLE}' if sources[0] == 'TABLE' else sources[0]}.{col_expr}"
    parts = [
        (
            f"{{% if _meep_need_common %}} ${{TABLE}}.{col_expr}, {{% endif %}}"
            if s == "TABLE"
            else (
                f"{{% if _meep_need_common %}} meep_common.{col_expr}, {{% endif %}}"
                if s == "meep_common"
                else f"{{% if {s}._in_query %}} {s}.{col_expr}, {{% endif %}}"
            )
        )
        for s in sources
    ]
    return f"COALESCE({' '.join(parts)} {null_expr})"


def _render_field_meta(
    lines: list[str],
    *,
    label: str | None = None,
    group_label: str | None = None,
    description: str | None = None,
    field_type: str | None = None,
    value_format_name: str | None = None,
    value_format: str | None = None,
    map_layer_name: str | None = None,
) -> None:
    if label:
        lines.append(f'    label: "{_quote_lkr_str(label)}"')
    if group_label:
        lines.append(f'    group_label: "{_quote_lkr_str(group_label)}"')
    if description:
        lines.append(f'    description: "{_quote_lkr_str(description)}"')
    if field_type:
        lines.append(f"    type: {field_type}")
    if value_format_name:
        lines.append(f"    value_format_name: {value_format_name}")
    elif value_format:
        lines.append(f'    value_format: "{_quote_lkr_str(value_format)}"')
    if map_layer_name:
        lines.append(f"    map_layer_name: {map_layer_name}")


def _render_date_grain_liquid(monotonic_tfs: Sequence[str], cyclic_tfs: Sequence[str], indent: str) -> list[str]:
    lines = [
        f"{indent}{{% assign _dt_sel = false %}}",
        f'{indent}{{% assign _dt_grain = "" %}}',
        f"{indent}{{% assign _dt_filt = false %}}",
    ]
    if not monotonic_tfs:
        return lines
    coarser = [tf for tf in ("month", "quarter", "year") if tf in monotonic_tfs]
    if "week" in monotonic_tfs and coarser:
        cond = " or ".join(f"meep_common.date_{tf}._is_selected" for tf in coarser)
        lines.append(f"{indent}{{% assign _dt_has_mqy = false %}}")
        lines.append(f"{indent}{{% if {cond} %}}{{% assign _dt_has_mqy = true %}}{{% endif %}}")

    branches: list[tuple[str, str]] = []
    if "time" in monotonic_tfs or "second" in monotonic_tfs:
        branches.append(
            (" or ".join(f"meep_common.date_{tf}._is_selected" for tf in ("time", "second") if tf in monotonic_tfs), "SECOND")
        )
    for tf, grain in (("minute", "MINUTE"), ("hour", "HOUR"), ("date", "DAY")):
        if tf in monotonic_tfs:
            branches.append((f"meep_common.date_{tf}._is_selected", grain))
    if "week" in monotonic_tfs and coarser:
        branches.append(("meep_common.date_week._is_selected and _dt_has_mqy", "DAY"))
    for tf, grain in (("week", "WEEK(MONDAY)"), ("month", "MONTH"), ("quarter", "QUARTER"), ("year", "YEAR")):
        if tf in monotonic_tfs:
            branches.append((f"meep_common.date_{tf}._is_selected", grain))

    for i, (cond, grain) in enumerate(branches):
        lines.append(f"{indent}{{% {'if' if i == 0 else 'elsif'} {cond} %}}")
        lines.append(f'{indent}  {{% assign _dt_sel = true %}}{{% assign _dt_grain = "{grain}" %}}')
    if branches:
        lines.append(f"{indent}{{% endif %}}")

    lines.append(f'{indent}{{% assign _dt_tfs = "{",".join(f"date_{tf}" for tf in monotonic_tfs)}" | split: "," %}}')
    lines.append(f"{indent}{{% for _tf in _dt_tfs %}}{{% if meep_common[_tf]._is_filtered %}}{{% assign _dt_filt = true %}}{{% endif %}}{{% endfor %}}")
    if cyclic_tfs:
        lines.append(f'{indent}{{% assign _dt_cyc = "{",".join(f"date_{tf}" for tf in cyclic_tfs)}" | split: "," %}}')
        lines.append(f"{indent}{{% for _cf in _dt_cyc %}}{{% if meep_common[_cf]._in_query %}}{{% assign _dt_filt = true %}}{{% endif %}}{{% endfor %}}")
    return lines


def _render_need_common_liquid(
    stream_names: Sequence[str],
    partial_orphan_groups: Sequence[tuple[tuple[str, ...], list[str]]],
    *,
    indent: str = "      ",
) -> list[str]:
    out = [
        f"{indent}{{% assign _meep_any_stream = false %}}",
        f"{indent}{{% if {' or '.join(f'{sn}._in_query' for sn in stream_names)} %}}{{% assign _meep_any_stream = true %}}{{% endif %}}",
        f"{indent}{{% assign _meep_need_common = false %}}",
        f"{indent}{{% unless _meep_any_stream %}}{{% assign _meep_need_common = true %}}{{% endunless %}}",
    ]
    for grp_idx, (owners, field_names) in enumerate(partial_orphan_groups):
        out.extend(
            [
                f"{indent}{{% unless {' or '.join(f'{o}._in_query' for o in owners)} %}}",
                f'{indent}  {{% assign _po_{grp_idx} = "{",".join(field_names)}" | split: "," %}}',
                f"{indent}  {{% for _p in _po_{grp_idx} %}}{{% if meep_common[_p]._in_query %}}{{% assign _meep_need_common = true %}}{{% endif %}}{{% endfor %}}",
                f"{indent}{{% endunless %}}",
            ]
        )
    return out


def _render_cte_body(
    *,
    stream: _Stream,
    common_dims: Mapping[str, _CommonDim],
    has_date: bool,
    monotonic_tfs: Sequence[str],
    cyclic_tfs: Sequence[str],
    dialect: str,
    include_measures: bool,
    indent: str,
) -> list[str]:
    """Emit dynamic-grain SELECT / FROM / JOIN / WHERE / GROUP BY shared by `meep_common` and `meep_stream_*`."""
    st_has_date = has_date and stream.timeline_raw_sql is not None
    st_dims = [slug for slug in stream.dim_slugs if slug in common_dims]
    out: list[str] = [f"{indent}{{% assign _g = 0 %}}"]
    if include_measures:
        for sa_var, sa_sql in stream.sa_pk_hashes:
            out.append(f'{indent}{{% assign {sa_var} = "{sa_sql}" %}}')

    if st_has_date:
        out.extend(_render_date_grain_liquid(monotonic_tfs, cyclic_tfs, indent))
    else:
        out.extend(
            [
                f"{indent}{{% assign _dt_sel = false %}}",
                f'{indent}{{% assign _dt_grain = "" %}}',
                f"{indent}{{% assign _dt_filt = false %}}",
            ]
        )

    # Join dependency flags (prune unreachable joins so excluded meep-x PDTs never trigger Looker RefParser)
    af_joins = {jn for saf in stream.access_filters for jn in saf.dep_joins}
    dims_by_join: dict[str, list[str]] = {}
    for slug in st_dims:
        for jn in common_dims[slug].by_explore[stream.explore_name].dep_joins:
            dims_by_join.setdefault(jn, []).append(slug)
    msrs_by_join: dict[str, list[str]] = {}
    if include_measures:
        for m in stream.measures:
            for jn in m.dep_joins:
                msrs_by_join.setdefault(jn, []).append(m.name)
    seed_joins: set[str] = {
        *stream.always_joins,
        *af_joins,
        *(stream.timeline_dep_joins if st_has_date else ()),
        *dims_by_join,
        *msrs_by_join,
    }
    reachable = set(_expand_transitive_joins(seed_joins, {j.name: j for j in stream.joins}))
    active_joins = [j for j in stream.joins if j.name in reachable]
    join_names = [j.name for j in active_joins]

    for jn in join_names:
        init = "true" if (jn in stream.always_joins or jn in af_joins) else "false"
        out.append(f"{indent}{{% assign _need_{_slugify(jn)} = {init} %}}")
    if st_has_date and any(jn in join_names for jn in stream.timeline_dep_joins):
        out.append(f"{indent}{{% if _dt_sel or _dt_filt %}}")
        for jn in stream.timeline_dep_joins:
            if jn in join_names:
                out.append(f"{indent}  {{% assign _need_{_slugify(jn)} = true %}}")
        out.append(f"{indent}{{% endif %}}")
    for jn in join_names:
        if slugs := dims_by_join.get(jn):
            cf_slugs = [f"{s}_filter" for s in slugs if common_dims[s].contextual_filter]
            out.append(f'{indent}{{% assign _jd_{_slugify(jn)} = "{",".join([*slugs, *cf_slugs])}" | split: "," %}}')
            out.append(f"{indent}{{% for _d in _jd_{_slugify(jn)} %}}{{% if meep_common[_d]._in_query %}}{{% assign _need_{_slugify(jn)} = true %}}{{% endif %}}{{% endfor %}}")
        if include_measures and (mnames := msrs_by_join.get(jn)):
            out.append(f'{indent}{{% assign _jm_{_slugify(jn)} = "{",".join(mnames)}" | split: "," %}}')
            out.append(f"{indent}{{% for _m in _jm_{_slugify(jn)} %}}{{% if {stream.view_name}[_m]._in_query %}}{{% assign _need_{_slugify(jn)} = true %}}{{% endif %}}{{% endfor %}}")
    for j in reversed(active_joins):
        for dep in j.dep_joins:
            if dep in join_names:
                out.append(f"{indent}{{% if _need_{_slugify(j.name)} %}}{{% assign _need_{_slugify(dep)} = true %}}{{% endif %}}")

    # 2-phase SELECT: Phase 1 (_is_selected, positions 1.._g), Phase 2 (ANY_VALUE + measures + _meep_cross + _pk)
    out.append(f"{indent}SELECT")
    ind2 = f"{indent}  "
    ts_expr = _dialect_cast_ts(stream.timeline_raw_sql, dialect) if st_has_date and stream.timeline_raw_sql else None
    if ts_expr:
        out.append(f"{ind2}{{% if _dt_sel %}}{{% assign _g = _g | plus: 1 %}}{_dialect_trunc_ts(ts_expr, '{{ _dt_grain }}', dialect)} AS _meep_date,{{% endif %}}")
        for ctf in cyclic_tfs:
            out.append(f"{ind2}{{% if meep_common.date_{ctf}._is_selected %}}{{% assign _g = _g | plus: 1 %}}{_dialect_extract_cyclic(ts_expr, ctf, dialect)} AS _meep_date_{ctf},{{% endif %}}")
    for slug in st_dims:
        cd, src = common_dims[slug], common_dims[slug].by_explore[stream.explore_name]
        if cd.field_type == "location" and src.lat_expr and src.lng_expr:
            out.append(f"{ind2}{{% if meep_common.{slug}._is_selected %}}{{% assign _g = _g | plus: 2 %}}{src.lat_expr} AS {slug}__lat, {src.lng_expr} AS {slug}__lng,{{% endif %}}")
        else:
            out.append(f"{ind2}{{% if meep_common.{slug}._is_selected %}}{{% assign _g = _g | plus: 1 %}}{src.sql_expr} AS {slug},{{% endif %}}")

    if ts_expr:
        out.append(f"{ind2}{{% if _dt_sel == false and _dt_filt %}}{_dialect_any_value(ts_expr, dialect)} AS _meep_date,{{% endif %}}")
        for ctf in cyclic_tfs:
            out.append(f"{ind2}{{% if meep_common.date_{ctf}._is_selected == false and meep_common.date_{ctf}._is_filtered %}}{_dialect_any_value(_dialect_extract_cyclic(ts_expr, ctf, dialect), dialect)} AS _meep_date_{ctf},{{% endif %}}")
    for slug in st_dims:
        cd, src = common_dims[slug], common_dims[slug].by_explore[stream.explore_name]
        if cd.field_type == "location" and src.lat_expr and src.lng_expr:
            out.append(f"{ind2}{{% if meep_common.{slug}._is_selected == false and meep_common.{slug}._is_filtered %}}{_dialect_any_value(src.lat_expr, dialect)} AS {slug}__lat, {_dialect_any_value(src.lng_expr, dialect)} AS {slug}__lng,{{% endif %}}")
        else:
            out.append(f"{ind2}{{% if meep_common.{slug}._is_selected == false and meep_common.{slug}._is_filtered %}}{_dialect_any_value(src.sql_expr, dialect)} AS {slug},{{% endif %}}")

    if include_measures:
        for m in stream.measures:
            out.append(f"{ind2}{{% if {stream.view_name}.{m.name}._in_query %}}{m.inner_sql} AS {m.name},{{% endif %}}")

    out.append(f"{ind2}1 AS _meep_cross,")
    out.append(f"{ind2}{{% if _g > 0 %}}{_dialect_pk_window(dialect)}{{% else %}}1{{% endif %}} AS _pk")

    # FROM + pruned JOINs (supports sql_on, foreign_key, sql_foreign_key, and raw `join: { sql: ... }`)
    base_tbl = stream.base_sql_table_name or f"${{{stream.base_view_name}.SQL_TABLE_NAME}}"
    out.append(f"{indent}FROM {base_tbl} AS {stream.base_view_alias}")
    for j in active_joins:
        out.append(f"{indent}{{% if _need_{_slugify(j.name)} %}}")
        if j.raw_sql:
            out.append(f"{ind2}{j.raw_sql}")
        else:
            kw = {"left_outer": "LEFT JOIN", "inner": "INNER JOIN", "full_outer": "FULL OUTER JOIN", "cross": "CROSS JOIN"}.get(j.join_type.lower(), "LEFT JOIN")
            tbl = j.sql_table_name or f"${{{j.from_view}.SQL_TABLE_NAME}}"
            on_part = f" ON {j.sql_on}" if j.sql_on and j.join_type.lower() != "cross" else ""
            out.append(f"{ind2}{kw} {tbl} AS {j.name}{on_part}")
        out.append(f"{indent}{{% endif %}}")

    # WHERE (explore sql_always_where + active join.sql_where + stream-scoped access_filters + contextual filters)
    out.append(f"{indent}WHERE 1 = 1")
    if stream.sql_always_where:
        out.append(f"{ind2}AND ({stream.sql_always_where})")
    for j in active_joins:
        if j.sql_where:
            # Looker applies join.sql_where in WHERE iff the join is active
            out.append(f"{ind2}{{% if _need_{_slugify(j.name)} %}}AND ({j.sql_where}){{% endif %}}")
    for saf in stream.access_filters:
        # Never gate access_filter behind _is_filtered (Looker leaves _is_filtered false for access_filters)
        out.append(f"{ind2}AND ({{% condition meep_common.{saf.filter_name} %}} {saf.sql_expr} {{% endcondition %}})")
    if ts_expr:
        out.append(f"{ind2}{{% if meep_common.date_filter._is_filtered %}}AND ({{% condition meep_common.date_filter %}} {ts_expr} {{% endcondition %}}){{% endif %}}")
        if monotonic_tfs:
            out.append(f"{ind2}{{% for _tf in _dt_tfs %}}{{% if meep_common[_tf]._is_filtered %}}{{% assign _f = meep_common[_tf] %}}AND ({{% condition _f %}} {ts_expr} {{% endcondition %}}){{% endif %}}{{% endfor %}}")
        for ctf in cyclic_tfs:
            out.append(f"{ind2}{{% if meep_common.date_{ctf}._is_filtered %}}AND ({{% condition meep_common.date_{ctf} %}} {_dialect_extract_cyclic(ts_expr, ctf, dialect)} {{% endcondition %}}){{% endif %}}")
    for slug in st_dims:
        if common_dims[slug].field_type == "location":
            continue
        expr = common_dims[slug].by_explore[stream.explore_name].sql_expr
        out.append(f"{ind2}{{% if meep_common.{slug}._is_filtered %}}AND ({{% condition meep_common.{slug} %}} {expr} {{% endcondition %}}){{% endif %}}")
        if common_dims[slug].contextual_filter:
            out.append(f"{ind2}{{% if meep_common.{slug}_filter._is_filtered %}}AND ({{% condition meep_common.{slug}_filter %}} {expr} {{% endcondition %}}){{% endif %}}")

    if dialect == "mssql":
        # T-SQL rejects positional `GROUP BY 1, 2`; emit explicit selected expressions
        gb_parts: list[str] = ["{% assign _gb_any = false %}"]
        if ts_expr:
            gb_parts.append(
                f"{{% if _dt_sel %}}{{% assign _gb_any = true %}}{_dialect_trunc_ts(ts_expr, '{{ _dt_grain }}', dialect)}{{% endif %}}"
            )
            for ctf in cyclic_tfs:
                gb_parts.append(
                    f"{{% if meep_common.date_{ctf}._is_selected %}}{{% if _gb_any %}}, {{% endif %}}{{% assign _gb_any = true %}}{_dialect_extract_cyclic(ts_expr, ctf, dialect)}{{% endif %}}"
                )
        for slug in st_dims:
            cd, src = common_dims[slug], common_dims[slug].by_explore[stream.explore_name]
            expr = f"{src.lat_expr}, {src.lng_expr}" if (cd.field_type == "location" and src.lat_expr and src.lng_expr) else src.sql_expr
            gb_parts.append(
                f"{{% if meep_common.{slug}._is_selected %}}{{% if _gb_any %}}, {{% endif %}}{{% assign _gb_any = true %}}{expr}{{% endif %}}"
            )
        out.append(f"{indent}{{% if _g > 0 %}}GROUP BY {' '.join(gb_parts)}{{% endif %}}")
    else:
        out.append(f"{indent}{{% if _g > 0 %}}GROUP BY {{% for _i in (1.._g) %}}{{% unless forloop.first %}}, {{% endunless %}}{{{{ _i }}}}{{% endfor %}}{{% endif %}}")
    return out


def _render_fanout_diagnostics_dim(
    *,
    streams: Sequence[_Stream],
    common_dims: Mapping[str, _CommonDim],
    has_date: bool,
    monotonic_tfs: Sequence[str],
    cyclic_tfs: Sequence[str],
    dialect: str,
) -> list[str]:
    """Emit a selectable `meep_common.fanned_out_measures` column reporting measures repeated over missing dims."""
    all_dim_slugs = sorted(common_dims)
    all_dt_fields = [*(f"date_{tf}" for tf in monotonic_tfs), *(f"date_{ctf}" for ctf in cyclic_tfs)]
    null_str = f"CAST(NULL AS {_str_type(dialect)})"
    lines = [
        "  dimension: fanned_out_measures {",
        '    label: "Fanned Out Measures"',
        '    group_label: "MEEP Diagnostics"',
        '    description: "Lists active measures evaluated at a coarser grain than the selected dimensions (and which selected dimensions each measure is missing)."',
        "    type: string",
        "    sql:",
        '      {% assign _fo_out = "" %}',
    ]
    for st in streams:
        if not st.measures:
            continue
        st_dim_set = set(st.dim_slugs)
        missing_pairs = [
            f"{slug}|{_quote_lkr_str(common_dims[slug].label).replace('|', ' ').replace(',', ' ').replace(chr(39), '')}"
            for slug in all_dim_slugs
            if slug not in st_dim_set
        ]
        missing_date = has_date and st.timeline_raw_sql is None and bool(all_dt_fields)
        if not missing_pairs and not missing_date:
            continue
        msr_pairs = [
            f"{m.name}|{_quote_lkr_str(m.label).replace('|', ' ').replace(',', ' ').replace(chr(39), '')}"
            for m in st.measures
        ]
        lines.append(f"      {{% if {st.view_name}._in_query %}}")
        lines.append('        {% assign _st_miss = "" %}')
        if missing_date:
            lines.append(f'        {{% assign _st_dt = "{",".join(all_dt_fields)}" | split: "," %}}')
            lines.append("        {% assign _st_dt_hit = false %}")
            lines.append("        {% for _dtf in _st_dt %}{% if meep_common[_dtf]._is_selected %}{% assign _st_dt_hit = true %}{% endif %}{% endfor %}")
            lines.append('        {% if _st_dt_hit %}{% assign _st_miss = "Date" %}{% endif %}')
        if missing_pairs:
            lines.append(f'        {{% assign _st_md = "{",".join(missing_pairs)}" | split: "," %}}')
            lines.append("        {% for _pair in _st_md %}")
            lines.append('          {% assign _kv = _pair | split: "|" %}')
            lines.append("          {% if meep_common[_kv.first]._is_selected %}")
            lines.append('            {% if _st_miss != "" %}{% assign _st_miss = _st_miss | append: ", " %}{% endif %}')
            lines.append("            {% assign _st_miss = _st_miss | append: _kv.last %}")
            lines.append("          {% endif %}")
            lines.append("        {% endfor %}")
        lines.append('        {% if _st_miss != "" %}')
        lines.append(f'          {{% assign _st_ms = "{",".join(msr_pairs)}" | split: "," %}}')
        lines.append("          {% for _mpair in _st_ms %}")
        lines.append('            {% assign _mk = _mpair | split: "|" %}')
        lines.append(f"            {{% if {st.view_name}[_mk.first]._is_selected %}}")
        lines.append('              {% if _fo_out != "" %}{% assign _fo_out = _fo_out | append: "; " %}{% endif %}')
        lines.append('              {% assign _fo_out = _fo_out | append: _mk.last | append: " (missing: " | append: _st_miss | append: ")" %}')
        lines.append("            {% endif %}")
        lines.append("          {% endfor %}")
        lines.append("        {% endif %}")
        lines.append("      {% endif %}")
    lines.extend(
        [
            f"      CASE WHEN ${{TABLE}}._pk IS NOT NULL OR ${{TABLE}}._pk IS NULL THEN {{% if _fo_out != \"\" %}}'{{{{ _fo_out }}}}'{{% else %}}{null_str}{{% endif %}} END ;;",
            "  }",
            "",
        ]
    )
    return lines


def compile_meep_explore(
    api_result: LookmlToApiResult,
    *,
    dialect: MeepDialect | str,
    model_name: str | None = None,
    explores: Sequence[str] | None = None,
    explore_name: str | None = None,
    strict: bool = False,
    single_line_sql: bool = False,
) -> MeepCompileResult:
    """Compile a parsed LookML project (`LookmlToApiResult`) into a single MEEP `.explore.lkml`."""
    by_model: dict[str, list[ApiLookmlModelExplore]] = {}
    for exp in api_result.lookml_model_explores.values():
        by_model.setdefault(exp.model_name, []).append(exp)
    if not by_model:
        raise ValueError("No LookML explores found in input project.")

    if model_name:
        if model_name not in by_model:
            raise ValueError(f"Model '{model_name}' not found. Available: {', '.join(sorted(by_model))}")
        resolved_model = model_name
    elif len(by_model) == 1:
        resolved_model = next(iter(by_model))
    else:
        raise ValueError(f"Multiple models found ({', '.join(sorted(by_model))}). Specify --model <name>.")

    raw_explores = sorted(by_model[resolved_model], key=lambda e: e.name)
    if explores:
        allowed = set(explores)
        raw_explores = [e for e in raw_explores if e.name in allowed]
        if not raw_explores:
            raise ValueError(f"None of requested explores {sorted(allowed)} found in model '{resolved_model}'.")

    active_dialect = map_looker_dialect(dialect)
    sql_dialect = "postgres" if active_dialect == "alloydb" else active_dialect
    detected_conn = next((e.connection_name for e in raw_explores if e.connection_name), None)

    out_explore_name = explore_name or f"meep_{_slugify(resolved_model)}"
    warnings: list[MeepWarning] = []
    common_dims: dict[str, _CommonDim] = {}
    streams: list[_Stream] = []
    filter_params: dict[str, _FilterParam] = {}
    global_access_filters: dict[str, tuple[str, str]] = {}
    explore_dim_groups_tfs: dict[str, dict[str, set[str]]] = {}
    active_timelines_by_explore: dict[str, set[str]] = {}
    base_date_timeline: tuple[str, str] | None = None
    spine_dim_stream: dict[str, str] = {}

    for exp in raw_explores:
        exp_tags = exp.tags
        is_spine = "meep-spine" in exp_tags
        if (
            exp.name == out_explore_name
            or "meep-x" in exp_tags
            or "meep-generated" in exp_tags
            or (exp.hidden and "meep-i" not in exp_tags and not is_spine)
        ):
            continue

        base_alias = exp.view_name or exp.name
        excluded_scopes = {t[len("meep-x:") :].strip() for t in exp_tags if t.startswith("meep-x:")}
        included_scopes = {t[len("meep-i:") :].strip() for t in exp_tags if t.startswith("meep-i:")}

        param_name_map: dict[str, str] = {}
        for kind_str, bucket in (("filter", exp.fields.filters), ("parameter", exp.fields.parameters)):
            for fp in bucket:
                if (
                    (fp.hidden and "meep-i" not in fp.tags and fp.scope not in included_scopes)
                    or "meep-x" in fp.tags
                    or fp.scope in excluded_scopes
                ):
                    continue
                short = fp.name.split(".", 1)[-1]
                fp_slug = _slugify(f"{exp.name}_{fp.name}") if short in filter_params else _slugify(short)
                param_name_map[fp.name] = fp_slug
                if fp_slug not in filter_params:
                    filter_params[fp_slug] = _FilterParam(
                        name=fp_slug,
                        kind="filter" if kind_str == "filter" else "parameter",
                        label=_resolve_field_label(fp, exp_tags),
                        group_label=_resolve_group_label(fp),
                        description=fp.description or None,
                        field_type=fp.type or "string",
                        default_value=fp.default_filter_value,
                        allowed_values=[(e.label or e.value, e.value) for e in (fp.enumerations or [])],
                    )

        resolver = _ExploreSqlResolver(exp, sql_dialect, param_name_map)

        # Scan time dimension_groups
        view_ddt: dict[str, str] = {}
        dg_tfs: dict[str, set[str]] = {}
        dg_raw_sql: dict[str, tuple[str, list[str]]] = {}
        for dim in exp.fields.dimensions:
            if dim.scope in excluded_scopes or not dim.dimension_group or not _is_time_dim(dim):
                continue
            dtx = {t[len("meep-dtx:") :].strip() for t in dim.tags if t.startswith("meep-dtx:")}
            tf = _extract_timeframe_name(dim)
            if "meep-ddt" in dim.tags and dim.scope:
                view_ddt[dim.scope] = dim.dimension_group
            if "meep-bdt" in dim.tags and base_date_timeline is None:
                base_date_timeline = (exp.name, dim.dimension_group)
            if tf != "raw" and not dim.hidden and tf not in dtx:
                dg_tfs.setdefault(dim.dimension_group, set()).add(tf)
            if dim.dimension_group not in dg_raw_sql:
                d_sql, d_deps = resolver.resolve_field_sql(dim.name)
                dg_raw_sql[dim.dimension_group] = (d_sql, _expand_transitive_joins(d_deps, resolver.join_by_name))
        explore_dim_groups_tfs[exp.name] = dg_tfs

        # Stream-scoped hidden `filter: _af_<ua>` targets for explore `access_filter:` blocks
        stream_afs: list[_StreamAccessFilter] = []
        for af in exp.access_filters:
            af_field, af_ua = str(af.get("field") or ""), str(af.get("user_attribute") or "")
            if not af_field or not af_ua:
                continue
            af_meta = resolver.field_map.get(af_field)
            af_raw_t = (af_meta.type if af_meta else "string").lower()
            af_type = "number" if af_raw_t in _NUMERIC_TYPES or af_raw_t.startswith("duration_") else "string"
            af_fname = f"_af_{_slugify(af_ua)}"
            if af_fname in global_access_filters and global_access_filters[af_fname][1] != af_type:
                af_fname = f"_af_{_slugify(af_ua)}_{af_type}"
            global_access_filters[af_fname] = (af_ua, af_type)
            af_sql, af_deps = resolver.resolve_field_sql(af_field)
            stream_afs.append(
                _StreamAccessFilter(
                    filter_name=af_fname,
                    sql_expr=af_sql,
                    dep_joins=_expand_transitive_joins(af_deps, resolver.join_by_name),
                )
            )

        # Common dimensions
        seen_label: dict[str, list[str]] = {}
        exp_dim_slugs: list[str] = []
        for dim in exp.fields.dimensions:
            if "meep-x" in dim.tags or dim.scope in excluded_scopes:
                continue
            if dim.hidden and "meep-i" not in dim.tags and dim.scope not in included_scopes:
                continue
            if _is_time_dim(dim) and "meep-i" not in dim.tags:
                continue
            label = _resolve_field_label(dim, exp_tags)
            group_label = _resolve_group_label(dim)
            common_key = f"{group_label} > {label}" if group_label else label
            slug = _slugify(common_key)
            if slug == "date" or slug.startswith("date_"):
                slug = f"dim_{slug}"
            fqfn = f"{resolved_model}.{exp.name}.{dim.name}"
            seen_label.setdefault(common_key, []).append(fqfn)

            lat_expr: str | None = None
            lng_expr: str | None = None
            if dim.type == "location":
                loc = resolver.resolve_location_sql(dim.name)
                if not loc:
                    continue
                lat_expr, lng_expr, raw_deps = loc
                sql_expr = f"{lat_expr}, {lng_expr}"
            else:
                sql_expr, raw_deps = resolver.resolve_field_sql(dim.name)

            desc, desc_locked = _resolve_description(dim)
            dsrc = _DimSource(
                explore_name=exp.name,
                sql_expr=sql_expr,
                lat_expr=lat_expr,
                lng_expr=lng_expr,
                dep_joins=_expand_transitive_joins(raw_deps, resolver.join_by_name),
            )
            is_cf = "meep-cf" in dim.tags and dim.type != "location"
            if slug not in common_dims:
                common_dims[slug] = _CommonDim(
                    slug=slug,
                    label=label,
                    group_label=group_label,
                    description=desc,
                    description_locked=desc_locked,
                    field_type="number" if dim.type.startswith("duration_") else dim.type,
                    value_format=dim.value_format,
                    value_format_name=dim.value_format_name,
                    map_layer_name=dim.map_layer.name if dim.map_layer else None,
                    contextual_filter=is_cf,
                    sources=[fqfn],
                    by_explore={exp.name: dsrc},
                )
            else:
                cd = common_dims[slug]
                if fqfn not in cd.sources:
                    cd.sources.append(fqfn)
                cd.by_explore.setdefault(exp.name, dsrc)
                if is_cf:
                    cd.contextual_filter = True
                if desc is not None and (desc_locked or not cd.description_locked):
                    cd.description = desc
                if desc_locked:
                    cd.description_locked = True
            if slug not in exp_dim_slugs:
                exp_dim_slugs.append(slug)

        for ck, fqfns in seen_label.items():
            if len(fqfns) > 1:
                warnings.append(
                    MeepWarning(
                        code="ambiguous_labels_in_explore",
                        explore=exp.name,
                        message=f"Ambiguous dimension label '{ck}' across {fqfns} in explore '{exp.name}'. Disambiguate with meep-gl:, meep-viewgroup, or meep-x.",
                    )
                )

        # Measures grouped by timeline
        msrs_by_tl: dict[str | None, list[_StreamMeasure]] = {}
        seen_mnames: set[str] = set()
        seen_mlabels: dict[str, list[str]] = {}
        for msr in exp.fields.measures:
            if "meep-x" in msr.tags or msr.scope in excluded_scopes:
                continue
            if msr.hidden and "meep-i" not in msr.tags and msr.scope not in included_scopes:
                continue
            if (msr.type or "").lower() in _POST_SQL_MEASURE_TYPES:
                warnings.append(
                    MeepWarning(
                        code="unsupported_post_sql_measure",
                        explore=exp.name,
                        field=msr.name,
                        message=f"Skipping post-SQL measure '{msr.name}' (type: {msr.type}) in explore '{exp.name}'; define it via Table Calculations or refine +meep_<model>.",
                    )
                )
                continue
            if sql_dialect == "mssql" and (msr.type or "").lower() in ("median", "median_distinct"):
                warnings.append(
                    MeepWarning(
                        code="unsupported_dialect_measure",
                        explore=exp.name,
                        field=msr.name,
                        message=f"Skipping measure '{msr.name}' (type: {msr.type}) in explore '{exp.name}': MSSQL does not support GROUP BY median aggregates.",
                    )
                )
                continue
            linked_dg: str | None = None
            for tag in msr.tags:
                if tag.startswith("meep-ldt:"):
                    cand = tag[len("meep-ldt:") :].strip()
                    if cand in dg_raw_sql:
                        linked_dg = cand
                    else:
                        warnings.append(
                            MeepWarning(
                                code="invalid_timeline_link",
                                explore=exp.name,
                                field=msr.name,
                                message=f"Measure '{msr.name}' in explore '{exp.name}' declares meep-ldt:{cand}, which does not exist in this explore; falling back to default timeline.",
                            )
                        )
                    break
            if linked_dg is None:
                linked_dg = view_ddt.get(msr.scope) or view_ddt.get(base_alias)
            if linked_dg is None and dg_raw_sql:
                warnings.append(
                    MeepWarning(
                        code="missing_timeline_link",
                        explore=exp.name,
                        field=msr.name,
                        message=f"Measure '{msr.name}' in explore '{exp.name}' has no meep-ldt tag and no meep-ddt default date; treating as timeless stream.",
                    )
                )
            inner_sql, m_deps = resolver.compile_measure_sql(msr, warnings=warnings, explore_name=exp.name)
            label = _resolve_field_label(msr, exp_tags)
            desc, _ = _resolve_description(msr)
            m_name = _slugify(msr.name)
            if m_name in seen_mnames:
                m_name = _slugify(f"{exp.name}_{msr.name}")
            seen_mnames.add(m_name)
            fqfn = f"{resolved_model}.{exp.name}.{msr.name}"
            seen_mlabels.setdefault(label, []).append(fqfn)
            msrs_by_tl.setdefault(linked_dg, []).append(
                _StreamMeasure(
                    name=m_name,
                    fqfn=fqfn,
                    label=label,
                    group_label=_resolve_group_label(msr),
                    description=desc,
                    outer_type=_outer_measure_type(msr.type),
                    inner_sql=inner_sql,
                    value_format=msr.value_format,
                    value_format_name=msr.value_format_name,
                    dep_joins=_expand_transitive_joins(m_deps, resolver.join_by_name),
                )
            )

        for mlbl, fqfns in seen_mlabels.items():
            if len(fqfns) > 1:
                warnings.append(
                    MeepWarning(
                        code="ambiguous_measure_labels_in_explore",
                        explore=exp.name,
                        message=f"Ambiguous measure label '{mlbl}' across {fqfns} in explore '{exp.name}'.",
                    )
                )

        # Allow 0-measure explores when explicitly tagged `meep-spine` (catalog dimension spine!)
        if not msrs_by_tl:
            if is_spine and exp_dim_slugs:
                msrs_by_tl[None] = []
            else:
                continue

        src_base_view = next(
            (f.original_view for f in (*exp.fields.dimensions, *exp.fields.measures) if f.scope == base_alias and f.original_view),
            base_alias,
        )
        always_joins = set(resolver.always_joins)
        sql_always_where: str | None = None
        if exp.sql_always_where:
            sql_always_where, aw_deps = resolver.resolve_expr(exp.sql_always_where, default_view=base_alias)
            always_joins.update(_expand_transitive_joins(aw_deps, resolver.join_by_name))

        multi_tl = len(msrs_by_tl) > 1
        exp_label = exp.label or exp.title or exp.name.replace("_", " ").title()
        for tl_dg, t_msrs in sorted(msrs_by_tl.items(), key=lambda kv: kv[0] or ""):
            if tl_dg:
                active_timelines_by_explore.setdefault(exp.name, set()).add(tl_dg)
                tl_slug = _slugify(tl_dg)
                stream_id = tl_slug if tl_slug.startswith(_slugify(exp.name)) else _slugify(f"{exp.name}_{tl_slug}")
                tl_raw, tl_deps = dg_raw_sql[tl_dg]
                tl_suffix = f" ({tl_dg.split('.')[-1].replace('_', ' ').title()})" if multi_tl else ""
            else:
                stream_id, tl_raw, tl_deps = _slugify(exp.name), None, []
                tl_suffix = " (Timeless)" if multi_tl else ""

            joined_msrs = " ".join(m.inner_sql for m in t_msrs)
            used_sa = [(v, h) for h, v in resolver.pk_hash_registry.items() if f"{{{{ {v} }}}}" in joined_msrs]
            st_view = f"{out_explore_name}__{stream_id}"
            if is_spine:
                for slug in exp_dim_slugs:
                    spine_dim_stream.setdefault(slug, st_view)
            streams.append(
                _Stream(
                    stream_id=stream_id,
                    view_name=st_view,
                    view_label=f"{exp_label}{tl_suffix}",
                    explore_name=exp.name,
                    base_view_name=src_base_view,
                    base_view_alias=base_alias,
                    base_sql_table_name=exp.explore_sql_table_name,
                    is_spine=is_spine,
                    timeline_group=tl_dg,
                    timeline_raw_sql=tl_raw,
                    timeline_dep_joins=tl_deps,
                    joins=resolver.joins,
                    always_joins=sorted(always_joins),
                    sql_always_where=sql_always_where,
                    access_filters=stream_afs,
                    sa_pk_hashes=used_sa,
                    dim_slugs=exp_dim_slugs,
                    measures=t_msrs,
                )
            )

    if not streams:
        raise ValueError(f"No active MEEP streams found in model '{resolved_model}'.")

    # Unified Date timeframe intersection + parity check
    tf_sets = [
        tfs
        for en, dgs in sorted(active_timelines_by_explore.items())
        for dg in sorted(dgs)
        if (tfs := explore_dim_groups_tfs.get(en, {}).get(dg))
    ]
    unified_tfs: list[str] = []
    if tf_sets:
        inter, union = set.intersection(*tf_sets), set.union(*tf_sets)
        if inter != union:
            warnings.append(
                MeepWarning(
                    code="timeframe_parity_mismatch",
                    message=f"Active MEEP timelines have mismatched timeframes (extra: {sorted(union - inter)}; intersection: {sorted(inter)}). Use meep-dtx:<timeframe> to enforce exact parity.",
                )
            )
        unified_tfs = sorted(inter)
    monotonic_tfs = [tf for tf in _MONOTONIC_TIMEFRAMES if tf in unified_tfs]
    cyclic_tfs = [tf for tf in unified_tfs if tf in _CYCLIC_TIMEFRAMES]

    # Non-collapsing measure label check across explores
    global_msr_labels: dict[str, list[str]] = {}
    for st in streams:
        for m in st.measures:
            global_msr_labels.setdefault(m.label, []).append(m.fqfn)
    for mlbl, fqfns in global_msr_labels.items():
        if len({f.split(".")[1] for f in fqfns if len(f.split(".")) >= 2}) > 1:
            warnings.append(
                MeepWarning(
                    code="ambiguous_measures_across_explores",
                    message=f"Measure label '{mlbl}' appears across multiple explores ({fqfns}). Use explore-level meep-l:<field>=<Label> to distinguish them.",
                )
            )

    if strict and warnings:
        raise ValueError(
            f"MEEP --strict validation failed with {len(warnings)} warning(s):\n"
            + "\n".join(f"  - [{w.code}] {w.message}" for w in warnings)
        )

    lookml = _render_explore_lkml(
        explore_name=out_explore_name,
        model_name=resolved_model,
        dialect=sql_dialect,
        display_dialect=active_dialect,
        common_dims=common_dims,
        streams=streams,
        monotonic_tfs=monotonic_tfs,
        cyclic_tfs=cyclic_tfs,
        filter_params=filter_params,
        global_access_filters=[(fn, ua, ft) for fn, (ua, ft) in sorted(global_access_filters.items())],
        base_date_timeline=base_date_timeline,
        spine_dim_stream=spine_dim_stream,
    )
    if single_line_sql:
        lookml = _collapse_sql_blocks(lookml)
    return MeepCompileResult(
        explore_name=out_explore_name,
        model_name=resolved_model,
        dialect=active_dialect,
        connection_name=detected_conn,
        lookml=lookml,
        stream_count=len(streams),
        dimension_count=len(common_dims),
        measure_count=sum(len(s.measures) for s in streams),
        date_timeframes=[*monotonic_tfs, *cyclic_tfs],
        warnings=warnings,
    )


def _render_explore_lkml(
    *,
    explore_name: str,
    model_name: str,
    dialect: str,
    display_dialect: str | None = None,
    common_dims: Mapping[str, _CommonDim],
    streams: Sequence[_Stream],
    monotonic_tfs: Sequence[str],
    cyclic_tfs: Sequence[str],
    filter_params: Mapping[str, _FilterParam],
    global_access_filters: Sequence[tuple[str, str, str]],
    base_date_timeline: tuple[str, str] | None,
    spine_dim_stream: Mapping[str, str],
) -> str:
    # Order spine streams first so fact streams FULL OUTER JOIN cleanly onto active spines
    ordered_streams = [*[s for s in streams if s.is_spine], *[s for s in streams if not s.is_spine]]
    stream_names = [s.view_name for s in ordered_streams]
    streams_with_date = [s for s in ordered_streams if s.timeline_raw_sql is not None]
    has_date = bool(monotonic_tfs or cyclic_tfs) and bool(streams_with_date)
    owning_streams = {slug: [s for s in ordered_streams if slug in s.dim_slugs] for slug in common_dims}

    fallback_stream = max(
        ordered_streams,
        key=lambda st: (
            sum(1 for slug, ow in owning_streams.items() if 2 <= len(ow) < len(ordered_streams) and slug in st.dim_slugs)
            + int(has_date and st.timeline_raw_sql is not None),
            int(base_date_timeline is not None and st.explore_name == base_date_timeline[0] and st.timeline_group == base_date_timeline[1]),
            len(st.dim_slugs),
        ),
    )
    fb_dim_set = {slug for slug in fallback_stream.dim_slugs if slug in common_dims}
    fb_has_date = has_date and fallback_stream.timeline_raw_sql is not None

    # Identify partial-overlap dims/dates served by `meep_common` when none of their owning streams is active.
    # ponytail: a rare multi-owner dim outside `fallback_stream` falls back to `required_joins: [owners[0]]`.
    partial_orphan_map: dict[tuple[str, ...], list[str]] = {}
    forced_single_owner: set[str] = set()
    if fb_has_date and len(streams_with_date) < len(ordered_streams):
        dt_fields = [*(f"date_{tf}" for tf in monotonic_tfs), *(f"date_{ctf}" for ctf in cyclic_tfs)]
        if dt_fields:
            partial_orphan_map.setdefault(tuple(s.view_name for s in streams_with_date), []).extend(dt_fields)
    for slug in sorted(common_dims):
        owners = owning_streams[slug]
        if slug in spine_dim_stream:
            continue
        if 2 <= len(owners) < len(ordered_streams):
            if slug in fb_dim_set:
                partial_orphan_map.setdefault(tuple(s.view_name for s in owners), []).append(slug)
            else:
                forced_single_owner.add(slug)
    partial_orphan_groups = list(partial_orphan_map.items())
    has_partial_orphans = bool(partial_orphan_groups)
    ts_null = {
        "snowflake": "CAST(NULL AS TIMESTAMP_NTZ)",
        "mssql": "CAST(NULL AS DATETIME2)",
    }.get(dialect, "CAST(NULL AS TIMESTAMP)")

    common_view_id = f"{explore_name}__common"
    lines: list[str] = [
        "# Auto-generated by `lkr tools meep generate`",
        f"# Source model: {model_name} | Dialect: {display_dialect or dialect}",
        f"# Streams: {', '.join(s.stream_id + (' [spine]' if s.is_spine else '') for s in ordered_streams)}",
        f"# Refine downstream via `explore: +{explore_name} {{ ... }}` — do not hand-edit this file.",
        "",
        f"view: {common_view_id} {{",
        '  label: "Dimensions"',
        "  derived_table: {",
        "    sql:",
        *_render_need_common_liquid(stream_names, partial_orphan_groups, indent="      "),
        "      {% unless _meep_need_common %}",
        "        SELECT 1 AS _pk, 0 AS _meep_cross FROM (SELECT 1 AS _x) AS _t WHERE 1 = 0",
        "      {% else %}",
        *_render_cte_body(
            stream=fallback_stream,
            common_dims=common_dims,
            has_date=has_date,
            monotonic_tfs=monotonic_tfs,
            cyclic_tfs=cyclic_tfs,
            dialect=dialect,
            include_measures=False,
            indent="        ",
        ),
        "      {% endunless %} ;;",
        "  }",
        "",
        "  dimension: _pk {",
        "    primary_key: yes",
        "    hidden: yes",
        "    type: number",
        "    sql: ${TABLE}._pk ;;",
        "  }",
        "",
    ]

    # Unified Date dimension_group + cyclic timeframes
    if has_date and monotonic_tfs:
        dt_names = [s.view_name for s in streams_with_date]
        dt_any = " or ".join(f"{sn}._in_query" for sn in dt_names)
        lines.extend(
            [
                "  filter: date_filter {",
                '    label: "Date Filter (Fact Streams Only)"',
                '    group_label: "Date"',
                '    description: "Filters timestamped fact streams without dropping zero-activity rows from timeless meep-spine catalogs."',
                "    type: date",
                "  }",
                "",
                "  dimension_group: date {",
                '    label: "Date"',
                '    group_label: "Date"',
                "    type: time",
                f"    datatype: {'datetime' if dialect == 'mssql' else 'timestamp'}",
                "    convert_tz: no",
                f"    timeframes: [{', '.join(['raw', *monotonic_tfs])}]",
                f"    sql: {{% if {dt_any} %}} {_liquid_coalesce(dt_names, '_meep_date', ts_null)} {{% else %}} ${{TABLE}}._meep_date {{% endif %}} ;;",
                "  }",
                "",
            ]
        )
    for ctf in cyclic_tfs:
        dt_names = [s.view_name for s in streams_with_date]
        dt_any = " or ".join(f"{sn}._in_query" for sn in dt_names)
        lines.extend(
            [
                f"  dimension: date_{ctf} {{",
                f'    label: "{_quote_lkr_str(ctf.replace("_", " ").title())}"',
                '    group_label: "Date"',
                f"    type: {'number' if ctf in _CYCLIC_NUMBER_TIMEFRAMES else 'string'}",
                f"    sql: {{% if {dt_any} %}} {_liquid_coalesce(dt_names, f'_meep_date_{ctf}')} {{% else %}} ${{TABLE}}._meep_date_{ctf} {{% endif %}} ;;",
                "  }",
                "",
            ]
        )

    # Unified Common Dimensions
    for slug in sorted(common_dims):
        cd, owners = common_dims[slug], owning_streams[slug]
        if not owners:
            continue
        owner_names = [s.view_name for s in owners]
        lines.append(f"  dimension: {slug} {{")
        _render_field_meta(
            lines,
            label=cd.label,
            group_label=cd.group_label,
            description=cd.description,
            field_type=cd.field_type,
            value_format_name=cd.value_format_name,
            value_format=cd.value_format,
            map_layer_name=cd.map_layer_name,
        )
        spine_st = spine_dim_stream.get(slug)
        if spine_st:
            lines.append(f"    required_joins: [{spine_st}]")
        if len(owners) == 1 or slug in forced_single_owner:
            if not spine_st:
                lines.append(f"    required_joins: [{owners[0].view_name}]")
            if cd.field_type == "location":
                lines.append(f"    sql_latitude: {owners[0].view_name}.{slug}__lat ;;")
                lines.append(f"    sql_longitude: {owners[0].view_name}.{slug}__lng ;;")
            else:
                lines.append(f"    sql: {owners[0].view_name}.{slug} ;;")
        else:
            need_common = (
                not spine_st
                and has_partial_orphans
                and slug in fb_dim_set
                and any(not set(owner_names).issubset(set(ot)) for ot, _ in partial_orphan_groups)
            )
            mc_prefix = " ".join(_render_need_common_liquid(stream_names, partial_orphan_groups, indent="")) + " " if need_common else ""
            c_sources = [*owner_names, *(["TABLE"] if need_common else [])]
            any_cond = " or ".join(f"{sn}._in_query" for sn in owner_names)
            if cd.field_type == "location":
                fb_lat = f"${{TABLE}}.{slug}__lat" if slug in fb_dim_set else "NULL"
                fb_lng = f"${{TABLE}}.{slug}__lng" if slug in fb_dim_set else "NULL"
                lines.append(f"    sql_latitude: {mc_prefix}{{% if {any_cond} %}} {_liquid_coalesce(c_sources, f'{slug}__lat')} {{% else %}} {fb_lat} {{% endif %}} ;;")
                lines.append(f"    sql_longitude: {mc_prefix}{{% if {any_cond} %}} {_liquid_coalesce(c_sources, f'{slug}__lng')} {{% else %}} {fb_lng} {{% endif %}} ;;")
            else:
                fb_col = f"${{TABLE}}.{slug}" if slug in fb_dim_set else "NULL"
                lines.append(f"    sql: {mc_prefix}{{% if {any_cond} %}} {_liquid_coalesce(c_sources, slug)} {{% else %}} {fb_col} {{% endif %}} ;;")
        lines.append(f"    tags: [{', '.join(f'\"meep-source:{_quote_lkr_str(s)}\"' for s in cd.sources)}]")
        lines.append("  }")
        lines.append("")
        if cd.contextual_filter:
            cf_type = "number" if cd.field_type in _NUMERIC_TYPES else ("yesno" if cd.field_type == "yesno" else "string")
            lines.append(f"  filter: {slug}_filter {{")
            _render_field_meta(
                lines,
                label=f"{cd.label} Filter (Owning Streams Only)",
                group_label=cd.group_label,
                description=f"Filters owning stream(s) for {cd.label} without dropping zero-overlap rows on unrelated streams.",
                field_type=cf_type,
            )
            lines.extend(["  }", ""])

    # Selectable grain-mismatch / fan-out diagnostics column
    lines.extend(
        _render_fanout_diagnostics_dim(
            streams=ordered_streams,
            common_dims=common_dims,
            has_date=has_date,
            monotonic_tfs=monotonic_tfs,
            cyclic_tfs=cyclic_tfs,
            dialect=dialect,
        )
    )

    for af_fname, _af_ua, af_ftype in global_access_filters:
        lines.extend([f"  filter: {af_fname} {{", "    hidden: yes", f"    type: {af_ftype}", "  }", ""])
    for fp in filter_params.values():
        lines.append(f"  {fp.kind}: {fp.name} {{")
        _render_field_meta(lines, label=fp.label, group_label=fp.group_label, description=fp.description, field_type=fp.field_type)
        if fp.default_value is not None:
            lines.append(f'    default_value: "{_quote_lkr_str(fp.default_value)}"')
        for av_lbl, av_val in fp.allowed_values:
            lines.append(f'    allowed_value: {{ label: "{_quote_lkr_str(av_lbl)}" value: "{_quote_lkr_str(av_val)}" }}')
        lines.extend(["  }", ""])
    lines.extend(["}", ""])

    # Fact & Spine Stream Views (scoped to explore_name so 2+ MEEP explores in one model never collide)
    for stream in ordered_streams:
        lines.extend(
            [
                f"view: {stream.view_name} {{",
                "  derived_table: {",
                "    sql:",
                *_render_cte_body(
                    stream=stream,
                    common_dims=common_dims,
                    has_date=has_date,
                    monotonic_tfs=monotonic_tfs,
                    cyclic_tfs=cyclic_tfs,
                    dialect=dialect,
                    include_measures=True,
                    indent="      ",
                ),
                "      ;;",
                "  }",
                "",
                "  dimension: _pk {",
                "    primary_key: yes",
                "    hidden: yes",
                "    type: number",
                "    sql: ${TABLE}._pk ;;",
                "  }",
                "",
            ]
        )
        for m in stream.measures:
            lines.append(f"  measure: {m.name} {{")
            _render_field_meta(
                lines,
                label=m.label,
                group_label=m.group_label,
                description=m.description,
                field_type=m.outer_type,
                value_format_name=m.value_format_name,
                value_format=m.value_format,
            )
            lines.append(f"    sql: ${{TABLE}}.{m.name} ;;")
            lines.append(f'    tags: ["meep-source:{_quote_lkr_str(m.fqfn)}"]')
            lines.extend(["  }", ""])
        lines.extend(["}", ""])

    # Unified Explore Block
    lines.extend(
        [
            f"explore: {explore_name} {{",
            f"  from: {common_view_id}",
            "  view_name: meep_common",
            f'  label: "MEEP {_quote_lkr_str(model_name.replace("_", " ").title())}"',
            '  tags: ["meep-x", "meep-generated"]',
            "",
        ]
    )
    for af_fname, af_ua, _ in global_access_filters:
        lines.extend(["  access_filter: {", f"    field: meep_common.{af_fname}", f"    user_attribute: {af_ua}", "  }", ""])

    for idx, stream in enumerate(ordered_streams):
        prev_streams = ordered_streams[:idx]
        lines.extend(
            [
                f"  join: {stream.view_name} {{",
                f'    view_label: "{_quote_lkr_str(stream.view_label)}"',
                "    type: full_outer",
                "    relationship: many_to_many",
                f"    fields: [{', '.join(['_pk', *(m.name for m in stream.measures)])}]",
            ]
        )
        if not prev_streams and not has_partial_orphans:
            lines.extend([f"    sql_on: meep_common._meep_cross = {stream.view_name}._meep_cross ;;", "  }", ""])
            continue

        lines.append("    sql_on:")
        if has_partial_orphans:
            lines.extend(_render_need_common_liquid(stream_names, partial_orphan_groups, indent="      "))
            prev_cond = " or ".join(["_meep_need_common", *(f"{p.view_name}._in_query" for p in prev_streams)])
        else:
            prev_cond = " or ".join(f"{p.view_name}._in_query" for p in prev_streams)

        lines.extend([f"      {{% if {prev_cond} %}}", "        {% assign _joined = false %}"])

        # Shared Date stitching
        prev_dt_sources = [
            *(["meep_common"] if has_partial_orphans and fb_has_date else []),
            *(p.view_name for p in prev_streams if p.timeline_raw_sql is not None),
        ]
        if has_date and stream.timeline_raw_sql is not None and prev_dt_sources:
            pdt_cond = " or ".join("_meep_need_common" if s == "meep_common" else f"{s}._in_query" for s in prev_dt_sources)
            if monotonic_tfs:
                dt_sel = " or ".join(f"meep_common.date_{tf}._is_selected" for tf in monotonic_tfs)
                lines.extend(
                    [
                        f"        {{% assign _prev_dt = false %}}{{% if {pdt_cond} %}}{{% assign _prev_dt = true %}}{{% endif %}}",
                        f"        {{% assign _dt_on = false %}}{{% if {dt_sel} %}}{{% assign _dt_on = true %}}{{% endif %}}",
                        "        {% if _prev_dt and _dt_on %}",
                        "          {% assign _joined = true %}",
                        f"          {_dialect_null_safe_eq(_liquid_coalesce(prev_dt_sources, '_meep_date', ts_null), f'{stream.view_name}._meep_date', dialect, is_timestamp=True)}",
                        "        {% endif %}",
                    ]
                )
            for ctf in cyclic_tfs:
                lines.extend(
                    [
                        f"        {{% assign _prev_dt_c = false %}}{{% if {pdt_cond} %}}{{% assign _prev_dt_c = true %}}{{% endif %}}",
                        f"        {{% if _prev_dt_c and meep_common.date_{ctf}._is_selected %}}",
                        "          {% if _joined %} AND {% endif %}{% assign _joined = true %}",
                        f"          {_dialect_null_safe_eq(_liquid_coalesce(prev_dt_sources, f'_meep_date_{ctf}'), f'{stream.view_name}._meep_date_{ctf}', dialect)}",
                        "        {% endif %}",
                    ]
                )

        # Shared non-date dimensions grouped by exact earlier-owner tuple
        shared_groups: dict[tuple[str, ...], list[str]] = {}
        shared_locs: list[tuple[str, tuple[str, ...]]] = []
        for slug in stream.dim_slugs:
            if slug not in common_dims:
                continue
            prev_owners = (
                *(("meep_common",) if has_partial_orphans and slug in fb_dim_set else ()),
                *(p.view_name for p in prev_streams if slug in p.dim_slugs),
            )
            if not prev_owners:
                continue
            if common_dims[slug].field_type == "location":
                shared_locs.append((slug, prev_owners))
            else:
                shared_groups.setdefault(prev_owners, []).append(slug)

        for grp_idx, (owner_tuple, grp_slugs) in enumerate(shared_groups.items()):
            ocond = " or ".join("_meep_need_common" if o == "meep_common" else f"{o}._in_query" for o in owner_tuple)
            lhs = _liquid_coalesce(owner_tuple, "{{ _d }}")
            lines.extend(
                [
                    f"        {{% if {ocond} %}}",
                    f'          {{% assign _sg_{grp_idx} = "{",".join(grp_slugs)}" | split: "," %}}',
                    f"          {{% for _d in _sg_{grp_idx} %}}",
                    "            {% if meep_common[_d]._is_selected %}",
                    "              {% if _joined %} AND {% endif %}{% assign _joined = true %}",
                    f"              {_dialect_null_safe_eq(lhs, f'{stream.view_name}.{{{{ _d }}}}', dialect)}",
                    "            {% endif %}",
                    "          {% endfor %}",
                    "        {% endif %}",
                ]
            )
        for loc_slug, owner_tuple in shared_locs:
            ocond = " or ".join("_meep_need_common" if o == "meep_common" else f"{o}._in_query" for o in owner_tuple)
            lines.extend(
                [
                    f"        {{% if {ocond} %}}{{% if meep_common.{loc_slug}._is_selected %}}",
                    "          {% if _joined %} AND {% endif %}{% assign _joined = true %}",
                    (
                        f"          {_dialect_null_safe_eq(_liquid_coalesce(owner_tuple, f'{loc_slug}__lat'), f'{stream.view_name}.{loc_slug}__lat', dialect)}"
                        f" AND {_dialect_null_safe_eq(_liquid_coalesce(owner_tuple, f'{loc_slug}__lng'), f'{stream.view_name}.{loc_slug}__lng', dialect)}"
                    ),
                    "        {% endif %}{% endif %}",
                ]
            )

        cross_lhs = (
            f"COALESCE({' '.join(f'{{% if {p.view_name}._in_query %}} {p.view_name}._meep_cross, {{% endif %}}' for p in prev_streams)} meep_common._meep_cross)"
            if prev_streams
            else "meep_common._meep_cross"
        )
        lines.extend(
            [
                f"        {{% unless _joined %}}{cross_lhs} = {stream.view_name}._meep_cross{{% endunless %}}",
                "      {% else %}",
                f"        meep_common._meep_cross = {stream.view_name}._meep_cross",
                "      {% endif %} ;;",
                "  }",
                "",
            ]
        )

    lines.extend(["}", ""])
    return "\n".join(lines)


def _resolve_output_path(raw: str, explore_name: str) -> Path:
    """Resolve user-chosen folder and/or base filename while keeping the `.explore.lkml` suffix."""
    p = Path(raw)
    if raw.endswith(("/", os.sep)) or p.is_dir():
        return p / f"{explore_name}.explore.lkml"
    if p.name.endswith(".explore.lkml"):
        return p
    stem = p.name.removesuffix(".lkml")
    return p.with_name(f"{stem}.explore.lkml")


def _parse_dialect_option(value: str) -> MeepDialect:
    if value not in _DIALECT_CHOICES:
        raise typer.BadParameter(
            f"'{value}' is not a supported MEEP dialect (choose from: {', '.join(_DIALECT_CHOICES)}). "
            f"Please open an issue at {_GITHUB_ISSUES_URL} for maintainers to add support."
        )
    return value


def _resolve_dialect_from_connection(ctx: typer.Context, connection_name: str) -> MeepDialect:
    from lkr.auth_service import get_auth

    sdk = get_auth(ctx).get_current_sdk()
    conn = sdk.connection(connection_name, fields="name,dialect_name,dialect")
    raw = (conn.dialect_name or (conn.dialect.name if conn.dialect else "") or "").strip()
    if not raw:
        raise ValueError(f"Looker connection '{connection_name}' returned no dialect_name.")
    try:
        return map_looker_dialect(raw)
    except ValueError as e:
        raise ValueError(f"Connection '{connection_name}': {e}") from None


@meep_group.command(name="generate")
def generate_command(
    ctx: typer.Context,
    path: Annotated[
        Path,
        typer.Option("--path", "-p", help="Path to local LookML project directory (source LookML)"),
    ] = Path("."),
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Source LookML model name (auto-detected if only one model exists)"),
    ] = None,
    explore: Annotated[
        list[str] | None,
        typer.Option("--explore", "-e", help="Optional subset of source explores to include (repeatable)"),
    ] = None,
    explore_name: Annotated[
        str | None,
        typer.Option("--explore-name", help="Generated MEEP explore name (default: meep_<model>)"),
    ] = None,
    dialect: Annotated[
        MeepDialect | None,
        typer.Option(
            "--dialect",
            "-d",
            parser=_parse_dialect_option,
            metavar=f"<{'|'.join(_DIALECT_CHOICES)}>",
            help=(
                "Target SQL dialect (required unless --dialect-from-connection is set). "
                f"Need another dialect? Open an issue at {_GITHUB_ISSUES_URL}"
            ),
        ),
    ] = None,
    dialect_from_connection: Annotated[
        str | None,
        typer.Option(
            "--dialect-from-connection",
            help="Look up target SQL dialect from a Looker connection name (maps e.g. alloydb -> postgres)",
        ),
    ] = None,
    output: Annotated[
        str | None,
        typer.Option(
            "--output",
            "-o",
            help="Output folder or file path (always enforces `.explore.lkml` suffix; writes to stdout if omitted)",
        ),
    ] = None,
    strict: Annotated[
        bool,
        typer.Option("--strict", help="Fail if any MEEP validation warnings are detected"),
    ] = False,
    check: Annotated[
        bool,
        typer.Option("--check", help="CI drift mode: fail if --output differs from freshly generated LookML"),
    ] = False,
    single_line_sql: Annotated[
        bool,
        typer.Option(
            "--single-line-sql",
            help="Collapse join/dimension SQL+Liquid blocks to one line and trim blank-line Liquid runs in CTEs",
        ),
    ] = False,
    manifest: Annotated[
        Path | None,
        typer.Option("--manifest", help="Optional manifest.lkml path for offline constant resolution"),
    ] = None,
    constant: Annotated[
        list[str] | None,
        typer.Option("--constant", "-C", help="Offline constant override KEY=VALUE (repeatable)"),
    ] = None,
) -> MeepCompileResult:
    """Compile MEEP-tagged source LookML explores into a single multi-fact `.explore.lkml` file."""
    if dialect is not None and dialect_from_connection is not None:
        logger.error("Specify either --dialect or --dialect-from-connection, not both.")
        raise typer.Exit(1)
    if dialect is None and dialect_from_connection is None:
        logger.error(
            f"Missing required option: pass --dialect <{'|'.join(_DIALECT_CHOICES)}> "
            f"or --dialect-from-connection <connection_name>. "
            f"Need another dialect? Open an issue at {_GITHUB_ISSUES_URL}"
        )
        raise typer.Exit(1)
    if check and output is None:
        logger.error("--check requires --output <file.explore.lkml>")
        raise typer.Exit(1)
    if not path.exists():
        logger.error(f"LookML path not found: {path}")
        raise typer.Exit(1)
    resolved_dialect: MeepDialect
    if dialect_from_connection is not None:
        try:
            resolved_dialect = _resolve_dialect_from_connection(ctx, dialect_from_connection)
        except Exception as e:  # noqa: BLE001
            logger.error(str(e))
            raise typer.Exit(1) from None
    else:
        assert dialect is not None
        resolved_dialect = dialect
    try:
        from lkr.parse.lookml_to_api import parse_lookml_to_api
        from lkr.parse.main import _parse_constant_overrides
    except ModuleNotFoundError as e:
        logger.error(f"MEEP generation requires optional dependencies: lkr-dev-cli[parse] ({e})")
        raise typer.Exit(1) from None

    api_result = parse_lookml_to_api(
        path=path,
        model=model,
        exclude_hidden=False,
        manifest=manifest,
        constants=_parse_constant_overrides(constant, manifest),
    )
    try:
        result = compile_meep_explore(
            api_result,
            model_name=model,
            explores=explore,
            explore_name=explore_name,
            dialect=resolved_dialect,
            strict=strict,
            single_line_sql=single_line_sql,
        )
    except ValueError as e:
        logger.error(str(e))
        raise typer.Exit(1) from None

    for w in result.warnings:
        logger.warning(f"[{w.code}] {w.message}")

    out_path = _resolve_output_path(output, result.explore_name) if output is not None else None

    if check and out_path is not None:
        if not out_path.exists() or out_path.read_text(encoding="utf-8") != result.lookml:
            logger.error(f"Drift check failed: {out_path} is missing or out of date. Re-run `lkr tools meep generate`.")
            raise typer.Exit(1)
        typer.echo(f"OK: {out_path} is up to date ({result.stream_count} streams, {result.dimension_count} dims, {result.measure_count} measures).")
        return result

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result.lookml, encoding="utf-8")
        typer.echo(
            f"Generated {out_path} ({result.explore_name}: {result.stream_count} streams, "
            f"{result.dimension_count} dims, {result.measure_count} measures, {len(result.warnings)} warnings)"
        )
        if f"{result.model_name}::{result.explore_name}" not in api_result.lookml_model_explores:
            try:
                rel = out_path.resolve().relative_to(path.resolve()).as_posix()
            except ValueError:
                rel = out_path.as_posix()
            typer.echo(
                f'Note: explore "{result.explore_name}" is not yet included in model "{result.model_name}". '
                f'Add `include: "/{rel}"` to your .model.lkml file.'
            )
    else:
        typer.echo(result.lookml)
    return result
