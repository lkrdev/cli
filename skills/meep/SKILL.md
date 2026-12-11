---
name: meep
description: >
  Multi-Explore Experience Pattern (MEEP) LookML tagging standard and single-Explore multi-fact compiler (`lkr tools meep generate`).
  Compiles MEEP-tagged LookML models/explores into one self-contained `.explore.lkml` file supporting Tableau MFR / MicroStrategy multi-dimensional SQL stitching, symmetric aggregates, unrelated dimension repetition at lowest valid grain, contextual filter pushdown, totals/pivots, and offline GitHub Actions CI drift checks.
  Use when tagging LookML with `meep-*` refinements, generating a unified multi-fact Explore with `lkr tools meep generate`, setting up MEEP GitHub Actions, or deciding between MEEP, OJOF, Hybrid Fact, and in-DB SQL Merge Queries.
---

# Multi-Explore Experience Pattern (`meep`)

MEEP uses lightweight LookML `tags` (isolated in a `+refinement` file) to declare how disparate Explores share dimensions, unify timelines, and expose measures — then compiles them via `lkr tools meep generate` into **one self-contained `.explore.lkml` file** that runs multi-fact, multi-dimensional analysis in a single Looker query.

## Installation

```bash
npx skills add lkrdev/cli --skill meep
```

## 1. Choosing the Right Multi-Fact Pattern

Pick the simplest architecture that satisfies your UI and SQL requirements:

| Pattern | Best When | Strengths | Limitations |
| :--- | :--- | :--- | :--- |
| **MEEP Single-Explore (`lkr tools meep generate`)** | Users build ad-hoc multi-fact Explores/Dashboards/CA queries with unrelated dimensions, contextual filters, and per-stream Symmetric Aggregates | Single Looker Explore; works in Explore UI, Dashboards, Schedules, Embed, and CA; unrelated dimensions repeat cleanly at lowest valid grain; exact Totals/Row Totals/Pivots; offline CI `--check` | Generated `.explore.lkml` uses Liquid + dynamic-grain CTEs (regenerate via CLI/CI, refine via `explore: +meep_<model>`) |
| **In-DB SQL Merge (`execute_looker_query` in `lkr code-mode`)** | Programmatic or agentic multi-explore queries with zero LookML authoring | Compiles `source_queries` into a warehouse `WITH cte_0 ... JOIN cte_1` SQL Runner query on the fly; zero LookML maintenance | Not a native Looker Explore (no Explore field picker, Looker schedules, or native UDD cross-filters) |
| **OJOF (`Outer Join on False`)** | 2–3 fact tables that ONLY ever query **100% shared** conformed dimensions (no unshared dims/filters) | Very short hand-written LookML; zero Liquid | Unrelated dimensions fall into `NULL` buckets instead of repeating; unshared filters wipe out other facts |
| **Hybrid Fact (Star + `UNION ALL` spine)** | Uniform, same-schema fact tables materialized into a warehouse fact table / PDT | Blazing-fast warehouse scan; clean star schema | Requires warehouse ETL / PDT storage; cannot preserve heterogeneous `many_to_one` Symmetric Aggregates without careful keying |

## 2. Quick Start (`lkr tools meep generate`)

### Source LookML Mode (`--path`, default `.`)

`lkr tools meep generate` compiles directly from **source LookML** so explore `sql_always_where`, join `sql_where`, and raw `join.sql` (such as `UNNEST`) are preserved losslessly (Looker's Explore REST API hides those clauses). If your project lives on Looker, pull it first with `lkr tools lookml pull`.

```bash
# Generate a single self-contained .explore.lkml from a local LookML repo
lkr tools meep generate \
  --path ./lookml \
  --model embed_demo \
  --dialect bigquery_standard_sql \
  --output ./lookml/explores/meep_embed_demo.explore.lkml

# Generate compact single-line SQL blocks (recommended for CI / committed files)
lkr tools meep generate \
  --path ./lookml \
  --model embed_demo \
  --dialect bigquery_standard_sql \
  --output ./lookml/explores/meep_embed_demo.explore.lkml \
  --single-line-sql \
  --strict \
  --check
```

### Pull, Generate, Push & Verify in Looker Dev Mode

```bash
lkr --dev tools lookml pull ./lookml --project my-project
# Choose any folder and base filename (`.explore.lkml` suffix is always enforced automatically)
lkr tools meep generate --path ./lookml --model embed_demo -d bigquery_standard_sql -o ./lookml/explores/custom/my_meep
lkr --dev tools lookml push ./lookml --project my-project --no-reset --file explores/custom/my_meep.explore.lkml
lkr --dev code-mode sandbox --code="
v = validate_project('my-project')
m = lookml_model('embed_demo')
explores = [e['name'] for e in (m.get('explores') or [])]
assert 'meep_embed_demo' in explores, f'meep_embed_demo not registered on model embed_demo (missing include: in .model.lkml?). Found: {explores}'
return {'model': m['name'], 'explore': 'meep_embed_demo', 'errors': len([e for e in (v.get('errors') or []) if e.get('severity') == 'error'])}
"
```

> **Tip (Missing `include:` check):** `validate_project` passes with 0 errors even if the generated `.explore.lkml` file is never `include:`d by a `.model.lkml`. `lkr tools meep generate` prints a reminder with the exact `include: "/..."` line offline whenever the explore isn't yet in the source model, and the `lookml_model('<model>')` check above verifies the explore is actually live in Looker dev mode. To check which models expose an explore across an instance, inspect `[m['name'] for m in all_lookml_models() if any(e['name'] == 'meep_embed_demo' for e in (m.get('explores') or []))]`.

### Supported CLI Options

| Flag | Description |
| :--- | :--- |
| `--path, -p <dir>` | Local LookML project directory (default: `.`) |
| `--model, -m <name>` | Source LookML model name (auto-detected if only one model exists) |
| `--explore, -e <name>` | Restrict to a subset of source explores (repeatable) |
| `--explore-name <name>` | Generated Explore name (default: `meep_<model>`) |
| `--dialect, -d <dialect>` | **Required** (unless `--dialect-from-connection` is set): `bigquery_standard_sql`, `snowflake`, `databricks`, `postgres`, `alloydb`, or `mssql` (unsupported dialects link to `https://github.com/lkrdev/cli/issues/new`) |
| `--dialect-from-connection <conn>` | Look up the dialect from a Looker connection name (requires Looker auth; maps Looker variants such as `alloydb`, `google_cloud_postgres` / `azure_postgres` → `postgres`, `mssql_2012` / `mssql_2016` / `mssql_2017` / `msazuresql` / `mssqldw` → `mssql`, `bigquery` → `bigquery_standard_sql`, `spark_3` → `databricks`) |
| `--output, -o <path>` | Output folder or file path — choose any folder and filename (`.explore.lkml` suffix is always preserved; passing a folder writes `<explore_name>.explore.lkml`; stdout if omitted) |
| `--strict` | Fail on any MEEP validation warning |
| `--check` | CI drift mode: exit non-zero if `--output` differs from freshly generated LookML |
| `--single-line-sql` | Collapse join `sql_on:` and dimension `sql:` blocks onto a single line and trim Liquid-only newline runs in CTEs (keeps CTE `SELECT`/`FROM`/`WHERE`/`GROUP BY` readable while eliminating blank lines in Looker-rendered SQL) |
| `--manifest <path>` / `-C K=V` | Offline `manifest.lkml` / constant overrides for `@{constant}` resolution |

## 3. How the Generated Single Explore Works

`lkr tools meep generate` emits **one `.explore.lkml` file** containing:

1. **`view: <explore_name>__common`** (base Explore view, joined as `view_name: meep_common` so 2+ MEEP explores in one model never collide):
   - Emits 0 rows (`SELECT 1 AS _pk, 0 AS _meep_cross FROM (SELECT 1) AS _t WHERE 1 = 0`) whenever active fact streams cover all queried dimensions — zero wasted scans.
   - Automatically switches to a lightweight `GROUP BY` fallback for **dimension-only queries**, **filter suggestions**, and **3+ stream partial-overlap orphan dimensions** (e.g., querying a date or user demographic dimension alongside a timeless catalog measure).
   - Holds unified `dimension_group: date`, contextual `filter: date_filter` (`Date Filter (Fact Streams Only)` — pushes into timestamped fact streams with **no outer `WHERE`**, keeping zero-activity rows from timeless `meep-spine` catalogs), every merged common dimension (`COALESCE` across active streams using bare SQL aliases so unused streams are never forced into the query), selectable **`meep_common.fanned_out_measures`** diagnostics (listing every active measure repeated over missing selected dimensions), and rewritten source `filter:` / `parameter:` blocks.
   - Single-stream unshared dimensions declare `required_joins: [meep_stream_<id>]` so selecting or filtering an unshared dimension without an owning measure still pulls in its stream cleanly. Dimensions belonging to a **`meep-spine`** explore declare `required_joins: [meep_stream_<spine>]` so zero-activity catalog entities always appear via `FULL OUTER JOIN`.

2. **`view: <explore_name>__<explore>_<timeline>`** (one dynamic-grain CTE per Explore + Timeline):
   - Each stream aggregates **independently at the intersection of selected dimensions and its own available dimensions** (`GROUP BY 1.._g`), mirroring Tableau Multi-Fact Relationships (MFR) and MicroStrategy multi-pass SQL.
   - **Symmetric Aggregates preserved**: inner joins honor `many_to_one`, `one_to_many`, `many_to_many`, and chasm-trap fanout rules (emitting Looker's exact dialect-native MD5 `SUM(DISTINCT)` / `COUNT(DISTINCT)` formulas); outer joins use `primary_key: yes` on `_pk` + `relationship: many_to_many` so outer sums and table subtotals never double-count.
   - **Contextual filter pushdown**: shared filters push into every matching stream; unshared filters push **only** into their owning stream; `access_filter` predicates are **never** gated by `_is_filtered` (because Looker's `SmartQueryParams` leaves `_is_filtered == false` when only an `access_filter` is active) and always project `ANY_VALUE(...)` when unselected.
   - **Dynamic join pruning & PDT `.SQL_TABLE_NAME` support**: every `FROM` and `JOIN` references `${view.SQL_TABLE_NAME}` so Looker uses materialized PDTs directly; joins excluded via `meep-x:<view>` with no transitive dependencies are omitted completely so Looker's pre-Liquid `RefParser` never triggers builds for unused PDTs. (Reachable PDTs still enter a stream's PDT dependency graph even when pruned at query time by Liquid.)
   - **Exact Totals, Row Totals, & Pivots**: referencing `_is_selected` triggers Looker's 4-context Liquid re-rendering (`MAIN`, `TOTAL`, `ROW_TOTAL`, `GRAND_TOTAL`), so averages, `count_distinct`, and conversion ratios compute exact totals without double-counting.

3. **`explore: meep_<model>`**:
   - Joins active streams via `type: full_outer` + `relationship: many_to_many` + `fields: [_pk, <measures...>]`.
   - Stitches on all shared selected dimensions using NULL-safe hash equi-joins (`COALESCE(CAST(lhs AS STRING), '__MEEP_NULL__') = ...` on BigQuery; `IS NOT DISTINCT FROM` on Snowflake/Databricks/Postgres).
   - Falls back to an equi-join cross-join (`COALESCE(prev._meep_cross, ...) = stream._meep_cross`) when 0 shared dimensions are selected, repeating unrelated measures cleanly at their lowest valid grain across every row.
   - Carries `tags: ["meep-x", "meep-generated"]` so re-running `lkr tools meep generate` in place is **100% idempotent**.

## 4. MEEP Tag Specification

Isolate all `meep-*` tags in a refinement file (e.g., `models/meep.refinement.lkml`) included by your source model so your core views stay untouched.

### 4.1 Field-Level Tags (`dimension`, `measure`, `dimension_group`, `filter`, `parameter`)

| Tag | Scope | Behavior |
| :--- | :--- | :--- |
| `meep-x` | Any field | Exclude field from MEEP completely |
| `meep-i` | Any field | Force-include a `hidden: yes` field in MEEP |
| `meep-l:<Label>` | Dimension / Measure | Override display label in MEEP (`meep-l` without value uses native label) |
| `meep-gl:<Group>` | Dimension / Measure | Override `group_label` folder in MEEP (dimensions with identical `(group_label, label)` unify across Explores) |
| `meep-viewgroup` | Dimension / Measure | Set MEEP `group_label` to the field's `view_label` (or view name) to disambiguate collisions (e.g., `Events > City` vs `Users > City`) |
| `meep-d:<Desc>` | Dimension | Override description and lock it as the winning description when unified across Explores (`meep-d` locks native description) |
| `meep-ldt:<view>.<group>` | **Measures only** | Link measure to its canonical timeline `dimension_group` (e.g., `meep-ldt:events.event`). Multiple timelines in one Explore split into separate streams automatically |
| `meep-ddt` | `dimension_group` (`type: time`) | Default timeline for all measures in the same view that omit `meep-ldt` |
| `meep-bdt` | `dimension_group` (`type: time`) | Preferred base timeline / fallback explore for dimension-only queries |
| `meep-dtx:<timeframe>` | `dimension_group` (`type: time`) | Suppress an extra timeframe (e.g., `meep-dtx:hour_of_day`) to maintain exact timeframe parity across timelines |
| `meep-cf` | `dimension` | Emit a companion filter-only field (`<dim>_filter`) pushed strictly into owning stream(s) with no outer `WHERE` — filters unshared dimensions without dropping zero-overlap rows on unrelated streams or `meep-spine` catalogs |

### 4.2 Explore-Level Tags (`explore: +<name>`)

| Tag | Behavior |
| :--- | :--- |
| `meep-x` | Exclude entire Explore from MEEP |
| `meep-i` | Force-include a `hidden: yes` Explore in MEEP |
| `meep-x:<view_alias>` | Exclude all fields belonging to `<view_alias>` in this Explore |
| `meep-i:<view_alias>` | Force-include hidden fields from `<view_alias>` in this Explore |
| `meep-l:<view.field>=<Label>` | Explore-scoped display label override (highest label priority; e.g., `meep-l:users.count=Purchasing Users`) |
| `meep-spine` | Promote this explore (even with 0 measures) into a `FULL OUTER` catalog spine: selecting any of its dimensions forces its spine stream into the query so zero-activity entities (e.g., unsold/unviewed products) appear alongside fact streams (preferred over legacy `meep-bf`) |

### 4.3 Resolution Priority Hierarchies

**Field Label Priority** (highest → lowest):
1. Explore tag `meep-l:<view.field>=<Label>`
2. Field tag `meep-l:<Label>`
3. Field tag `meep-l` (uses native `label_short` / `label` / `name`)
4. Native LookML `label_short` → `label` → `name`

**Group Label Priority** (highest → lowest):
1. Field tag `meep-gl:<Group>`
2. Field tag `meep-viewgroup` → `view_label` or `view`
3. Native LookML `field_group_label` / `group_label`
4. Root level (no folder)

**Unified Dimension Rules**:
- Dimensions with identical resolved `(group_label, label)` across Explores merge into one `meep_common` dimension (each retaining `tags: ["meep-source:..."]`).
- **Measures are NEVER merged by label** — every measure preserves its own aggregation, filter, and stream ownership.
- **Standalone date dimensions are pruned by default** — only `dimension_group` timelines targeted by `meep-ldt` or `meep-ddt` feed the unified `Date` group.

### 4.4 Recommended Refinement Pattern

```lookml
# File: models/meep.refinement.lkml
explore: +order_items {
  tags: [
    "meep-x:inventory_items",
    "meep-x:user_order_facts",
    "meep-l:products.count=Ordered Products Count"
  ]
}

explore: +events {
  tags: [
    "meep-x:user_order_facts",
    "meep-l:product_viewed.count=Viewed Products Count"
  ]
}

explore: +affinity { tags: ["meep-x"] }

view: +order_items {
  dimension: id { tags: ["meep-x"] }
  dimension_group: created { tags: ["meep-ddt", "meep-bdt"] }
}

view: +events {
  dimension_group: event { tags: ["meep-ddt", "meep-dtx:hour_of_day"] }
  measure: count { tags: ["meep-ldt:events.event"] }
}

explore: +products { tags: ["meep-spine", "meep-i"] } # Product IS a spine (zero-activity products appear); users is NOT a spine (activity-only)

view: +products {
  dimension: brand { tags: ["meep-gl:Product Hierarchy"] } # Product Hierarchy > Brand
  dimension: category { tags: ["meep-gl:Product Hierarchy"] } # Product Hierarchy > Category
}
```

### 4.5 Explicit Spines (`meep-spine`) vs Activity-Only Entities

By default, MEEP only unions rows that exist in the queried fact streams. Tag a catalog explore with `meep-spine` when you want zero-activity entities to appear even when no fact stream has events or orders for them:

- **Product IS a spine (`explore: +products { tags: ["meep-spine", "meep-i"] }`)**: selecting `Product Name` + `Events Count` + `Order Count` forces `meep_stream_products` into the `FULL OUTER JOIN`. Filter dates with **`meep_common.date_filter`** (fact-stream-only pushdown, no outer `WHERE`) so unsold/unviewed products remain in the result with `0`/`NULL` metrics; filtering `meep_common.date_year` applies an outer `WHERE` and returns active products only.
- **User is NOT a spine** (no `explore: +users` with `meep-spine`): selecting `Demographics > Gender` + `Events Count` + `Order Count` prunes `meep_stream_products` completely and returns only users with activity in the queried fact streams.

## 5. Customizing the Generated Explore Downstream

Do **not** hand-edit the generated `.explore.lkml` file. Layer presentation, `always_filter`, `access_grant`, or quick-start `query:` blocks in a separate refinement file included after it:

> **Important (`aggregate_table`):** Do **not** attach Looker `aggregate_table:` blocks directly to `meep_<model>`. Because `meep_stream_*` uses dynamic Liquid CTEs, `relationship: many_to_many`, and hidden `filter: _af_*` access filters, Looker's Aggregate Awareness cannot safely roll up across grains and could bypass filter-only `access_filter`s. Pre-aggregate underlying warehouse tables or source PDTs instead.

```lookml
include: "/explores/meep_embed_demo.explore.lkml"

explore: +meep_embed_demo {
  label: "Unified Commerce & Web Analytics"
  always_filter: {
    filters: [meep_common.date_year: "2024"]
  }
}
```

## 6. Automated Validation (`--strict`) & GitHub Actions CI

`lkr tools meep generate --strict --check` enforces:
1. **No ambiguous dimension labels inside a single Explore** (`ambiguous_labels_in_explore`) — disambiguate with `meep-gl:`, `meep-viewgroup`, or `meep-x`.
2. **Every active measure has a valid timeline** (`missing_timeline_link`, `invalid_timeline_link`) — link via `meep-ldt:<view>.<group>` or view-level `meep-ddt`.
3. **Exact timeframe parity across unified timelines** (`timeframe_parity_mismatch`) — suppress extra timeframes with `meep-dtx:<tf>`.
4. **Distinct measure labels across Explores** (`ambiguous_measures_across_explores`) — distinguish via explore-level `meep-l:<view.field>=<Label>`.
5. **Zero drift (`--check`)** — fails CI if committed `.explore.lkml` is stale.

For complete GitHub Actions workflows (offline zero-secret PR gate, auto-regenerate, multi-model matrix, and live Looker dev validation + data tests), see:
- [`references/github-action.md`](./references/github-action.md)
- [`examples/meep-generate.yml`](./examples/meep-generate.yml)
