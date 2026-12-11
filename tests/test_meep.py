from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from lkr.parse.lookml import LookmlFile, parse_lookml
from lkr.parse.lookml_to_api import parse_lookml_to_api
from lkr.tools.main import group as tools_group
from lkr.tools.meep import SUPPORTED_DIALECTS, compile_meep_explore, map_looker_dialect

runner = CliRunner()


def _write_multi_fact_project(
    root: Path, *, include_prefix: str = "./", product_is_spine: bool = False
) -> None:
    """Create a lean multi-explore LookML project covering all MEEP features."""
    (root / "views").mkdir(parents=True, exist_ok=True)
    (root / "models").mkdir(parents=True, exist_ok=True)
    (root / "explores").mkdir(parents=True, exist_ok=True)

    (root / "views" / "products.view.lkml").write_text(
        """
view: products {
  sql_table_name: `demo.products` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; }
  dimension: brand { type: string description: "Raw brand" sql: ${TABLE}.brand ;; }
  dimension: name { type: string sql: ${TABLE}.name ;; }
  dimension: catalog_code { hidden: yes type: string sql: ${TABLE}.catalog_code ;; }
  measure: count { type: count }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "views" / "users.view.lkml").write_text(
        """
view: users {
  sql_table_name: `demo.users` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; }
  dimension: gender { type: string sql: ${TABLE}.gender ;; }
  dimension: tenant_id { hidden: yes type: string sql: ${TABLE}.tenant_id ;; }
  dimension: location { type: location sql_latitude: ${TABLE}.lat ;; sql_longitude: ${TABLE}.lng ;; }
  dimension_group: created { type: time timeframes: [raw, date, month, year] sql: ${TABLE}.created_at ;; }
  measure: count { type: count }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "views" / "order_items.view.lkml").write_text(
        """
view: order_items {
  sql_table_name: `demo.order_items` ;;
  parameter: min_price { type: number default_value: "10" }
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; }
  dimension: order_id { type: number sql: ${TABLE}.order_id ;; }
  dimension: user_id { type: number sql: ${TABLE}.user_id ;; }
  dimension: product_id { type: number sql: ${TABLE}.product_id ;; }
  dimension: tags { hidden: yes sql: ${TABLE}.tags ;; }
  dimension: status { type: string sql: ${TABLE}.status ;; }
  dimension: is_completed { type: yesno sql: ${TABLE}.status = 'Complete' ;; }
  dimension: price_bucket {
    case: {
      when: { sql: ${TABLE}.sale_price >= {% parameter min_price %} ;; label: "High" }
      else: "Low"
    }
  }
  dimension_group: created { type: time timeframes: [raw, date, week, month, quarter, year, day_of_week] sql: ${TABLE}.created_at ;; }
  dimension_group: since_signup { type: duration intervals: [month] sql_start: ${users.created_raw} ;; sql_end: ${created_raw} ;; }
  measure: count { type: count }
  measure: complete_count { type: count filters: [is_completed: "Yes"] }
  measure: active_count { type: count filters: [status: "Complete,Shipped,-Cancelled"] }
  measure: total_sale_price { type: sum value_format_name: usd sql: ${TABLE}.sale_price ;; }
  measure: order_count { type: count_distinct sql: ${order_id} ;; }
  measure: avg_order_value { type: number value_format_name: usd sql: SAFE_DIVIDE(${total_sale_price}, ${order_count}) ;; }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "views" / "order_tags.view.lkml").write_text(
        """
view: order_tags {
  dimension: tag_name { type: string sql: ${TABLE} ;; }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "views" / "sessions.view.lkml").write_text(
        """
view: sessions {
  derived_table: { sql: SELECT session_id, SUM(is_purchase) AS purchases FROM `demo.events` GROUP BY 1 ;; }
  dimension: session_id { primary_key: yes type: string sql: ${TABLE}.session_id ;; }
  measure: count { type: count }
  measure: total_purchases { type: sum sql: ${TABLE}.purchases ;; }
  measure: overall_conversion { type: average value_format_name: percent_2 sql: SAFE_DIVIDE(${TABLE}.purchases, 1) ;; }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "views" / "events.view.lkml").write_text(
        """
view: events {
  sql_table_name: `demo.events` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; }
  dimension: user_id { type: number sql: ${TABLE}.user_id ;; }
  dimension: session_id { type: string sql: ${TABLE}.session_id ;; }
  dimension: product_id { type: number sql: ${TABLE}.product_id ;; }
  dimension: browser { type: string sql: ${TABLE}.browser ;; }
  dimension_group: event { type: time timeframes: [raw, date, week, month, quarter, year, day_of_week, hour_of_day] sql: ${TABLE}.created_at ;; }
  measure: count { type: count }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    prod_tags = '["meep-spine", "meep-i:products", "meep-l:products.count=Catalog Products Count"]' if product_is_spine else '["meep-i", "meep-i:products", "meep-l:products.count=Catalog Products Count"]'
    (root / "models" / "meep.refinement.lkml").write_text(
        f"""
explore: +order_items {{
  tags: ["meep-l:users.count=Purchasing Users", "meep-l:products.count=Purchased Products Count"]
}}
explore: +events {{
  tags: ["meep-l:users.count=Active Visitors", "meep-l:product_viewed.count=Viewed Products Count"]
}}
explore: +products {{ tags: {prod_tags} }}
explore: +excluded_explore {{ tags: ["meep-x"] }}

view: +products {{
  dimension: id {{ tags: ["meep-x"] }}
  dimension: brand {{ tags: ["meep-gl:Product Hierarchy", "meep-d:Canonical Brand"] }}
}}
view: +users {{
  dimension: id {{ tags: ["meep-x"] }}
  dimension: gender {{ tags: ["meep-gl:Demographics"] }}
}}
view: +order_items {{
  dimension: id {{ tags: ["meep-x"] }}
  dimension: order_id {{ tags: ["meep-x"] }}
  dimension: user_id {{ tags: ["meep-x"] }}
  dimension: product_id {{ tags: ["meep-x"] }}
  dimension_group: created {{ tags: ["meep-ddt", "meep-bdt"] }}
}}
view: +events {{
  dimension: id {{ tags: ["meep-x"] }}
  dimension: user_id {{ tags: ["meep-x"] }}
  dimension: session_id {{ tags: ["meep-x"] }}
  dimension: product_id {{ tags: ["meep-x"] }}
  dimension_group: event {{ tags: ["meep-ddt", "meep-dtx:hour_of_day"] }}
}}
view: +sessions {{
  dimension: session_id {{ tags: ["meep-x"] }}
  measure: count {{ tags: ["meep-ldt:events.event"] }}
  measure: total_purchases {{ tags: ["meep-ldt:events.event"] }}
  measure: overall_conversion {{ tags: ["meep-ldt:events.event"] }}
}}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "models" / "commerce.model.lkml").write_text(
        f"""
connection: "demo_bq"
include: "/views/*.view.lkml"
include: "{include_prefix}meep.refinement.lkml"

explore: order_items {{
  sql_always_where: ${{order_items.status}} != 'Test' ;;
  access_filter: {{ field: products.brand user_attribute: brand }}
  access_filter: {{ field: users.tenant_id user_attribute: tenant_id }}
  join: users {{
    relationship: many_to_one
    sql_on: ${{order_items.user_id}} = ${{users.id}} ;;
    sql_where: ${{users.gender}} IS NOT NULL ;;
  }}
  join: products {{
    relationship: many_to_one
    sql_on: ${{order_items.product_id}} = ${{products.id}} ;;
  }}
  join: order_tags {{
    relationship: one_to_many
    sql: LEFT JOIN UNNEST(${{order_items.tags}}) AS order_tags ;;
  }}
}}

explore: events {{
  join: users {{ relationship: many_to_one sql_on: ${{events.user_id}} = ${{users.id}} ;; }}
  join: sessions {{ relationship: many_to_one sql_on: ${{events.session_id}} = ${{sessions.session_id}} ;; }}
  join: product_viewed {{ from: products relationship: many_to_one sql_on: ${{events.product_id}} = ${{product_viewed.id}} ;; }}
}}

explore: products {{ hidden: yes }}
explore: excluded_explore {{ from: products }}
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_relative_dot_slash_include_applies_refinements(tmp_path: Path) -> None:
    _write_multi_fact_project(tmp_path, include_prefix="./")
    api = parse_lookml_to_api(tmp_path)
    oi = api.lookml_model_explores["commerce::order_items"]
    assert "meep-l:users.count=Purchasing Users" in oi.tags
    assert oi.sql_always_where == "${order_items.status} != 'Test' ;;" or "status" in (oi.sql_always_where or "")
    users_j = next(j for j in oi.joins if j.name == "users")
    assert "gender" in (users_j.sql_where or "")
    tags_j = next(j for j in oi.joins if j.name == "order_tags")
    assert "UNNEST" in (tags_j.sql or "")


def test_compile_meep_explore_end_to_end_strict_and_roundtrip(tmp_path: Path) -> None:
    _write_multi_fact_project(tmp_path)
    res = compile_meep_explore(
        parse_lookml_to_api(tmp_path),
        model_name="commerce",
        dialect="bigquery_standard_sql",
        strict=True,
    )
    assert res.explore_name == "meep_commerce"
    assert res.stream_count == 3
    assert res.warnings == []
    assert "hour_of_day" not in res.date_timeframes
    assert "day_of_week" in res.date_timeframes

    lkml = res.lookml
    assert 'tags: ["meep-x", "meep-generated"]' in lkml
    assert "primary_key: yes" in lkml
    assert 'description: "Canonical Brand"' in lkml
    assert "excluded_explore" not in lkml

    # Stream-scoped hidden access_filters (including hidden users.tenant_id!)
    assert "filter: _af_brand {" in lkml
    assert "filter: _af_tenant_id {" in lkml
    events_sec = lkml.split("view: meep_commerce__events_event {")[1].split("view: meep_commerce__order_items_created {")[0]
    oi_sec = lkml.split("view: meep_commerce__order_items_created {")[1].split("view: meep_commerce__products {")[0]
    assert "_af_brand" not in events_sec
    assert "{% condition meep_common._af_brand %} products.brand {% endcondition %}" in oi_sec
    assert "{% condition meep_common._af_tenant_id %} users.tenant_id {% endcondition %}" in oi_sec

    # Explore sql_always_where + join sql_where (in WHERE guarded by _need_users, NOT in ON!) + raw join.sql UNNEST
    assert "AND ((order_items.status) != 'Test')" in oi_sec
    assert "{% if _need_users %}AND ((users.gender) IS NOT NULL){% endif %}" in oi_sec
    assert "ON (order_items.user_id) = (users.id)\n" in oi_sec
    assert "LEFT JOIN UNNEST(" in oi_sec

    # Hoisted SA PK hash via Liquid assign (MD5 appears only in upper/lower of _sa_pk_0)
    assert "{% assign _sa_pk_0 = " in events_sec
    assert events_sec.count("TO_HEX(MD5(CAST(sessions.session_id AS STRING)))") == 2
    assert "{{ _sa_pk_0 }}" in events_sec

    # Selectable fanned_out_measures diagnostics dimension & spine-safe contextual date_filter
    assert "dimension: fanned_out_measures {" in lkml
    assert " (missing: " in lkml
    assert "filter: date_filter {" in lkml
    assert "{% condition meep_common.date_filter %}" in oi_sec

    # Single-stream unshared dims declare required_joins; never emit `${meep_commerce__...}` in common/explore
    assert "required_joins: [meep_commerce__order_items_created]" in lkml
    assert "required_joins: [meep_commerce__events_event]" in lkml
    assert "required_joins: [meep_commerce__products]" in lkml
    assert "${meep_commerce__" not in lkml.split("view: meep_commerce__events_event {")[0]
    assert "${meep_commerce__" not in lkml.split("explore: meep_commerce {")[1]

    # Round-trip parse & in-place idempotency
    out_file = tmp_path / "explores" / "meep_commerce.explore.lkml"
    out_file.write_text(lkml, encoding="utf-8")
    parsed = parse_lookml(tmp_path)
    assert isinstance(parsed.file, LookmlFile) and parsed.file.explore is not None
    assert "explores/meep_commerce" in parsed.file.explore

    model_file = tmp_path / "models" / "commerce.model.lkml"
    model_file.write_text(
        model_file.read_text(encoding="utf-8") + '\ninclude: "/explores/meep_commerce.explore.lkml"\n',
        encoding="utf-8",
    )
    assert (
        compile_meep_explore(
            parse_lookml_to_api(tmp_path), model_name="commerce", dialect="bigquery_standard_sql", strict=True
        ).lookml
        == lkml
    )


def test_spine_explore_forces_catalog_join_while_non_spine_does_not(tmp_path: Path) -> None:
    _write_multi_fact_project(tmp_path, product_is_spine=True)
    res = compile_meep_explore(
        parse_lookml_to_api(tmp_path),
        model_name="commerce",
        dialect="bigquery_standard_sql",
        strict=True,
    )
    lkml = res.lookml
    assert "# Streams: products [spine]," in lkml
    # Product (spine!) dimensions force-join `meep_stream_products` so zero-activity products always appear
    name_block = lkml.split("dimension: name {")[1].split("}")[0]
    brand_block = lkml.split("dimension: product_hierarchy_brand {")[1].split("}")[0]
    assert "required_joins: [meep_commerce__products]" in name_block
    assert "required_joins: [meep_commerce__products]" in brand_block
    # User (NOT a spine!) dimensions do NOT force-join any spine — only users with events or orders appear
    gender_block = lkml.split("dimension: demographics_gender {")[1].split("}")[0]
    assert "required_joins:" not in gender_block


def test_zero_measure_spine_explore_is_preserved(tmp_path: Path) -> None:
    (tmp_path / "m.model.lkml").write_text(
        """
connection: "bq"
view: products {
  sql_table_name: `demo.products` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; tags: ["meep-x"] }
  dimension: name { type: string sql: ${TABLE}.name ;; }
}
view: orders {
  sql_table_name: `demo.orders` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; tags: ["meep-x"] }
  dimension: product_id { type: number sql: ${TABLE}.product_id ;; tags: ["meep-x"] }
  dimension_group: created { type: time timeframes: [raw, date, month] sql: ${TABLE}.created_at ;; tags: ["meep-ddt"] }
  measure: order_count { type: count }
}
explore: products { tags: ["meep-spine"] }
explore: orders {
  join: products { relationship: many_to_one sql_on: ${orders.product_id} = ${products.id} ;; }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    res = compile_meep_explore(parse_lookml_to_api(tmp_path), model_name="m", dialect="bigquery_standard_sql", strict=True)
    assert res.stream_count == 2
    assert "view: meep_m__products {" in res.lookml
    assert "join: meep_m__products {" in res.lookml
    assert "fields: [_pk]" in res.lookml
    assert "required_joins: [meep_m__products]" in res.lookml


@pytest.mark.parametrize("dialect", sorted(SUPPORTED_DIALECTS))
def test_all_dialects_compile_cleanly(tmp_path: Path, dialect: str) -> None:
    _write_multi_fact_project(tmp_path)
    lkml = compile_meep_explore(parse_lookml_to_api(tmp_path), model_name="commerce", dialect=dialect, strict=True).lookml
    if dialect == "bigquery_standard_sql":
        assert "TIMESTAMP_TRUNC(" in lkml and "TO_HEX(MD5(" in lkml and "__MEEP_NULL__" in lkml
    elif dialect == "snowflake":
        assert "DATE_TRUNC(" in lkml and "TO_NUMBER(SUBSTR(MD5(" in lkml and "IS NOT DISTINCT FROM" in lkml
    elif dialect == "databricks":
        assert "DATE_TRUNC(" in lkml and "CONV(SUBSTR(MD5(" in lkml and "IS NOT DISTINCT FROM" in lkml
    elif dialect in ("postgres", "alloydb"):
        assert "DATE_TRUNC(" in lkml and "::bit(60)::bigint" in lkml and "MIN(" in lkml
    elif dialect == "mssql":
        assert "HASHBYTES('MD5'" in lkml
        assert "ROW_NUMBER() OVER (ORDER BY (SELECT NULL))" in lkml
        assert "datatype: datetime" in lkml
        assert "GROUP BY {% assign _gb_any = false %}" in lkml
        assert "GROUP BY {% for _i in (1.._g) %}" not in lkml
        assert "(SELECT 1 AS _x) AS _t" in lkml


def test_conditional_chasm_trap_one_to_many_symmetric_aggregates(tmp_path: Path) -> None:
    (tmp_path / "model.model.lkml").write_text(
        """
connection: "bq"
view: orders {
  sql_table_name: `demo.orders` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; }
  dimension: region { type: string sql: ${TABLE}.region ;; }
  dimension_group: created { type: time timeframes: [raw, date, month] sql: ${TABLE}.created_at ;; tags: ["meep-ddt"] }
  measure: total_shipping { type: sum sql: ${TABLE}.shipping ;; }
}
view: line_items {
  sql_table_name: `demo.line_items` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; }
  dimension: order_id { type: number sql: ${TABLE}.order_id ;; tags: ["meep-x"] }
  measure: line_revenue { type: sum sql: ${TABLE}.revenue ;; tags: ["meep-ldt:orders.created"] }
}
view: shipments {
  sql_table_name: `demo.shipments` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; }
  dimension: order_id { type: number sql: ${TABLE}.order_id ;; tags: ["meep-x"] }
  measure: shipment_count { type: count tags: ["meep-ldt:orders.created"] }
}
explore: orders {
  join: line_items { relationship: one_to_many sql_on: ${orders.id} = ${line_items.order_id} ;; }
  join: shipments { relationship: one_to_many sql_on: ${orders.id} = ${shipments.order_id} ;; }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    lkml = compile_meep_explore(parse_lookml_to_api(tmp_path), model_name="model", dialect="bigquery_standard_sql").lookml
    assert "{% if _need_line_items or _need_shipments %}" in lkml
    assert "{% if _need_shipments %}" in lkml
    assert "{% if _need_line_items %}" in lkml


def test_strict_validation_catches_ambiguity_and_timeframe_mismatch(tmp_path: Path) -> None:
    (tmp_path / "bad.model.lkml").write_text(
        """
connection: "bq"
view: a {
  sql_table_name: `demo.a` ;;
  dimension: city { type: string sql: ${TABLE}.city ;; }
  dimension_group: dt { type: time timeframes: [raw, date, month] sql: ${TABLE}.ts ;; tags: ["meep-ddt"] }
  measure: cnt { type: count }
}
view: b {
  sql_table_name: `demo.b` ;;
  dimension: city { type: string sql: ${TABLE}.city ;; }
  dimension_group: dt { type: time timeframes: [raw, date, month, quarter] sql: ${TABLE}.ts ;; tags: ["meep-ddt"] }
  measure: cnt { type: count }
}
explore: a { join: b { relationship: many_to_one sql_on: ${a.city} = ${b.city} ;; } }
explore: b {}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    api = parse_lookml_to_api(tmp_path)
    codes = {w.code for w in compile_meep_explore(api, model_name="bad", dialect="bigquery_standard_sql").warnings}
    assert {"ambiguous_labels_in_explore", "timeframe_parity_mismatch", "ambiguous_measures_across_explores"} <= codes
    with pytest.raises(ValueError, match="--strict"):
        compile_meep_explore(api, model_name="bad", dialect="bigquery_standard_sql", strict=True)


def test_cli_generate_and_ci_drift_check(tmp_path: Path) -> None:
    _write_multi_fact_project(tmp_path)
    out_explore = tmp_path / "explores" / "meep_commerce.explore.lkml"

    r1 = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "bigquery_standard_sql", "--output", str(out_explore), "--strict"],
    )
    assert r1.exit_code == 0, r1.output
    assert out_explore.exists()

    r2 = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "bigquery_standard_sql", "--output", str(out_explore), "--check"],
    )
    assert r2.exit_code == 0, r2.output

    out_explore.write_text(out_explore.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
    r3 = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "bigquery_standard_sql", "--output", str(out_explore), "--check"],
    )
    assert r3.exit_code == 1

    # --single-line-sql collapses join sql_on / dimension sql onto one line while keeping CTE clauses readable
    out_compact = tmp_path / "explores" / "meep_commerce_compact.explore.lkml"
    r4 = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "bigquery_standard_sql", "--output", str(out_compact), "--single-line-sql", "--strict"],
    )
    assert r4.exit_code == 0, r4.output
    compact_text = out_compact.read_text(encoding="utf-8")
    prev_line = ""
    cte_sql_seen = False
    for line in compact_text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("sql_on:", "sql_latitude:", "sql_longitude:")) or (
            stripped.startswith("sql:") and "derived_table:" not in prev_line
        ):
            assert stripped.endswith(";;"), f"Expected single-line non-CTE SQL block, got: {line[:120]}"
        elif stripped.startswith("sql:") and "derived_table:" in prev_line:
            cte_sql_seen = True
            assert not stripped.endswith(";;"), "Expected CTE derived_table SQL to remain clause-structured across lines"
        prev_line = stripped
    assert cte_sql_seen
    assert "\n      SELECT " in compact_text and "\n      FROM " in compact_text and "\n      WHERE 1 = 1" in compact_text
    assert 'append: ", "' in compact_text
    assert 'append: "; "' in compact_text
    assert "${sessions.SQL_TABLE_NAME}" in compact_text
    assert parse_lookml(tmp_path).file is not None

    r5 = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "bigquery_standard_sql", "--output", str(out_compact), "--single-line-sql", "--check"],
    )
    assert r5.exit_code == 0, r5.output

    # Custom folder + custom base filename always keeps `.explore.lkml`, and warns when model hasn't included it
    custom_base = tmp_path / "custom_dir" / "my_unified_sales"
    r6 = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "bigquery_standard_sql", "--output", str(custom_base)],
    )
    assert r6.exit_code == 0, r6.output
    assert (tmp_path / "custom_dir" / "my_unified_sales.explore.lkml").exists()
    assert 'include: "/custom_dir/my_unified_sales.explore.lkml"' in r6.output

    # Directory path (trailing `/`) writes `<explore_name>.explore.lkml` inside that folder
    r7 = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "bigquery_standard_sql", "--output", f"{tmp_path / 'folder_only'}/"],
    )
    assert r7.exit_code == 0, r7.output
    assert (tmp_path / "folder_only" / "meep_commerce.explore.lkml").exists()


def test_single_line_sql_comments_dead_pdt_pruning_and_edge_cases(tmp_path: Path) -> None:
    (tmp_path / "edge.model.lkml").write_text(
        """
connection: "bq"
view: orders {
  sql_table_name: `demo.orders` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; tags: ["meep-x"] }
  dimension: label_with_comment {
    type: string
    sql: /*+ hint */ CASE
      WHEN ${TABLE}.code = 'a--b' THEN 'a--b' -- keep literal dashes, strip comment
      ELSE 'other'
    END ;;
  }
  dimension_group: created { type: time timeframes: [raw, date, month] sql: ${TABLE}.created_at ;; tags: ["meep-ddt"] }
  measure: count { type: count }
  measure: pct_orders { type: percent_of_total sql: ${count} ;; }
}
view: items {
  derived_table: { sql: SELECT 1 AS id, 1 AS order_id ;; }
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; tags: ["meep-x"] }
  dimension: order_id { type: number sql: ${TABLE}.order_id ;; tags: ["meep-x"] }
  measure: item_count { type: count tags: ["meep-ldt:orders.created"] }
}
view: unused_pdt {
  derived_table: { datagroup_trigger: dg sql: SELECT 1 AS order_id ;; }
  dimension: order_id { primary_key: yes type: number sql: ${TABLE}.order_id ;; }
}
explore: orders {
  tags: ["meep-x:unused_pdt"]
  join: items { relationship: one_to_many sql_on: ${orders.id} = ${items.order_id} ;; }
  join: unused_pdt { relationship: one_to_one sql_on: ${orders.id} = ${unused_pdt.order_id} ;; }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    res = compile_meep_explore(
        parse_lookml_to_api(tmp_path),
        model_name="edge",
        dialect="bigquery_standard_sql",
        single_line_sql=True,
    )
    lkml = res.lookml
    # Active derived table uses .SQL_TABLE_NAME; excluded meep-x PDT is pruned (never triggers Looker RefParser)
    assert "${items.SQL_TABLE_NAME}" in lkml
    assert "unused_pdt" not in lkml
    # Joined one_to_many count uses COUNT(DISTINCT pk) rather than COUNT(*) so 0-child rows aren't inflated
    assert "COUNT(DISTINCT items.id)" in lkml
    # SQL `--` comments stripped while `'a--b'` literal and `/*+ hint */` preserved
    assert "'a--b'" in lkml
    assert "/*+ hint */" in lkml
    assert "strip comment" not in lkml
    # Post-SQL measure warns and is skipped cleanly
    assert any(w.code == "unsupported_post_sql_measure" for w in res.warnings)
    assert "pct_orders" not in lkml


def test_dialect_required_literal_and_connection_mapping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_multi_fact_project(tmp_path)

    # Missing both --dialect and --dialect-from-connection fails cleanly
    r_missing = runner.invoke(tools_group, ["meep", "generate", "--path", str(tmp_path), "--model", "commerce"])
    assert r_missing.exit_code == 1

    # Unsupported literal dialect rejects with GitHub issue link
    r_bad = runner.invoke(
        tools_group, ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect", "oracle"]
    )
    assert r_bad.exit_code == 2
    assert "github.com/lkrdev/cli/issues/new" in r_bad.output

    # Looker connection dialect mapping (alloydb, postgres variants, mssql variants, bigquery, spark_3, unsupported)
    assert map_looker_dialect("alloydb") == "alloydb"
    assert map_looker_dialect("google_cloud_postgres") == "postgres"
    assert map_looker_dialect("azure_postgres") == "postgres"
    assert map_looker_dialect("bigquery") == "bigquery_standard_sql"
    assert map_looker_dialect("spark_3") == "databricks"
    assert map_looker_dialect("mssql_2017") == "mssql"
    assert map_looker_dialect("msazuresql") == "mssql"
    assert map_looker_dialect("mssqldw") == "mssql"
    with pytest.raises(ValueError, match="github.com/lkrdev/cli/issues/new"):
        map_looker_dialect("oracle")

    # --dialect-from-connection resolves via Looker SDK (e.g. alloydb -> alloydb emitting Postgres SQL, mssql_2017 -> mssql)
    monkeypatch.setattr("lkr.tools.meep._resolve_dialect_from_connection", lambda _ctx, _name: map_looker_dialect("alloydb"))
    r_conn = runner.invoke(
        tools_group,
        ["meep", "generate", "--path", str(tmp_path), "--model", "commerce", "--dialect-from-connection", "my_alloydb"],
    )
    assert r_conn.exit_code == 0, r_conn.output
    assert "Dialect: alloydb" in r_conn.output
    assert "::bit(60)::bigint" in r_conn.output

    # Specifying both --dialect and --dialect-from-connection fails
    r_both = runner.invoke(
        tools_group,
        [
            "meep",
            "generate",
            "--path",
            str(tmp_path),
            "--model",
            "commerce",
            "--dialect",
            "postgres",
            "--dialect-from-connection",
            "my_alloydb",
        ],
    )
    assert r_both.exit_code == 1


def test_multi_meep_in_one_model_sql_distinct_key_required_joins_and_meep_cf(tmp_path: Path) -> None:
    (tmp_path / "adv.model.lkml").write_text(
        """
connection: "bq"
view: helper {
  sql_table_name: `demo.helper` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; tags: ["meep-x"] }
  dimension: flag { type: string sql: ${TABLE}.flag ;; tags: ["meep-x"] }
}
view: orders {
  sql_table_name: `demo.orders` ;;
  dimension: id { primary_key: yes type: number sql: ${TABLE}.id ;; tags: ["meep-x"] }
  dimension: order_group_id { type: string sql: ${TABLE}.order_group_id ;; tags: ["meep-x"] }
  dimension: status { type: string sql: ${TABLE}.status ;; tags: ["meep-cf"] }
  dimension: flagged_code { type: string sql: ${TABLE}.code ;; required_joins: [helper] }
  dimension_group: created { type: time timeframes: [raw, date, month] sql: ${TABLE}.created_at ;; tags: ["meep-ddt"] }
  measure: group_amount {
    type: sum_distinct
    sql_distinct_key: ${order_group_id} ;;
    sql: ${TABLE}.amount ;;
  }
}
explore: orders {
  sql_table_name: `demo.orders_override` ;;
  join: helper { relationship: many_to_one sql_on: ${orders.id} = ${helper.id} ;; }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    api = parse_lookml_to_api(tmp_path)
    r1 = compile_meep_explore(api, model_name="adv", explore_name="meep_one", dialect="bigquery_standard_sql", strict=True)
    r2 = compile_meep_explore(api, model_name="adv", explore_name="meep_two", dialect="bigquery_standard_sql", strict=True)

    # Scoped view names allow 2+ MEEP explores in one model without duplicate-view collisions
    assert "view: meep_one__common {" in r1.lookml and "from: meep_one__common" in r1.lookml
    assert "view: meep_two__common {" in r2.lookml and "from: meep_two__common" in r2.lookml
    (tmp_path / "meep_one.explore.lkml").write_text(r1.lookml, encoding="utf-8")
    (tmp_path / "meep_two.explore.lkml").write_text(r2.lookml, encoding="utf-8")
    (tmp_path / "adv.model.lkml").write_text(
        (tmp_path / "adv.model.lkml").read_text(encoding="utf-8")
        + '\ninclude: "/meep_one.explore.lkml"\ninclude: "/meep_two.explore.lkml"\n',
        encoding="utf-8",
    )
    parsed_multi = parse_lookml_to_api(tmp_path)
    assert "adv::meep_one" in parsed_multi.lookml_model_explores
    assert "adv::meep_two" in parsed_multi.lookml_model_explores

    # Explore-level sql_table_name override honored
    assert "FROM `demo.orders_override` AS orders" in r1.lookml
    # sql_distinct_key hashes order_group_id instead of orders.id
    assert "MD5(CAST((orders.order_group_id) AS STRING))" in r1.lookml
    # Field-level required_joins pulls `helper` into _need_helper
    assert '_jd_helper = "flagged_code"' in r1.lookml
    # meep-cf emits companion filter: status_filter pushed strictly inside owning stream CTE
    assert "filter: status_filter {" in r1.lookml
    assert "{% if meep_common.status_filter._is_filtered %}AND ({% condition meep_common.status_filter %} orders.status {% endcondition %}){% endif %}" in r1.lookml


