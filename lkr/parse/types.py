from pydantic import BaseModel, ConfigDict, Field

from lkr.parse.sql import JoinSpec, ParsedQuery


# LookML to API models
class ApiLookmlModelNavExplore(BaseModel):
    description: str | None = None
    label: str | None = None
    hidden: bool = False
    group_label: str | None = None
    name: str


class ApiLookmlModel(BaseModel):
    has_content: bool = False
    label: str | None = None
    name: str
    project_name: str | None = None
    unlimited_db_connections: bool = False
    allowed_db_connection_names: list[str] = Field(default_factory=list)
    explores: list[ApiLookmlModelNavExplore] = Field(default_factory=list)


class ApiLookmlModelExploreFieldTimeInterval(BaseModel):
    name: str
    count: int


class ApiLookmlModelExploreFieldEnumeration(BaseModel):
    label: str
    value: str


class ApiLookmlModelExploreFieldSqlCase(BaseModel):
    value: str
    condition: str


class ApiLookmlModelExploreFieldMeasureFilters(BaseModel):
    field: str
    condition: str


class ApiLookmlModelExploreFieldMapLayer(BaseModel):
    extents_json_url: str | None = None
    feature_key: str | None = None
    format: str | None = None
    max_zoom_level: int | None = None
    min_zoom_level: int | None = None
    name: str | None = None
    projection: str | None = None
    property_key: str | None = None
    property_label_key: str | None = None
    url: str | None = None


class ApiLookmlModelExploreField(BaseModel):
    align: str = "left"
    available_custom_timeframes: list[str] | None = None
    can_filter: bool = True
    category: str
    default_filter_value: str | None = None
    description: str | None = ""
    enumerations: list[ApiLookmlModelExploreFieldEnumeration] | None = None
    field_group_label: str | None = None
    fill_style: str | None = None
    fiscal_month_offset: int = 0
    has_allowed_values: bool = False
    hidden: bool = False
    is_filter: bool = False
    is_numeric: bool = False
    label: str
    label_from_parameter: str | None = None
    label_short: str
    map_layer: ApiLookmlModelExploreFieldMapLayer | None = None
    name: str
    strict_value_format: bool = False
    requires_refresh_on_sort: bool = False
    sortable: bool = True
    suggestions: list[str] | None = None
    synonyms: list[str] | None = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    type: str
    user_attribute_filter_types: list[str] = Field(default_factory=list)
    value_format: str | None = None
    value_format_name: str | None = None
    view: str
    view_label: str
    dynamic: bool = False
    week_start_day: str = "monday"
    original_view: str
    dimension_group: str | None = None
    error: str | None = None
    field_group_variant: str | None = None
    measure: bool = False
    parameter: bool = False
    primary_key: bool = False
    project_name: str | None = None
    scope: str
    suggest_dimension: str | None = None
    suggest_explore: str | None = None
    suggestable: bool = False
    liquid_expression: str | None = None
    lookml_expression: str | None = None
    is_fiscal: bool = False
    is_timeframe: bool = False
    can_time_filter: bool = False
    time_interval: ApiLookmlModelExploreFieldTimeInterval | None = None
    lookml_link: str | None = None
    period_over_period_params: dict[str, object] | None = None
    permanent: bool | None = None
    source_file: str | None = None
    source_file_path: str | None = None
    sql: str | None = None
    sql_case: list[ApiLookmlModelExploreFieldSqlCase] | None = None
    sql_distinct_key: str | None = None
    required_joins: list[str] | None = None
    required_fields: list[str] | None = None
    filters: list[ApiLookmlModelExploreFieldMeasureFilters] | None = None


class ApiLookmlModelExploreFieldset(BaseModel):
    dimensions: list[ApiLookmlModelExploreField] = Field(default_factory=list)
    measures: list[ApiLookmlModelExploreField] = Field(default_factory=list)
    filters: list[ApiLookmlModelExploreField] = Field(default_factory=list)
    parameters: list[ApiLookmlModelExploreField] = Field(default_factory=list)


class ApiLookmlModelExploreAlias(BaseModel):
    name: str
    value: str


class ApiLookmlModelExploreSet(BaseModel):
    name: str
    value: list[str] = Field(default_factory=list)


class ApiLookmlModelExploreJoins(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    dependent_fields: list[str] = Field(default_factory=list)
    fields: list[str] | None = None
    foreign_key: str | None = None
    from_: str | None = Field(default=None, alias="from", serialization_alias="from")
    outer_only: bool | None = None
    relationship: str = ""
    required_joins: list[str] | None = None
    sql: str | None = None
    sql_foreign_key: str | None = None
    sql_on: str | None = None
    sql_table_name: str | None = None
    sql_where: str | None = None
    type: str | None = None
    view_label: str | None = None
    name: str


class ApiLookmlModelExploreTurtleLook(BaseModel):
    dimensions: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    pivots: list[str] = Field(default_factory=list)
    filters: dict[str, str] = Field(default_factory=dict)
    limit: int | str | None = None
    sorts: list[dict[str, object]] = Field(default_factory=list)
    name: str
    label: str
    label_short: str
    can_turtle: bool = False
    type: str = "query"
    description: str | None = None
    lookml_link: str | None = None


class ApiLookmlModelExplore(BaseModel):
    id: str
    name: str
    description: str | None = None
    scopes: list[str] = Field(default_factory=list)
    connection_name: str | None = None
    null_sort_treatment: str | None = "low"
    files: list[str] = Field(default_factory=list)
    source_file: str | None = None
    model_name: str
    view_name: str
    hidden: bool = False
    sql_always_where: str | None = None
    sql_table_name: str | None = None
    explore_sql_table_name: str | None = None
    access_filters: list[dict[str, object]] = Field(default_factory=list)
    aliases: list[ApiLookmlModelExploreAlias] = Field(default_factory=list)
    always_filter: list[dict[str, str]] = Field(default_factory=list)
    conditionally_filter: list[dict[str, str]] = Field(default_factory=list)
    index_fields: list[str] = Field(default_factory=list)
    sets: list[ApiLookmlModelExploreSet] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    errors: list[dict[str, object]] | None = None
    fields: ApiLookmlModelExploreFieldset = Field(
        default_factory=ApiLookmlModelExploreFieldset
    )
    joins: list[ApiLookmlModelExploreJoins] = Field(default_factory=list)
    group_label: str | None = None
    always_join: list[str] = Field(default_factory=list)
    label: str | None = None
    project_name: str | None = None
    title: str | None = None
    lookml_link: str | None = None
    access_filter_fields: list[str] = Field(default_factory=list)
    turtle_looks: list[ApiLookmlModelExploreTurtleLook] = Field(default_factory=list)


class LookmlToApiResult(BaseModel):
    all_lookml_models: list[ApiLookmlModel] = Field(default_factory=list)
    lookml_model_explores: dict[str, ApiLookmlModelExplore] = Field(
        default_factory=dict
    )


# SQL to LookML comparison models
class LookmlSourceLocation(BaseModel):
    file: str
    line: int
    end_line: int
    position: list[int]


class LookmlExploreFieldMatch(BaseModel):
    model_name: str
    explore_name: str
    field: str
    view_alias: str
    view_name: str
    join_name: str | None = None
    file: str
    line: int
    end_line: int
    position: list[int]
    join_location: LookmlSourceLocation | None = None


class LookmlTestMatch(BaseModel):
    model_name: str
    test_name: str
    explore_name: str
    field: str
    file: str
    line: int
    end_line: int
    position: list[int]
    fields: list[str] = Field(default_factory=list)


class LookmlQueryFieldUsage(BaseModel):
    field: str
    used_in: str


class LookmlAggregateTableMatch(BaseModel):
    model_name: str
    explore_name: str
    aggregate_table_name: str
    coverage: str | None = None
    matched_fields: list[LookmlQueryFieldUsage] = Field(default_factory=list)
    missing_query_fields: list[str] = Field(default_factory=list)
    timeframe_granularity: str | None = None
    datagroup_trigger: str | None = None
    sql_trigger_value: str | None = None
    increment_key: str | None = None
    file: str
    line: int
    end_line: int
    position: list[int]


class LookmlExploreQueryMatch(BaseModel):
    model_name: str
    explore_name: str
    query_name: str
    coverage: str | None = None
    matched_fields: list[LookmlQueryFieldUsage] = Field(default_factory=list)
    unmatched_explore_query_fields: list[str] = Field(default_factory=list)
    missing_query_fields: list[str] = Field(default_factory=list)
    file: str
    line: int
    end_line: int
    position: list[int]


class LookmlUsageMatch(BaseModel):
    model_name: str | None = None
    explore_name: str | None = None
    view_name: str | None = None
    join_name: str | None = None
    field_name: str | None = None
    datagroup_name: str | None = None
    matched_property: str
    property_path: str
    expression: str | None = None
    sql_table: str | None = None
    sql_column: str | None = None
    file: str
    line: int
    end_line: int
    position: list[int] = Field(default_factory=list)


class LookmlFieldMatch(BaseModel):
    sql_column: str
    field_type: str
    field_name: str
    lookml_type: str | None = None
    timeframes: list[str] | None = None
    primary_key: bool = False
    hidden: bool = False
    sql: str | None = None
    matched_property: str = "sql"
    property_path: str | None = None
    expression: str | None = None
    via: list[str] = Field(default_factory=list)
    ext_views: set[str] = Field(default_factory=set, exclude=True)
    dep_fields: set[tuple[str, str]] = Field(default_factory=set, exclude=True)
    unmatched_filter: bool = Field(default=False, exclude=True)
    file: str
    line: int
    end_line: int
    position: list[int]
    sql_location: LookmlSourceLocation | None = None
    explores: list[LookmlExploreFieldMatch] = Field(default_factory=list)
    tests: list[LookmlTestMatch] = Field(default_factory=list)
    aggregate_tables: list[LookmlAggregateTableMatch] = Field(default_factory=list)
    explore_queries: list[LookmlExploreQueryMatch] = Field(default_factory=list)
    usages: list[LookmlUsageMatch] = Field(default_factory=list)


class LookmlViewMatch(BaseModel):
    sql_table: str
    view_name: str
    sql_table_name: str | None = None
    model_name: str | None = None
    file: str
    line: int
    end_line: int
    position: list[int]
    sql_table_name_location: LookmlSourceLocation | None = None
    fields: list[LookmlFieldMatch] = Field(default_factory=list)
    unmodeled_db_columns: list[str] = Field(default_factory=list)
    missing_db_columns: list[str] = Field(default_factory=list)


class JoinPrecedent(BaseModel):
    model_name: str
    explore_name: str
    join_name: str
    target_view: str
    type: str | None = None
    relationship: str | None = None
    sql_on: str | None = None
    file: str | None = None
    line: int | None = None


class JoinSafetyWarning(BaseModel):
    rule: str
    severity: str = "warning"
    message: str
    joins: list[str] = Field(default_factory=list)


class ExploreJoinComparison(BaseModel):
    explore_name: str
    model_name: str | None = None
    sql_join: JoinSpec
    status: str
    matched_explore_join: str | None = None
    explore_join_type: str | None = None
    sql_join_type: str | None = None
    relationship: str | None = None
    inferred_relationship: str | None = None
    safety_warnings: list[JoinSafetyWarning] = Field(default_factory=list)
    precedents: list[JoinPrecedent] = Field(default_factory=list)


class QueryLookmlMapping(BaseModel):
    raw_sql: str
    parsed_query: ParsedQuery
    views: list[LookmlViewMatch] = Field(default_factory=list)
    explores: list[LookmlExploreFieldMatch] = Field(default_factory=list)
    tests: list[LookmlTestMatch] = Field(default_factory=list)
    aggregate_tables: list[LookmlAggregateTableMatch] = Field(default_factory=list)
    explore_queries: list[LookmlExploreQueryMatch] = Field(default_factory=list)
    join_analysis: list[ExploreJoinComparison] = Field(default_factory=list)
    usages: list[LookmlUsageMatch] = Field(default_factory=list)


class SqlToLookmlResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    doc_: dict[str, str] | None = Field(default=None, alias="_doc")
    queries: list[QueryLookmlMapping] = Field(default_factory=list)
    dialect: str | None = None

    @property
    def doc(self) -> dict[str, str] | None:
        return self.doc_


# Alias SqlLookmlCompareResult to SqlToLookmlResult
SqlLookmlCompareResult = SqlToLookmlResult


# LookML Database Compare models
class CompiledTableInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    table: str
    catalog: str | None = None
    schema_: str | None = Field(default=None, alias="schema")
    name: str
    connection: str | None = None
    explores: list[str] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)

    @property
    def schema(self) -> str | None:
        return self.schema_


class MissingTableInfo(BaseModel):
    table: str
    explores: list[str] = Field(default_factory=list)


class MissingColumnInfo(BaseModel):
    table: str
    column: str
    explores: list[str] = Field(default_factory=list)


class TypeMismatchInfo(BaseModel):
    table: str
    column: str
    lookml_type: str | None = None
    db_type: str | None = None
    explores: list[str] = Field(default_factory=list)


class UnmodeledColumnsInfo(BaseModel):
    table: str
    columns: list[str] = Field(default_factory=list)


class MissingInDatabase(BaseModel):
    tables: list[MissingTableInfo] = Field(default_factory=list)
    columns: list[MissingColumnInfo] = Field(default_factory=list)
    type_mismatches: list[TypeMismatchInfo] = Field(default_factory=list)


class UnmodeledInLookml(BaseModel):
    tables: list[str] = Field(default_factory=list)
    columns: list[UnmodeledColumnsInfo] = Field(default_factory=list)


class ValidationResult(BaseModel):
    missing_in_database: MissingInDatabase = Field(default_factory=MissingInDatabase)
    unmodeled_in_lookml: UnmodeledInLookml = Field(default_factory=UnmodeledInLookml)


class CompileErrorInfo(BaseModel):
    """Per-explore compilation error captured during `lookml-database-compare`."""

    model: str
    explore: str
    error: str


class LookmlDatabaseCompareResult(BaseModel):
    """Result of compiling LookML explores and comparing against the database schema.

    Attributes:
        warnings: Non-fatal notices emitted during compilation or validation:
            - `"ALL_FIELDS* SQL compilation does not evaluate filter-only fields or non-default parameter values."`
            - `"Cannot validate against database: Looker SDK is not authenticated and no --db-schema-file was provided."`
        tables: Deduplicated physical database tables and columns referenced across explores.
        validation: Bidirectional database comparison (`missing_in_database` and `unmodeled_in_lookml`) when `--validate`, `--validate-columns`, or `--db-schema-file` is enabled.
        compile_errors: Per-explore compilation errors (`{model, explore, error}`) when Looker SDK inline query compilation (`run_inline_query`) or static LookML AST compilation fails for an explore.
    """

    warnings: list[str] = Field(
        default_factory=list,
        description=(
            "Non-fatal notices such as ALL_FIELDS* filter/parameter coverage caveats "
            "or missing database credentials/schema file when --validate is requested."
        ),
    )
    tables: list[CompiledTableInfo] = Field(default_factory=list)
    validation: ValidationResult | None = None
    compile_errors: list[CompileErrorInfo] = Field(
        default_factory=list,
        description=(
            "Per-explore errors captured when SDK SQL compilation (run_inline_query) "
            "or static LookML AST compilation fails for a specific model.explore."
        ),
    )


__all__ = [
    "ApiLookmlModel",
    "ApiLookmlModelExplore",
    "ApiLookmlModelExploreAlias",
    "ApiLookmlModelExploreField",
    "ApiLookmlModelExploreFieldEnumeration",
    "ApiLookmlModelExploreFieldMapLayer",
    "ApiLookmlModelExploreFieldMeasureFilters",
    "ApiLookmlModelExploreFieldSqlCase",
    "ApiLookmlModelExploreFieldTimeInterval",
    "ApiLookmlModelExploreFieldset",
    "ApiLookmlModelExploreJoins",
    "ApiLookmlModelExploreSet",
    "ApiLookmlModelExploreTurtleLook",
    "ApiLookmlModelNavExplore",
    "CompileErrorInfo",
    "CompiledTableInfo",
    "ExploreJoinComparison",
    "JoinPrecedent",
    "JoinSafetyWarning",
    "LookmlAggregateTableMatch",
    "LookmlDatabaseCompareResult",
    "LookmlExploreFieldMatch",
    "LookmlExploreQueryMatch",
    "LookmlFieldMatch",
    "LookmlQueryFieldUsage",
    "LookmlSourceLocation",
    "LookmlTestMatch",
    "LookmlToApiResult",
    "LookmlUsageMatch",
    "LookmlViewMatch",
    "MissingColumnInfo",
    "MissingInDatabase",
    "MissingTableInfo",
    "QueryLookmlMapping",
    "SqlLookmlCompareResult",
    "SqlToLookmlResult",
    "TypeMismatchInfo",
    "UnmodeledColumnsInfo",
    "UnmodeledInLookml",
    "ValidationResult",
]
