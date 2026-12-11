# Running MEEP Generation in GitHub Actions

`lkr tools meep generate` runs **100% offline** against local LookML files (`--path`), so PR checks require **zero Looker API secrets** for tag validation, strict parity checks, and drift detection.

See the ready-to-copy workflow at [`../examples/meep-generate.yml`](../examples/meep-generate.yml).

## 1. Three Recommended CI Patterns

### Pattern A: Zero-Secret PR Drift Gate (Recommended Default)
Runs on every pull request touching `*.lkml` / `*.lookml`. Fails the PR if:
- Any MEEP tag validation rule fails (`--strict`: ambiguous labels, missing `meep-ldt`/`meep-ddt`, mismatched date timeframes without `meep-dtx`, invalid `meep-ldt` targets).
- The committed `explores/meep_<model>.explore.lkml` differs from what `lkr tools meep generate` freshly produces (`--check`).

```yaml
- uses: astral-sh/setup-uv@v7
- run: uv tool install "lkr-dev-cli[parse,tools]"
- run: |
    lkr tools meep generate \
      --path . \
      --model my_model \
      --dialect bigquery_standard_sql \
      --output explores/meep_my_model.explore.lkml \
      --single-line-sql \
      --strict \
      --check
```

*(Pass `--single-line-sql` in CI to collapse join `sql_on:` and dimension `sql:` blocks onto one line and trim blank-line Liquid runs inside CTEs — keeping CTE `SELECT`/`FROM`/`WHERE`/`GROUP BY` readable while eliminating blank-line gaps in Looker's rendered SQL.)*

### Pattern B: Auto-Regenerate & Push (or Auto-PR) on Source Model Changes
Trigger on `workflow_dispatch` (or on `pull_request` for same-repo PRs with `contents: write`) so engineers only edit source views and `meep.refinement.lkml` and never hand-edit the generated `.explore.lkml`:

```bash
lkr tools meep generate --path . --model my_model -d bigquery_standard_sql -o explores/meep_my_model.explore.lkml --single-line-sql
```

Because generated explores carry `tags: ["meep-x", "meep-generated"]`, re-running `lkr tools meep generate` in place is **100% idempotent** even when `explores/meep_<model>.explore.lkml` is included directly in `models/<model>.model.lkml`.

### Pattern C: Live Looker Dev Validation & Data Tests (With Secrets)
When your repo also configures Looker CI secrets (`LOOKERSDK_BASE_URL`, `LOOKERSDK_CLIENT_ID`, `LOOKERSDK_CLIENT_SECRET`) and repository variable `LOOKER_PROJECT_NAME`:
1. Push the PR branch to a Looker dev workspace with `lkr --dev tools lookml push`.
2. Run `validate_project` and check `lookml_model('<model>')['explores']` via `lkr --dev code-mode sandbox` to verify the generated explore is actually `include:`d by the model (not just syntactically valid as an unincluded file).
3. Execute `.test.lkml` parity assertions via `run_lookml_test` to prove numerical parity between your source explores and `meep_<model>`.

*(Always run `lkr tools meep generate` against source LookML via `--path`; if your CI needs files from Looker first, run `lkr --dev tools lookml pull` before generating.)*

## 2. Multi-Model Matrix Strategy

For LookML repositories with multiple MEEP models, fan out with a GitHub Actions `matrix`:

```yaml
strategy:
  fail-fast: false
  matrix:
    include:
      - model: commerce
        dialect: bigquery_standard_sql
        output: explores/meep_commerce.explore.lkml
      - model: marketing
        dialect: snowflake
        output: explores/meep_marketing.explore.lkml
steps:
  - uses: actions/checkout@v5
  - uses: astral-sh/setup-uv@v7
  - run: uv tool install "lkr-dev-cli[parse,tools]"
  - run: |
      lkr tools meep generate \
        --path . \
        --model "${{ matrix.model }}" \
        --dialect "${{ matrix.dialect }}" \
        --output "${{ matrix.output }}" \
        --single-line-sql \
        --strict \
        --check
```

## 3. Customizing the Generated Explore Without Breaking `--check`

Never hand-edit `explores/meep_<model>.explore.lkml` (doing so will fail `--check`). Instead, create a separate refinement file (e.g., `explores/meep_<model>.refinement.lkml`) included **after** the generated file:

```lookml
include: "/explores/meep_commerce.explore.lkml"

explore: +meep_commerce {
  label: "Unified Commerce Analytics"
  description: "Multi-fact explore spanning Order Items, Events, and Products."
  always_filter: {
    filters: [meep_common.date_date: "90 days"]
  }
}
```

## 4. Offline Constants & Manifests

If your LookML uses `@{constant_name}` tokens from `manifest.lkml`, pass `--manifest manifest.lkml` (auto-discovered at `<path>/manifest.lkml` by default) or override per environment with `-C KEY=VALUE`:

```bash
lkr tools meep generate \
  --path . \
  --model my_model \
  --manifest manifest.lkml \
  -C connection_name=prod_bq \
  --output explores/meep_my_model.explore.lkml \
  --check
```
