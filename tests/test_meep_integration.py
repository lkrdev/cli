"""Opt-in live Looker integration tests for `lkr tools meep generate`.

Disabled by default so offline `pytest` never touches a Looker instance. Run explicitly:
  LKR_MEEP_LIVE_TEST=1 LKR_MEEP_TEST_PROJECT=<dev-project> \
    LKR_MEEP_TEST_CONNECTION=<bq-connection> \
    pytest tests/test_meep_integration.py --no-cov -v
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

import pytest
from looker_sdk.sdk.api40 import models as looker_models

from lkr.auth_service import get_auth
from lkr.classes import LkrCtxObj
from lkr.parse.lookml_to_api import parse_lookml_to_api
from lkr.tools.lookml import _upsert_remote_file
from lkr.tools.meep import compile_meep_explore

_LIVE = os.getenv("LKR_MEEP_LIVE_TEST") == "1"
_PROJECT = os.getenv("LKR_MEEP_TEST_PROJECT", "")
_CONNECTION = os.getenv("LKR_MEEP_TEST_CONNECTION", "")
_TEST_MODEL = "meep_live_int_test"


def _write_self_contained_bq_project(root: Path, connection: str) -> None:
    """Create a self-contained BigQuery LookML model (inline SELECT UNION ALL, zero external tables)."""
    (root / "models").mkdir(parents=True, exist_ok=True)
    (root / "explores").mkdir(parents=True, exist_ok=True)
    (root / "models" / f"{_TEST_MODEL}.model.lkml").write_text(
        f"""
connection: "{connection}"

include: "/explores/meep_{_TEST_MODEL}.explore.lkml"
include: "/explores/meep_{_TEST_MODEL}_alt.explore.lkml"

view: int_products {{
  derived_table: {{
    sql:
      SELECT 1 AS id, 'Widget A' AS name, 'Acme' AS brand UNION ALL
      SELECT 2 AS id, 'Widget B' AS name, 'Acme' AS brand UNION ALL
      SELECT 3 AS id, 'Zero Activity Widget' AS name, 'Acme' AS brand ;;
  }}
  dimension: id {{ primary_key: yes type: number sql: ${{TABLE}}.id ;; tags: ["meep-x"] }}
  dimension: name {{ type: string sql: ${{TABLE}}.name ;; tags: ["meep-l:Product Name"] }}
  dimension: brand {{ type: string sql: ${{TABLE}}.brand ;; tags: ["meep-gl:Product"] }}
}}

view: int_users {{
  derived_table: {{
    sql:
      SELECT 10 AS id, 'Female' AS gender, TRUE AS active UNION ALL
      SELECT 20 AS id, 'Male' AS gender, FALSE AS active UNION ALL
      SELECT 30 AS id, 'Other' AS gender, TRUE AS active ;;
  }}
  dimension: id {{ primary_key: yes type: number sql: ${{TABLE}}.id ;; tags: ["meep-x"] }}
  dimension: gender {{ type: string sql: ${{TABLE}}.gender ;; }}
  dimension: active {{ type: yesno sql: ${{TABLE}}.active ;; tags: ["meep-x"] }}
}}

view: int_line_items {{
  derived_table: {{
    sql:
      SELECT 101 AS id, 1 AS order_id, 50.0 AS amount UNION ALL
      SELECT 102 AS id, 1 AS order_id, 25.0 AS amount ;;
  }}
  dimension: id {{ primary_key: yes type: number sql: ${{TABLE}}.id ;; tags: ["meep-x"] }}
  dimension: order_id {{ type: number sql: ${{TABLE}}.order_id ;; tags: ["meep-x"] }}
  measure: line_count {{ type: count tags: ["meep-ldt:int_orders.created"] }}
  measure: line_revenue {{ type: sum sql: ${{TABLE}}.amount ;; tags: ["meep-ldt:int_orders.created"] }}
}}

view: int_order_tags {{
  dimension: tag_name {{ type: string sql: ${{TABLE}} ;; }}
}}

view: int_unused_pdt {{
  derived_table: {{
    sql: SELECT 1 AS order_id ;;
  }}
  dimension: order_id {{ primary_key: yes type: number sql: ${{TABLE}}.order_id ;; }}
}}

view: int_orders {{
  derived_table: {{
    sql:
      SELECT 1 AS id, 1 AS product_id, 10 AS user_id, 'Complete' AS status, TIMESTAMP '2024-06-01 00:00:00 UTC' AS created_at, 100.0 AS amount, ['vip', 'web'] AS tags UNION ALL
      SELECT 2 AS id, 2 AS product_id, 20 AS user_id, 'Pending' AS status, TIMESTAMP '2024-06-02 00:00:00 UTC' AS created_at, 40.0 AS amount, ['mobile'] AS tags UNION ALL
      SELECT 3 AS id, 1 AS product_id, 10 AS user_id, 'Test' AS status, TIMESTAMP '2024-06-03 00:00:00 UTC' AS created_at, 999.0 AS amount, ['test'] AS tags ;;
  }}
  dimension: id {{ primary_key: yes type: number sql: ${{TABLE}}.id ;; tags: ["meep-x"] }}
  dimension: product_id {{ type: number sql: ${{TABLE}}.product_id ;; tags: ["meep-x"] }}
  dimension: user_id {{ type: number sql: ${{TABLE}}.user_id ;; tags: ["meep-x"] }}
  dimension: tags {{ hidden: yes sql: ${{TABLE}}.tags ;; }}
  dimension: status {{
    type: string
    sql: ${{TABLE}}.status -- trailing SQL comment must survive single-line trim ;;
    tags: ["meep-cf"]
  }}
  dimension_group: created {{
    type: time
    timeframes: [raw, date, month, year]
    sql: ${{TABLE}}.created_at ;;
    tags: ["meep-ddt", "meep-bdt"]
  }}
  measure: order_count {{ type: count }}
  measure: total_amount {{ type: sum sql: ${{TABLE}}.amount ;; }}
  measure: distinct_product_amount {{
    type: sum_distinct
    sql_distinct_key: ${{product_id}} ;;
    sql: ${{TABLE}}.amount ;;
  }}
}}

view: int_events {{
  derived_table: {{
    sql:
      SELECT 1 AS id, 1 AS product_id, 10 AS user_id, 'Chrome' AS browser, TIMESTAMP '2024-06-01 12:00:00 UTC' AS event_at UNION ALL
      SELECT 2 AS id, 1 AS product_id, 10 AS user_id, 'Safari' AS browser, TIMESTAMP '2024-06-01 13:00:00 UTC' AS event_at ;;
  }}
  dimension: id {{ primary_key: yes type: number sql: ${{TABLE}}.id ;; tags: ["meep-x"] }}
  dimension: product_id {{ type: number sql: ${{TABLE}}.product_id ;; tags: ["meep-x"] }}
  dimension: user_id {{ type: number sql: ${{TABLE}}.user_id ;; tags: ["meep-x"] }}
  dimension: browser {{ type: string sql: ${{TABLE}}.browser ;; }}
  dimension_group: event {{
    type: time
    timeframes: [raw, date, month, year]
    sql: ${{TABLE}}.event_at ;;
    tags: ["meep-ddt"]
  }}
  measure: event_count {{ type: count }}
}}

explore: int_products {{
  tags: ["meep-spine"]
}}

explore: int_orders {{
  tags: ["meep-x:int_unused_pdt"]
  sql_always_where: ${{int_orders.status}} != 'Test' ;;
  join: int_products {{
    relationship: many_to_one
    sql_on: ${{int_orders.product_id}} = ${{int_products.id}} ;;
  }}
  join: int_users {{
    relationship: many_to_one
    sql_on: ${{int_orders.user_id}} = ${{int_users.id}} ;;
    sql_where: ${{int_users.active}} = TRUE ;;
  }}
  join: int_line_items {{
    relationship: one_to_many
    sql_on: ${{int_orders.id}} = ${{int_line_items.order_id}} ;;
  }}
  join: int_order_tags {{
    relationship: one_to_many
    sql: LEFT JOIN UNNEST(${{int_orders.tags}}) AS int_order_tags ;;
  }}
  join: int_unused_pdt {{
    relationship: one_to_one
    sql_on: ${{int_orders.id}} = ${{int_unused_pdt.order_id}} ;;
  }}
}}

explore: int_events {{
  join: int_products {{
    relationship: many_to_one
    sql_on: ${{int_events.product_id}} = ${{int_products.id}} ;;
  }}
  join: int_users {{
    relationship: many_to_one
    sql_on: ${{int_events.user_id}} = ${{int_users.id}} ;;
  }}
}}
""".strip()
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.skipif(not (_LIVE and _PROJECT and _CONNECTION), reason="Set LKR_MEEP_LIVE_TEST=1, LKR_MEEP_TEST_PROJECT, and LKR_MEEP_TEST_CONNECTION to run live Looker integration tests")
def test_meep_live_looker_integration(tmp_path: Path) -> None:
    """Push a self-contained MEEP model to Looker dev mode, validate SQL + results, and reset cleanly."""
    _write_self_contained_bq_project(tmp_path, _CONNECTION)
    model_path = tmp_path / "models" / f"{_TEST_MODEL}.model.lkml"
    out_explore = tmp_path / "explores" / f"meep_{_TEST_MODEL}.explore.lkml"

    # Compile primary + secondary MEEP explores in the SAME model (verifying zero view-name collisions + --single-line-sql)
    parsed_api = parse_lookml_to_api(tmp_path, model=_TEST_MODEL, exclude_hidden=False)
    compiled = compile_meep_explore(
        parsed_api,
        model_name=_TEST_MODEL,
        dialect="bigquery_standard_sql",
        strict=True,
        single_line_sql=True,
    )
    compiled_alt = compile_meep_explore(
        parsed_api,
        model_name=_TEST_MODEL,
        explore_name=f"meep_{_TEST_MODEL}_alt",
        dialect="bigquery_standard_sql",
        strict=True,
        single_line_sql=True,
    )
    out_explore.write_text(compiled.lookml, encoding="utf-8")
    (tmp_path / "explores" / f"meep_{_TEST_MODEL}_alt.explore.lkml").write_text(compiled_alt.lookml, encoding="utf-8")
    assert "int_unused_pdt" not in compiled.lookml
    assert "${int_line_items.SQL_TABLE_NAME}" in compiled.lookml

    sdk = get_auth(LkrCtxObj(use_production=False)).get_current_sdk()
    created_model = False
    try:
        created_dirs: set[str] = set()
        _upsert_remote_file(
            sdk=sdk,
            project_id=_PROJECT,
            file_path=f"models/{_TEST_MODEL}.model.lkml",
            content=model_path.read_text(encoding="utf-8"),
            created_dirs=created_dirs,
            in_remote=False,
        )
        _upsert_remote_file(
            sdk=sdk,
            project_id=_PROJECT,
            file_path=f"explores/meep_{_TEST_MODEL}.explore.lkml",
            content=compiled.lookml,
            created_dirs=created_dirs,
            in_remote=False,
        )
        _upsert_remote_file(
            sdk=sdk,
            project_id=_PROJECT,
            file_path=f"explores/meep_{_TEST_MODEL}_alt.explore.lkml",
            content=compiled_alt.lookml,
            created_dirs=created_dirs,
            in_remote=False,
        )
        with contextlib.suppress(Exception):
            sdk.create_lookml_model(
                looker_models.WriteLookmlModel(
                    name=_TEST_MODEL,
                    project_name=_PROJECT,
                    allowed_db_connection_names=[_CONNECTION],
                )
            )
            created_model = True

        # 1. LookML Validator: 0 errors on our test model / generated explore
        val = sdk.validate_project(_PROJECT)
        test_errs = [
            e
            for e in (val.errors or [])
            if e.severity == "error" and _TEST_MODEL in (e.model_id or e.file_path or "")
        ]
        assert test_errs == [], f"LookML validation errors: {test_errs}"

        # 1b. Verify BOTH generated explores are registered on the Looker model in dev mode (zero view collisions!)
        dev_model = sdk.lookml_model(_TEST_MODEL)
        dev_explores = [e.name for e in (dev_model.explores or [])]
        assert f"meep_{_TEST_MODEL}" in dev_explores
        assert f"meep_{_TEST_MODEL}_alt" in dev_explores

        def _run(fmt: str, fields: list[str], filters: dict[str, str] | None = None) -> str:
            q = looker_models.WriteQuery(
                model=_TEST_MODEL,
                view=f"meep_{_TEST_MODEL}",
                fields=fields,
                filters=filters,
                limit="100",
            )
            return str(sdk.run_inline_query(fmt, q))

        st_orders = f"meep_{_TEST_MODEL}__int_orders_created"
        st_events = f"meep_{_TEST_MODEL}__int_events_event"
        st_products = f"meep_{_TEST_MODEL}__int_products"

        # 2. sql_always_where filters out Test order (id=3, amount=999), join.sql_where NOT applied until int_users joined!
        rows_no_users = json.loads(_run("json", [f"{st_orders}.int_orders_order_count", f"{st_orders}.int_orders_total_amount"]))
        assert rows_no_users[0][f"{st_orders}.int_orders_order_count"] == 2
        assert rows_no_users[0][f"{st_orders}.int_orders_total_amount"] == pytest.approx(140.0)

        # 3. Selecting gender activates int_users AND its join.sql_where (active = TRUE) -> excludes Male (active=FALSE)
        sql_with_users = _run("sql", ["meep_common.gender", f"{st_orders}.int_orders_order_count"])
        assert "((int_users.active) = TRUE)" in sql_with_users
        rows_with_users = json.loads(_run("json", ["meep_common.gender", f"{st_orders}.int_orders_order_count"]))
        assert rows_with_users == [{"meep_common.gender": "Female", f"{st_orders}.int_orders_order_count": 1}]

        # 4. Raw join.sql (LEFT JOIN UNNEST) + symmetric aggregate on order total_amount (not doubled by 2 tags!)
        rows_tags = json.loads(_run("json", ["meep_common.tag_name", f"{st_orders}.int_orders_total_amount"]))
        by_tag = {r["meep_common.tag_name"]: r[f"{st_orders}.int_orders_total_amount"] for r in rows_tags}
        assert by_tag == {"vip": pytest.approx(100.0), "web": pytest.approx(100.0), "mobile": pytest.approx(40.0)}

        # 5. one_to_many LEFT JOIN COUNT does NOT inflate order 2 (which has 0 line items!)
        rows_lines = json.loads(
            _run(
                "json",
                [
                    "meep_common.status",
                    f"{st_orders}.int_orders_order_count",
                    f"{st_orders}.int_line_items_line_count",
                    f"{st_orders}.int_line_items_line_revenue",
                ],
            )
        )
        by_status = {r["meep_common.status"]: r for r in rows_lines}
        assert by_status["Complete"][f"{st_orders}.int_orders_order_count"] == 1
        assert by_status["Complete"][f"{st_orders}.int_line_items_line_count"] == 2
        assert by_status["Complete"][f"{st_orders}.int_line_items_line_revenue"] == pytest.approx(75.0)
        assert by_status["Pending"][f"{st_orders}.int_orders_order_count"] == 1
        assert by_status["Pending"][f"{st_orders}.int_line_items_line_count"] == 0

        # 6. meep-spine (int_products IS a spine) + contextual date_filter keeps Zero Activity Widget;
        #    date_year outer WHERE drops Zero Activity Widget; int_users (NOT a spine) prunes int_products!
        rows_spine_df = json.loads(
            _run(
                "json",
                ["meep_common.product_name", f"{st_orders}.int_orders_order_count", f"{st_events}.int_events_event_count"],
                filters={"meep_common.date_filter": "2024"},
            )
        )
        by_prod = {r["meep_common.product_name"]: r for r in rows_spine_df}
        assert set(by_prod) == {"Widget A", "Widget B", "Zero Activity Widget"}
        assert by_prod["Zero Activity Widget"][f"{st_orders}.int_orders_order_count"] in (None, 0)
        assert by_prod["Zero Activity Widget"][f"{st_events}.int_events_event_count"] in (None, 0)

        rows_spine_dy = json.loads(
            _run(
                "json",
                ["meep_common.product_name", f"{st_orders}.int_orders_order_count"],
                filters={"meep_common.date_year": "2024"},
            )
        )
        assert {r["meep_common.product_name"] for r in rows_spine_dy} == {"Widget A", "Widget B"}

        sql_user_not_spine = _run(
            "sql",
            ["meep_common.gender", f"{st_events}.int_events_event_count"],
            filters={"meep_common.date_filter": "2024"},
        )
        assert st_products not in sql_user_not_spine

        # 7. fanned_out_measures reports exact missing fields across streams, AND rendered SQL has no blank-line walls!
        fo_fields = [
            "meep_common.product_name",
            "meep_common.status",
            "meep_common.browser",
            f"{st_orders}.int_orders_order_count",
            f"{st_events}.int_events_event_count",
            "meep_common.fanned_out_measures",
        ]
        sql_fo = _run("sql", fo_fields)
        assert "\n\n\n" not in sql_fo, f"Unexpected multi-blank-line wall in rendered SQL:\n{sql_fo}"
        rows_fo = json.loads(_run("json", fo_fields))
        assert rows_fo[0]["meep_common.fanned_out_measures"] == "Event Count (missing: Status); Order Count (missing: Browser)"

        # 8. meep-cf contextual filter (`status_filter = "Pending"`) filters int_orders WITHOUT dropping Widget A events or Zero Activity Widget!
        rows_cf = json.loads(
            _run(
                "json",
                [
                    "meep_common.product_name",
                    f"{st_orders}.int_orders_order_count",
                    f"{st_orders}.int_orders_distinct_product_amount",
                    f"{st_events}.int_events_event_count",
                ],
                filters={"meep_common.status_filter": "Pending"},
            )
        )
        by_cf = {r["meep_common.product_name"]: r for r in rows_cf}
        assert set(by_cf) == {"Widget A", "Widget B", "Zero Activity Widget"}
        assert by_cf["Widget A"][f"{st_orders}.int_orders_order_count"] in (None, 0)
        assert by_cf["Widget A"][f"{st_events}.int_events_event_count"] == 2
        assert by_cf["Widget B"][f"{st_orders}.int_orders_order_count"] == 1
        assert by_cf["Widget B"][f"{st_orders}.int_orders_distinct_product_amount"] == pytest.approx(40.0)
    finally:
        if created_model:
            with contextlib.suppress(Exception):
                sdk.delete_lookml_model(_TEST_MODEL)
        sdk.reset_project_to_production(_PROJECT)
