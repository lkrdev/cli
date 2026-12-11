# LookML & SQL Parsing (`lkr parse`)

`lkr parse` provides offline and SDK-assisted tools for parsing SQL queries, assembling LookML projects (including `extends` and `+` refinements), mapping SQL queries to LookML fields, and comparing LookML models against database schemas.

## Subcommands

| Command | Description |
| :--- | :--- |
| `lkr parse sql` | Parse semicolon-delimited SQL queries (`--sql` or `--file`) into structured AST tables, columns, joins, CTEs, and aggregations. |
| `lkr parse lookml` | Parse a LookML project directory (`--path`), file (`--file`), or inline string (`--lookml`) with model assembly, extensions/refinements, and source file/line positions. |
| `lkr parse sql-lookml-compare` | Map SQL queries (`--sql` / `--sql-file`) to LookML views, dimensions, measures, and explores (`--path` / `--lookml-file` / `--lookml`) with exact source file and line numbers. |
| `lkr parse lookml-to-api` | Generate offline Looker SDK `all_lookml_models` and `lookml_model_explore` responses directly from local LookML files (pass `--exclude-hidden` to skip hidden explores and hidden fields). |
| `lkr parse lookml-to-links` | Build Knowledge-Catalog-ready entities (N-layer tag groupings/glossaries, explores, explore queries, fields) and direct links (filtered/similar/equivalent measures, grouping links, `dimension_group`, `date_measure`, `sql_depends_on` Field DAG, relative `/explore/*`, LookML `?line=N&tab=file`, and optional Looker Data Dictionary URLs). |
| `lkr parse lookml-database-compare` | Compile physical database tables and columns referenced across LookML explores and bidirectionally validate them against the database schema. |

---

## Database Schema Comparison (`lkr parse lookml-database-compare`)

`lkr parse lookml-database-compare` compiles physical tables and columns referenced by LookML explores (via Looker SDK `run_inline_query(result_format="sql", fields=["ALL_FIELDS*"])` when authenticated, or offline static LookML AST compilation) and compares them against your database catalog.

### How It Complements Looker CI/CD and `spectacles` SQL Validator

Looker's built-in CI/CD SQL Validator and `spectacles sql` test whether existing LookML fields generate runnable SQL by executing queries against the warehouse (`SELECT ... LIMIT 0` or `EXPLAIN`).

`lkr parse lookml-database-compare` is narrower in some ways and broader in others:
1. **Database $\rightarrow$ LookML (`unmodeled_in_lookml`)**: Identifies tables in referenced schemas and columns on modeled tables that exist in the database warehouse but have **not** been added to LookML yet. Neither Looker's SQL Validator nor `spectacles` checks for unmodeled warehouse tables or columns, because unmodeled objects never appear in LookML-generated SQL.
2. **LookML $\rightarrow$ Database (`missing_in_database`)**: Identifies tables and columns referenced in LookML that do not exist in the database catalog without executing per-explore warehouse queries (and works completely offline in CI against an `INFORMATION_SCHEMA` JSON snapshot via `--db-schema-file`).

### Usage Examples

```bash
# List all physical tables and columns referenced across explores (offline)
uvx "lkr-dev-cli[parse]" parse lookml-database-compare --path ./lookml --columns

# Validate tables and columns against an active Looker connection
uvx "lkr-dev-cli[parse]" parse lookml-database-compare --path ./lookml --validate-columns

# Validate offline in CI against a JSON database schema snapshot
uvx "lkr-dev-cli[parse]" parse lookml-database-compare \
  --path ./lookml \
  --validate-columns \
  --db-schema-file ./db_schema.json \
  --format json \
  --output ./compare_result.json
```

### `LookmlDatabaseCompareResult`: `warnings` and `compile_errors` Reference

When `lkr parse lookml-database-compare` runs (or when calling `parse_lookml_database_compare()` in Python), it returns a `LookmlDatabaseCompareResult` containing `warnings`, `tables`, `validation`, and `compile_errors`.

#### `warnings` (`list[str]`)
Non-fatal informational notices about compilation coverage or validation prerequisites:

| Warning Message | When It Is Emitted |
| :--- | :--- |
| `"ALL_FIELDS* SQL compilation does not evaluate filter-only fields or non-default parameter values."` | Always included as a baseline coverage notice: compiling an explore with `fields=["ALL_FIELDS*"]` expands dimensions and measures in the `SELECT` clause, but does not activate `filter:`-only fields or non-default `parameter:` branches (e.g., Liquid `{% if parameter._parameter_value == ... %}` table/column swaps). |
| `"Cannot validate against database: Looker SDK is not authenticated and no --db-schema-file was provided."` | Emitted when `--validate` or `--validate-columns` is requested, but no `--db-schema-file` was supplied and no authenticated Looker SDK session is active to call `sdk.connection_tables()` / `sdk.connection_columns()`. |

#### `compile_errors` (`list[CompileErrorInfo]`)
Per-explore compilation errors (`{"model": str, "explore": str, "error": str}`) captured when an explore cannot be compiled, allowing the remaining explores in the project to still be analyzed:

| Source | Cause & Behavior |
| :--- | :--- |
| **Looker SDK inline query compilation** (`_extract_explore_via_sdk_sql`) | Recorded when `sdk.run_inline_query(result_format="sql", body=WriteQuery(model=..., view=..., fields=["ALL_FIELDS*"]))` raises an API error (for example, an explore with broken LookML references or an undeployed local explore) or when SQLGlot cannot parse the returned SQL string. After recording the error in `compile_errors`, the tool automatically falls back to static LookML AST compilation for that explore. |
| **Static LookML AST compilation** (`_extract_explore_via_ast`) | Recorded if resolving an explore's `extends` / refinement chain, base view (`from` / `view_name`), or `sql_table_name` raises an unexpected error during static analysis. The failing explore is skipped and compilation continues for all other explores. |

---

## Grouping, Glossary, and Measure/Dimension Linking (`lkr parse lookml-to-links`)

`lkr parse lookml-to-links` reuses `lkr parse lookml-to-api` (or pulls compiled explores directly from an authenticated Looker instance via `--from-looker`, or consumes JSON via `--api-json -`) to build a Knowledge-Catalog-ready `{entities, links}` graph of N-layer tag groupings/glossaries, Looker Explores, Explore `query:` blocks (`turtle_looks`), and explore-scoped fields—emitting relative Looker URLs only (no database entities or DB links).

### Tag Conventions

- **N-layer groupings & glossaries** (`--tag-prefix`, repeatable; defaults: `grouping:`, `glossary:`, `concept:`): split on `:` after the prefix preserving exact user-friendly labels (no normalization). For example, `tags: ["grouping:Finance:Gross Margin:Net"]` emits three linked grouping entities (`Finance` → `Finance:Gross Margin` → `Finance:Gross Margin:Net`) with `parent_of` links and per-explore projections (`fields`, `aliased_fields`, `hidden_fields`, `missing_fields`, runnable `/explore/...` query URL, and matching `explore_query_ids`).
- **Date-to-measure time binding** (`--time-tag-prefix`, default `time:`): explicit `tags: ["time:created"]` or `tags: ["time:returned_date"]` on measures disambiguates multi-date views (resolving in priority order: `time:` tag → `period_over_period` `based_on_time` → measure date `filters:` → unambiguous single time `dimension_group`/dimension on the measure's resolved view).

### Link Types

| `link_type` | Direct? | Meaning |
| :--- | :---: | :--- |
| `parent_of` | No | N-layer grouping hierarchy (`Finance` → `Finance:Gross Margin`) |
| `grouping_link` | No | Field or `explore_query` → leaf grouping entity |
| `grouping_peer` | Yes | Fields sharing ≥ 1 grouping (single edge per pair with `shared_groupings` and deepest `depth`) |
| `filtered_measure` | Yes | Measures resolving to the same target and aggregation type with different `filters:` (e.g. `count` ↔ `returned_count`) |
| `similar_measure` | Yes | Measures resolving to the same target with different aggregation types (including across bare joins) or `period_over_period` `based_on` |
| `equivalent_measure` | Yes | Identical measures across explores (including `from:` aliases and symmetric `one_to_many` promotions) |
| `dimension_group` | Yes | Uncollapsed timeframes belonging to the same `dimension_group` (primary-timeframe star + cross-explore primary links) |
| `date_measure` | No | Measure → bound date/time field |
| `sql_depends_on` | Yes | Directed Field DAG dependency (`dependent` → `referenced` via `${field}` / `${view.field}` / Liquid `._sql` in `sql:` and `case:` blocks; toggleable in `--format html`, full tree in sidebar **Field Dependencies**) |
| `in_explore` | No | Field or `explore_query` → Looker Explore |
| `used_in_query` | No | Field → LookML `explore` `query:` block |

### Cross-Explore Projections & `missing_fields`

Each grouping computes a per-explore projection under `entities.groupings[*].explores[explore_id]` containing:
- `fields`: explore-qualified field names present in that explore.
- `aliased_fields`: map of canonical `original_view.field` → aliased `view.field` when a view is joined via `from:` under a different name.
- `hidden_fields`: grouping members hidden in that explore.
- `missing_fields` (**"Missing vs other explores"**): canonical fields (`original_view.field`) tagged in the grouping in *other* explores that are not joined or exposed in *this* explore—surfacing cross-explore metric drift and coverage gaps. In `--format html`, each missing field shows the explore(s) it comes from, switches between **Labels** and **Names**, and jumps to the source field on click.
- `explore_url` & `explore_query_ids`: runnable `/explore/...` query URL for that explore's grouping members and matching LookML `explore` `query:` IDs.

### Relative Looker URLs & Refinement Chains

- **Explore & Explore Query URLs**: `/explore/{model}/{explore}` and `/explore/{model}/{explore}?fields=...&pivots=...&f[view.field]=...&sorts=...&limit=...` (omitting `vis=`).
- **LookML IDE Source Links**: `/projects/{project}/files/{file_path}?line={line}&tab=file` (winning/latest refinement in `lookml_link`, plus ordered `extends` / `base` / `refinement` chain in `source_links`).
- **Optional Looker Data Dictionary URLs** (`--include-data-dictionary`, customizable via `--data-dictionary-id`, default `marketplace_extension_data_dictionary::data-dictionary`): `/extensions/{ext_id}/models/{model}/explores/{explore}` and `.../field/{field}/pane/0`.

### Usage Examples

```bash
# Build Knowledge-Catalog-ready JSON from a local LookML directory
uvx "lkr-dev-cli[parse]" parse lookml-to-links --path ./lookml --include-data-dictionary -o links.json

# Pull compiled explores directly from a live Looker instance (Dev Mode)
uvx "lkr-dev-cli[parse]" --dev parse lookml-to-links \
  --from-looker \
  --model thelook \
  --exclude-hidden \
  --include-data-dictionary \
  --format html \
  -o grouping_map.html

# Pipe from lkr parse lookml-to-api (or live Looker API JSON)
uvx "lkr-dev-cli[parse]" parse lookml-to-api --path ./lookml \
  | uvx "lkr-dev-cli[parse]" parse lookml-to-links --api-json - --no-direct-links

# Filter to specific link types and custom tag prefixes
uvx "lkr-dev-cli[parse]" parse lookml-to-links \
  --path ./lookml \
  --tag-prefix grouping: --tag-prefix domain: \
  --include-link-type filtered_measure --include-link-type similar_measure --include-link-type date_measure

# Render a zero-dependency, scrollable interactive HTML grouping map (L1 expanded; click sub-groupings to expand)
uvx "lkr-dev-cli[parse]" parse lookml-to-links \
  --path ./lookml \
  --include-data-dictionary \
  --format html \
  --output grouping_map.html
```

### Interactive HTML Grouping Map (`--format html`)

- **Canvas navigation**: click-and-drag anywhere on the canvas to pan, scroll the mouse wheel to zoom toward the cursor, pinch on trackpads/touchscreens to zoom and pan, or use the bottom-right zoom dock (`−`, `%`, `+`, Fit).
- **Labels vs Names**: the right-aligned toolbar toggle switches nodes, explore chips, the explore filter, **Field Dependencies**, and **Missing vs other explores** between Looker business labels and raw LookML names (`view.field` / `model::explore`).
- **Interactive legend & sidebar**: click legend pills to show/hide link types (including OFF-by-default **Field DAG** arrows and **Grouping Peer** edges), and click any grouping or field to open its drawer with Looker links, refinement chains, cross-explore coverage, and recursive **Field Dependencies**.

![LookML Grouping & Link Map](https://raw.githubusercontent.com/lkrdev/cli/main/assets/lookml_grouping_map.png)
