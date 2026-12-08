import ast
import json
from pathlib import Path
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

import lkr.mcp.main as mcp_mod
from lkr.exceptions import InvalidRefreshTokenError
from lkr.main import app

runner = CliRunner()

SAMPLE_EXPLORES: list[dict[str, object]] = [
    {
        "name": "orders",
        "view_name": "orders",
        "label": "Orders",
        "tags": ["certified"],
        "sql_table_name": "`acme-prod.analytics.orders`",
        "fields": {
            "dimensions": [
                {"name": "orders.region", "type": "string", "label": "Region"},
                {"name": "orders.status", "type": "string", "label": "Status"},
            ],
            "measures": [
                {
                    "name": "orders.net_revenue",
                    "type": "sum",
                    "label_short": "Net Revenue",
                    "sql": "${TABLE}.amount - ${TABLE}.discount",
                }
            ],
        },
        "turtle_looks": [
            {
                "name": "turtle::rev_by_region",
                "label": "Revenue by Region",
                "dimensions": ["orders.region"],
                "measures": ["orders.net_revenue"],
                "can_turtle": True,
            }
        ],
    },
    {
        "name": "finance_ledger",
        "view_name": "ledger",
        "label": "Finance Ledger",
        "tags": ["certified"],
        "fields": {
            "dimensions": [
                {"name": "orders.region", "type": "string", "label": "Region"},
            ],
            "measures": [
                {
                    "name": "ledger.net_revenue",
                    "type": "sum",
                    "label_short": "Net Revenue",
                    "sql": "${TABLE}.gaap_amount",
                }
            ],
        },
    },
]


def test_mcp_registers_expected_tools_and_has_no_duckdb_or_fastapi() -> None:
    src = Path(mcp_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "duckdb" not in imported
    assert "fastapi" not in imported

    tool_names = set(mcp_mod.mcp._tool_manager._tools.keys())
    assert tool_names == {"schema_context", "schema_validate", "execute_looker_query"}


def test_mcp_schema_context_validate_and_execute_offline(tmp_path: Path) -> None:
    explores_file = tmp_path / "explores.json"
    explores_file.write_text(json.dumps(SAMPLE_EXPLORES), encoding="utf-8")
    kc_file = tmp_path / "kc.json"
    kc_file.write_text(
        json.dumps([{"fqn": "bigquery:acme-prod.analytics.orders", "certified": True, "matched_terms": ["Revenue"]}]),
        encoding="utf-8",
    )

    # 1. schema_context inherits #205 collisions, #206 turtle_looks, and #207 KC metadata
    ctx = mcp_mod.schema_context(
        model="ecommerce",
        prompt="net revenue by region",
        explore_file=str(explores_file),
        kc_file=str(kc_file),
    )
    assert ctx["model"] == "ecommerce"
    explores = cast("dict[str, dict[str, object]]", ctx["explores"])
    assert next(iter(explores)) == "orders"
    assert cast("dict[str, object]", explores["orders"]["kc"])["certified"] is True
    assert "turtle_looks" in explores["orders"]
    collisions = cast("list[dict[str, object]]", ctx["semantic_collisions"])
    assert len(collisions) == 1 and collisions[0]["severity"] == "disambiguate"

    # 2. schema_validate validates single WriteQuery and multi-Explore source_queries
    valid_res = mcp_mod.schema_validate(
        query={"model": "ecommerce", "view": "orders", "fields": ["orders.region", "orders.net_revenue"]},
        explore_file=str(explores_file),
    )
    assert valid_res["valid"] is True

    invalid_res = mcp_mod.schema_validate(
        query={"model": "ecommerce", "view": "orders", "fields": ["orders.nonexistent"]},
        explore_file=str(explores_file),
    )
    assert invalid_res["valid"] is False
    assert invalid_res["errors"]

    merge_res = mcp_mod.schema_validate(
        query={
            "source_queries": [
                {"model": "ecommerce", "view": "orders", "fields": ["orders.region", "orders.net_revenue"]},
                {"model": "ecommerce", "view": "finance_ledger", "fields": ["orders.region", "ledger.net_revenue"]},
            ]
        },
        explore_file=str(explores_file),
    )
    assert merge_res["valid"] is True

    # 3. execute_looker_query validates offline and delegates to ExtendedLooker40SDK
    fake_sdk = MagicMock()
    fake_sdk.execute_looker_query.return_value = [{"orders.region": "US", "orders.net_revenue": 42.0}]
    with patch("lkr.mcp.main.get_mcp_sdk", return_value=fake_sdk):
        exec_res = mcp_mod.execute_looker_query(
            spec={"model": "ecommerce", "view": "orders", "fields": ["orders.region", "orders.net_revenue"]},
            explore_file=str(explores_file),
        )
    assert exec_res == {
        "rows": [{"orders.region": "US", "orders.net_revenue": 42.0}],
        "row_count": 1,
    }


def test_mcp_expired_oauth_returns_error_without_pkce_or_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mcp_mod._EXPLORES_CACHE.clear()
    fake_auth = MagicMock()
    fake_auth.get_current_sdk.side_effect = InvalidRefreshTokenError("prod")
    pkce_mock = MagicMock()
    monkeypatch.setattr("lkr.mcp.main.get_auth", lambda _ctx: fake_auth)
    monkeypatch.setattr("lkr.auth.oauth.OAuth2PKCE.initiate_login", pkce_mock)

    res = mcp_mod.schema_context(model="ecommerce")
    assert "error" in res and "expired" in str(res["error"]).lower()
    fake_auth.get_current_sdk.assert_called_once_with(prompt_refresh_invalid_token=False)
    pkce_mock.assert_not_called()

    val_res = mcp_mod.schema_validate(query={"model": "ecommerce", "view": "orders"})
    assert val_res["valid"] is False
    assert any("expired" in str(e).lower() for e in cast("list[object]", val_res["errors"]))


def test_mcp_run_cli_wires_streamable_http_and_debug() -> None:
    with (
        patch.object(mcp_mod.mcp, "run") as mock_run,
        patch("lkr.mcp.main.set_log_level") as mock_log,
    ):
        res = runner.invoke(
            app,
            ["mcp", "run", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "9001", "--debug"],
        )
    assert res.exit_code == 0, res.output
    mock_run.assert_called_once_with(transport="streamable-http")
    assert mcp_mod.mcp.settings.host == "0.0.0.0"
    assert mcp_mod.mcp.settings.port == 9001
    assert mcp_mod.mcp.settings.stateless_http is True
    mock_log.assert_called_once()
