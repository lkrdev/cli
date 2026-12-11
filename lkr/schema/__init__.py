from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from lkr.schema.builder import (
        build_compact_explore_schema,
        build_explore_query_schema,
        build_schema_context,
    )
    from lkr.schema.eval import format_eval_report, load_eval_cases, run_schema_eval
    from lkr.schema.kc import (
        KcEntry,
        KcExploreMatch,
        load_kc_entries,
        rerank_explores_with_kc,
        search_kc_entries,
    )
    from lkr.schema.main import group
    from lkr.schema.validator import (
        ValidationResult,
        execute_looker_query,
        validate_batch_queries,
        validate_merge_query,
        validate_query,
    )

__all__ = [
    "KcEntry",
    "KcExploreMatch",
    "ValidationResult",
    "build_compact_explore_schema",
    "build_explore_query_schema",
    "build_schema_context",
    "execute_looker_query",
    "format_eval_report",
    "group",
    "load_eval_cases",
    "load_kc_entries",
    "rerank_explores_with_kc",
    "run_schema_eval",
    "search_kc_entries",
    "validate_batch_queries",
    "validate_merge_query",
    "validate_query",
]

_LAZY_EXPORTS: dict[str, str] = {
    "build_compact_explore_schema": "lkr.schema.builder",
    "build_explore_query_schema": "lkr.schema.builder",
    "build_schema_context": "lkr.schema.builder",
    "format_eval_report": "lkr.schema.eval",
    "load_eval_cases": "lkr.schema.eval",
    "run_schema_eval": "lkr.schema.eval",
    "KcEntry": "lkr.schema.kc",
    "KcExploreMatch": "lkr.schema.kc",
    "load_kc_entries": "lkr.schema.kc",
    "rerank_explores_with_kc": "lkr.schema.kc",
    "search_kc_entries": "lkr.schema.kc",
    "group": "lkr.schema.main",
    "ValidationResult": "lkr.schema.validator",
    "execute_looker_query": "lkr.schema.validator",
    "validate_batch_queries": "lkr.schema.validator",
    "validate_merge_query": "lkr.schema.validator",
    "validate_query": "lkr.schema.validator",
}


def __getattr__(name: str) -> object:
    if mod_name := _LAZY_EXPORTS.get(name):
        import importlib

        val = getattr(importlib.import_module(mod_name), name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
