import ast
import inspect
import json
import keyword
import os
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Literal, NoReturn

import pydantic_monty
import typer
from looker_sdk.rtl.transport import TransportOptions
from mcp.server.fastmcp import FastMCP

from lkr.auth_service import get_auth, is_auth_expired
from lkr.classes import LkrCtxObj
from lkr.codemode.constant import EXCLUDED_FUNCS
from lkr.codemode.examples import EXAMPLES
from lkr.codemode.help import lookup_function, search_help, search_with_lookups
from lkr.codemode.readme import get_readme
from lkr.codemode.type import lookup_type, to_primitive
from lkr.custom_types import LogLevel
from lkr.extended_sdk_methods import ExtendedLooker40SDK
from lkr.logger import logger, set_log_level

__all__ = ["group"]

mcp = FastMCP("lkr:codemode")
group = typer.Typer(
    no_args_is_help=True,
    help=(
        "Discover Looker SDK methods/types offline and run Python in the Monty sandbox.\n\n"
        "\b\n"
        "Examples:\n"
        '  lkr code-mode help "*dashboard*"\n'
        "  lkr code-mode help run_lookml_test\n"
        "  lkr code-mode search board_item\n"
        "  lkr code-mode type WriteQuery\n"
        '  lkr code-mode sandbox --code="return me()"'
    ),
)
ctx_lkr: LkrCtxObj | None = None
_is_mcp_server: bool = False
class OSCapture:
    def __init__(self) -> None:
        self.output = ""

@contextmanager
def capture_os_stdout() -> Iterator[OSCapture]:
    cap = OSCapture()
    fd, temp_path = tempfile.mkstemp()
    
    if sys.stdout and hasattr(sys.stdout, "flush"):
        sys.stdout.flush()
        
    original_stdout = sys.stdout
    original_stdout_fd = os.dup(1)
    try:
        os.dup2(fd, 1)
        with os.fdopen(os.dup(1), "w", encoding="utf-8", errors="replace") as f:
            sys.stdout = f
            yield cap
            f.flush()
    finally:
        sys.stdout = original_stdout
        os.dup2(original_stdout_fd, 1)
        os.close(original_stdout_fd)
        os.close(fd)
        
        try:
            with open(temp_path, "r", encoding="utf-8", errors="replace") as f:
                cap.output = f.read()
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

def get_mcp_sdk(
    ctx: LkrCtxObj, *, prompt_refresh_invalid_token: bool | None = None
) -> ExtendedLooker40SDK:
    should_prompt = (
        not _is_mcp_server
        if prompt_refresh_invalid_token is None
        else prompt_refresh_invalid_token
    )
    sdk = get_auth(ctx).get_current_sdk(prompt_refresh_invalid_token=should_prompt)
    tag = sdk.auth.settings.agent_tag or ""
    if not tag.endswith("-codemode"):
        sdk.auth.settings.agent_tag = tag + "-codemode"
    return sdk


def _sudo_login_user(
    sdk: ExtendedLooker40SDK,
    user_id: str | int,
    transport_options: TransportOptions | None = None,
) -> dict[str, object]:
    """Switch sdk.auth in memory to impersonate user_id without persisting to auth.db."""
    if user_id is None or isinstance(user_id, bool) or not (uid := str(user_id).strip()):
        raise ValueError("user_id must be a non-empty string or integer")
    try:
        int_uid = int(uid)
    except ValueError:
        raise ValueError("user_id must be a valid integer") from None
    current_sudo = getattr(sdk.auth, "_sudo_id", None)
    if current_sudo is not None and current_sudo != int_uid:
        sdk.auth.logout(transport_options=transport_options)
    sdk.auth.login_user(int_uid, transport_options=transport_options)
    tok = sdk.auth.sudo_token
    return {
        "user_id": str(int_uid),
        "token_type": tok.token_type,
        "expires_in": tok.expires_in,
    }


def _run_python_code(
    code: str,
    *,
    dev_mode: bool = False,
    allow_update_session: bool = False,
    allow_login_user: bool = False,
    login_user_id: str | None = None,
) -> str:
    try:
        ctx = (
            LkrCtxObj(
                force_oauth=ctx_lkr.force_oauth,
                use_production=ctx_lkr.use_production,
                oauth_account=ctx_lkr.oauth_account,
                base_url=ctx_lkr.base_url,
            )
            if ctx_lkr
            else LkrCtxObj(force_oauth=False)
        )

        if dev_mode:
            ctx.use_production = False
        sdk = get_mcp_sdk(ctx)
        if login_user_id is not None:
            _sudo_login_user(sdk, login_user_id)
        
        external_funcs: dict[str, object] = {}
        for name, method in inspect.getmembers(
            sdk, predicate=lambda m: inspect.ismethod(m) or inspect.isfunction(m)
        ):
            if not name.startswith('_'):
                # Wrap in a lambda to recursively convert output to primitives
                def make_wrapper(
                    m: Callable[..., object],
                ) -> Callable[..., object]:
                    def wrapper(*args: object, **kwargs: object) -> object:
                        res = m(*args, **kwargs)
                        return to_primitive(res)

                    return wrapper

                external_funcs[name] = make_wrapper(method)

        if not allow_update_session:
            def _blocked_update_session(*args: object, **kwargs: object) -> None:
                raise RuntimeError(
                    "update_session is disabled in code-mode by default because calling update_session "
                    "affects anyone using this OAuth token/session. "
                    "Use --dev on the CLI with Client ID and Client Secret auth, "
                    "login to an OAuth account pinned to dev, "
                    "or pass --allow-update-session to explicitly allow calling update_session."
                )

            external_funcs["update_session"] = _blocked_update_session
        elif callable(orig_session := external_funcs.get("update_session")):

            def _warn_update_session(*args: object, **kwargs: object) -> object:
                logger.warning(
                    "WARNING: Calling update_session will affect API clients using this access token"
                )
                return orig_session(*args, **kwargs)

            external_funcs["update_session"] = _warn_update_session

        def _blocked_logout(*args: object, **kwargs: object) -> NoReturn:
            raise RuntimeError(
                "logout is disabled in code-mode unless ending an active --allow-login-user sudo session."
            )

        if not allow_login_user:
            def _blocked_login_user(*args: object, **kwargs: object) -> None:
                raise RuntimeError(
                    "login_user (sudo) is disabled in code-mode by default. "
                    "Pass --allow-login-user or --login-user-id=<user_id> to `lkr code-mode sandbox`."
                )

            external_funcs["login_user"] = _blocked_login_user
            external_funcs["logout"] = _blocked_logout
        else:
            def _login_user(
                user_id: str | int,
                transport_options: TransportOptions | None = None,
            ) -> dict[str, object]:
                return _sudo_login_user(sdk, user_id, transport_options)

            def _logout(
                transport_options: TransportOptions | None = None,
            ) -> str:
                if getattr(sdk.auth, "_sudo_id", None) is None:
                    _blocked_logout()
                sdk.auth.logout(transport_options=transport_options)
                return ""

            external_funcs["login_user"] = _login_user
            external_funcs["logout"] = _logout

        # Provide helper functions for the LLM to explore the SDK
        external_funcs['dir'] = lambda: list(external_funcs.keys())
        
        external_funcs['help'] = lambda query="": search_help(query, external_funcs, sdk)
        external_funcs['lookup'] = lambda name: lookup_function(name, external_funcs, sdk)
        external_funcs['search_with_lookups'] = lambda query: search_with_lookups(query, external_funcs, sdk)
        external_funcs['lookup_type'] = lookup_type

        external_funcs['examples'] = lambda: EXAMPLES
        external_funcs['readme'] = get_readme

        # Add sdk object to support sdk.method_name
        class SDK:
            pass
        for name, func in external_funcs.items():
            if name not in EXCLUDED_FUNCS and callable(func):
                setattr(SDK, name, staticmethod(func))
        external_funcs['sdk'] = SDK

        # Monty external_functions do not support attribute lookups on objects.
        # Pre-process the code to replace `sdk.method_name` with `method_name` safely using AST.
        try:
            class SDKAttributeRewriter(ast.NodeTransformer):
                def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
                    self.generic_visit(node)
                    if isinstance(node.value, ast.Name) and node.value.id == 'sdk':
                        return ast.copy_location(ast.Name(id=node.attr, ctx=node.ctx), node)
                    return node

            tree = ast.parse(code)
            tree = SDKAttributeRewriter().visit(tree)
            ast.fix_missing_locations(tree)
            code = ast.unparse(tree)
        except Exception:  # noqa: BLE001
            # Fallback to regex if parsing fails
            code = re.sub(r"\bsdk\.([a-zA-Z_][a-zA-Z0-9_]*)\b", r"\1", code)

        collector = pydantic_monty.CollectString()
        with pydantic_monty.Monty() as m, m.checkout() as session:
            # Use low-level OS stdout capture and CollectString to ensure print() statements
            # don't corrupt the JSON-RPC stream
            with capture_os_stdout() as cap:
                result = session.feed_run(
                    code,
                    external_lookup=external_funcs,
                    print_callback=collector,
                )
            printed_output = collector.output or cap.output
                
            # session.feed_run() returns the evaluated result of the last expression
            try:
                # Use JSON for nice formatting if it's a dict/list
                if result is not None:
                    if isinstance(result, str):
                        output = result
                    else:
                        output = json.dumps(result, indent=2, default=str)
                else:
                    output = ""
            except Exception:  # noqa: BLE001
                output = repr(result)
            
            if printed_output:
                return json.dumps({
                    "stdout": printed_output,
                    "result": result
                }, indent=2, default=str)
            return output
    except (Exception, typer.Exit) as e:  # noqa: BLE001
        logger.error(f"Error executing Monty: {e}")
        if isinstance(e, typer.Exit) or is_auth_expired(e):
            return "Error: Your Looker OAuth session has expired. Please run 'lkr auth login' to re-authenticate."
        return f"Error: {e!s}"


@mcp.tool()
def run_python_code(
    code: str, dev_mode: bool = False, allow_update_session: bool = False
) -> str:
    """
    Execute Python code safely with access to all Looker SDK methods as global functions.
    Capture the result.

    AGENT HINTS:
    - CRITICAL: Call `readme()` first if you haven't already to see full instructions and examples.
    - Use `dir()`, `help('pattern')`, `lookup('method_name')`, `lookup_type('TypeName')`, and `examples()` to discover available SDK methods, types, and patterns.
    - Do not instantiate an SDK; use global functions directly (e.g. `me()`).
    - You can also use `sdk.method_name()` (e.g. `sdk.me()`) if preferred.
    - Returned Looker models are primitive dictionaries (use `obj["id"]`, not `obj.id`).
    - Return your output (avoid using print() as it may pollute the stdio stream).
    - Recursion: Use `folder_children(id)` to traverse nested folders.
    - Dev Mode: Set `dev_mode=True` to ensure you are in development mode before running code.
    """
    return _run_python_code(
        code,
        dev_mode=dev_mode,
        allow_update_session=allow_update_session,
    )


@group.command(name="sandbox")
def sandbox(
    ctx: typer.Context,
    code: str | None = typer.Option(
        None, "--code", "-c", help="Execute Python code directly in the sandbox"
    ),
    file: str | None = typer.Option(
        None, "--file", "-f", help="Execute Python code from a file in the sandbox"
    ),
    dev_mode: bool = typer.Option(
        False,
        "--dev-mode",
        help="Deprecated: Use global 'lkr --dev' instead.",
        hidden=True,
    ),
    allow_update_session: bool = typer.Option(
        False,
        "--allow-update-session",
        help="Allow calling update_session inside code-mode",
    ),
    allow_login_user: bool = typer.Option(
        False,
        "--allow-login-user",
        help="Allow calling login_user/logout (sudo) inside code-mode in memory without writing auth.db",
    ),
    login_user_id: str | None = typer.Option(
        None,
        "--login-user-id",
        help="Sudo/impersonate this Looker user ID in memory before executing code (login_user)",
    ),
    var: list[str] | None = typer.Option(  # noqa: B008
        None, "--var", "-v", help="Inject variable as key=value pair (e.g. -v project=my_project)"
    ),
) -> None:
    """Execute Python code or a script file in the Monty sandbox.

    \b
    Examples:
      lkr code-mode sandbox --code="return me()"
      lkr --dev code-mode sandbox --file=script.py --var project_id=my_proj
    """
    if not code and not file:
        logger.error("Must specify either --code or --file")
        raise typer.Exit(1)
        
    if code and file:
        logger.error("Cannot specify both --code and --file")
        raise typer.Exit(1)
        
    if file:
        try:
            with open(file, "r", encoding="utf-8") as f:
                code_to_run = f.read()
        except Exception as e:  # noqa: BLE001
            logger.error(f"Failed to read file {file}: {e}")
            raise typer.Exit(1)
    elif code:
        code_to_run = code
    else:
        raise typer.Exit(1)

    if var:
        var_defs = []
        for v_str in var:
            if "=" not in v_str:
                logger.error(f"Invalid variable format: '{v_str}'. Must be key=value.")
                raise typer.Exit(1)
            k, v = v_str.split("=", 1)
            k = k.strip()
            if not k.isidentifier() or keyword.iskeyword(k):
                logger.error(f"Invalid variable name: '{k}'. Must be a valid Python identifier and not a keyword.")
                raise typer.Exit(1)
            var_defs.append(f"{k} = {json.dumps(v)}")
        code_to_run = "\n".join(var_defs) + "\n" + code_to_run

    global ctx_lkr
    ctx_lkr = (
        ctx.obj.get("ctx_lkr")
        if (ctx and ctx.obj and "ctx_lkr" in ctx.obj)
        else LkrCtxObj(force_oauth=False)
    )
    if dev_mode:
        logger.warning(
            "DeprecationWarning: '--dev-mode' on sandbox is deprecated and will be removed in a future release. Use global 'lkr --dev code-mode sandbox' instead."
        )
        ctx_lkr.use_production = False
    result = _run_python_code(
        code_to_run,
        dev_mode=dev_mode,
        allow_update_session=allow_update_session,
        allow_login_user=allow_login_user,
        login_user_id=login_user_id,
    )
    typer.echo(result)


def _offline_sdk() -> tuple[ExtendedLooker40SDK, dict[str, object]]:
    sdk = ExtendedLooker40SDK.__new__(ExtendedLooker40SDK)
    return sdk, {
        n: m for n, m in inspect.getmembers(sdk, inspect.ismethod) if not n.startswith("_")
    }


@group.command(name="help")
def cli_help(
    pattern_or_method: str | None = typer.Argument(
        None,
        metavar="[PATTERN_OR_METHOD]",
        help="Search pattern (e.g. '*dashboard*') or exact method/type name (e.g. 'run_lookml_test', 'WriteQuery').",
    ),
) -> None:
    """Search SDK methods or show detailed signature/docstring if an exact method or type name is given.

    \b
    Examples:
      lkr code-mode help                   # Show Code Mode overview & recipes
      lkr code-mode help "*dashboard*"     # Wildcard search across methods & types
      lkr code-mode help run_lookml_test   # Exact signature, docstring & return type
    """
    if not pattern_or_method:
        typer.echo(get_readme().strip())
        return
    sdk, funcs = _offline_sdk()
    exact = lookup_function(pattern_or_method, funcs, sdk)
    summary = search_help(pattern_or_method, funcs, sdk)
    if exact.startswith(f"Function or type '{pattern_or_method}' not found."):
        typer.echo(summary)
        return
    other = [
        ln
        for ln in summary.splitlines()[1:]
        if ln.startswith("- ") and f": {pattern_or_method.lower()} (" not in ln.lower()
    ]
    typer.echo(
        exact.strip()
        + (f"\n\nOther matches for '{pattern_or_method}':\n" + "\n".join(other) if other else "")
    )


@group.command(name="search")
def cli_search(
    pattern: str = typer.Argument(
        ...,
        help="Search pattern for SDK methods and types (supports * and ? wildcards).",
    ),
) -> None:
    """Search SDK methods and types and return full signatures and docstrings.

    \b
    Examples:
      lkr code-mode search board_item
      lkr code-mode search "*lookml_test*"
    """
    sdk, funcs = _offline_sdk()
    results = search_with_lookups(pattern, funcs, sdk)
    typer.echo(
        ("\n\n" + "-" * 40 + "\n\n").join(r.strip() for r in results)
        if results
        else f"No matches found for '{pattern}'."
    )


@group.command(name="type")
def cli_type(
    type_name: str = typer.Argument(
        ...,
        help="Looker SDK model/type name to inspect (e.g. Dashboard, WriteQuery).",
    ),
) -> None:
    """Inspect fields and types of Looker SDK models.

    \b
    Examples:
      lkr code-mode type WriteQuery
      lkr code-mode type LookmlTestResult
    """
    typer.echo(lookup_type(type_name))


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
    """Start the Code Mode MCP server over stdio or streamable-http."""
    global ctx_lkr, _is_mcp_server
    _is_mcp_server = True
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
    _is_mcp_server = True
    mcp.settings.stateless_http = True
    mcp.run(transport="streamable-http")
