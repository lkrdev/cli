import json
import sys
from pathlib import Path
from typing import Annotated, Literal

import typer

from lkr.auth_service import get_auth
from lkr.logger import logger
from lkr.parse.curation import (
    CurationMetadataResult,
    build_api_result_from_lookml,
    extract_curation_metadata,
)
from lkr.parse.links import (
    DEFAULT_DATA_DICTIONARY_ID,
    DEFAULT_TAG_PREFIXES,
    DEFAULT_TIME_TAG_PREFIX,
    LookmlLinksResult,
    build_lookml_links,
)
from lkr.parse.links_html import render_links_html
from lkr.parse.lookml import LookmlProject, parse_lookml
from lkr.parse.lookml_database_compare import (
    format_compare_result,
    parse_lookml_database_compare,
)
from lkr.parse.lookml_snapshot import (
    LookmlSnapshotResult,
    run_lookml_snapshot,
)
from lkr.parse.lookml_to_api import LookmlToApiResult, parse_lookml_to_api
from lkr.parse.sql import (
    SqlGroupResult,
    SqlParseResult,
    group_sql_queries,
    parse_sql,
)
from lkr.parse.sql_to_lookml import (
    SqlToLookmlResult,
    check_sql_lookml_compare,
    compact_sql_to_lookml,
    parse_sql_to_lookml,
)
from lkr.parse.translations import (
    TranslationAnalysisResult,
    analyze_lookml_translations,
    format_translations_console,
    format_translations_text,
)
from lkr.parse.types import LookmlDatabaseCompareResult
from lkr.parse.user_attributes import (
    LookmlUserAttributesResult,
    format_user_attributes,
    parse_user_attributes,
)

__all__ = [
    "curation_meta_command",
    "group",
    "lookml_command",
    "lookml_database_compare_command",
    "lookml_group",
    "lookml_to_api_command",
    "lookml_to_links_command",
    "snapshot_command",
    "sql_command",
    "sql_group_command",
    "sql_lookml_compare_command",
    "translations_command",
    "user_attributes_command",
]


group = typer.Typer(
    name="parse",
    help="Parse SQL and LookML into structured components",
    no_args_is_help=True,
)


ManifestOpt = Annotated[
    Path | None,
    typer.Option(
        "--manifest",
        help="Optional path to a manifest.lkml file for constant resolution",
    ),
]
ConstantOpt = Annotated[
    list[str] | None,
    typer.Option(
        "--constant",
        "-C",
        help="Constant override in KEY=VALUE format (repeatable)",
    ),
]


def _write_or_echo(text: str, output: Path | None) -> None:
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + "\n", encoding="utf-8")
    else:
        typer.echo(text)


def _validate_sql_args(
    sql: str | None, file: Path | None, file_flag: str = "--file"
) -> None:
    if (sql is not None) == (file is not None):
        logger.error(f"Specify exactly one of --sql or {file_flag}")
        raise typer.Exit(1)
    if file is not None and not file.exists():
        logger.error(f"SQL file not found: {file}")
        raise typer.Exit(1)


def _validate_lookml_args(
    path: Path | None,
    file: Path | None,
    lookml: str | None,
    file_flag: str = "--file",
    manifest: Path | None = None,
) -> None:
    if sum(x is not None for x in (path, file, lookml)) != 1:
        logger.error(f"Specify exactly one of --path, {file_flag}, or --lookml")
        raise typer.Exit(1)
    for p, label in ((path, "path"), (file, "file"), (manifest, "manifest")):
        if p is not None and not p.exists():
            logger.error(f"LookML {label} not found: {p}")
            raise typer.Exit(1)


def _parse_constant_overrides(
    constant: list[str] | dict[str, str] | None,
    manifest: Path | None = None,
) -> dict[str, str] | None:
    if manifest is not None and not manifest.exists():
        logger.error(f"LookML manifest not found: {manifest}")
        raise typer.Exit(1)
    if not constant:
        return None
    if isinstance(constant, dict):
        return {str(k): str(v) for k, v in constant.items()}
    out: dict[str, str] = {}
    for item in constant:
        k, sep, v = item.partition("=")
        if not sep or not k.strip():
            logger.error(f"Invalid --constant '{item}'; expected KEY=VALUE")
            raise typer.Exit(1)
        out[k.strip()] = v
    return out


@group.command(name="sql")
def sql_command(
    sql: Annotated[
        str | None,
        typer.Option("--sql", "-s", help="Inline SQL string (semicolon-delimited)"),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option("--file", "-f", help="Path to SQL file (semicolon-delimited)"),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output .json file path"),
    ] = None,
    dialect: Annotated[
        str | None,
        typer.Option(
            "--dialect",
            "-d",
            help="Optional SQLGlot dialect (e.g. bigquery, snowflake)",
        ),
    ] = None,
) -> SqlParseResult:
    """Parse semicolon-delimited SQL queries from --sql or --file into structured JSON."""
    _validate_sql_args(sql, file)
    result = parse_sql(sql=sql, file=file, dialect=dialect)
    _write_or_echo(result.model_dump_json(indent=2), output)
    return result


@group.command(name="sql-group")
def sql_group_command(
    sql: Annotated[
        str | None,
        typer.Option("--sql", "-s", help="Inline SQL string (semicolon-delimited)"),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option(
            "--file",
            "-f",
            help="Path to SQL file (.sql), JSON (.json), or JSONL (.jsonl) file",
        ),
    ] = None,
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", help="Path to directory of .sql files"),
    ] = None,
    threshold: Annotated[
        float,
        typer.Option(
            "--threshold",
            "-t",
            min=0.0,
            max=1.0,
            help="Minimum similarity threshold (0.0 to 1.0) to group queries",
        ),
    ] = 0.7,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output .json file path"),
    ] = None,
    dialect: Annotated[
        str | None,
        typer.Option(
            "--dialect",
            "-d",
            help="Optional SQLGlot dialect (e.g. bigquery, snowflake)",
        ),
    ] = None,
    sql_db: Annotated[
        str | None,
        typer.Option(
            "--sql-db",
            envvar="LKR_SQL_DB",
            help="Default database/project for unqualified SQL tables",
        ),
    ] = None,
    sql_schema: Annotated[
        str | None,
        typer.Option(
            "--sql-schema",
            envvar="LKR_SQL_SCHEMA",
            help="Default schema/dataset for unqualified SQL tables",
        ),
    ] = None,
) -> SqlGroupResult:
    """Parse and group SQL queries by structural similarity, summing frequency and scoring complexity."""
    if sum(x is not None for x in (sql, file, path)) != 1:
        logger.error("Specify exactly one of --sql, --file, or --path")
        raise typer.Exit(1)
    if file is not None and not file.exists():
        logger.error(f"SQL file not found: {file}")
        raise typer.Exit(1)
    if path is not None and not path.exists():
        logger.error(f"SQL path not found: {path}")
        raise typer.Exit(1)
    result = group_sql_queries(
        sql=sql,
        file=file,
        path=path,
        threshold=threshold,
        dialect=dialect,
        default_db=sql_db,
        default_schema=sql_schema,
    )
    _write_or_echo(result.model_dump_json(indent=2), output)
    return result


lookml_group = typer.Typer(
    name="lookml",
    help="Parse LookML from --path, --file, or --lookml with extensions/refinements and positions.",
    invoke_without_command=True,
    no_args_is_help=False,
)
group.add_typer(lookml_group, name="lookml")


@lookml_group.callback(invoke_without_command=True)
def lookml_callback(
    ctx: typer.Context,
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", help="Path to a LookML directory"),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option("--file", "-f", help="Path to a LookML file"),
    ] = None,
    lookml: Annotated[
        str | None,
        typer.Option("--lookml", "-l", help="Inline LookML string"),
    ] = None,
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output .json file path"),
    ] = None,
) -> LookmlProject | None:
    """Parse LookML from --path, --file, or --lookml with extensions/refinements and positions."""
    if ctx.invoked_subcommand is None:
        return lookml_command(
            path=path,
            file=file,
            lookml=lookml,
            manifest=manifest,
            constant=constant,
            output=output,
        )
    return None


def lookml_command(
    path: Path | None = None,
    file: Path | None = None,
    lookml: str | None = None,
    output: Path | None = None,
    manifest: Path | None = None,
    constant: list[str] | dict[str, str] | None = None,
) -> LookmlProject:
    """Parse LookML from --path, --file, or --lookml with extensions/refinements and positions."""
    _validate_lookml_args(path, file, lookml, manifest=manifest)
    result = parse_lookml(
        path=path,
        file=file,
        lookml=lookml,
        manifest=manifest,
        constants=_parse_constant_overrides(constant),
    )
    _write_or_echo(
        result.model_dump_json(indent=2, by_alias=True, exclude_none=True), output
    )
    return result


@lookml_group.command(name="user-attributes")
def user_attributes_command(
    ctx: typer.Context,
    path: Annotated[
        Path | None,
        typer.Option(
            "--path",
            "-p",
            help="Path to a LookML directory (defaults to '.' when no other input is specified)",
        ),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option(
            "--file",
            "-f",
            help="Path to a LookML or LookML dashboard (.dashboard.lookml) file",
        ),
    ] = None,
    lookml: Annotated[
        str | None,
        typer.Option("--lookml", "-l", help="Inline LookML string"),
    ] = None,
    dashboard_file: Annotated[
        Path | None,
        typer.Option(
            "--dashboard-file",
            help=(
                "Path to a JSON file containing a Looker DashboardFilter object, "
                "a Dashboard object with dashboard_filters/dashboard_elements "
                "(e.g. looker-cli export), or a JSON array of DashboardFilter/Dashboard objects"
            ),
        ),
    ] = None,
    dashboard_json: Annotated[
        str | None,
        typer.Option(
            "--dashboard-json",
            "--dashboard-filters",
            help=(
                "Inline JSON string containing a DashboardFilter object, "
                "a Dashboard object with dashboard_filters/dashboard_elements, "
                "or a JSON array of DashboardFilter/Dashboard objects"
            ),
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output file path"),
    ] = None,
    validate: Annotated[
        bool,
        typer.Option(
            "--validate", help="Validate user attributes against Looker instance"
        ),
    ] = False,
    format: Annotated[
        str,
        typer.Option("--format", help="Output format (text or json)"),
    ] = "text",
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
) -> LookmlUserAttributesResult:
    """Extract all user attributes referenced in a LookML project, LookML dashboards (.dashboard.lookml), or JSON dashboard filters with optional instance validation."""
    effective_path = (
        path
        if any(
            x is not None for x in (path, file, lookml, dashboard_file, dashboard_json)
        )
        else Path(".")
    )
    if effective_path is not None and not effective_path.exists():
        logger.error(f"LookML path not found: {effective_path}")
        raise typer.Exit(1)
    if file is not None and not file.exists():
        logger.error(f"LookML file not found: {file}")
        raise typer.Exit(1)
    if dashboard_file is not None and not dashboard_file.exists():
        logger.error(f"Dashboard JSON file not found: {dashboard_file}")
        raise typer.Exit(1)
    if format.lower() not in ("text", "json"):
        logger.error(f"Invalid format: '{format}'. Must be 'text' or 'json'")
        raise typer.Exit(1)

    try:
        result = parse_user_attributes(
            path=effective_path,
            file=file,
            lookml=lookml,
            dashboard_file=dashboard_file,
            dashboard_json=dashboard_json,
            validate=validate,
            ctx=ctx,
            manifest=manifest,
            constants=_parse_constant_overrides(constant, manifest),
        )
    except ValueError as e:
        logger.error(str(e))
        raise typer.Exit(1)

    formatted = format_user_attributes(result, format=format.lower())
    _write_or_echo(formatted, output)
    return result


@lookml_group.command(name="snapshot")
def snapshot_command(
    path: Annotated[
        Path,
        typer.Option("--path", "-p", help="Path to LookML directory to snapshot"),
    ],
    update: Annotated[
        bool,
        typer.Option(
            "--update",
            "-u",
            help="Update snapshots in place with received data",
        ),
    ] = False,
    ci: Annotated[
        bool,
        typer.Option(
            "--ci",
            help="CI mode: fail on missing or mismatched snapshots without writing",
        ),
    ] = False,
    only: Annotated[
        str | None,
        typer.Option(
            "--only",
            help="Comma-separated list of objects to snapshot (tests, access, measures, connections, manifest)",
        ),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Optional model name filter for snapshot"),
    ] = None,
    format: Annotated[
        Literal["console", "json"],
        typer.Option("--format", help="Output format: console or json"),
    ] = "console",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output file path"),
    ] = None,
    allow_additions: Annotated[
        bool,
        typer.Option(
            "--allow-additions",
            help="Pass on additive snapshot changes; fail only on material modifications or removals",
        ),
    ] = False,
    base_path: Annotated[
        Path | None,
        typer.Option(
            "--base-path",
            help="Optional base LookML or snapshot directory to compare against instead of <path>/__snapshots__",
        ),
    ] = None,
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
) -> LookmlSnapshotResult:
    """Jest-style LookML snapshot testing to guard tests, access controls, measure labels, connections, and manifest changes."""
    result, console_output = run_lookml_snapshot(
        path=path,
        update=update,
        ci=ci,
        only=only,
        model=model,
        format_=format,
        allow_additions=allow_additions,
        base_path=base_path,
        manifest=manifest,
        constants=_parse_constant_overrides(constant, manifest),
    )
    if format == "json":
        _write_or_echo(result.model_dump_json(indent=2), output)
    else:
        _write_or_echo(console_output, output)

    if not result.success:
        raise typer.Exit(1)
    return result


@lookml_group.command(name="translations")
def translations_command(
    path: Annotated[
        Path,
        typer.Option("--path", "-p", help="Path to a LookML directory"),
    ],
    locale: Annotated[
        str | None,
        typer.Option("--locale", "-l", help="Optional specific locale to evaluate"),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output file path"),
    ] = None,
    format: Annotated[
        str,
        typer.Option("--format", help="Output format: console, json, or text"),
    ] = "console",
    strict: Annotated[
        bool,
        typer.Option(
            "--strict",
            help="Exit non-zero if missing or bypassed translations or missing labels are detected",
        ),
    ] = False,
    validate: Annotated[
        bool,
        typer.Option(
            "--validate",
            help="Alias for --strict",
        ),
    ] = False,
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
) -> TranslationAnalysisResult:
    """Detect missing and bypassed locale strings across LookML models, explores, views, and fields."""
    if not path.exists():
        logger.error(f"LookML path not found: {path}")
        raise typer.Exit(1)

    try:
        result = analyze_lookml_translations(
            path=path,
            locale=locale,
            manifest=manifest,
            constants=_parse_constant_overrides(constant, manifest),
        )
    except (ValueError, FileNotFoundError) as e:
        logger.error(str(e))
        raise typer.Exit(1)

    fmt = format.lower()
    if fmt == "json":
        text = result.model_dump_json(indent=2)
    elif fmt in ("text", "txt"):
        text = format_translations_text(result)
    elif fmt == "console":
        text = format_translations_console(result)
    else:
        logger.error(
            f"Invalid format '{format}'. Supported formats: console, json, text"
        )
        raise typer.Exit(1)

    _write_or_echo(text, output)

    if (strict or validate) and result.missing_translations:
        raise typer.Exit(1)

    return result


@group.command(name="sql-lookml-compare")
def sql_lookml_compare_command(
    sql: Annotated[
        str | None,
        typer.Option("--sql", "-s", help="Inline SQL string (semicolon-delimited)"),
    ] = None,
    sql_file: Annotated[
        Path | None,
        typer.Option("--sql-file", help="Path to SQL file (semicolon-delimited)"),
    ] = None,
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", help="Path to a LookML directory"),
    ] = None,
    lookml_file: Annotated[
        Path | None,
        typer.Option("--lookml-file", "-f", help="Path to a LookML file"),
    ] = None,
    lookml: Annotated[
        str | None,
        typer.Option("--lookml", "-l", help="Inline LookML string"),
    ] = None,
    dialect: Annotated[
        str | None,
        typer.Option(
            "--dialect",
            "-d",
            help="Optional SQLGlot dialect (e.g. bigquery, snowflake)",
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output .json file path"),
    ] = None,
    describe: Annotated[
        bool,
        typer.Option(
            "--describe",
            help="Include high-level property documentation (_doc) in output JSON",
        ),
    ] = False,
    sql_db: Annotated[
        str | None,
        typer.Option(
            "--sql-db",
            envvar="LKR_SQL_DB",
            help="Default database/project for unqualified SQL tables",
        ),
    ] = None,
    sql_schema: Annotated[
        str | None,
        typer.Option(
            "--sql-schema",
            envvar="LKR_SQL_SCHEMA",
            help="Default schema/dataset for unqualified SQL tables",
        ),
    ] = None,
    lkml_conn: Annotated[
        str | None,
        typer.Option(
            "--lkml-conn",
            envvar="LKR_LKML_CONN",
            help="Looker connection name override for LookML views",
        ),
    ] = None,
    lkml_db: Annotated[
        str | None,
        typer.Option(
            "--lkml-db",
            envvar="LKR_LKML_DB",
            help="Database/project override for LookML views",
        ),
    ] = None,
    lkml_schema: Annotated[
        str | None,
        typer.Option(
            "--lkml-schema",
            envvar="LKR_LKML_SCHEMA",
            help="Schema/dataset override for LookML views",
        ),
    ] = None,
    offline: Annotated[
        bool,
        typer.Option(
            "--offline",
            help="Skip live Looker connection and column metadata lookups",
        ),
    ] = False,
    compact: Annotated[
        bool,
        typer.Option(
            "--compact",
            help="Omit duplicate per-field cross-references, 0-indexed positions, and empty defaults",
        ),
    ] = False,
    check: Annotated[
        bool,
        typer.Option(
            "--check",
            help="Exit non-zero on missing Quick Start match, target Explore fan/chasm traps, missing aggregate measures, or incomplete Bronze foundation",
        ),
    ] = False,
    data_file: Annotated[
        Path | None,
        typer.Option(
            "--data-file",
            exists=True,
            help="Optional workflow data.json or inline_queries.json to verify Quick Start alignment against inline_query",
        ),
    ] = None,
    base_path: Annotated[
        Path | None,
        typer.Option(
            "--base-path",
            exists=True,
            help="Optional baseline LookML directory to identify newly added Bronze views in --check",
        ),
    ] = None,
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
) -> SqlToLookmlResult:
    """Compare and map SQL queries (--sql / --sql-file) to LookML views and fields (--path / --lookml-file / --lookml) with file and line numbers."""
    _validate_sql_args(sql, sql_file, "--sql-file")
    _validate_lookml_args(path, lookml_file, lookml, "--lookml-file", manifest=manifest)
    consts = _parse_constant_overrides(constant)
    try:
        result = parse_sql_to_lookml(
            sql=sql,
            sql_file=sql_file,
            path=path,
            lookml_file=lookml_file,
            lookml=lookml,
            dialect=dialect,
            describe=describe,
            sql_db=sql_db,
            sql_schema=sql_schema,
            lkml_conn=lkml_conn,
            lkml_db=lkml_db,
            lkml_schema=lkml_schema,
            offline=offline,
            manifest=manifest,
            constants=consts,
        )
    except ValueError as e:
        logger.error(str(e))
        raise typer.Exit(1)

    def _dump_compact(v: object, ind: int = 0) -> str:
        pad = " " * (ind + 1)
        if isinstance(v, dict) and any(isinstance(x, dict) or (isinstance(x, (list, tuple)) and any(isinstance(i, dict) for i in x)) for x in v.values()):
            return "{\n" + ",\n".join(f"{pad}{json.dumps(k)}: {_dump_compact(val, ind + 1)}" for k, val in v.items()) + f"\n{' ' * ind}}}"
        if isinstance(v, (list, tuple)) and any(isinstance(x, dict) for x in v):
            return "[\n" + ",\n".join(f"{pad}{_dump_compact(x, ind + 1)}" for x in v) + f"\n{' ' * ind}]"
        return json.dumps(v)

    payload = (
        _dump_compact(compact_sql_to_lookml(result))
        if compact
        else result.model_dump_json(indent=2, by_alias=True, exclude_none=True)
    )
    _write_or_echo(payload, output)
    if check:
        check_errors = check_sql_lookml_compare(
            result,
            path=path,
            lookml_file=lookml_file,
            lookml=lookml,
            manifest=manifest,
            constants=consts,
            data_file=data_file,
            base_path=base_path,
        )
        if check_errors:
            for msg in check_errors:
                logger.error(msg)
            raise typer.Exit(1)
    return result


@group.command(name="lookml-to-api")
def lookml_to_api_command(
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", help="Path to a LookML directory"),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option("--file", "-f", help="Path to a LookML file"),
    ] = None,
    lookml: Annotated[
        str | None,
        typer.Option("--lookml", "-l", help="Inline LookML string"),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Optional LookML model name filter"),
    ] = None,
    explore: Annotated[
        str | None,
        typer.Option("--explore", "-e", help="Optional LookML explore name filter"),
    ] = None,
    exclude_hidden: Annotated[
        bool,
        typer.Option(
            "--exclude-hidden",
            help="Exclude hidden explores and hidden fields from output",
        ),
    ] = False,
    validate: Annotated[
        bool,
        typer.Option(
            "--validate",
            help="Fail with non-zero exit code on field/dimension_group name collisions, alias collisions, duplicate field logic, SCD2 *_id vs *_sk PK mismatches, cross-view/NDT ratio dimensions, unknown value_format_name, '* 100' paired with literal '%' value_format, raw percentile/stddev/variance SQL in type: number measures, or raw SQL table names in derived_table.sql",
        ),
    ] = False,
    base_path: Annotated[
        Path | None,
        typer.Option(
            "--base-path",
            exists=True,
            help="Baseline LookML directory; --validate ignores pre-existing errors present in --base-path",
        ),
    ] = None,
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output .json file path"),
    ] = None,
) -> LookmlToApiResult:
    """Generate Looker API all_lookml_models and lookml_model_explore responses from LookML."""
    _validate_lookml_args(path, file, lookml, manifest=manifest)
    result = parse_lookml_to_api(
        path=path,
        file=file,
        lookml=lookml,
        model=model,
        explore=explore,
        exclude_hidden=exclude_hidden,
        manifest=manifest,
        constants=_parse_constant_overrides(constant),
    )
    _write_or_echo(result.model_dump_json(indent=2, by_alias=True), output)
    if validate:

        def _err_key(err: dict[str, object]) -> tuple[object, ...]:
            flds = err.get("fields")
            fns = err.get("functions")
            return (
                err.get("type"),
                err.get("field"),
                err.get("alias"),
                tuple(flds) if isinstance(flds, (list, tuple)) else (),
                tuple(fns) if isinstance(fns, (list, tuple)) else (),
            )

        base_keys = (
            {
                _err_key(err)
                for exp_obj in parse_lookml_to_api(
                    path=base_path if base_path.is_dir() else None,
                    file=base_path if base_path.is_file() else None,
                    model=model,
                    explore=None,
                    exclude_hidden=exclude_hidden,
                    manifest=manifest,
                    constants=_parse_constant_overrides(constant),
                ).lookml_model_explores.values()
                for err in (exp_obj.errors or [])
            }
            if base_path
            and (
                (base_path.is_dir() and any(base_path.rglob("*.lkml")))
                or (base_path.is_file() and base_path.suffix == ".lkml")
            )
            else set()
        )
        new_msgs: list[str] = []
        for exp_id, exp_obj in result.lookml_model_explores.items():
            for err in exp_obj.errors or []:
                msg = f"Explore '{exp_id}': {err.get('message', err)}"
                if _err_key(err) in base_keys:
                    logger.warning(f"(baseline) {msg}")
                else:
                    new_msgs.append(msg)
        if new_msgs:
            for msg in new_msgs:
                logger.error(msg)
            raise typer.Exit(1)
    return result


def _fetch_lookml_api_from_looker(
    ctx: typer.Context,
    *,
    model: str | None = None,
    explore: str | None = None,
    exclude_hidden: bool = False,
) -> dict[str, object]:
    from looker_sdk.error import SDKError

    from lkr.codemode.type import to_primitive

    def _err_msg(exc: Exception) -> str:
        return " ".join(
            str(getattr(exc, "message", None) or exc or "Request failed").split()
        )

    def _record_explore(m_name: str, e_name: str, raw_exp: object) -> None:
        exp_dict = to_primitive(raw_exp)
        if not isinstance(exp_dict, dict) or (exclude_hidden and exp_dict.get("hidden")):
            return
        if exclude_hidden and isinstance(fields := exp_dict.get("fields"), dict):
            exp_dict["fields"] = {
                k: [f for f in v if not (isinstance(f, dict) and f.get("hidden"))]
                if isinstance(v, list)
                else v
                for k, v in fields.items()
            }
        explores_map[f"{m_name}::{e_name}"] = exp_dict

    try:
        sdk = get_auth(ctx).get_current_sdk(prompt_refresh_invalid_token=True)
    except (SDKError, ValueError) as e:
        logger.error(f"SDKError: {_err_msg(e)}")
        raise typer.Exit(1) from None

    all_models: list[object] = []
    explores_map: dict[str, object] = {}

    if model and explore:
        try:
            _record_explore(model, explore, sdk.lookml_model_explore(model, explore))
        except SDKError as e:
            logger.error(f"SDKError ({model}::{explore}): {_err_msg(e)}")
            raise typer.Exit(1) from None
        return {"all_lookml_models": all_models, "lookml_model_explores": explores_map}

    try:
        raw_models = [sdk.lookml_model(model)] if model else list(sdk.all_lookml_models())
    except SDKError as e:
        suffix = f" ({model})" if model else ""
        logger.error(f"SDKError{suffix}: {_err_msg(e)}")
        raise typer.Exit(1) from None

    # ponytail: sequential lookml_model_explore calls; parallelize with ThreadPoolExecutor if full-instance scans are slow
    if not explore and sys.stderr.isatty():
        logger.info("Fetching compiled explores from Looker API...")

    for m_obj in raw_models:
        m_name = getattr(m_obj, "name", None)
        if not isinstance(m_name, str) or not m_name:
            continue
        all_models.append(to_primitive(m_obj))
        for nav_exp in getattr(m_obj, "explores", None) or []:
            e_name = getattr(nav_exp, "name", None)
            if not isinstance(e_name, str) or not e_name:
                continue
            if (explore and e_name != explore) or (
                exclude_hidden and getattr(nav_exp, "hidden", False)
            ):
                continue
            try:
                _record_explore(m_name, e_name, sdk.lookml_model_explore(m_name, e_name))
            except SDKError as e:
                logger.warning(f"Skipping explore {m_name}::{e_name}: {_err_msg(e)}")

    return {"all_lookml_models": all_models, "lookml_model_explores": explores_map}


@group.command(name="lookml-to-links")
def lookml_to_links_command(
    ctx: typer.Context,
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", help="Path to a LookML directory"),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option("--file", "-f", help="Path to a LookML file"),
    ] = None,
    lookml: Annotated[
        str | None,
        typer.Option("--lookml", "-l", help="Inline LookML string"),
    ] = None,
    api_json: Annotated[
        str | None,
        typer.Option(
            "--api-json",
            help="Path to JSON output from 'lkr parse lookml-to-api' (or '-' for stdin)",
        ),
    ] = None,
    from_looker: Annotated[
        bool,
        typer.Option(
            "--from-looker",
            help="Fetch compiled explores directly from the authenticated Looker API (honors global --dev)",
        ),
    ] = False,
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Optional LookML model name filter"),
    ] = None,
    explore: Annotated[
        str | None,
        typer.Option("--explore", "-e", help="Optional LookML explore name filter"),
    ] = None,
    tag_prefix: Annotated[
        list[str] | None,
        typer.Option(
            "--tag-prefix",
            help="Tag prefix for N-layer groupings/glossaries (repeatable; default: grouping:, glossary:, concept:)",
        ),
    ] = None,
    time_tag_prefix: Annotated[
        str,
        typer.Option(
            "--time-tag-prefix",
            help="Tag prefix on measures linking to a date/time field (default: time:)",
        ),
    ] = DEFAULT_TIME_TAG_PREFIX,
    no_direct_links: Annotated[
        bool,
        typer.Option(
            "--no-direct-links",
            help="Omit direct field-to-field links (filtered_measure, similar_measure, equivalent_measure, grouping_peer, dimension_group, sql_depends_on)",
        ),
    ] = False,
    include_link_type: Annotated[
        list[str] | None,
        typer.Option(
            "--include-link-type",
            help="Include only specified link_type(s) (repeatable)",
        ),
    ] = None,
    exclude_link_type: Annotated[
        list[str] | None,
        typer.Option(
            "--exclude-link-type",
            help="Exclude specified link_type(s) (repeatable)",
        ),
    ] = None,
    include_data_dictionary: Annotated[
        bool,
        typer.Option(
            "--include-data-dictionary",
            help="Include relative Looker Data Dictionary URLs on explores and fields",
        ),
    ] = False,
    data_dictionary_id: Annotated[
        str,
        typer.Option(
            "--data-dictionary-id",
            help="Looker Data Dictionary extension ID (default: marketplace_extension_data_dictionary::data-dictionary)",
        ),
    ] = DEFAULT_DATA_DICTIONARY_ID,
    project_name: Annotated[
        str | None,
        typer.Option(
            "--project-name",
            help="Optional LookML project name override for /projects/<name>/files/... links",
        ),
    ] = None,
    exclude_hidden: Annotated[
        bool,
        typer.Option(
            "--exclude-hidden",
            help="Exclude hidden explores and hidden fields from output",
        ),
    ] = False,
    format: Annotated[
        Literal["json", "html"],
        typer.Option(
            "--format",
            help="Output format: json (default) or self-contained zero-dependency html grouping map",
        ),
    ] = "json",
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output file path (.json or .html)"),
    ] = None,
) -> LookmlLinksResult:
    """Build Knowledge-Catalog-ready entities and direct links from LookML explores via lookml-to-api or the Looker API."""
    prefixes = tuple(tag_prefix) if tag_prefix else DEFAULT_TAG_PREFIXES
    try:
        if from_looker:
            if api_json is not None or any(x is not None for x in (path, file, lookml)):
                logger.error(
                    "Specify only one input source: --from-looker, --api-json, or one of --path, --file, --lookml"
                )
                raise typer.Exit(1)
            api_input: LookmlToApiResult | dict[str, object] = (
                _fetch_lookml_api_from_looker(
                    ctx, model=model, explore=explore, exclude_hidden=exclude_hidden
                )
            )
            proj: LookmlProject | None = None
        elif api_json is not None:
            if any(x is not None for x in (path, file, lookml)):
                logger.error("Specify either --api-json or one of --path, --file, --lookml")
                raise typer.Exit(1)
            if api_json != "-" and not Path(api_json).exists():
                logger.error(f"API JSON file not found: {api_json}")
                raise typer.Exit(1)
            try:
                api_input = json.loads(
                    sys.stdin.read() if api_json == "-" else Path(api_json).read_text(encoding="utf-8")
                )
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse API JSON: {e}")
                raise typer.Exit(1) from None
            proj = None
        else:
            _validate_lookml_args(path, file, lookml, manifest=manifest)
            proj = parse_lookml(
                path=path,
                file=file,
                lookml=lookml,
                manifest=manifest,
                constants=_parse_constant_overrides(constant, manifest),
            ).apply_defaults()
            api_input = parse_lookml_to_api(
                project=proj, model=model, explore=explore, exclude_hidden=exclude_hidden
            )
        result = build_lookml_links(
            api_input,
            project=proj,
            tag_prefixes=prefixes,
            time_tag_prefix=time_tag_prefix,
            no_direct_links=no_direct_links,
            include_link_types=include_link_type,
            exclude_link_types=exclude_link_type,
            include_data_dictionary=include_data_dictionary,
            data_dictionary_id=data_dictionary_id,
            project_name=project_name,
        )
    except ValueError as e:
        logger.error(str(e))
        raise typer.Exit(1) from None
    payload_text = (
        render_links_html(result)
        if format == "html"
        else result.model_dump_json(indent=2)
    )
    _write_or_echo(payload_text, output)
    return result


@group.command(name="curation-meta")
def curation_meta_command(
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", help="Path to a LookML directory"),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option("--file", "-f", help="Path to a LookML file"),
    ] = None,
    lookml: Annotated[
        str | None,
        typer.Option("--lookml", "-l", help="Inline LookML string"),
    ] = None,
    api_json: Annotated[
        str | None,
        typer.Option(
            "--api-json",
            help="Path to JSON output from 'lkr parse lookml-to-api' (or '-' for stdin)",
        ),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Optional LookML model name filter"),
    ] = None,
    explore: Annotated[
        str | None,
        typer.Option("--explore", "-e", help="Optional LookML explore name filter"),
    ] = None,
    view: Annotated[
        str | None,
        typer.Option("--view", "-v", help="Optional LookML view name filter"),
    ] = None,
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output .json file path"),
    ] = None,
) -> CurationMetadataResult:
    """Extract LookML field curation candidates and Monty sandbox inputs offline."""
    if api_json is not None:
        if any(x is not None for x in (path, file, lookml)):
            logger.error("Specify either --api-json or one of --path, --file, --lookml")
            raise typer.Exit(1)
        if api_json != "-" and not Path(api_json).exists():
            logger.error(f"API JSON file not found: {api_json}")
            raise typer.Exit(1)
        try:
            payload: dict[str, object] | LookmlToApiResult = json.loads(
                sys.stdin.read()
                if api_json == "-"
                else Path(api_json).read_text(encoding="utf-8")
            )
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse API JSON: {e}")
            raise typer.Exit(1) from None
    else:
        _validate_lookml_args(path, file, lookml, manifest=manifest)
        payload = build_api_result_from_lookml(
            path=path,
            file=file,
            lookml=lookml,
            model=model,
            explore=explore,
            manifest=manifest,
            constants=_parse_constant_overrides(constant, manifest),
        )
    result = extract_curation_metadata(payload, view_filter=view)
    _write_or_echo(json.dumps(result, indent=2), output)
    return result


@group.command(name="lookml-database-compare")
def lookml_database_compare_command(
    ctx: typer.Context,
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", exists=True, help="Path to a LookML directory"),
    ] = None,
    lookml_file: Annotated[
        Path | None,
        typer.Option("--lookml-file", "-f", exists=True, help="Path to a LookML file"),
    ] = None,
    lookml: Annotated[
        str | None,
        typer.Option("--lookml", "-l", help="Inline LookML string"),
    ] = None,
    model: Annotated[
        list[str] | None,
        typer.Option(
            "--model", "-m", help="Filter to one or more LookML models (repeatable)"
        ),
    ] = None,
    explore: Annotated[
        list[str] | None,
        typer.Option(
            "--explore", "-e", help="Filter to one or more LookML explores (repeatable)"
        ),
    ] = None,
    columns: Annotated[
        bool,
        typer.Option(
            "--columns", "-c", help="Include physical columns referenced on each table"
        ),
    ] = False,
    validate: Annotated[
        bool,
        typer.Option(
            "--validate",
            help="Compare compiled LookML tables against the database schema",
        ),
    ] = False,
    validate_columns: Annotated[
        bool,
        typer.Option(
            "--validate-columns",
            help="Validate compiled tables and columns against the database schema",
        ),
    ] = False,
    db_schema_file: Annotated[
        Path | None,
        typer.Option(
            "--db-schema-file",
            exists=True,
            help="Path to JSON file containing database schema for offline validation",
        ),
    ] = None,
    format: Annotated[
        Literal["console", "json", "txt"],
        typer.Option("--format", help="Output format: console, json, txt"),
    ] = "console",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional output file path"),
    ] = None,
    manifest: ManifestOpt = None,
    constant: ConstantOpt = None,
) -> LookmlDatabaseCompareResult:
    """Compile explore SQL and validate tables and columns against the database.

    Complements Looker's CI/CD and `spectacles` SQL Validator: while SQL validators
    verify that LookML fields generate runnable SQL across transformations, this
    command checks bidirectional schema coverage—verifying both that all database
    tables and columns are modeled in LookML (`unmodeled_in_lookml`) and that LookML
    references exist in the database (`missing_in_database`).
    """
    _validate_lookml_args(path, lookml_file, lookml, "--lookml-file", manifest=manifest)
    sdk = None
    try:
        auth = get_auth(ctx)
        if auth.get_current_instance():
            sdk = auth.get_current_sdk(prompt_refresh_invalid_token=False)
    except (Exception, typer.Exit):  # noqa: BLE001
        sdk = None

    try:
        result = parse_lookml_database_compare(
            path=path,
            lookml_file=lookml_file,
            lookml=lookml,
            model=model,
            explore=explore,
            columns=columns,
            validate=validate,
            validate_columns=validate_columns,
            db_schema_file=db_schema_file,
            sdk=sdk,
            manifest=manifest,
            constants=_parse_constant_overrides(constant),
        )
    except (ValueError, FileNotFoundError) as e:
        logger.error(str(e))
        raise typer.Exit(1)

    formatted = format_compare_result(result, fmt=format)
    _write_or_echo(formatted, output)
    return result
