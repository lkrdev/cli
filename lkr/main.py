from __future__ import annotations

import importlib
import os
import sys
from typing import TYPE_CHECKING, Annotated

import typer
import typer.core
import typer.main

if TYPE_CHECKING:
    from typer import _click
else:
    try:
        from typer import _click
    except ImportError:  # typer < 0.24 uses external click
        import click as _click

if os.name == "nt":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure") and getattr(
            _stream, "encoding", ""
        ).lower() not in ("utf-8", "utf8"):
            _stream.reconfigure(encoding="utf-8", errors="replace")

from lkr.custom_types import LogLevel

# (module.attr, static help for top-level --help, optional extra flag)
_LAZY_GROUPS: dict[str, tuple[str, str, bool]] = {
    "auth": ("lkr.auth.main.group", "Authentication commands for LookML Repository", False),
    "schema": (
        "lkr.schema.main.group",
        "Generate and validate strongly-typed Looker Explore query schemas",
        False,
    ),
    "mcp": (
        "lkr.mcp.main.group",
        "Run the Looker schema & query MCP server (stdio or streamable-http)",
        True,
    ),
    "observability": ("lkr.observability.main.group", "", True),
    "tools": ("lkr.tools.main.group", "", True),
    "code-mode": (
        "lkr.codemode.main.group",
        "Discover Looker SDK methods/types offline and run Python code in a Monty sandbox",
        True,
    ),
    "parse": ("lkr.parse.main.group", "Parse SQL and LookML into structured components", True),
}


def _missing_extra_command(group_name: str, err: ModuleNotFoundError) -> _click.Command:
    def _fallback() -> None:
        from lkr.logger import logger

        logger.error(
            f"{group_name} tools (dependencies not available, try installing optional dependencies: lkr-dev-cli\\[{group_name}])"
        )
        logger.error(err)
        raise typer.Exit(1)

    return typer.core.TyperCommand(
        name=group_name,
        callback=_fallback,
        add_help_option=False,
        context_settings={
            "allow_extra_args": True,
            "ignore_unknown_options": True,
        },
    )


class LazyTyperGroup(typer.core.TyperGroup):
    """Defer importing subcommand groups until dispatched (or docs generation)."""

    _formatting_help: bool = False

    def list_commands(self, ctx: _click.Context) -> list[str]:
        return list(dict.fromkeys([*self.commands.keys(), *_LAZY_GROUPS.keys()]))

    def format_help(self, ctx: _click.Context, formatter: _click.HelpFormatter) -> None:
        self._formatting_help = True
        try:
            super().format_help(ctx, formatter)
        finally:
            self._formatting_help = False

    def get_command(self, ctx: _click.Context, cmd_name: str) -> _click.Command | None:
        if cmd_name in self.commands:
            return self.commands[cmd_name]
        spec = _LAZY_GROUPS.get(cmd_name)
        if spec is None:
            return None
        import_path, help_text, is_optional = spec
        if self._formatting_help:
            return typer.core.TyperCommand(name=cmd_name, help=help_text or None)
        module_path, attr = import_path.rsplit(".", 1)
        try:
            sub = getattr(importlib.import_module(module_path), attr)
        except ModuleNotFoundError as err:
            if not is_optional:
                raise
            cmd: _click.Command = _missing_extra_command(cmd_name, err)
        else:
            cmd = typer.main.get_group(sub)
            cmd.name = cmd_name
        self.commands[cmd_name] = cmd
        return cmd


app = typer.Typer(
    name="lkr",
    help="A CLI for Looker with helpful tools",
    add_completion=True,
    no_args_is_help=True,
    cls=LazyTyperGroup,
)

IMPORT_ERROR = None


def version_callback(value: bool) -> None:
    if value:
        import importlib.metadata

        try:
            version = importlib.metadata.version("lkr-dev-cli")
        except importlib.metadata.PackageNotFoundError:
            version = "0.0.0"
        typer.echo(version)
        raise typer.Exit()


@app.callback()
def callback(
    ctx: typer.Context,
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            callback=version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = None,
    client_id: Annotated[
        str | None, typer.Option(envvar="LOOKERSDK_CLIENT_ID")
    ] = None,
    client_secret: Annotated[
        str | None, typer.Option(envvar="LOOKERSDK_CLIENT_SECRET")
    ] = None,
    base_url: Annotated[str | None, typer.Option(envvar="LOOKERSDK_BASE_URL")]
    = None,
    log_level: Annotated[LogLevel | None, typer.Option(envvar="LOG_LEVEL")]
    = None,
    quiet: Annotated[bool, typer.Option("--quiet")] = False,
    force_oauth: Annotated[bool, typer.Option("--force-oauth")] = False,
    dev: Annotated[bool | None, typer.Option("--dev")] = None,
    oauth_account: Annotated[
        str | None,
        typer.Option(
            "--oauth-account",
            help="OAuth account to lookup in DB and use regardless of what's active",
        ),
    ] = None,
) -> None:
    from lkr.classes import LkrCtxObj
    from lkr.logger import logger

    if client_id:
        os.environ["LOOKERSDK_CLIENT_ID"] = client_id
        logger.debug("Set LOOKERSDK_CLIENT_ID from command line")
    if client_secret:
        os.environ["LOOKERSDK_CLIENT_SECRET"] = client_secret
        logger.debug("Set LOOKERSDK_CLIENT_SECRET from command line")
    if base_url:
        os.environ["LOOKERSDK_BASE_URL"] = base_url
        logger.debug("Set LOOKERSDK_BASE_URL from command line")
    # Initialize ctx.obj as a dictionary if it's None
    if ctx.obj is None:
        ctx.obj = {}

    ctx_obj = LkrCtxObj(
        force_oauth=force_oauth,
        use_production=not dev if dev is not None else True,
        oauth_account=oauth_account,
        base_url=base_url,
    )
    ctx.obj["ctx_lkr"] = ctx_obj
    if not force_oauth and (client_id or client_secret) and not ctx_obj.api_key:
        missing = [
            flag
            for flag, val in (
                ("--base-url", base_url),
                ("--client-id", client_id),
                ("--client-secret", client_secret),
            )
            if not val
        ]
        logger.error(f"Incomplete API key configuration. Missing: {', '.join(missing)}")
        raise typer.Exit(1)

    if log_level:
        from lkr.logger import set_log_level

        set_log_level(log_level)
    if quiet:
        from lkr.logger import set_log_level

        set_log_level(LogLevel.ERROR)


if __name__ == "__main__":
    app()
