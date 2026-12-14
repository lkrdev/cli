---
name: lkr-code-mode
description: >
  Execute Python code, scripts, or Looker SDK operations against Looker instances using `lkr code-mode sandbox` and the Monty sandbox.
  Use when asked to run Python code against Looker, query explores, inspect LookML models/views, manage dashboards/folders, check user auth, or run Looker SDK recipes.
---

# Looker Code Mode Agent Skill (`lkr code-mode`)

This skill teaches AI agents how to execute Python code and Looker SDK operations against active Looker instances non-interactively using `lkr code-mode sandbox`.

## Mental Model

Instead of exposing hundreds of separate tool definitions (which bloats context windows), `lkr code-mode sandbox` runs Python code inside the Monty sandbox with direct access to all Looker SDK methods as global functions.

- No SDK instantiation needed. Looker SDK methods are pre-bound as globals (such as `me()`, `folder(id)`, `run_inline_query()`, `all_dashboards()`) or accessible via `sdk.<method>()` (such as `sdk.me()`).
- No imports required. Do not write `import looker_sdk`.
- Return values are plain Python dictionaries and lists. Access properties with dictionary keys (`user["id"]`), not attribute dot notation (`user.id`).
- Always return the final result. Avoid `print()` statements so the output is cleanly structured JSON.

## Installation

Install into your agent workspace using `npx skills`:

```bash
npx skills add lkrdev/cli --skill lkr-code-mode
```

## Command Discovery and CLI Help

Inspect CLI options, authentication subcommands, or sandbox parameters:

```bash
# General CLI help
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli --help
uv run lkr --help

# Authentication commands (login, logout, whoami, list)
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli auth --help
uv run lkr auth --help

# Code-mode subcommands (sandbox, help, search, type, run)
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli code-mode --help
uv run lkr code-mode --help

# Offline SDK discovery via CLI (no Looker auth required)
uv run lkr code-mode help run_lookml_test
uv run lkr code-mode help "*dashboard*"
uv run lkr code-mode search board_item
uv run lkr code-mode type WriteQuery

# Sandbox specific options (--code, --file, --var, --dev-mode)
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli code-mode sandbox --help
uv run lkr code-mode sandbox --help
```

## Command Execution Syntax

### Direct Inline Code Execution (`--code` / `-c`)

```bash
# In local repository workspace:
uv run lkr code-mode sandbox --code="return me()"

# Using uvx:
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli code-mode sandbox --code="return me()"
```

### Script File Execution (`--file` / `-f`)

Run standalone script files directly or execute pre-built scripts located in `scripts/`:

```bash
# Execute pre-built helper scripts:
uv run lkr code-mode sandbox --file=./skills/lkr-code-mode/scripts/personal_folder_dashboards.py
uv run lkr code-mode sandbox --file=./skills/lkr-code-mode/scripts/order_items_query.py
uv run lkr code-mode sandbox --file=./skills/lkr-code-mode/scripts/traverse_folders.py

# Using uvx:
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli code-mode sandbox --file=./path/to/script.py
```

### Injected Variables (`--var` / `-v`)

Inject string variables into the sandbox as top-level Python identifiers:

```bash
uv run lkr code-mode sandbox --file=./script.py --var project=my_project --var folder_id=123
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli code-mode sandbox --file=./script.py -v project=my_project -v folder_id=123
```

Inside `script.py`, `project` and `folder_id` are directly accessible as global strings:

```python
# script.py
p = project
f = folder(folder_id)
return {"project": p, "folder_name": f.get("name")}
```

### Development Mode (`--dev-mode`)

Run operations in Looker Development Mode:

```bash
uv run lkr code-mode sandbox --dev-mode --code="return all_projects()"
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli code-mode sandbox --dev-mode --code="return all_projects()"
```

### Sudo / User Impersonation (`login_user`)

Impersonate another Looker user in memory (never written to `~/.lkr/auth.db`):

- **Known user ID (`--login-user-id`)**: Sudo as that user for the whole sandbox run (`login_user()` and `logout()` stay blocked):
  ```bash
  uv run lkr code-mode sandbox --login-user-id=42 --code="return me()"
  ```
- **Dynamic lookup & revert (`--allow-login-user`)**: Use default credentials to find a user, call `login_user(id)` to switch tokens in memory, then `logout()` to revert to default credentials (`logout()` is blocked when not sudo'ing):
  ```bash
  uv run lkr code-mode sandbox --allow-login-user --code='
  u = search_users(email="alice@example.com", fields="id")[0]
  login_user(u["id"])
  impersonated = me()
  logout()
  return {"impersonated": impersonated["id"], "reverted_to": me()["id"]}
  '
  ```

## Authentication Workflow and Pre-Flight Checks

Perform this check once per conversation when establishing the Looker connection. Once verified or when an active session exists, subsequent sandbox commands reuse the session directly.

### Step 1: Prompt for Authentication Preference

Prompt the user to choose their preferred authentication method:
- OAuth (Interactive user session)
- API Key (`LOOKERSDK_*` environment variables)

### Step 2: Session Management and Verification

Check existing credentials and verify connectivity:

```bash
# List configured OAuth accounts
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli auth list
uv run lkr auth list

# Verify current authentication and active user
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli auth whoami
uv run lkr auth whoami
```

### Step 3: OAuth Pre-Flight Verification and Login Flow

If OAuth is selected and no active account is configured, perform this setup once:

1. Prompt the user for their Looker instance URL (e.g. `https://mycompany.looker.com`).
2. Run a pre-flight `GET` check against the instance auth endpoint before opening a browser:
   ```
   https://<instance_url>/auth?client_id=lkr-cli&redirect_uri=YOUR_REDIRECT_URI&response_type=code&scope=api&state=YOUR_UNIQUE_STATE_STRING&code_challenge=CHALLENGE_STRING&code_challenge_method=S256
   ```
3. If the response HTML contains "The OAuth client was not found", inform the user that `lkr-cli` is not registered on their Looker instance and link them to the configuration guide at [https://www.lkr.dev/docs/tools/cli/#oauth2-prerequisites](https://www.lkr.dev/docs/tools/cli/#oauth2-prerequisites).
4. If the client is detected (the response returns "redirect_uri mismatch"), run the interactive login command:
   ```bash
   uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli auth login
   ```

### Step 4: Authentication Execution Options

Execute codemode directly via CLI (`lkr-dev-cli code-mode sandbox --code="..."`) instead of running an MCP server. Pass `--oauth-account` or `uvx --env-file=.env` so credentials stay out of version-controlled files:

#### Named OAuth Profiles (`--oauth-account`)
```bash
# Local workspace execution:
uv run lkr --oauth-account=abc code-mode sandbox --code="return me()"

# Using uvx:
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli --oauth-account=abc code-mode sandbox --code="return me()"
```

#### Custom Environment File (`--env-file`)
```bash
# Passed to uvx directly:
uvx --env-file .env --from "lkr-dev-cli[code-mode]" lkr-dev-cli code-mode sandbox --code="return me()"

# Passed to lkr CLI:
uv run lkr --env-file=.env code-mode sandbox --code="return me()"
```

#### Force OAuth Flow (`--force-oauth`)
```bash
uv run lkr --force-oauth code-mode sandbox --code="return me()"
uvx --from "lkr-dev-cli[code-mode]" lkr-dev-cli --force-oauth code-mode sandbox --code="return me()"
```

#### Standard Environment Variables
- `LOOKERSDK_BASE_URL`: Looker instance API URL (e.g. `https://your-instance.looker.com:19999` or `https://your-instance.looker.com`)
- `LOOKERSDK_CLIENT_ID`: API3 client ID
- `LOOKERSDK_CLIENT_SECRET`: API3 client secret
- `LOOKERSDK_VERIFY_SSL`: `true` or `false` (default: `true`)

## SDK Discovery (CLI & Sandbox Builtins)

Discover Looker SDK methods, signatures, docstrings, and models offline via first-class CLI subcommands (no Looker authentication required):

| CLI Command | Description | Example |
| :--- | :--- | :--- |
| `lkr code-mode help [PATTERN_OR_METHOD]` | Show overview (no args), full signature/docstring for an exact method/type, or search matching methods/types | `lkr code-mode help run_lookml_test` |
| `lkr code-mode search <PATTERN>` | Search SDK methods/types and print full signatures and docstrings | `lkr code-mode search board_item` |
| `lkr code-mode type <TYPE_NAME>` | Inspect fields and nested types of a Looker SDK model | `lkr code-mode type Dashboard` |

Inside the Monty sandbox, these built-in functions provide equivalent introspection:

| Function | Description | Example |
| :--- | :--- | :--- |
| `dir()` | Lists all available SDK methods | `return [m for m in dir() if 'dashboard' in m]` |
| `help(pattern)` | Search SDK methods matching pattern | `return help('dashboard')` |
| `lookup(method_name)` | Get full docstring and signature for a method | `return lookup('search_dashboards')` |
| `search_with_lookups(pattern)` | Get docstrings for all matching methods | `return search_with_lookups('board_item')` |
| `lookup_type(type_name)` | Inspect fields and types of a Looker model | `return lookup_type('Dashboard')` |
| `examples()` | Built-in SDK code recipes | `return examples()` |
| `readme()` | Full reference documentation | `return readme()` |

## Bundled Helper Scripts (`scripts/`)

Pre-packaged scripts are located in `scripts/`:

- [scripts/personal_folder_dashboards.py](./scripts/personal_folder_dashboards.py): Inspects `me()`, extracts `personal_folder_id`, and returns personal folder dashboards.
- [scripts/order_items_query.py](./scripts/order_items_query.py): Runs an inline query on `thelook` / `order_items` with `created_year` and `users.count` filtered by `status: Returned`.
- [scripts/traverse_folders.py](./scripts/traverse_folders.py): Recursively collects dashboards and looks across all subfolders.

## Common Looker SDK Recipes

### Inspect User and Personal Folder Dashboards

Get the authenticated user, inspect their `personal_folder_id`, and retrieve all dashboards in their personal folder:

```python
user = me()
if not user:
    return {"error": "Unable to retrieve current user metadata."}

personal_folder_id = user.get("personal_folder_id")
if not personal_folder_id:
    return {"error": "User does not have a personal folder configured."}

personal_folder = folder(personal_folder_id)
if not personal_folder:
    return {"error": f"Unable to retrieve folder with ID {personal_folder_id}."}

return {
    "user_id": user.get("id"),
    "user_email": user.get("email"),
    "personal_folder_id": personal_folder_id,
    "dashboards": personal_folder.get("dashboards", []),
}
```

### Recursively Traverse Folders for Dashboards and Looks

Traverse a personal folder and all nested subfolders to gather all dashboards and looks:

```python
def get_all_items(folder_id):
    if not folder_id:
        return {"dashboards": [], "looks": []}
    f = folder(folder_id)
    if not f:
        return {"dashboards": [], "looks": []}
    items = {"dashboards": f.get("dashboards", []), "looks": f.get("looks", [])}
    children = folder_children(folder_id) or []
    for child in children:
        child_items = get_all_items(child.get("id"))
        items["dashboards"].extend(child_items["dashboards"])
        items["looks"].extend(child_items["looks"])
    return items

user_data = me()
if not user_data or not user_data.get("personal_folder_id"):
    return {"dashboards": [], "looks": []}
return get_all_items(user_data["personal_folder_id"])
```

### Run an Inline Explore Query on `thelook` (`order_items`)

Execute an inline query on model `thelook`, explore `order_items`, with fields `order_items.created_year` and `users.count`, filtered by `order_items.status: Returned`:

```python
return run_inline_query(
    result_format="json",
    body={
        "model": "thelook",
        "view": "order_items",
        "fields": [
            "order_items.created_year",
            "users.count",
        ],
        "filters": {
            "order_items.status": "Returned",
        },
        "sorts": ["order_items.created_year desc"],
        "limit": "500",
    },
)
```

### Inspect LookML Models and Explores

Inspect model configuration and extract available fields (dimensions and measures) from an explore:

```python
explore = lookml_model_explore("thelook", "order_items")

fields = explore.get("fields", {})
dimensions = [d["name"] for d in fields.get("dimensions", [])]
measures = [m["name"] for m in fields.get("measures", [])]

return {
    "model": "thelook",
    "explore": "order_items",
    "total_dimensions": len(dimensions),
    "total_measures": len(measures),
    "sample_dimensions": dimensions[:5],
    "sample_measures": measures[:5],
}
```

### Manage LookML Projects and Git Branches

List all LookML projects and inspect git branch state:

```python
projects = all_projects(fields="id,name,git_remote_url")
project_name = projects[0]["id"] if projects else None

branches = git_branches(project_name) if project_name else []
return {
    "projects": projects,
    "selected_project": project_name,
    "branches": branches,
}
```

### Search Dashboards with Field Filtering

Always specify `fields` when querying collections on large instances to prevent timeouts:

```python
return search_dashboards(
    title="Marketing%",
    fields="id,title,folder,user_id,created_at",
    limit=20,
)
```

## Query Planning Playbook: Single-Explore vs. Merged Results (`source_queries`)

Before writing a Looker query, inspect the model's Explore topology with `lkr schema context --model <model> --prompt "<question>"` (or `build_schema_context(model, explores_data, prompt=...)`):

1. **Check `base_view` grain & `joins` before picking an Explore:**
   - Looker Explores execute `LEFT JOIN` outward from `base_view`. Querying `users.count` from `order_items` (`many_to_one` join `order_items.user_id = users.id`) only counts users who have placed an order. If the question includes zero-activity entities (e.g., all users or all inventory items), pick an Explore whose `base_view` is that entity or merge two Explores.
   - Avoid Gold specialty explores (`tags: ["gold"]`, unpivoted `UNION ALL` ledgers that multiply rows, or self-join co-occurrence explores) for standard base-entity queries unless their specialty dimension or metric is explicitly requested; prefer canonical Bronze/Silver base Explores.
2. **Reuse modeled fields before `dynamic_fields`, enforce strict `GROUP BY` fidelity, & align date fields to the named entity:**
   - Check the candidate Explore's dimensions and measures first. Only create a Custom Dimension, Custom Measure, or Table Calculation when no modeled field already computes the bucket, filtered metric, or ratio.
   - Include in `fields` **only** the grouping dimensions explicitly requested (e.g., after *"grouped by ..."*) plus the requested measures. If a dimension is only mentioned in a `WHERE` filter clause (e.g., *"where Traffic Source is in 'Adwords', 'Email', or 'Organic', grouped by Created Month"*), put it **only** in `filters`, never in `fields`.
   - When an Explore joins multiple timestamped entities (e.g., `order_items`, `orders`, `users`, `inventory_items`), bind both the `GROUP BY` time dimension and `filters` date predicate to the entity named in the prompt (e.g., *"orders created..."* / *"Order Created Year"* → `orders.created_date` & `orders.created_year`; *"order items created..."* → `order_items.created_date` & `order_items.created_year_utc`; *"customer signup..."* → `users.created_date` & `users.cohort_signup_year`).
3. **Single-Explore (`WriteQuery`) vs. Multi-Explore (`source_queries`):**
   - **Single-Explore**: Use a single `WriteQuery` (`model`, `view`, `fields`, `filters`, `sorts`, `limit`) whenever one Explore holds all required views at a compatible grain (Looker's Symmetric Aggregates accurately compute measures like `orders.avg_items_per_order` or `orders.distinct_users` across `many_to_one` / `one_to_many` joins inside `order_items` or `users`).
   - **Never split into `source_queries` if a secondary Explore lacks a requested `GROUP BY` dimension:** If the question groups by dimensions (D_1, D_2, D_3, D_4) and a single Explore exposes all 4 dimensions plus all requested metrics, keep it as a single `WriteQuery`. Splitting a metric into a second Explore that only exposes (D_1, D_2, D_3) aggregates that metric at a coarser grain and repeats identical values across D_4.
   - **Shared filter consistency across `source_queries`:** When a question applies a population or time filter (e.g., cohort signup year, date window, or segment filter) and requires `source_queries`, apply that filter to **every** sub-query whose Explore exposes that dimension so all sub-queries measure the same cohort.
   - **Merged Results (`source_queries`)**: Use a multi-query merge payload when metrics live in disjoint Explores (e.g., `order_items` + `inventory_items` or `events`), or when a question combines an entity-level ranking (e.g., zero-order accounts in `users` or unsold items in `products`) with a separate fact table at the same shared dimension grain (`candidate_merge_keys`):
     ```json
     {
       "source_queries": [
         {
           "name": "sales",
           "model": "thelook",
           "view": "order_items",
           "fields": ["products.category", "order_items.total_sale_price"],
           "sorts": ["order_items.total_sale_price desc"],
           "limit": "10"
         },
         {
           "name": "stock",
           "model": "thelook",
           "view": "inventory_items",
           "fields": ["products.category", "inventory_items.count"],
           "merge_fields": [
             {"source_field_name": "products.category", "field_name": "products.category"}
           ]
         }
       ],
       "join_type": "left",
       "sorts": ["order_items.total_sale_price desc"],
       "limit": "10"
     }
     ```
   - Validate offline with `lkr schema validate --model <model> --explore-file <explores.json> --query '<json>'` (or `validate_merge_query(payload, model, explores_map)`) and execute via `execute_looker_query(spec)` (`sdk.execute_looker_query(spec)` or `lkr.schema.execute_looker_query(sdk, spec, model=..., explores_data=..., candidate_explores=...)`).
   - **`execute_looker_query(spec)` Execution Modes & Extended Sandbox Globals:**
     - Single queries delegate to `run_inline_query("json", body)`. Multi-query `source_queries` fetch sub-query SQL via `run_inline_query("sql", qb)` (stripping trailing `LIMIT` on `-1` and ignoring source-query `table_calculations`), compile a warehouse SQL CTE join (`WITH cte_0 AS (...), cte_1 AS (...)`), execute via `create_sql_query` + `run_sql_query(slug, "json")` (or via `model: f"sql__{slug}"`, `view: "sql_runner_query"` with rewritten `${sql_runner_query.<alias>}` expressions when top-level `table_calculations` are present), and fall back to an in-memory Python hash join if SQL Runner is unavailable.
     - Additional sandbox & `ExtendedLooker40SDK` globals: `global_search_v2(term=..., sections=..., limit=...)` (`GET /global_search_v2`), `decompile_kda_target(target=..., model_name=..., explore_name=..., fields=..., filters=...)`, and `run_key_driver_analysis(body=...)`.
   - **`POST /api/4.0/merge_queries` (`create_merge_query`) & `total` Propagation Rules:**
     - `create_merge_query` accepts arbitrary `vis_config` dictionaries (including Highcharts `advanced_vis_config` overrides not exposed in the `/merge` UI), `column_limit`, and `total`.
     - For in-memory merges (`HTMergeQuery#compute_totals_from_source_query_totals`), Looker only populates `totals_data` if `total: true` is set on **both** the top-level `MergeQuery` and **every** constituent `source_query` (`validate_merge_query` and `execute_looker_query` propagate `total: True` automatically when `total: True` or a `:total` table calculation is present).
     - Instance-level merge policies `merge_results_global_policy_disabled` and `merge_results_dashboard_policy_disabled` are controllable via `setting()` / `set_setting()` (`GET`/`PATCH /api/4.0/setting`).

## Agent Guidelines for Non-Interactive Execution

- Run `me()` once early in a task to verify authentication before executing multiple operations.
- Responses are JSON primitives. Write `dash["title"]` instead of `dash.title`.
- Always filter returned attributes with `fields` (e.g. `fields="id,title"`) when querying large instances.
- Pass `--dev-mode` on the CLI when making changes against LookML files or personal dev branches.
- Always return structured objects (dicts, lists, strings). Do not use `print()` statements.
