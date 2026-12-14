# `lkr`

A CLI for Looker with helpful tools

**Usage**:

```console
$ lkr [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--version`: Show the version and exit.
* `--client-id <str>`: [env var: LOOKERSDK_CLIENT_ID]
* `--client-secret <str>`: [env var: LOOKERSDK_CLIENT_SECRET]
* `--base-url <str>`: [env var: LOOKERSDK_BASE_URL]
* `--log-level <DEBUG|INFO|WARNING|ERROR|CRITICAL>`: [env var: LOG_LEVEL]
* `--quiet`
* `--force-oauth`
* `--dev`
* `--oauth-account <str>`: OAuth account to lookup in DB and use regardless of what&#x27;s active
* `--install-completion`: Install completion for the current shell.
* `--show-completion`: Show completion for the current shell, to copy it or customize the installation.
* `--help`: Show this message and exit.

**Commands**:

* `auth`: Authentication commands for LookML Repository
* `schema`: Generate and validate strongly-typed...
* `mcp`: Run the Looker schema &amp; query MCP server...
* `observability`
* `tools`
* `code-mode`: Discover Looker SDK methods/types offline...
* `parse`: Parse SQL and LookML into structured...

## `lkr auth`

Authentication commands for LookML Repository

**Usage**:

```console
$ lkr auth [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `add-access-token`: Mint an access token via API key and save...
* `login`: Login to Looker instance using OAuth2 or...
* `logout`: Logout and clear saved credentials
* `whoami`: Check current authentication
* `list`: List all authenticated Looker instances

### `lkr auth add-access-token`

Mint an access token via API key and save it to the database

**Usage**:

```console
$ lkr auth add-access-token [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

### `lkr auth login`

Login to Looker instance using OAuth2 or switch to an existing authenticated instance

**Usage**:

```console
$ lkr auth login [OPTIONS]
```

**Options**:

* `-I, --instance-name <str>`: Name of the Looker instance to login or switch to
* `-p, --port <int range>`: Port to run the local OAuth redirect web server on  [1&lt;=x&lt;=65535]
* `--no-browser, --remote`: Do not automatically open a local browser; copy the authorization code from https://www.lkr.dev/oauth/callback/
* `--help`: Show this message and exit.

### `lkr auth logout`

Logout and clear saved credentials

**Usage**:

```console
$ lkr auth logout [OPTIONS]
```

**Options**:

* `--instance-name <str>`: Name of the Looker instance to logout from. If not provided, logs out from all instances.
* `--all`: Logout from all instances
* `--help`: Show this message and exit.

### `lkr auth whoami`

Check current authentication

**Usage**:

```console
$ lkr auth whoami [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

### `lkr auth list`

List all authenticated Looker instances

**Usage**:

```console
$ lkr auth list [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `lkr schema`

Generate and validate strongly-typed Looker Explore query schemas

**Usage**:

```console
$ lkr schema [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `generate`: Generate a strongly-typed run_inline_query...
* `validate`: Validate a query (--query or --query-file)...
* `context`: Prune LookML Explores and fields into a...
* `eval`: Evaluate offline NL-to-Explore/field...

### `lkr schema generate`

Generate a strongly-typed run_inline_query JSON Schema for --model and --explore.

**Usage**:

```console
$ lkr schema generate [OPTIONS]
```

**Options**:

* `-m, --model <str>`: LookML model name  [required]
* `-e, --explore <str>`: LookML explore name  [required]
* `-f, --explore-file <path>`: Path to a local lookml_model_explore JSON file (e.g. tmp/order_items.json)
* `--compact`: Emit minified query-authoring projection (model, view, fields, filters, sorts, limit) instead of full JSON Schema
* `-o, --output <path>`: Optional file path to write the generated JSON schema
* `--help`: Show this message and exit.

### `lkr schema validate`

Validate a query (--query or --query-file) against an Explore schema.

**Usage**:

```console
$ lkr schema validate [OPTIONS]
```

**Options**:

* `-m, --model <str>`: LookML model name
* `-e, --explore <str>`: LookML explore name
* `-f, --explore-file <path>`: Path to a local lookml_model_explore JSON file (e.g. tmp/order_items.json)
* `--schema <str>`: Inline JSON schema string (optional; if omitted, generates schema from --model and --explore)
* `--schema-file <path>`: Path to a generated JSON schema file (optional; if omitted, generates schema from --model and --explore)
* `-q, --query <str>`: Inline query JSON string (either full run_inline_query payload or body WriteQuery)
* `--query-file <path>`: Path to a query JSON file (either full run_inline_query payload or body WriteQuery)
* `--help`: Show this message and exit.

### `lkr schema context`

Prune LookML Explores and fields into a compact local BM25 context catalog.

**Usage**:

```console
$ lkr schema context [OPTIONS]
```

**Options**:

* `-m, --model <str>`: LookML model name  [required]
* `--path <path>`: Path to local LookML repository directory
* `-f, --explore-file <path>`: Path to a local lookml-to-api JSON file
* `-p, --prompt <str>`: User analytics question for BM25 ranking
* `--top-explores <int>`: Number of top Explores to include  [default: 3]
* `--max-fields-per-view <int>`: Maximum dimensions/measures to include per view when --prompt is set  [default: 35]
* `--fail-on-collisions`: Exit non-zero if any semantic collision has severity &#x27;disambiguate&#x27;
* `--kc-project <str>`: GCP project ID for live Dataplex Universal Catalog searchEntries reranking
* `--kc-location <str>`: Dataplex location for --kc-project (default: global)  [default: global]
* `--kc-scope <str>`: Optional Dataplex searchEntries scope (e.g. projects/&lt;p&gt; or organizations/&lt;org&gt;)
* `--gcp-token <str>`: Explicit GCP OAuth access token for Dataplex (defaults to env/gcloud ADC)
* `--kc-file <path>`: Path to pre-fetched Knowledge Catalog entries JSON for deterministic offline reranking
* `--help`: Show this message and exit.

### `lkr schema eval`

Evaluate offline NL-to-Explore/field retrieval quality against golden cases.

**Usage**:

```console
$ lkr schema eval [OPTIONS]
```

**Options**:

* `--cases <path>`: Path to golden NL eval cases (.jsonl or .json)  [required]
* `-m, --model <str>`: Default LookML model name
* `--path <path>`: Path to local LookML repository directory
* `-f, --explore-file <path>`: Path to local lookml-to-api JSON file
* `--kc-file <path>`: Path to pre-fetched Knowledge Catalog JSON file
* `--top-explores <int>`: Number of top Explores returned per case  [default: 3]
* `--max-fields-per-view <int>`: Maximum dimensions/measures per view per case  [default: 35]
* `--runner-cmd <str>`: Optional external command receiving {case, context} JSON on stdin and returning Looker query JSON on stdout
* `--min-explore-recall <float>`: Fail CI if Explore Recall@K falls below threshold
* `--min-field-recall <float>`: Fail CI if Field Recall falls below threshold
* `--min-top1-accuracy <float>`: Fail CI if Explore Top-1 Accuracy falls below threshold
* `--min-disambiguation-accuracy <float>`: Fail CI if Disambiguation Accuracy falls below threshold
* `--format <text|json>`: Output format: text or json  [default: text]
* `--help`: Show this message and exit.

## `lkr mcp`

Run the Looker schema &amp; query MCP server (stdio or streamable-http)

**Usage**:

```console
$ lkr mcp [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `run`: Start the Looker schema &amp; query MCP server.

### `lkr mcp run`

Start the Looker schema &amp; query MCP server.

**Usage**:

```console
$ lkr mcp run [OPTIONS]
```

**Options**:

* `--transport <stdio|streamable-http>`: MCP transport protocol (stdio or streamable-http)  [default: stdio]
* `--host <str>`: Bind host for streamable-http transport  [default: 127.0.0.1]
* `--port <int>`: Bind port for streamable-http transport  [default: 8000]
* `--debug`: Enable debug logging on stderr
* `--help`: Show this message and exit.

## `lkr observability`

**Usage**:

```console
$ lkr observability [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `embed`: Start the observability FastAPI server.

### `lkr observability embed`

Start the observability FastAPI server.

**Usage**:

```console
$ lkr observability embed [OPTIONS]
```

**Options**:

* `--host <str>`: Host to bind to  [env var: HOST; default: 0.0.0.0]
* `--port <int>`: Port to bind to  [env var: PORT; default: 8080]
* `--timeout <int>`: Timeout for the health check  [env var: TIMEOUT; default: 120]
* `--event-prefix <str>`: Event prefix  [env var: EVENT_PREFIX; default: lkr-observability]
* `--help`: Show this message and exit.

## `lkr tools`

**Usage**:

```console
$ lkr tools [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `user-attribute-updater`
* `schedule-download-deprecation`: Build a table of users and their...
* `lookml`: LookML synchronization and deployment tools
* `agents`: Conversational Analytics and Gemini...
* `meep`: Multi-Explore Experience Pattern (MEEP)...

### `lkr tools user-attribute-updater`

**Usage**:

```console
$ lkr tools user-attribute-updater [OPTIONS]
```

**Options**:

* `--host <str>`: [env var: HOST; default: 0.0.0.0]
* `--port <int>`: [env var: PORT; default: 8080]
* `--help`: Show this message and exit.

### `lkr tools schedule-download-deprecation`

Build a table of users and their scheduling/downloading permissions per model.

**Usage**:

```console
$ lkr tools schedule-download-deprecation [OPTIONS]
```

**Options**:

* `--limit <int>`: Search batch size  [default: 500]
* `--model-offset <int>`: Offset for model columns  [default: 0]
* `--csv`: Output as CSV instead of a table
* `--csv-file-name <str>`: Name for the output CSV file (without extension)  [default: schedule_download_deprecation]
* `--unfiltered`: Show all rows, including those with no missing permissions
* `--email`: Use Email instead of Name
* `--help`: Show this message and exit.

### `lkr tools lookml`

LookML synchronization and deployment tools

**Usage**:

```console
$ lkr tools lookml [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `push`: Push local files to Looker, removing files...
* `pull`: Pull remote files from Looker to local...
* `deploy`: Commit dev workspace and deploy Looker...
* `create`: Create or update LookML views remotely on...

#### `lkr tools lookml push`

Push local files to Looker, removing files on the instance that aren&#x27;t being pushed.
If --file / -f is specified (or folder_name is a file), only that single file is pushed without deleting remote orphans.

**Usage**:

```console
$ lkr tools lookml push [OPTIONS] {folder_name}
```

**Arguments**:

* `folder_name`: Local folder name / Looker project ID to push  [required]

**Options**:

* `--project-id, --project <str>`: Looker project ID to push to (if different from folder name)
* `-f, --file <str>`: Single file relative path (or absolute path) to push
* `--deploy`: Commit and deploy to production after push
* `--reset / --no-reset`: Reset developer workspace to production before pushing  [default: reset]
* `--message <str>`: Commit message when deploying  [default: push from lkr cli]
* `--sync-hidden, --include-hidden, --sync-dot-directories`: Enable syncing of hidden dot-directories (e.g. .agents/, .github/)
* `--only-changed`: Only upload files whose content changed since the last pull/push
* `--create-project / --no-create-project`: Create Looker project and initialize bare Git repo if it does not exist  [default: no-create-project]
* `--help`: Show this message and exit.

#### `lkr tools lookml pull`

Pull remote files from Looker to local disk, removing local files that aren&#x27;t on the instance.
If --file / -f is specified, only that single file is pulled without deleting local orphans.

**Usage**:

```console
$ lkr tools lookml pull [OPTIONS] {folder_name}
```

**Arguments**:

* `folder_name`: Local folder name / Looker project ID to pull into  [required]

**Options**:

* `--project-id, --project <str>`: Looker project ID to pull from (if different from folder name)
* `-f, --file <str>`: Single file relative path to pull from Looker
* `--deploy`: Commit and deploy to production on Looker after pull
* `--message <str>`: Commit message when deploying  [default: pull from lkr cli then commit and deploy]
* `--sync-hidden, --include-hidden, --sync-dot-directories`: Enable syncing of hidden dot-directories (e.g. .agents/, .github/)
* `--help`: Show this message and exit.

#### `lkr tools lookml deploy`

Commit dev workspace and deploy Looker project to production.

**Usage**:

```console
$ lkr tools lookml deploy [OPTIONS] [folder_name]
```

**Arguments**:

* `folder_name`: Local folder name / Looker project ID to deploy

**Options**:

* `--project-id, --project <str>`: Looker project ID to deploy (if folder_name not specified)
* `--message <str>`: Commit message  [default: commit and deploy from lkr cli]
* `--help`: Show this message and exit.

#### `lkr tools lookml create`

Create or update LookML views remotely on the Looker instance from database tables.
Does not pull or write files to local disk unless --out-dir / -o is provided.

**Usage**:

```console
$ lkr tools lookml create [OPTIONS]
```

**Options**:

* `-p, --project-id, --project <str>`: Looker project ID  [required]
* `-c, --connection <str>`: Looker database connection name  [required]
* `--model <str>`: LookML model name (defaults to project ID)
* `-d, --dataset <str>`: Optional database/catalog (GCP project ID for BigQuery) for views/{dataset}/{schema} folder path
* `-s, --schema <str>`: Database schema / BigQuery dataset name
* `-t, --table <str>`: Table name to create or update LookML view for
* `-m, --match <str>`: Wildcard pattern to match schemas and tables (e.g. &#x27;raw.*&#x27;, &#x27;*.orders*&#x27;)
* `--folder <str>`: Target folder in Looker project for generated views
* `--branch-prefix <str>`: Branch prefix for Looker dev branch and PRs  [default: lkr-sync/]
* `--deploy / --no-deploy`: Deploy changes to production, falling back to a GitHub PR if required  [default: deploy]
* `--create-pr`: Open a GitHub PR instead of deploying directly to production
* `--allow-update-without-header`: Allow overwriting existing .view.lkml files even if they lack the # AUTOGENERATED header
* `--bq-security / --no-bq-security`: Mirror BigQuery ACLs, Table IAM, Row Access Policies, Policy Tags, and Dynamic Masking into LookML and Looker User Attributes  [default: no-bq-security]
* `--gcp-token <str>`: GCP OAuth Bearer token for BigQuery/Data Catalog ACL discovery (defaults to GCP_ACCESS_TOKEN or ADC)  [env var: GCP_ACCESS_TOKEN, GOOGLE_OAUTH_ACCESS_TOKEN]
* `--github-token <str>`: GitHub personal access token for opening PRs (defaults to GITHUB_TOKEN or GH_TOKEN)  [env var: GITHUB_TOKEN, GH_TOKEN]
* `--event-json <str>`: Cloud Logging BigQueryAuditMetadata or webhook event JSON payload
* `--create-project / --no-create-project`: Create Looker project and initialize bare Git repo if it does not exist  [default: no-create-project]
* `--reset / --no-reset`: Reset developer workspace to production before generating views  [default: reset]
* `--branch / --no-branch`: Create and switch to a timestamped Git branch before generating views  [default: branch]
* `-o, --out-dir <str>`: Optional local directory to pull/write generated LookML files into (by default create only generates files remotely on Looker)
* `--host <str>`: Host interface to bind the HTTP webhook listener to  [env var: HOST; default: 0.0.0.0]
* `--port <int>`: Run as an HTTP webhook listener on the specified port  [env var: PORT]
* `--webhook-secret <str>`: Shared secret required in X-Webhook-Secret header when --port is set  [env var: LKR_WEBHOOK_SECRET]
* `--help`: Show this message and exit.

### `lkr tools agents`

Conversational Analytics and Gemini Enterprise agent tools

**Usage**:

```console
$ lkr tools agents [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `publish`: Publish a Looker CA agent to a Gemini...
* `delete`: Unpublish/delete a Looker CA agent from...
* `list`: List and deduplicate published agents...
* `card`: Generate and save an A2A 0.3.0 Agent Card...

#### `lkr tools agents publish`

Publish a Looker CA agent to a Gemini Enterprise app and record it in Looker Artifacts.

**Usage**:

```console
$ lkr tools agents publish [OPTIONS] {agent_id}
```

**Arguments**:

* `agent_id`: Looker Conversational Analytics Agent ID (GUID)  [required]

**Options**:

* `-p, --project-number <str>`: Google Cloud Project Number for Gemini Enterprise  [env var: GE_GCP_PROJECT_NUMBER]
* `-l, --location <str>`: Google Cloud Location for Gemini Enterprise (e.g., global, us, eu)  [env var: GE_GCP_LOCATION]
* `-e, --engine-id <str>`: Gemini Enterprise Engine / App ID  [env var: GE_ENGINE_ID]
* `--validate / --no-validate`: Validate Gemini Enterprise metadata before publishing  [default: no-validate]
* `--help`: Show this message and exit.

#### `lkr tools agents delete`

Unpublish/delete a Looker CA agent from Gemini Enterprise and update its Looker Artifact.

For secondary/multi-app Gemini Enterprise targets, pass `--gcp-token $(gcloud auth print-access-token)`.

**Usage**:

```console
$ lkr tools agents delete [OPTIONS] {agent_id}
```

**Arguments**:

* `agent_id`: Looker Conversational Analytics Agent ID (GUID)  [required]

**Options**:

* `-p, --project-number <str>`: Target Gemini Enterprise GCP Project Number (for multi-app unpublish)  [env var: GE_GCP_PROJECT_NUMBER]
* `-e, --engine-id <str>`: Target Gemini Enterprise Engine / App ID (for multi-app unpublish)  [env var: GE_ENGINE_ID]
* `--platform-agent-id <str>`: Full Discovery Engine agent resource name to delete directly
* `--gcp-token <str>`: GCP OAuth access token, e.g. --gcp-token $(gcloud auth print-access-token)  [env var: GCP_ACCESS_TOKEN]
* `--help`: Show this message and exit.

#### `lkr tools agents list`

List and deduplicate published agents across Looker and Gemini Enterprise.

To also scan Gemini Enterprise Discovery Engine across locations (global, us, eu),
pass `--project-number`, `--engine-id`, and `--gcp-token $(gcloud auth print-access-token)`.

**Usage**:

```console
$ lkr tools agents list [OPTIONS]
```

**Options**:

* `-p, --project-number <str>`: GCP Project Number to enable Discovery Engine search  [env var: GE_GCP_PROJECT_NUMBER]
* `-e, --engine-id <str>`: Comma-separated Gemini Enterprise Engine ID(s) for Discovery Engine search  [env var: GE_ENGINE_ID]
* `--gcp-token <str>`: GCP OAuth access token, e.g. --gcp-token $(gcloud auth print-access-token)  [env var: GCP_ACCESS_TOKEN]
* `--looker-api`: Scan all Looker agents sequentially via Looker API (paced at 10 req/min) when --gcp-token is omitted
* `--update-artifact / --no-update-artifact`: Sync discovered publication states (including Gemini UI deletions) back to the Looker artifact store  [default: update-artifact]
* `--json`: Output deduplicated agent publications as JSON
* `--help`: Show this message and exit.

#### `lkr tools agents card`

Generate and save an A2A 0.3.0 Agent Card JSON for a Looker CA agent.

**Usage**:

```console
$ lkr tools agents card [OPTIONS] {agent_id}
```

**Arguments**:

* `agent_id`: Looker Conversational Analytics Agent ID (GUID)  [required]

**Options**:

* `-o, --output <path>`: Output file path (&#x27;-&#x27; for stdout)
* `--offline`: Skip Looker API call
* `--name <str>`: Override card name
* `--description <str>`: Override card description
* `--auth <oauth2|bearer>`: Security scheme  [default: oauth2]
* `--skills-file <str>`: Local path or Looker project path (with --project-id) to JSON skill(s)
* `--project-id <str>`: Looker project ID to read --skills-file from
* `--help`: Show this message and exit.

### `lkr tools meep`

Multi-Explore Experience Pattern (MEEP) single-Explore LookML generator

**Usage**:

```console
$ lkr tools meep [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `generate`: Compile MEEP-tagged source LookML explores...

#### `lkr tools meep generate`

Compile MEEP-tagged source LookML explores into a single multi-fact `.explore.lkml` file.

**Usage**:

```console
$ lkr tools meep generate [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to local LookML project directory (source LookML)  [default: .]
* `-m, --model <str>`: Source LookML model name (auto-detected if only one model exists)
* `-e, --explore <str>`: Optional subset of source explores to include (repeatable)
* `--explore-name <str>`: Generated MEEP explore name (default: meep_&lt;model&gt;)
* `-d, --dialect <bigquery_standard_sql|snowflake|databricks|postgres|alloydb|mssql>`: Target SQL dialect (required unless --dialect-from-connection is set). Need another dialect? Open an issue at https://github.com/lkrdev/cli/issues/new
* `--dialect-from-connection <str>`: Look up target SQL dialect from a Looker connection name (maps e.g. alloydb -&gt; postgres)
* `-o, --output <str>`: Output folder or file path (always enforces `.explore.lkml` suffix; writes to stdout if omitted)
* `--strict`: Fail if any MEEP validation warnings are detected
* `--check`: CI drift mode: fail if --output differs from freshly generated LookML
* `--single-line-sql`: Collapse join/dimension SQL+Liquid blocks to one line and trim blank-line Liquid runs in CTEs
* `--manifest <path>`: Optional manifest.lkml path for offline constant resolution
* `-C, --constant <str>`: Offline constant override KEY=VALUE (repeatable)
* `--help`: Show this message and exit.

## `lkr code-mode`

Discover Looker SDK methods/types offline and run Python in the Monty sandbox.


Examples:
  lkr code-mode help &quot;*dashboard*&quot;
  lkr code-mode help run_lookml_test
  lkr code-mode search board_item
  lkr code-mode type WriteQuery
  lkr code-mode sandbox --code=&quot;return me()&quot;

**Usage**:

```console
$ lkr code-mode [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `sandbox`: Execute Python code or a script file in...
* `help`: Search SDK methods or show detailed...
* `search`: Search SDK methods and types and return...
* `type`: Inspect fields and types of Looker SDK...
* `run`: Start the Code Mode MCP server over stdio...

### `lkr code-mode sandbox`

Execute Python code or a script file in the Monty sandbox.


Examples:
  lkr code-mode sandbox --code=&quot;return me()&quot;
  lkr --dev code-mode sandbox --file=script.py --var project_id=my_proj

**Usage**:

```console
$ lkr code-mode sandbox [OPTIONS]
```

**Options**:

* `-c, --code <str>`: Execute Python code directly in the sandbox
* `-f, --file <str>`: Execute Python code from a file in the sandbox
* `--allow-update-session`: Allow calling update_session inside code-mode
* `--allow-login-user`: Allow calling login_user/logout (sudo) inside code-mode in memory without writing auth.db
* `--login-user-id <str>`: Sudo/impersonate this Looker user ID in memory before executing code (login_user)
* `-v, --var <str>`: Inject variable as key=value pair (e.g. -v project=my_project)
* `--help`: Show this message and exit.

### `lkr code-mode help`

Search SDK methods or show detailed signature/docstring if an exact method or type name is given.


Examples:
  lkr code-mode help                   # Show Code Mode overview &amp; recipes
  lkr code-mode help &quot;*dashboard*&quot;     # Wildcard search across methods &amp; types
  lkr code-mode help run_lookml_test   # Exact signature, docstring &amp; return type

**Usage**:

```console
$ lkr code-mode help [OPTIONS] [PATTERN_OR_METHOD]
```

**Arguments**:

* `[PATTERN_OR_METHOD]`: Search pattern (e.g. &#x27;*dashboard*&#x27;) or exact method/type name (e.g. &#x27;run_lookml_test&#x27;, &#x27;WriteQuery&#x27;).

**Options**:

* `--help`: Show this message and exit.

### `lkr code-mode search`

Search SDK methods and types and return full signatures and docstrings.


Examples:
  lkr code-mode search board_item
  lkr code-mode search &quot;*lookml_test*&quot;

**Usage**:

```console
$ lkr code-mode search [OPTIONS] {pattern}
```

**Arguments**:

* `pattern`: Search pattern for SDK methods and types (supports * and ? wildcards).  [required]

**Options**:

* `--help`: Show this message and exit.

### `lkr code-mode type`

Inspect fields and types of Looker SDK models.


Examples:
  lkr code-mode type WriteQuery
  lkr code-mode type LookmlTestResult

**Usage**:

```console
$ lkr code-mode type [OPTIONS] {type_name}
```

**Arguments**:

* `type_name`: Looker SDK model/type name to inspect (e.g. Dashboard, WriteQuery).  [required]

**Options**:

* `--help`: Show this message and exit.

### `lkr code-mode run`

Start the Code Mode MCP server over stdio or streamable-http.

**Usage**:

```console
$ lkr code-mode run [OPTIONS]
```

**Options**:

* `--transport <stdio|streamable-http>`: MCP transport protocol (stdio or streamable-http)  [default: stdio]
* `--host <str>`: Bind host for streamable-http transport  [default: 127.0.0.1]
* `--port <int>`: Bind port for streamable-http transport  [default: 8000]
* `--debug`: Enable debug logging on stderr
* `--help`: Show this message and exit.

## `lkr parse`

Parse SQL and LookML into structured components

**Usage**:

```console
$ lkr parse [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `sql`: Parse semicolon-delimited SQL queries from...
* `sql-group`: Parse and group SQL queries by structural...
* `sql-lookml-compare`: Compare and map SQL queries (--sql /...
* `lookml-to-api`: Generate Looker API all_lookml_models and...
* `lookml-to-links`: Build Knowledge-Catalog-ready entities and...
* `curation-meta`: Extract LookML field curation candidates...
* `lookml-database-compare`: Compile explore SQL and validate tables...
* `lookml`: Parse LookML from --path, --file, or...

### `lkr parse sql`

Parse semicolon-delimited SQL queries from --sql or --file into structured JSON.

**Usage**:

```console
$ lkr parse sql [OPTIONS]
```

**Options**:

* `-s, --sql <str>`: Inline SQL string (semicolon-delimited)
* `-f, --file <path>`: Path to SQL file (semicolon-delimited)
* `-o, --output <path>`: Optional output .json file path
* `-d, --dialect <str>`: Optional SQLGlot dialect (e.g. bigquery, snowflake)
* `--help`: Show this message and exit.

### `lkr parse sql-group`

Parse and group SQL queries by structural similarity, summing frequency and scoring complexity.

**Usage**:

```console
$ lkr parse sql-group [OPTIONS]
```

**Options**:

* `-s, --sql <str>`: Inline SQL string (semicolon-delimited)
* `-f, --file <path>`: Path to SQL file (.sql), JSON (.json), or JSONL (.jsonl) file
* `-p, --path <path>`: Path to directory of .sql files
* `-t, --threshold <float range>`: Minimum similarity threshold (0.0 to 1.0) to group queries  [default: 0.7; 0.0&lt;=x&lt;=1.0]
* `-o, --output <path>`: Optional output .json file path
* `-d, --dialect <str>`: Optional SQLGlot dialect (e.g. bigquery, snowflake)
* `--sql-db <str>`: Default database/project for unqualified SQL tables  [env var: LKR_SQL_DB]
* `--sql-schema <str>`: Default schema/dataset for unqualified SQL tables  [env var: LKR_SQL_SCHEMA]
* `--help`: Show this message and exit.

### `lkr parse sql-lookml-compare`

Compare and map SQL queries (--sql / --sql-file) to LookML views and fields (--path / --lookml-file / --lookml) with file and line numbers.

**Usage**:

```console
$ lkr parse sql-lookml-compare [OPTIONS]
```

**Options**:

* `-s, --sql <str>`: Inline SQL string (semicolon-delimited)
* `--sql-file <path>`: Path to SQL file (semicolon-delimited)
* `-p, --path <path>`: Path to a LookML directory
* `-f, --lookml-file <path>`: Path to a LookML file
* `-l, --lookml <str>`: Inline LookML string
* `-d, --dialect <str>`: Optional SQLGlot dialect (e.g. bigquery, snowflake)
* `-o, --output <path>`: Optional output .json file path
* `--describe`: Include high-level property documentation (_doc) in output JSON
* `--sql-db <str>`: Default database/project for unqualified SQL tables  [env var: LKR_SQL_DB]
* `--sql-schema <str>`: Default schema/dataset for unqualified SQL tables  [env var: LKR_SQL_SCHEMA]
* `--lkml-conn <str>`: Looker connection name override for LookML views  [env var: LKR_LKML_CONN]
* `--lkml-db <str>`: Database/project override for LookML views  [env var: LKR_LKML_DB]
* `--lkml-schema <str>`: Schema/dataset override for LookML views  [env var: LKR_LKML_SCHEMA]
* `--offline`: Skip live Looker connection and column metadata lookups
* `--compact`: Omit duplicate per-field cross-references, 0-indexed positions, and empty defaults
* `--check`: Exit non-zero on missing Quick Start match, target Explore fan/chasm traps, missing aggregate measures, or incomplete Bronze foundation
* `--data-file <path>`: Optional workflow data.json or inline_queries.json to verify Quick Start alignment against inline_query
* `--base-path <path>`: Optional baseline LookML directory to identify newly added Bronze views in --check
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `--help`: Show this message and exit.

### `lkr parse lookml-to-api`

Generate Looker API all_lookml_models and lookml_model_explore responses from LookML.

**Usage**:

```console
$ lkr parse lookml-to-api [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to a LookML directory
* `-f, --file <path>`: Path to a LookML file
* `-l, --lookml <str>`: Inline LookML string
* `-m, --model <str>`: Optional LookML model name filter
* `-e, --explore <str>`: Optional LookML explore name filter
* `--exclude-hidden`: Exclude hidden explores and hidden fields from output
* `--validate`: Fail with non-zero exit code on field/dimension_group name collisions, alias collisions, duplicate field logic, SCD2 *_id vs *_sk PK mismatches, cross-view/NDT ratio dimensions, unknown value_format_name, &#x27;* 100&#x27; paired with literal &#x27;%&#x27; value_format, raw percentile/stddev/variance SQL in type: number measures, or raw SQL table names in derived_table.sql
* `--base-path <path>`: Baseline LookML directory; --validate ignores pre-existing errors present in --base-path
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `-o, --output <path>`: Optional output .json file path
* `--help`: Show this message and exit.

### `lkr parse lookml-to-links`

Build Knowledge-Catalog-ready entities and direct links from LookML explores via lookml-to-api or the Looker API.

**Usage**:

```console
$ lkr parse lookml-to-links [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to a LookML directory
* `-f, --file <path>`: Path to a LookML file
* `-l, --lookml <str>`: Inline LookML string
* `--api-json <str>`: Path to JSON output from &#x27;lkr parse lookml-to-api&#x27; (or &#x27;-&#x27; for stdin)
* `--from-looker`: Fetch compiled explores directly from the authenticated Looker API (honors global --dev)
* `-m, --model <str>`: Optional LookML model name filter
* `-e, --explore <str>`: Optional LookML explore name filter
* `--tag-prefix <str>`: Tag prefix for N-layer groupings/glossaries (repeatable; default: grouping:, glossary:, concept:)
* `--time-tag-prefix <str>`: Tag prefix on measures linking to a date/time field (default: time:)  [default: time:]
* `--no-direct-links`: Omit direct field-to-field links (filtered_measure, similar_measure, equivalent_measure, grouping_peer, dimension_group, sql_depends_on)
* `--include-link-type <str>`: Include only specified link_type(s) (repeatable)
* `--exclude-link-type <str>`: Exclude specified link_type(s) (repeatable)
* `--include-data-dictionary`: Include relative Looker Data Dictionary URLs on explores and fields
* `--data-dictionary-id <str>`: Looker Data Dictionary extension ID (default: marketplace_extension_data_dictionary::data-dictionary)  [default: marketplace_extension_data_dictionary::data-dictionary]
* `--project-name <str>`: Optional LookML project name override for /projects/&lt;name&gt;/files/... links
* `--exclude-hidden`: Exclude hidden explores and hidden fields from output
* `--format <json|html>`: Output format: json (default) or self-contained zero-dependency html grouping map  [default: json]
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `-o, --output <path>`: Optional output file path (.json or .html)
* `--help`: Show this message and exit.

### `lkr parse curation-meta`

Extract LookML field curation candidates and Monty sandbox inputs offline.

**Usage**:

```console
$ lkr parse curation-meta [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to a LookML directory
* `-f, --file <path>`: Path to a LookML file
* `-l, --lookml <str>`: Inline LookML string
* `--api-json <str>`: Path to JSON output from &#x27;lkr parse lookml-to-api&#x27; (or &#x27;-&#x27; for stdin)
* `-m, --model <str>`: Optional LookML model name filter
* `-e, --explore <str>`: Optional LookML explore name filter
* `-v, --view <str>`: Optional LookML view name filter
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `-o, --output <path>`: Optional output .json file path
* `--help`: Show this message and exit.

### `lkr parse lookml-database-compare`

Compile explore SQL and validate tables and columns against the database.

Complements Looker&#x27;s CI/CD and `spectacles` SQL Validator: while SQL validators
verify that LookML fields generate runnable SQL across transformations, this
command checks bidirectional schema coverage—verifying both that all database
tables and columns are modeled in LookML (`unmodeled_in_lookml`) and that LookML
references exist in the database (`missing_in_database`).

**Usage**:

```console
$ lkr parse lookml-database-compare [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to a LookML directory
* `-f, --lookml-file <path>`: Path to a LookML file
* `-l, --lookml <str>`: Inline LookML string
* `-m, --model <str>`: Filter to one or more LookML models (repeatable)
* `-e, --explore <str>`: Filter to one or more LookML explores (repeatable)
* `-c, --columns`: Include physical columns referenced on each table
* `--validate`: Compare compiled LookML tables against the database schema
* `--validate-columns`: Validate compiled tables and columns against the database schema
* `--db-schema-file <path>`: Path to JSON file containing database schema for offline validation
* `--format <console|json|txt>`: Output format: console, json, txt  [default: console]
* `-o, --output <path>`: Optional output file path
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `--help`: Show this message and exit.

### `lkr parse lookml`

Parse LookML from --path, --file, or --lookml with extensions/refinements and positions.

**Usage**:

```console
$ lkr parse lookml [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `-p, --path <path>`: Path to a LookML directory
* `-f, --file <path>`: Path to a LookML file
* `-l, --lookml <str>`: Inline LookML string
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `-o, --output <path>`: Optional output .json file path
* `--help`: Show this message and exit.

**Commands**:

* `user-attributes`: Extract all user attributes referenced in...
* `snapshot`: Jest-style LookML snapshot testing to...
* `translations`: Detect missing and bypassed locale strings...

#### `lkr parse lookml user-attributes`

Extract all user attributes referenced in a LookML project, LookML dashboards (.dashboard.lookml), or JSON dashboard filters with optional instance validation.

**Usage**:

```console
$ lkr parse lookml user-attributes [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to a LookML directory (defaults to &#x27;.&#x27; when no other input is specified)
* `-f, --file <path>`: Path to a LookML or LookML dashboard (.dashboard.lookml) file
* `-l, --lookml <str>`: Inline LookML string
* `--dashboard-file <path>`: Path to a JSON file containing a Looker DashboardFilter object, a Dashboard object with dashboard_filters/dashboard_elements (e.g. looker-cli export), or a JSON array of DashboardFilter/Dashboard objects
* `--dashboard-json, --dashboard-filters <str>`: Inline JSON string containing a DashboardFilter object, a Dashboard object with dashboard_filters/dashboard_elements, or a JSON array of DashboardFilter/Dashboard objects
* `-o, --output <path>`: Optional output file path
* `--validate`: Validate user attributes against Looker instance
* `--format <str>`: Output format (text or json)  [default: text]
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `--help`: Show this message and exit.

#### `lkr parse lookml snapshot`

Jest-style LookML snapshot testing to guard tests, access controls, measure labels, connections, and manifest changes.

**Usage**:

```console
$ lkr parse lookml snapshot [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to LookML directory to snapshot  [required]
* `-u, --update`: Update snapshots in place with received data
* `--ci`: CI mode: fail on missing or mismatched snapshots without writing
* `--only <str>`: Comma-separated list of objects to snapshot (tests, access, measures, connections, manifest)
* `-m, --model <str>`: Optional model name filter for snapshot
* `--format <console|json>`: Output format: console or json  [default: console]
* `-o, --output <path>`: Optional output file path
* `--allow-additions`: Pass on additive snapshot changes; fail only on material modifications or removals
* `--base-path <path>`: Optional base LookML or snapshot directory to compare against instead of &lt;path&gt;/__snapshots__
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `--help`: Show this message and exit.

#### `lkr parse lookml translations`

Detect missing and bypassed locale strings across LookML models, explores, views, and fields.

**Usage**:

```console
$ lkr parse lookml translations [OPTIONS]
```

**Options**:

* `-p, --path <path>`: Path to a LookML directory  [required]
* `-l, --locale <str>`: Optional specific locale to evaluate
* `-o, --output <path>`: Optional output file path
* `--format <str>`: Output format: console, json, or text  [default: console]
* `--strict`: Exit non-zero if missing or bypassed translations or missing labels are detected
* `--validate`: Alias for --strict
* `--manifest <path>`: Optional path to a manifest.lkml file for constant resolution
* `-C, --constant <str>`: Constant override in KEY=VALUE format (repeatable)
* `--help`: Show this message and exit.
