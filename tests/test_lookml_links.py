"""Targeted tests for `lkr parse lookml-to-links` and `build_lookml_links`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from lkr.main import app
from lkr.parse.links import (
    DIRECT_LINK_TYPES,
    parse_lookml_to_links,
)
from lkr.parse.links_html import render_links_html

runner = CliRunner()


def _write_ecomm_project(tmp_path: Path) -> Path:
    (tmp_path / "manifest.lkml").write_text(
        'project_name: "thelook_ecomm"\n', encoding="utf-8"
    )
    views_dir = tmp_path / "views"
    models_dir = tmp_path / "models"
    views_dir.mkdir()
    models_dir.mkdir()

    (views_dir / "order_items.view.lkml").write_text(
        """view: order_items {
  sql_table_name: `proj.thelook.order_items` ;;

  dimension: id {
    primary_key: yes
    type: number
    sql: ${TABLE}.id ;;
  }

  dimension: order_id {
    type: number
    sql: ${TABLE}.order_id ;;
  }

  dimension: status {
    type: string
    tags: ["low_cardinality_enum", "glossary:Order Lifecycle:Status"]
    sql: ${TABLE}.status ;;
  }

  dimension: sale_price {
    type: number
    sql: ${TABLE}.sale_price ;;
  }

  dimension_group: created {
    type: time
    timeframes: [raw, date, week, month, year]
    sql: ${TABLE}.created_at ;;
  }

  dimension_group: returned {
    type: time
    timeframes: [raw, date, month]
    sql: ${TABLE}.returned_at ;;
  }

  filter: reporting_window {
    type: date
    tags: ["grouping:Finance"]
  }

  measure: count {
    type: count
    tags: ["time:created"]
  }

  measure: returned_count {
    type: count
    filters: [status: "Returned"]
    tags: ["time:returned"]
  }

  measure: cancelled_count {
    type: count
    filters: [status: "Cancelled"]
  }

  measure: total_sale_price {
    type: sum
    sql: ${sale_price} ;;
    tags: ["certified", "grouping:Finance:Revenue"]
  }

  measure: returned_total_sale_price {
    type: sum
    sql: ${sale_price} ;;
    filters: [status: "Returned"]
  }
}
""",
        encoding="utf-8",
    )

    (views_dir / "order_items.refinement.lkml").write_text(
        """include: "order_items.view.lkml"

view: +order_items {
  measure: total_sale_price {
    description: "Refined total sale price"
    tags: ["certified", "grouping:Finance:Revenue", "time:created_date"]
  }

  measure: total_sale_price_yoy {
    type: period_over_period
    based_on: total_sale_price
    based_on_time: created_year
    period: year
    kind: relative_change
  }
}
""",
        encoding="utf-8",
    )

    (views_dir / "inventory_items.view.lkml").write_text(
        """view: inventory_items {
  sql_table_name: `proj.thelook.inventory_items` ;;

  dimension: id {
    primary_key: yes
    type: number
    sql: ${TABLE}.id ;;
  }

  dimension: cost {
    type: number
    sql: ${TABLE}.cost ;;
  }
}
""",
        encoding="utf-8",
    )

    (views_dir / "finance_fields.view.lkml").write_text(
        """view: finance_fields {
  dimension: gross_margin {
    type: number
    sql: ${order_items.sale_price} - ${inventory_items.cost} ;;
  }

  measure: total_gross_margin {
    type: sum
    sql: ${gross_margin} ;;
    tags: ["concept:Finance:Gross Margin:Net"]
  }

  measure: avg_sale_price_bare {
    type: average
    sql: ${order_items.sale_price} ;;
  }
}
""",
        encoding="utf-8",
    )

    (views_dir / "users.view.lkml").write_text(
        """view: users {
  sql_table_name: `proj.thelook.users` ;;

  dimension: id {
    primary_key: yes
    type: number
    sql: ${TABLE}.id ;;
  }

  dimension_group: signup {
    type: time
    timeframes: [raw, date, month, year]
    sql: ${TABLE}.created_at ;;
  }

  measure: count {
    type: count
  }
}
""",
        encoding="utf-8",
    )

    (models_dir / "thelook.model.lkml").write_text(
        """connection: "bigquery_prod"
include: "/views/*.lkml"

explore: order_items {
  join: inventory_items {
    type: left_outer
    relationship: one_to_one
    sql_on: ${order_items.id} = ${inventory_items.id} ;;
  }
  join: finance_fields {
    relationship: one_to_one
    sql: ;;
  }
  join: users {
    type: left_outer
    relationship: many_to_one
    sql_on: ${order_items.order_id} = ${users.id} ;;
  }

  query: revenue_by_year {
    dimensions: [order_items.created_month, order_items.created_year]
    measures: [order_items.total_sale_price, finance_fields.total_gross_margin]
    pivots: [order_items.created_year]
    filters: [order_items.created_date: "before 0 months ago", order_items.created_year: "4 years"]
    sorts: [order_items.created_year: asc]
    limit: 5000
  }
}

explore: orders {
  view_name: users
  join: line_items {
    from: order_items
    type: left_outer
    relationship: one_to_many
    sql_on: ${users.id} = ${line_items.order_id} ;;
  }
}
""",
        encoding="utf-8",
    )
    return tmp_path


def test_measures_groupings_refinements_and_cross_explore(tmp_path: Path) -> None:
    proj_dir = _write_ecomm_project(tmp_path)
    res = parse_lookml_to_links(path=proj_dir, include_data_dictionary=True)

    links = res.links
    groupings = {g.id: g for g in res.entities.groupings}
    fields = {f.id: f for f in res.entities.fields}
    explores = {e.id: e for e in res.entities.explores}
    queries = {q.id: q for q in res.entities.explore_queries}

    # Zero DB entities or links
    assert set(res.entities.model_dump().keys()) == {
        "groupings",
        "explores",
        "explore_queries",
        "fields",
    }
    assert all(not e.link_type.startswith("db") for e in links)

    def _edge_types(a: str, b: str) -> set[str]:
        return {
            e.link_type
            for e in links
            if (e.source == a and e.target == b) or (e.source == b and e.target == a)
        }

    oi_count = "thelook::order_items::order_items.count"
    oi_ret_count = "thelook::order_items::order_items.returned_count"
    oi_can_count = "thelook::order_items::order_items.cancelled_count"
    oi_sale = "thelook::order_items::order_items.total_sale_price"
    oi_ret_sale = "thelook::order_items::order_items.returned_total_sale_price"
    oi_gm = "thelook::order_items::finance_fields.total_gross_margin"
    oi_bare_avg = "thelook::order_items::finance_fields.avg_sale_price_bare"
    li_count = "thelook::orders::line_items.count"
    li_sale = "thelook::orders::line_items.total_sale_price"

    # Filtered measures share same target + type, different filters
    assert "filtered_measure" in _edge_types(oi_count, oi_ret_count)
    assert "filtered_measure" in _edge_types(oi_count, oi_can_count)
    assert "filtered_measure" in _edge_types(oi_ret_count, oi_can_count)
    assert "filtered_measure" in _edge_types(oi_sale, oi_ret_sale)

    # Bare-joined view referencing ${order_items.sale_price} with type: average -> similar_measure
    assert "similar_measure" in _edge_types(oi_sale, oi_bare_avg)
    assert "similar_measure" in _edge_types(oi_ret_sale, oi_bare_avg)

    # Gross margin (different calculation) is NOT auto-linked to total_sale_price,
    # ONLY linked via grouping_peer under Finance
    gm_sale_types = _edge_types(oi_sale, oi_gm)
    assert gm_sale_types == {"grouping_peer"}
    peer_edge = next(
        e
        for e in links
        if e.link_type == "grouping_peer"
        and {e.source, e.target} == {oi_sale, oi_gm}
    )
    assert peer_edge.shared_groupings == ["Finance"]
    assert peer_edge.depth == 1

    # Cross-explore equivalent measures (including symmetric one_to_many promotion sum_distinct/count_distinct)
    assert "equivalent_measure" in _edge_types(oi_count, li_count)
    assert "equivalent_measure" in _edge_types(oi_sale, li_sale)

    # Directed Field DAG (sql_depends_on) chains, including untagged intermediate/leaf fields & aliased views
    dag_edges = {(e.source, e.target) for e in links if e.link_type == "sql_depends_on"}
    oi_gm_dim = "thelook::order_items::finance_fields.gross_margin"
    oi_sale_dim = "thelook::order_items::order_items.sale_price"
    ii_cost_dim = "thelook::order_items::inventory_items.cost"
    assert (oi_gm, oi_gm_dim) in dag_edges
    assert (oi_gm_dim, oi_sale_dim) in dag_edges
    assert (oi_gm_dim, ii_cost_dim) in dag_edges
    assert (oi_sale, oi_sale_dim) in dag_edges
    assert (oi_ret_sale, oi_sale_dim) in dag_edges
    assert (oi_bare_avg, oi_sale_dim) in dag_edges
    assert (li_sale, "thelook::orders::line_items.sale_price") in dag_edges
    # Strictly directed: target does not point back to source
    assert (oi_gm_dim, oi_gm) not in dag_edges
    assert (oi_sale_dim, oi_sale) not in dag_edges
    cross_edge = next(
        e
        for e in links
        if e.link_type == "equivalent_measure"
        and {e.source, e.target} == {oi_sale, li_sale}
    )
    assert cross_edge.scope == "cross_explore"

    # N-layer un-normalized groupings with friendly labels & exact parent_id
    # (verifies grouping:, glossary:, and concept: default tag prefixes all merge cleanly)
    assert "Finance" in groupings
    assert "Finance:Gross Margin" in groupings
    assert "Finance:Gross Margin:Net" in groupings
    assert "Finance:Revenue" in groupings
    assert "Order Lifecycle:Status" in groupings
    assert "certified" not in groupings
    assert "low_cardinality_enum" not in groupings

    assert groupings["Finance"].parent_id is None
    assert groupings["Finance"].depth == 1
    assert set(groupings["Finance"].namespaces) == {"grouping", "concept"}
    assert groupings["Finance:Gross Margin"].parent_id == "Finance"
    assert groupings["Finance:Gross Margin"].depth == 2
    assert groupings["Finance:Gross Margin"].label == "Gross Margin"
    assert groupings["Finance:Gross Margin:Net"].parent_id == "Finance:Gross Margin"
    assert groupings["Finance:Gross Margin:Net"].depth == 3

    # Per-explore grouping diffs (Finance has gross_margin in order_items, missing in orders, aliased sale_price)
    fin_exp_oi = groupings["Finance"].explores["thelook::order_items"]
    fin_exp_orders = groupings["Finance"].explores["thelook::orders"]
    assert "order_items.total_sale_price" in fin_exp_oi.fields
    assert "finance_fields.total_gross_margin" in fin_exp_oi.fields
    assert fin_exp_oi.missing_fields == []
    assert "thelook::order_items::query::revenue_by_year" in fin_exp_oi.explore_query_ids
    assert fin_exp_orders.aliased_fields == {
        "order_items.reporting_window": "line_items.reporting_window",
        "order_items.total_sale_price": "line_items.total_sale_price",
    }
    assert fin_exp_orders.missing_fields == ["finance_fields.total_gross_margin"]
    assert fin_exp_orders.explore_url == (
        "/explore/thelook/orders?fields=line_items.total_sale_price"
    )

    # Uncollapsed dimension_group timeframes auto-link (star from _date)
    oi_created_date = "thelook::order_items::order_items.created_date"
    oi_created_month = "thelook::order_items::order_items.created_month"
    oi_created_year = "thelook::order_items::order_items.created_year"
    assert oi_created_date in fields and oi_created_month in fields
    assert "dimension_group" in _edge_types(oi_created_date, oi_created_month)
    assert "dimension_group" in _edge_types(oi_created_date, oi_created_year)
    assert "dimension_group" in _edge_types(
        oi_created_date, "thelook::orders::line_items.created_date"
    )

    # date_measure priority: time: tag, period_over_period, single-time-group default, no guess when ambiguous
    date_links = {(e.source, e.target): e.reason for e in links if e.link_type == "date_measure"}
    assert date_links[(oi_count, oi_created_date)] == "tag:time:created"
    assert (
        date_links[(oi_ret_count, "thelook::order_items::order_items.returned_date")]
        == "tag:time:returned"
    )
    assert date_links[(oi_sale, oi_created_date)] == "tag:time:created_date"
    assert (
        date_links[("thelook::order_items::order_items.total_sale_price_yoy", oi_created_year)]
        == "period_over_period:based_on_time"
    )
    assert "similar_measure" in _edge_types(
        "thelook::order_items::order_items.total_sale_price_yoy", oi_sale
    )
    # users has 1 dimension_group (signup) -> defaults automatically
    assert (
        date_links[("thelook::order_items::users.count", "thelook::order_items::users.signup_date")]
        == "default_single_view_time_dimension"
    )
    # cancelled_count has NO time: tag on order_items (which has 2 date groups: created & returned) -> no guess
    assert not any(src == oi_can_count for src, _ in date_links)

    # LookML IDE links with exact line numbers & refinement chain
    sale_fe = fields[oi_sale]
    assert sale_fe.lookml_link is not None
    assert sale_fe.lookml_link.startswith(
        "/projects/thelook_ecomm/files/views/order_items.refinement.lkml?line="
    )
    assert sale_fe.lookml_link.endswith("&tab=file")
    assert [sl.kind for sl in sale_fe.source_links] == ["base", "refinement"]
    assert sale_fe.source_links[0].file == "views/order_items.view.lkml"
    assert sale_fe.source_links[1].file == "views/order_items.refinement.lkml"

    # Explore query URL matches Looker share URL format (without vis=)
    q_ent = queries["thelook::order_items::query::revenue_by_year"]
    assert q_ent.explore_url == (
        "/explore/thelook/order_items"
        "?fields=order_items.created_month,order_items.created_year,"
        "order_items.total_sale_price,finance_fields.total_gross_margin"
        "&pivots=order_items.created_year"
        "&f[order_items.created_date]=before+0+months+ago"
        "&f[order_items.created_year]=4+years"
        "&sorts=order_items.created_year"
        "&limit=5000"
    )
    assert "vis=" not in q_ent.explore_url
    assert q_ent.lookml_link is not None and "&tab=file" in q_ent.lookml_link
    assert "used_in_query" in _edge_types(oi_sale, q_ent.id)
    assert "Finance" in q_ent.groupings
    assert "Finance:Gross Margin:Net" in q_ent.groupings
    assert "grouping_link" in _edge_types(q_ent.id, "Finance:Revenue")
    assert "grouping_link" in _edge_types(q_ent.id, "Finance:Gross Margin:Net")

    # Tagged filter field is emitted, linked to its grouping, and uses ?f[...] Explore URL
    oi_filter = "thelook::order_items::order_items.reporting_window"
    assert oi_filter in fields
    assert fields[oi_filter].category == "filter"
    assert fields[oi_filter].explore_url == "/explore/thelook/order_items?f[order_items.reporting_window]="
    assert "grouping_link" in _edge_types(oi_filter, "Finance")

    # Optional Data Dictionary URLs (verified app-data-dictionary routes: pane/0)
    assert explores["thelook::order_items"].data_dictionary_url == (
        "/extensions/marketplace_extension_data_dictionary::data-dictionary"
        "/models/thelook/explores/order_items"
    )
    assert sale_fe.data_dictionary_url == (
        "/extensions/marketplace_extension_data_dictionary::data-dictionary"
        "/models/thelook/explores/order_items/field/order_items.total_sale_price/pane/0"
    )


def test_n_hop_expansion_cycles_and_date_filter_links() -> None:
    lkml = """
    view: orders {
      sql_table_name: prod.orders ;;
      dimension: id { primary_key: yes sql: ${TABLE}.id ;; }
      dimension: base_amt { type: number sql: ${TABLE}.amount ;; }
      dimension: hop1 { type: number sql: ${base_amt} ;; }
      dimension: hop2 { type: number sql: ${hop1} ;; }
      dimension: hop3 { type: number sql: ${hop2} ;; }
      dimension: hop4 { type: number sql: ${hop3} ;; }
      dimension: cyc_a { type: number sql: ${cyc_b} ;; }
      dimension: cyc_b { type: number sql: ${cyc_a} ;; }
      dimension_group: created {
        type: time
        timeframes: [date, month]
        sql: ${TABLE}.created_at ;;
      }
      dimension_group: updated {
        type: time
        timeframes: [date, month]
        sql: ${TABLE}.updated_at ;;
      }
      measure: sum_direct { type: sum sql: ${TABLE}.amount ;; }
      measure: avg_4_hops { type: average sql: ${hop4} ;; }
      measure: sum_recent {
        type: sum
        sql: ${TABLE}.amount ;;
        filters: [created_date: "30 days"]
      }
      measure: sum_cyclic { type: sum sql: ${cyc_a} ;; }
      dimension: amt_tier {
        case: {
          when: { sql: ${base_amt} > 100 ;; label: "High" }
          else: "Low"
        }
      }
    }
    explore: orders {}
    """
    res = parse_lookml_to_links(lookml=lkml)
    # 4-hop chain expands cleanly beyond 3 hops and links to direct ${TABLE}.amount
    assert any(
        e.link_type == "similar_measure"
        and {e.source, e.target}
        == {
            "inline::orders::orders.sum_direct",
            "inline::orders::orders.avg_4_hops",
        }
        for e in res.links
    )
    # Field DAG covers multi-hop chains, cycles, and case: when.sql references
    dag_pairs = {(e.source, e.target) for e in res.links if e.link_type == "sql_depends_on"}
    assert ("inline::orders::orders.avg_4_hops", "inline::orders::orders.hop4") in dag_pairs
    assert ("inline::orders::orders.hop4", "inline::orders::orders.hop3") in dag_pairs
    assert ("inline::orders::orders.hop1", "inline::orders::orders.base_amt") in dag_pairs
    assert ("inline::orders::orders.cyc_a", "inline::orders::orders.cyc_b") in dag_pairs
    assert ("inline::orders::orders.cyc_b", "inline::orders::orders.cyc_a") in dag_pairs
    assert ("inline::orders::orders.amt_tier", "inline::orders::orders.base_amt") in dag_pairs
    # Measure filtering on created_date links via date_measure even with 2 date groups
    assert any(
        e.link_type == "date_measure"
        and e.source == "inline::orders::orders.sum_recent"
        and e.target == "inline::orders::orders.created_date"
        and e.reason == "measure_date_filter"
        for e in res.links
    )

    # Refined view (list[LookmlView]) keeps its physical sql_table_name to match another view over the same table
    refined_lkml = """
    view: orders_v1 {
      sql_table_name: prod.orders ;;
      measure: total_amt { type: sum sql: ${TABLE}.amount ;; }
    }
    view: +orders_v1 {
      measure: total_amt { tags: ["grouping:Finance"] }
    }
    view: orders_v2 {
      sql_table_name: prod.orders ;;
      measure: total_amt { type: sum sql: ${TABLE}.amount ;; }
    }
    explore: orders_v1 {}
    explore: orders_v2 {}
    """
    ref_res = parse_lookml_to_links(lookml=refined_lkml)
    assert any(
        e.link_type == "equivalent_measure"
        and {e.source, e.target}
        == {
            "inline::orders_v1::orders_v1.total_amt",
            "inline::orders_v2::orders_v2.total_amt",
        }
        for e in ref_res.links
    )


def test_cli_flags_link_filters_and_api_json_pipe(tmp_path: Path) -> None:
    proj_dir = _write_ecomm_project(tmp_path)

    # 1. --no-direct-links strips all DIRECT_LINK_TYPES
    res_no_direct = runner.invoke(
        app,
        [
            "parse",
            "lookml-to-links",
            "--path",
            str(proj_dir),
            "--no-direct-links",
        ],
    )
    assert res_no_direct.exit_code == 0, res_no_direct.output
    data_nd = json.loads(res_no_direct.stdout)
    link_types_nd = {e["link_type"] for e in data_nd["links"]}
    assert not (link_types_nd & DIRECT_LINK_TYPES)
    assert "grouping_link" in link_types_nd
    assert "date_measure" in link_types_nd

    # 2. --include-link-type / --exclude-link-type + custom --data-dictionary-id
    res_inc = runner.invoke(
        app,
        [
            "parse",
            "lookml-to-links",
            "--path",
            str(proj_dir),
            "--include-link-type",
            "filtered_measure",
            "--include-link-type",
            "similar_measure",
            "--include-data-dictionary",
            "--data-dictionary-id",
            "custom_dd::data-dictionary",
        ],
    )
    assert res_inc.exit_code == 0, res_inc.output
    data_inc = json.loads(res_inc.stdout)
    assert {e["link_type"] for e in data_inc["links"]} == {
        "filtered_measure",
        "similar_measure",
    }
    assert data_inc["entities"]["explores"][0]["data_dictionary_url"].startswith(
        "/extensions/custom_dd::data-dictionary/models/"
    )

    # 3. Unknown link type fails cleanly
    res_bad = runner.invoke(
        app,
        [
            "parse",
            "lookml-to-links",
            "--path",
            str(proj_dir),
            "--exclude-link-type",
            "not_a_real_type",
        ],
    )
    assert res_bad.exit_code == 1

    # 4. Pipe from `lkr parse lookml-to-api` via --api-json -
    api_cli = runner.invoke(
        app, ["parse", "lookml-to-api", "--path", str(proj_dir)]
    )
    assert api_cli.exit_code == 0, api_cli.output
    pipe_cli = runner.invoke(
        app,
        ["parse", "lookml-to-links", "--api-json", "-"],
        input=api_cli.stdout,
    )
    assert pipe_cli.exit_code == 0, pipe_cli.output
    pipe_data = json.loads(pipe_cli.stdout)
    assert any(g["id"] == "Finance:Gross Margin:Net" for g in pipe_data["entities"]["groupings"])
    assert any(e["link_type"] == "filtered_measure" for e in pipe_data["links"])
    assert any(e["link_type"] == "sql_depends_on" for e in pipe_data["links"])
    assert all(
        f["lookml_link"].endswith("&tab=file")
        for f in pipe_data["entities"]["fields"]
        if f["lookml_link"]
    )
    # Default omits data_dictionary_url (None)
    assert pipe_data["entities"]["explores"][0]["data_dictionary_url"] is None


def test_invalid_link_type_raises_value_error() -> None:
    with pytest.raises(ValueError, match="Unknown link type"):
        parse_lookml_to_links(
            lookml="view: a { dimension: id { primary_key: yes } } explore: a {}",
            include_link_types=["bogus"],
        )


def test_cli_format_html_zero_dependency_output(tmp_path: Path) -> None:
    proj_dir = _write_ecomm_project(tmp_path)
    out_html = tmp_path / "grouping_map.html"
    res = runner.invoke(
        app,
        [
            "parse",
            "lookml-to-links",
            "--path",
            str(proj_dir),
            "--include-data-dictionary",
            "--format",
            "html",
            "--output",
            str(out_html),
        ],
    )
    assert res.exit_code == 0, res.output
    html = out_html.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    # Zero external scripts/stylesheets (100% offline self-contained)
    assert "<script src=" not in html
    assert '<link rel="stylesheet"' not in html
    # Embedded JSON payload includes groupings, cross-explore IDs, and Data Dictionary links
    assert "Finance:Gross Margin:Net" in html
    assert "thelook::order_items" in html
    assert "thelook::orders" in html
    assert "marketplace_extension_data_dictionary::data-dictionary" in html
    assert "__LINKS_JSON__" not in html
    # Dense grouping map UX: Title Case legend, explore.query, Cross-Grouping, Field DAG (off by default), no "Grouping: " pill prefix
    for lbl in ("Filtered Measure", "Similar Measure", "Equivalent Measure", "Used in Query", "Cross-Grouping", "Grouping Peer", "Field DAG", "Field Dependencies"):
        assert lbl in html
    assert "LookML Grouping Map" in html
    assert "Cross-Concept" not in html
    assert "Concept Peer" not in html
    assert 'id="arrow-rest"' in html
    assert 'id="arrow-active"' in html
    assert 'new Set(["filtered_measure", "similar_measure", "equivalent_measure", "date_measure", "cross_grouping"])' in html
    assert "explore.query" in html
    assert "Concept: " not in html
    assert "Open Mini-Explore" not in html
    assert "Open Query" in html
    assert "zoom-dock" in html
    assert "zoom-fit" in html
    assert "mode-user" in html
    assert "mode-dev" in html
    assert "margin-left: auto;" in html
    assert 'id="stage"' in html
    assert "pointerdown" in html
    assert "gesturechange" in html
    assert "canonFieldsInG" in html
    assert "miss-src" in html
    assert ".edge.active, .edge:hover" in html

    # Optional embed options: base_url, nonce, show_brand
    parsed = parse_lookml_to_links(path=proj_dir)
    embedded = render_links_html(
        parsed,
        base_url="https://demo.looker.com/",
        nonce="csp-nonce-123",
        show_brand=False,
    )
    assert '<base href="https://demo.looker.com/" target="_blank" />' in embedded
    assert '<script nonce="csp-nonce-123">' in embedded
    assert 'class="brand"' not in embedded

    # Reject non-http(s) base_url schemes; allow uppercase HTTP(S) schemes
    unsafe = render_links_html(parsed, base_url="javascript:alert(1)")
    assert "<base " not in unsafe
    upper_scheme = render_links_html(parsed, base_url="HTTPS://demo.looker.com")
    assert '<base href="HTTPS://demo.looker.com/" target="_blank" />' in upper_scheme


def test_from_looker_and_sdk_enum_unwrapping(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #231: unwrap SDK Enums in to_primitive(), accept raw SDK JSON, and support --from-looker."""
    from looker_sdk.error import SDKError
    from looker_sdk.sdk.api40 import models as sdk_models

    import lkr.parse.main as parse_main
    from lkr.codemode.type import to_primitive

    visible_dim = sdk_models.LookmlModelExploreField(
        name="order_items.status",
        align=sdk_models.Align.left,
        category=sdk_models.Category.dimension,
        label="Order Items Status",
        label_short="Status",
        type="string",
        view="order_items",
        view_label="Order Items",
        original_view="order_items",
        scope="order_items",
        tags=["grouping:Orders:Status"],
        user_attribute_filter_types=[sdk_models.UserAttributeFilterTypes.string],
        hidden=False,
    )
    hidden_dim = sdk_models.LookmlModelExploreField(
        name="order_items.internal_id",
        align=sdk_models.Align.right,
        category=sdk_models.Category.dimension,
        label="Internal ID",
        label_short="Internal ID",
        type="number",
        view="order_items",
        view_label="Order Items",
        original_view="order_items",
        scope="order_items",
        hidden=True,
    )
    sdk_exp = sdk_models.LookmlModelExplore(
        id="thelook::order_items",
        name="order_items",
        model_name="thelook",
        view_name="order_items",
        project_name="thelook_ecomm",
        hidden=False,
        fields=sdk_models.LookmlModelExploreFieldset(
            dimensions=[visible_dim, hidden_dim]
        ),
    )
    sdk_model = sdk_models.LookmlModel(
        name="thelook",
        project_name="thelook_ecomm",
        explores=[
            sdk_models.LookmlModelNavExplore(name="order_items", hidden=False),
            sdk_models.LookmlModelNavExplore(name="secret_exp", hidden=True),
        ],
    )

    # 1. to_primitive() unwraps Enum values to plain strings (nested inside lists/dicts too).
    prim_exp = to_primitive(sdk_exp)
    assert isinstance(prim_exp, dict)
    prim_fields = prim_exp["fields"]
    assert isinstance(prim_fields, dict)
    prim_dim = prim_fields["dimensions"][0]
    assert prim_dim["align"] == "left"
    assert prim_dim["category"] == "dimension"
    assert prim_dim["user_attribute_filter_types"] == ["string"]

    # 2. Raw to_primitive() SDK payload (with None fields intact) pipes cleanly via --api-json -.
    piped = runner.invoke(
        app,
        ["parse", "lookml-to-links", "--api-json", "-"],
        input=json.dumps(
            {
                "all_lookml_models": [to_primitive(sdk_model)],
                "lookml_model_explores": {"thelook::order_items": prim_exp},
            }
        ),
    )
    assert piped.exit_code == 0, piped.output
    piped_data = json.loads(piped.stdout)
    assert [e["id"] for e in piped_data["entities"]["explores"]] == ["thelook::order_items"]
    assert {g["id"] for g in piped_data["entities"]["groupings"]} == {
        "Orders",
        "Orders:Status",
    }

    # 3. --from-looker honors global --dev, --model, --explore, and --exclude-hidden.
    seen_use_prod: list[bool] = []
    calls: list[str] = []

    class _FakeSdk:
        def __init__(self, *, fail: bool = False) -> None:
            self.fail = fail

        def all_lookml_models(self) -> list[sdk_models.LookmlModel]:
            calls.append("all_lookml_models")
            return [sdk_model]

        def lookml_model(self, model: str) -> sdk_models.LookmlModel:
            calls.append(f"lookml_model:{model}")
            if self.fail:
                raise SDKError("Model not found")
            return sdk_model

        def lookml_model_explore(
            self, model: str, explore: str
        ) -> sdk_models.LookmlModelExplore:
            calls.append(f"lookml_model_explore:{model}::{explore}")
            if self.fail:
                raise SDKError("Explore not found")
            return sdk_exp

    class _FakeAuth:
        def __init__(self, sdk: _FakeSdk) -> None:
            self._sdk = sdk

        def get_current_sdk(self, *, prompt_refresh_invalid_token: bool = True) -> _FakeSdk:
            assert prompt_refresh_invalid_token is True
            return self._sdk

    def _fake_get_auth(ctx: object, *, fail: bool = False) -> _FakeAuth:
        obj = getattr(ctx, "obj", {})
        ctx_lkr = obj.get("ctx_lkr")
        seen_use_prod.append(bool(getattr(ctx_lkr, "use_production", True)))
        return _FakeAuth(_FakeSdk(fail=fail))

    monkeypatch.setattr(parse_main, "get_auth", _fake_get_auth)
    res_dev = runner.invoke(
        app,
        [
            "--dev",
            "parse",
            "lookml-to-links",
            "--from-looker",
            "--model",
            "thelook",
            "--exclude-hidden",
        ],
    )
    assert res_dev.exit_code == 0, res_dev.output
    assert seen_use_prod == [False]
    assert calls == ["lookml_model:thelook", "lookml_model_explore:thelook::order_items"]
    dev_data = json.loads(res_dev.stdout)
    assert [f["name"] for f in dev_data["entities"]["fields"]] == ["order_items.status"]

    # Direct --model + --explore takes the single-call fast path.
    calls.clear()
    res_direct = runner.invoke(
        app,
        [
            "parse",
            "lookml-to-links",
            "--from-looker",
            "--model",
            "thelook",
            "--explore",
            "order_items",
        ],
    )
    assert res_direct.exit_code == 0, res_direct.output
    assert calls == ["lookml_model_explore:thelook::order_items"]

    # Mutual exclusivity check.
    res_conflict = runner.invoke(
        app,
        ["parse", "lookml-to-links", "--from-looker", "--api-json", "-"],
    )
    assert res_conflict.exit_code == 1

    # Concise SDKError handling.
    monkeypatch.setattr(
        parse_main, "get_auth", lambda ctx: _fake_get_auth(ctx, fail=True)
    )
    with caplog.at_level("ERROR", logger="lkr"):
        res_err = runner.invoke(
            app,
            [
                "parse",
                "lookml-to-links",
                "--from-looker",
                "--model",
                "bad",
                "--explore",
                "missing",
            ],
        )
    assert res_err.exit_code == 1
    assert "SDKError (bad::missing): Explore not found" in caplog.text


