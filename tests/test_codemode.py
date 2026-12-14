import json
import os
import tempfile
from collections.abc import Iterator
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from looker_sdk import models40 as mdls
from looker_sdk.rtl.auth_session import AuthSession
from looker_sdk.rtl.transport import Transport
from typer.testing import CliRunner

from lkr.codemode.main import get_mcp_sdk as _REAL_GET_MCP_SDK
from lkr.codemode.main import run_python_code
from lkr.extended_sdk_methods import ExtendedLooker40SDK
from lkr.main import app


class DummyAuth:
    def __init__(self) -> None:
        self.settings = MagicMock()
        self.settings.base_url = "https://example.looker.com"
        self.settings.agent_tag = "test"

    def authenticate(self, request: object) -> object:
        return request


class MockLookerSDK(ExtendedLooker40SDK):
    def __init__(self) -> None:
        super().__init__(
            auth=cast(AuthSession, DummyAuth()),
            deserialize=MagicMock(),
            serialize=MagicMock(),
            transport=cast(Transport, MagicMock()),
            api_version="4.0",
        )

    def me(self, *args: object, **kwargs: object) -> mdls.User:
        """Get information about the currently calling user."""
        return cast(
            "mdls.User",
            {
                "first_name": "Test",
                "last_name": "User",
                "personal_folder_id": "1",
            },
        )

    def folder(
        self, folder_id: str, *args: object, **kwargs: object
    ) -> mdls.Folder:
        """Get a specific folder."""
        return cast(
            "mdls.Folder",
            {
                "id": folder_id,
                "name": f"Folder {folder_id}",
            },
        )

    def folder_children(
        self, folder_id: str, *args: object, **kwargs: object
    ) -> list[mdls.Folder]:
        """Get the children of a specific folder."""
        if str(folder_id) == "1":
            return cast(
                "list[mdls.Folder]",
                [
                    {
                        "id": "2",
                        "name": "Child Folder 1",
                    }
                ],
            )
        return []

    def update_session(
        self, body: object = None, *args: object, **kwargs: object
    ) -> mdls.ApiSession:
        """Update session workspace."""
        return cast(
            "mdls.ApiSession",
            {
                "workspace_id": body.get("workspace_id", "dev")
                if isinstance(body, dict)
                else "dev"
            },
        )


@pytest.fixture(autouse=True)
def mock_get_mcp_sdk() -> Iterator[None]:
    with patch("lkr.codemode.main.get_mcp_sdk", return_value=MockLookerSDK()):
        yield


def test_sdk_object() -> None:
    code_sdk = """
me_obj = sdk.me()
return me_obj["first_name"]
"""
    result = run_python_code(code_sdk)
    assert result == "Test"

def test_examples() -> None:
    code_examples = """
return examples()
"""
    result = run_python_code(code_examples)
    assert "Find all dashboard-related methods" in result

def test_dev_mode() -> None:
    code_dev = """
return "Dev mode ran"
"""
    result = run_python_code(code_dev, dev_mode=True)
    assert result == "Dev mode ran"

def test_help_search() -> None:
    res_empty = run_python_code("return help()")
    assert "SANDBOX DISCOVERY" in res_empty
    assert 'lookup("run_inline_query")' in res_empty
    assert 'lookup_type("WriteQuery")' in res_empty

    code_help = """
return help('dashboard')
"""
    result = run_python_code(code_help)
    assert "Matches found" in result
    assert "Tip: Use lookup('func_name') or lookup_type('TypeName')" in result

    res_none = run_python_code("return help('zzz_no_such_method_xyz')")
    assert "Try help('*keyword*'), lookup('func_name'), or lookup_type('TypeName')" in res_none

def test_lookup() -> None:
    code_lookup = """
return lookup('me')
"""
    result = run_python_code(code_lookup)
    assert len(result) > 0

def test_readme() -> None:
    code_readme = """
return readme()
"""
    result = run_python_code(code_readme)
    assert "SDK Access" in result

def test_wildcard_search() -> None:
    code_help = """
return help('*dashboard*')
"""
    result = run_python_code(code_help)
    assert "Matches found" in result

def test_search_with_lookups() -> None:
    code_search = """
return search_with_lookups('board_item')
"""
    result = run_python_code(code_search)
    assert "Function: board_item" in result

def test_lookup_type() -> None:
    code_type = """
return lookup_type('User')
"""
    result = run_python_code(code_type)
    assert "Type: User" in result
    assert "CredentialsApi3" in result

def test_help_search_description() -> None:
    code_help = """
return help('currently calling')
"""
    result = run_python_code(code_help)
    assert "Matches found" in result
    assert "me" in result

def test_lookup_type_recursion() -> None:
    import lkr.codemode.type
    
    mock_swagger = {
        "definitions": {
            "Node": {
                "properties": {
                    "name": {"type": "string"},
                    "child": {"$ref": "#/definitions/Node"}
                }
            }
        }
    }
    
    original_get_swagger = lkr.codemode.type._get_swagger_data
    lkr.codemode.type._get_swagger_data = lambda: mock_swagger  # type: ignore
    
    try:
        code = """
return lookup_type('Node')
"""
        result = run_python_code(code)
        assert result.count("Type: Node") == 1
        assert "child: Node (Ref)" in result
    finally:
        lkr.codemode.type._get_swagger_data = original_get_swagger

def test_basic_usage() -> None:
    code = """
me_obj = me()
res = []
res.append("Name: " + me_obj["first_name"] + " " + me_obj["last_name"])
personal_folder = folder(me_obj["personal_folder_id"])
res.append("Folders:")
for f in folder_children(personal_folder["id"]):
    res.append(" - " + f["name"])
return "\\n".join(res)
"""
    result = run_python_code(code)
    assert "Name:" in result
    assert "Folders:" in result

def test_recursive_listing() -> None:
    code = """
me_obj = me()
personal_folder_id = me_obj["personal_folder_id"]

res = []
def print_folder(folder_id, indent):
    f = folder(folder_id)
    res.append(indent + "+ Folder: " + f["name"])
    
    children = folder_children(folder_id)
    for child in children:
        print_folder(child["id"], indent + "  ")

print_folder(personal_folder_id, "")
return "\\n".join(res)
"""
    result = run_python_code(code)
    assert "+ Folder:" in result


def test_extended_sdk_methods_present() -> None:
    ext_methods = [
        k for k, v in ExtendedLooker40SDK.__dict__.items() if not k.startswith("_") and callable(v)
    ]
    code = f"""
methods = {ext_methods!r}
for m in methods:
    if m not in dir():
        return "Missing " + m
return "All present"
"""
    result = run_python_code(code)
    assert result == "All present"


def test_extended_models_help_search() -> None:
    code_help = """
return help('ProjectGeneratorTable')
"""
    result = run_python_code(code_help)
    assert "Type: ProjectGeneratorTable" in result
    assert "Property match" in result or "Name match" in result

    code_lookup = """
return lookup('ProjectGeneratorTable')
"""
    result_lookup = run_python_code(code_lookup)
    assert "Type: ProjectGeneratorTable" in result_lookup
    assert "The fully qualified schema" in result_lookup
    assert "primary_key: string" in result_lookup


def test_commit_help_and_lookup() -> None:
    code_help = """
return help('commit')
"""
    result = run_python_code(code_help)
    assert "Function: commit" in result or "Type: ProjectCommitRequest" in result

    code_lookup = """
return lookup('commit')
"""
    result_lookup = run_python_code(code_lookup)
    assert "Function: commit" in result_lookup
    assert "Looker automatically stages and commits all modified" in result_lookup

    code_lookup_model = """
return lookup('ProjectCommitRequest')
"""
    result_model = run_python_code(code_lookup_model)
    assert "Type: ProjectCommitRequest" in result_model
    assert "Looker automatically stages and commits" in result_model


def test_captured_print_json() -> None:
    code = """
print("Hello from stdout")
return {"status": "success"}
"""
    result_raw = run_python_code(code)
    data = json.loads(result_raw)
    assert data["stdout"] == "Hello from stdout\n"
    assert data["result"] == {"status": "success"}

def test_captured_print_json_many() -> None:
    code = """
for i in range(10):
    print(i)
return {"status": "success"}
"""
    result_raw = run_python_code(code)
    data = json.loads(result_raw)
    assert data["stdout"] == "0\n1\n2\n3\n4\n5\n6\n7\n8\n9\n"
    assert data["result"] == {"status": "success"}


def test_parent_runtime_not_polluted(capfd: pytest.CaptureFixture[str]) -> None:
    code = """
print("This should be trapped and not leak to parent stdout")
print("Also checking second print")
return {"status": "clean"}
"""
    result_raw = run_python_code(code)
    data = json.loads(result_raw)
    assert "This should be trapped" in data["stdout"]
    assert "Also checking" in data["stdout"]
    
    out, _err = capfd.readouterr()
    assert out == ""

runner = CliRunner()

def test_cli_code_mode_sandbox_code() -> None:
    result = runner.invoke(app, ["code-mode", "sandbox", "--code", "return me()"])
    assert result.exit_code == 0
    assert "Test" in result.stdout

def test_cli_code_mode_sandbox_sdk_code() -> None:
    result = runner.invoke(app, ["code-mode", "sandbox", "--code", "return sdk.me()"])
    assert result.exit_code == 0
    assert "Test" in result.stdout

def test_cli_code_mode_sandbox_file() -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False) as f:
        f.write("return me()")
        temp_path = f.name
        
    try:
        result = runner.invoke(app, ["code-mode", "sandbox", "--file", temp_path])
        assert result.exit_code == 0
        assert "Test" in result.stdout
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

def test_cli_code_mode_sandbox_both_error() -> None:
    result = runner.invoke(app, ["code-mode", "sandbox", "--code", "return me()", "--file", "dummy.py"])
    assert result.exit_code == 1

def test_cli_code_mode_sandbox_neither_error() -> None:
    result = runner.invoke(app, ["code-mode", "sandbox"])
    assert result.exit_code == 1


def test_update_session_blocked_by_default() -> None:
    code = """
update_session(body={"workspace_id": "dev"})
"""
    result = run_python_code(code)
    assert "update_session is disabled in code-mode by default" in result
    assert "calling update_session affects anyone using this OAuth token/session" in result


def test_update_session_allowed_with_flag(caplog: pytest.LogCaptureFixture) -> None:
    code = """
res = update_session(body={"workspace_id": "dev"})
return res["workspace_id"]
"""
    result = run_python_code(code, allow_update_session=True)
    assert result == "dev"
    assert "Calling update_session will affect API clients using this access token" in caplog.text


def test_cli_code_mode_sandbox_update_session_blocked() -> None:
    result = runner.invoke(
        app,
        ["code-mode", "sandbox", "--code", 'update_session(body={"workspace_id": "dev"})'],
    )
    assert "update_session is disabled in code-mode by default" in result.stdout
    assert "calling update_session affects anyone using this OAuth token/session" in result.stdout



def test_cli_code_mode_sandbox_update_session_allowed() -> None:
    result = runner.invoke(
        app,
        ["code-mode", "sandbox", "--allow-update-session", "--code", 'return update_session(body={"workspace_id": "dev"})["workspace_id"]'],
    )
    assert result.exit_code == 0
    assert "dev" in result.stdout


def test_cli_code_mode_discovery_offline() -> None:
    with patch("lkr.codemode.main.get_mcp_sdk", side_effect=AssertionError("should not authenticate")):
        res_group_help = runner.invoke(app, ["code-mode", "--help"])
        assert res_group_help.exit_code == 0
        assert "lkr code-mode type WriteQuery" in res_group_help.stdout

        res_default = runner.invoke(app, ["code-mode", "help"])
        assert res_default.exit_code == 0
        assert "SDK Access" in res_default.stdout
        assert "lkr code-mode help run_inline_query" in res_default.stdout

        res_exact = runner.invoke(app, ["code-mode", "help", "run_lookml_test"])
        assert res_exact.exit_code == 0
        assert "Function: run_lookml_test" in res_exact.stdout
        assert "Optional[str]" in res_exact.stdout
        assert "Sequence[LookmlTestResult]" in res_exact.stdout

        res_exact_with_others = runner.invoke(app, ["code-mode", "help", "dashboard"])
        assert res_exact_with_others.exit_code == 0
        assert "Function: dashboard" in res_exact_with_others.stdout
        assert "Other matches for 'dashboard':" in res_exact_with_others.stdout
        assert "search_dashboards" in res_exact_with_others.stdout

        res_pattern = runner.invoke(app, ["code-mode", "help", "*dashboard*"])
        assert res_pattern.exit_code == 0
        assert "Matches found for '*dashboard*':" in res_pattern.stdout

        res_search = runner.invoke(app, ["code-mode", "search", "board_item"])
        assert res_search.exit_code == 0
        assert "Function: board_item" in res_search.stdout

        res_search_none = runner.invoke(app, ["code-mode", "search", "zzz_no_such_method_xyz"])
        assert res_search_none.exit_code == 0
        assert "No matches found" in res_search_none.stdout

        res_type = runner.invoke(app, ["code-mode", "type", "writequery"])
        assert res_type.exit_code == 0
        assert "Type: WriteQuery" in res_type.stdout
        assert "model: string" in res_type.stdout


def test_codemode_mcp_run_streamable_http_and_headless_oauth_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lkr.codemode.main as cm_mod
    from lkr.exceptions import InvalidRefreshTokenError

    with (
        patch.object(cm_mod.mcp, "run") as mock_run,
        patch("lkr.codemode.main.set_log_level") as mock_log,
    ):
        res = runner.invoke(
            app,
            [
                "code-mode",
                "run",
                "--transport",
                "streamable-http",
                "--host",
                "0.0.0.0",
                "--port",
                "9002",
                "--debug",
            ],
        )
    assert res.exit_code == 0, res.output
    mock_run.assert_called_once_with(transport="streamable-http")
    assert cm_mod.mcp.settings.host == "0.0.0.0"
    assert cm_mod.mcp.settings.port == 9002
    assert cm_mod.mcp.settings.stateless_http is True
    mock_log.assert_called_once()

    # In MCP server mode, expired OAuth refresh token must fail fast without PKCE or typer.Exit
    fake_auth = MagicMock()
    fake_auth.get_current_sdk.side_effect = InvalidRefreshTokenError("prod")
    pkce_mock = MagicMock()
    monkeypatch.setattr(cm_mod, "_is_mcp_server", True)
    monkeypatch.setattr(cm_mod, "get_mcp_sdk", _REAL_GET_MCP_SDK)
    monkeypatch.setattr("lkr.codemode.main.get_auth", lambda _ctx: fake_auth)
    monkeypatch.setattr("lkr.auth.oauth.OAuth2PKCE.initiate_login", pkce_mock)

    out = run_python_code("return me()")
    assert "expired" in out.lower()
    fake_auth.get_current_sdk.assert_called_once_with(prompt_refresh_invalid_token=False)
    pkce_mock.assert_not_called()


def test_login_user_blocked_by_default_and_hidden_from_mcp() -> None:
    import inspect

    params = inspect.signature(run_python_code).parameters
    assert "allow_login_user" not in params
    assert "login_user_id" not in params

    res = run_python_code("return login_user('42')")
    assert "login_user (sudo) is disabled in code-mode by default" in res

    cli_res = runner.invoke(
        app, ["code-mode", "sandbox", "--code", "login_user('42')"]
    )
    assert "login_user (sudo) is disabled in code-mode by default" in cli_res.stdout

    logout_res = run_python_code("return logout()")
    assert "logout is disabled in code-mode unless ending an active --allow-login-user sudo session." in logout_res

    sudo_help = run_python_code("return help('sudo')")
    assert "Function: login_user" in sudo_help
    assert "Function: logout" in sudo_help

    login_lookup = run_python_code("return lookup('login_user')")
    assert "--login-user-id" in login_lookup
    assert "--allow-login-user" in login_lookup

    assert "--login-user-id" in run_python_code("return readme()")


def test_cli_sandbox_login_user_id_and_allow_login_user(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    from pathlib import Path

    from looker_sdk.rtl.auth_token import AccessToken
    from looker_sdk.rtl.transport import Response, ResponseMode

    import lkr.codemode.main as cm_mod
    from lkr.auth_service import MonkeyPatchTransport, SqlLiteAuth
    from lkr.classes import LkrCtxObj

    db_path = Path(str(tmp_path)) / "auth.db"
    with SqlLiteAuth(LkrCtxObj(), db_path=str(db_path)) as sql_auth:
        sql_auth.add_auth(
            "active-inst",
            "https://example.looker.com",
            AccessToken(
                access_token="token-active",
                refresh_token="refresh-active",
                token_type="Bearer",
                expires_in=3600,
            ),
            use_production=True,
        )

    blocked_login_msg = "login_user (sudo) is disabled in code-mode by default"
    blocked_logout_msg = (
        "logout is disabled in code-mode unless ending an active --allow-login-user sudo session."
    )

    monkeypatch.setattr("lkr.auth_service.os.path.expanduser", lambda _p: str(db_path))
    monkeypatch.setattr(cm_mod, "get_mcp_sdk", _REAL_GET_MCP_SDK)
    for env_var in ("LOOKERSDK_CLIENT_ID", "LOOKERSDK_CLIENT_SECRET", "LOOKERSDK_BASE_URL"):
        monkeypatch.delenv(env_var, raising=False)

    http_log: list[tuple[str, str, str]] = []

    def fake_request(
        self: object,
        method: object,
        path: str,
        query_params: object = None,
        body: object = None,
        authenticator: object = None,
        transport_options: object = None,
    ) -> Response:
        headers = authenticator(transport_options or {}) if callable(authenticator) else {}
        auth_header = (
            str(headers.get("Authorization", "")) if isinstance(headers, dict) else ""
        )
        m_str = getattr(method, "name", str(method))
        http_log.append((m_str, path, auth_header))
        if m_str == "POST" and "/api/4.0/login/" in path:
            uid = path.rsplit("/", 1)[-1]
            payload = json.dumps(
                {
                    "access_token": f"sudo-tok-{uid}",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                }
            ).encode()
            return Response(True, payload, ResponseMode.STRING)
        if m_str == "GET" and path.endswith("/api/4.0/user"):
            token_val = auth_header.removeprefix("Bearer ")
            uid = token_val.removeprefix("sudo-tok-") if token_val.startswith("sudo-tok-") else "admin"
            return Response(True, json.dumps({"id": uid}).encode(), ResponseMode.STRING)
        if m_str == "DELETE" and path.endswith("/api/logout"):
            return Response(True, b"", ResponseMode.STRING)
        raise AssertionError(f"Unexpected request: {m_str} {path}")

    monkeypatch.setattr(MonkeyPatchTransport, "request", fake_request)

    # 1) Static --login-user-id=42 impersonates user 42 in memory without DB writes
    res_static = runner.invoke(
        app,
        ["code-mode", "sandbox", "--login-user-id=42", "--code", "return me()"],
    )
    assert res_static.exit_code == 0, res_static.output
    assert json.loads(res_static.stdout)["id"] == "42"
    assert http_log == [
        ("POST", "https://example.looker.com/api/4.0/login/42", "Bearer token-active"),
        ("GET", "https://example.looker.com/api/4.0/user", "Bearer sudo-tok-42"),
    ]

    # Static --login-user-id still blocks in-sandbox login_user() and logout() unless --allow-login-user is passed
    res_static_blocked_login = runner.invoke(
        app,
        ["code-mode", "sandbox", "--login-user-id=42", "--code", "login_user('99')"],
    )
    assert blocked_login_msg in res_static_blocked_login.stdout

    res_static_blocked_logout = runner.invoke(
        app,
        ["code-mode", "sandbox", "--login-user-id=42", "--code", "logout()"],
    )
    assert blocked_logout_msg in res_static_blocked_logout.stdout

    # 2) Dynamic --allow-login-user: logout() blocked when not sudo'ing, allowed while sudo'ing, then blocked again after reverting
    http_log.clear()
    res_not_sudo_logout = runner.invoke(
        app,
        ["code-mode", "sandbox", "--allow-login-user", "--code", "logout()"],
    )
    assert blocked_logout_msg in res_not_sudo_logout.stdout
    assert http_log == []

    res_double_logout = runner.invoke(
        app,
        ["code-mode", "sandbox", "--allow-login-user", "--code", "login_user('42'); logout(); logout()"],
    )
    assert blocked_logout_msg in res_double_logout.stdout
    http_log.clear()

    dynamic_code = """
default_u = me()
l42 = login_user("42")
u42 = me()
l99 = sdk.login_user(99)
u99 = me()
out_ret = logout()
after_u = me()
return {
    "default_u": default_u["id"],
    "l42": l42,
    "u42": u42["id"],
    "l99": l99,
    "u99": u99["id"],
    "out_ret": out_ret,
    "after_u": after_u["id"],
}
"""
    res_dyn = runner.invoke(
        app,
        ["code-mode", "sandbox", "--allow-login-user", "--code", dynamic_code],
    )
    assert res_dyn.exit_code == 0, res_dyn.output
    parsed = json.loads(res_dyn.stdout)
    assert parsed == {
        "default_u": "admin",
        "l42": {"user_id": "42", "token_type": "Bearer", "expires_in": 3600},
        "u42": "42",
        "l99": {"user_id": "99", "token_type": "Bearer", "expires_in": 3600},
        "u99": "99",
        "out_ret": "",
        "after_u": "admin",
    }
    assert http_log == [
        ("GET", "https://example.looker.com/api/4.0/user", "Bearer token-active"),
        ("POST", "https://example.looker.com/api/4.0/login/42", "Bearer token-active"),
        ("GET", "https://example.looker.com/api/4.0/user", "Bearer sudo-tok-42"),
        ("DELETE", "https://example.looker.com/api/logout", "Bearer sudo-tok-42"),
        ("POST", "https://example.looker.com/api/4.0/login/99", "Bearer token-active"),
        ("GET", "https://example.looker.com/api/4.0/user", "Bearer sudo-tok-99"),
        ("DELETE", "https://example.looker.com/api/logout", "Bearer sudo-tok-99"),
        ("GET", "https://example.looker.com/api/4.0/user", "Bearer token-active"),
    ]

    # 3) Empty user_id errors cleanly
    res_empty_flag = runner.invoke(
        app, ["code-mode", "sandbox", "--login-user-id", "  ", "--code", "return me()"]
    )
    assert "user_id must be a non-empty string or integer" in res_empty_flag.stdout

    res_empty_call = runner.invoke(
        app, ["code-mode", "sandbox", "--allow-login-user", "--code", "login_user('')"]
    )
    assert "user_id must be a non-empty string or integer" in res_empty_call.stdout

    res_none_call = runner.invoke(
        app, ["code-mode", "sandbox", "--allow-login-user", "--code", "login_user(None)"]
    )
    assert "user_id must be a non-empty string or integer" in res_none_call.stdout

    res_invalid_call = runner.invoke(
        app, ["code-mode", "sandbox", "--allow-login-user", "--code", "login_user('abc')"]
    )
    assert "user_id must be a valid integer" in res_invalid_call.stdout

    # 4) Verify auth.db was never overwritten with sudo tokens
    check_conn = sqlite3.connect(db_path)
    rows = check_conn.execute("SELECT instance_name, access_token FROM auth").fetchall()
    check_conn.close()
    assert rows == [("active-inst", "token-active")]
