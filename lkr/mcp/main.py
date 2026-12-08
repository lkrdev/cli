import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal, cast

import typer
from mcp.server.fastmcp import FastMCP

from lkr.auth_service import get_auth, is_auth_expired
from lkr.classes import LkrCtxObj
from lkr.codemode.type import to_primitive
from lkr.custom_types import LogLevel
from lkr.extended_sdk_methods import ExtendedLooker40SDK
from lkr.logger import logger, set_log_level
from lkr.schema.builder import build_schema_context
from lkr.schema.kc import KcEntry, load_kc_entries, search_kc_entries
from lkr.schema.validator import (
    execute_looker_query as _execute_looker_query,
)
from lkr.schema.validator import (
    validate_merge_query,
)

__all__ = ["group", "mcp"]

# ponytail: single server-scoped Looker auth; add per-request Authorization header passthrough when hosting multi-user Cloud Run MCP.

mcp = FastMCP("lkr:mcp")
group = typer.Typer(
    name="mcp",
    help="Run the Looker schema & query MCP server (stdio or streamable-http)",
    no_args_is_help=True,
)
ctx_lkr: LkrCtxObj | None = None
_EXPLORES_CACHE: dict[tuple[str, bool, str], dict[str, object]] = {}


def get_mcp_sdk(ctx: LkrCtxObj | None = None) -> ExtendedLooker40SDK:
    active_ctx = ctx or ctx_lkr or LkrCtxObj(force_oauth=False)
    sdk = get_auth(active_ctx).get_current_sdk(prompt_refresh_invalid_token=False)
    tag = sdk.auth.settings.agent_tag or ""
    if not tag.endswith("-mcp"):
        sdk.auth.settings.agent_tag = tag + "-mcp"
    return sdk


def _format_error(exc: BaseException) -> str:
    if isinstance(exc, typer.Exit):
        return (
            "Looker authentication failed or expired. "
            "Run 'lkr auth login' or set LOOKERSDK_* environment variables."
        )
    if isinstance(exc, Exception) and is_auth_expired(exc):
        return "Your Looker OAuth session has expired. Please run 'lkr auth login' to re-authenticate."
    return str(exc)


def _resolve_explores(
    model: str,
    *,
    path: str | None = None,
    explore_file: str | None = None,
) -> dict[str, object] | list[object]:
    if explore_file:
        return cast(
            dict[str, object] | list[object],
            json.loads(Path(explore_file).read_text(encoding="utf-8")),
        )
    if path:
        from lkr.parse.lookml_to_api import parse_lookml_to_api

        return parse_lookml_to_api(
            Path(path), model=model, exclude_hidden=True
        ).model_dump(exclude_none=True)

    sdk = get_mcp_sdk()
    active_ctx = ctx_lkr or LkrCtxObj(force_oauth=False)
    cache_key = (
        str(sdk.auth.settings.base_url or ""),
        not bool(active_ctx.use_production),
        model,
    )
    if cache_key in _EXPLORES_CACHE:
        return _EXPLORES_CACHE[cache_key]

    model_obj = sdk.lookml_model(model)
    explore_names = [
        nav_exp.name
        for nav_exp in model_obj.explores or []
        if nav_exp.name and not nav_exp.hidden
    ]
    explores: dict[str, object] = {}
    if explore_names:
        with ThreadPoolExecutor(max_workers=min(10, len(explore_names))) as pool:
            fetched = pool.map(
                lambda name: (name, to_primitive(sdk.lookml_model_explore(model, name))),
                explore_names,
            )
            explores = dict(fetched)
    _EXPLORES_CACHE[cache_key] = explores
    return explores


def _infer_model(
    payload: dict[str, object] | list[dict[str, object]],
    explicit_model: str | None,
) -> str | None:
    if explicit_model:
        return explicit_model
    if isinstance(payload, list):
        sqs: object = payload
    else:
        if isinstance(m := payload.get("model"), str) and m:
            return m
        if isinstance(b := payload.get("body"), dict) and isinstance(bm := b.get("model"), str) and bm:
            return bm
        sqs = payload.get("source_queries")
    if isinstance(sqs, list):
        for sq in sqs:
            if not isinstance(sq, dict):
                continue
            q = sq.get("query") if isinstance(sq.get("query"), dict) else sq
            if isinstance(q, dict):
                b = q.get("body") if isinstance(q.get("body"), dict) else q
                if isinstance(b, dict) and isinstance(bm := b.get("model"), str) and bm:
                    return bm
    return None


@mcp.tool()
def schema_context(
    model: str,
    prompt: str | None = None,
    path: str | None = None,
    explore_file: str | None = None,
    top_explores: int = 3,
    max_fields_per_view: int = 35,
    kc_project: str | None = None,
    kc_location: str = "global",
    kc_scope: str | None = None,
    kc_file: str | None = None,
) -> dict[str, object]:
    """Return a pruned LookML Explore catalog with Quick Start queries, KC metadata, merge keys, and semantic collisions."""
    try:
        if kc_file and kc_project:
            return {"error": "Cannot specify both kc_file and kc_project"}
        kc_entries: list[KcEntry] | None = None
        if kc_file:
            kc_entries = load_kc_entries(Path(kc_file))
        elif kc_project:
            kc_entries = search_kc_entries(
                prompt or model,
                kc_project,
                location=kc_location,
                scope=kc_scope,
            )
        explores_data = _resolve_explores(model, path=path, explore_file=explore_file)
        return build_schema_context(
            model,
            explores_data,
            prompt=prompt,
            top_explores=top_explores,
            max_fields_per_view=max_fields_per_view,
            kc_entries=kc_entries,
        )
    except (Exception, typer.Exit) as e:  # noqa: BLE001
        logger.error(f"schema_context failed: {e}")
        return {"error": _format_error(e)}


@mcp.tool()
def schema_validate(
    query: dict[str, object],
    model: str | None = None,
    explore: str | None = None,
    explore_file: str | None = None,
    path: str | None = None,
) -> dict[str, object]:
    """Validate a single WriteQuery or multi-Explore source_queries merge payload against LookML Explore metadata."""
    try:
        resolved_model = _infer_model(query, model)
        if not resolved_model:
            return {
                "valid": False,
                "errors": ["Must provide model (either argument or inside query payload)"],
                "warnings": [],
            }
        payload = dict(query)
        if explore and "source_queries" not in payload:
            if isinstance(b := payload.get("body"), dict):
                payload["body"] = {**b, "view": b.get("view") or explore}
            elif not payload.get("view"):
                payload["view"] = explore
        explores_data = _resolve_explores(
            resolved_model, path=path, explore_file=explore_file
        )
        return validate_merge_query(payload, resolved_model, explores_data).to_dict()
    except (Exception, typer.Exit) as e:  # noqa: BLE001
        logger.error(f"schema_validate failed: {e}")
        return {"valid": False, "errors": [_format_error(e)], "warnings": []}


@mcp.tool()
def execute_looker_query(
    spec: dict[str, object] | list[dict[str, object]],
    model: str | None = None,
    explore_file: str | None = None,
    path: str | None = None,
) -> dict[str, object]:
    """Validate (when Explore metadata is available) and execute a Looker query or Merged Results spec."""
    try:
        resolved_model = _infer_model(spec, model)
        explores_data: dict[str, object] | list[object] | None = None
        if (explore_file or path) and resolved_model:
            explores_data = _resolve_explores(
                resolved_model, path=path, explore_file=explore_file
            )
        sdk = get_mcp_sdk()
        rows = _execute_looker_query(
            sdk,
            spec,
            model=resolved_model,
            explores_data=explores_data,
        )
        return {"rows": rows, "row_count": len(rows)}
    except (Exception, typer.Exit) as e:  # noqa: BLE001
        logger.error(f"execute_looker_query failed: {e}")
        return {"error": _format_error(e)}


@group.command(name="run")
def run(
    ctx: typer.Context,
    transport: Annotated[
        Literal["stdio", "streamable-http"],
        typer.Option("--transport", help="MCP transport protocol (stdio or streamable-http)"),
    ] = "stdio",
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host for streamable-http transport"),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option("--port", help="Bind port for streamable-http transport"),
    ] = 8000,
    debug: Annotated[
        bool,
        typer.Option("--debug", help="Enable debug logging on stderr"),
    ] = False,
) -> None:
    """Start the Looker schema & query MCP server."""
    global ctx_lkr
    ctx_lkr = (
        ctx.obj.get("ctx_lkr")
        if (ctx and ctx.obj and "ctx_lkr" in ctx.obj)
        else LkrCtxObj(force_oauth=False)
    )
    set_log_level(LogLevel.DEBUG if debug else LogLevel.ERROR)
    if transport == "streamable-http":
        mcp.settings.host = host
        mcp.settings.port = port
        mcp.settings.stateless_http = True
    mcp.run(transport=transport)


if __name__ == "__main__":
    mcp.settings.stateless_http = True
    mcp.run(transport="streamable-http")
