"""Lightweight Knowledge Catalog (Dataplex Universal Catalog) REST client and Explore reranker."""

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict
from urllib.parse import quote

import requests

from lkr.utils import resolve_gcp_token

# ponytail: REST via requests + resolve_gcp_token; switch to google-cloud-dataplex SDK only if gRPC streaming/batch pagination becomes a bottleneck.

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_BQ_RESOURCE_RE = re.compile(
    r"projects/([^/]+)/datasets/([^/]+)/tables/([^/?#]+)", re.IGNORECASE
)
_LOOKER_EXPLORE_RE = re.compile(
    r"(?:models/([^/]+)/)?explores/([^/?#]+)", re.IGNORECASE
)
_CERTIFIED_STATUSES = frozenset({"certified", "approved", "verified"})


class KcEntry(TypedDict):
    fqn: str
    entry_type: str
    display_name: str
    description: str
    certified: bool
    aspects: dict[str, object]
    matched_terms: list[str]
    looker_explore: str | None
    table_fqn: str | None


class KcExploreMatch(TypedDict):
    boost: float
    certified: bool
    glossary_terms: list[str]
    entry_fqn: str


def _normalize_table_fqn(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    s = raw.strip().strip(";").strip()
    if not s or " " in s.strip("`\"'"):
        return None
    if m := _BQ_RESOURCE_RE.search(s):
        return f"{m.group(1)}.{m.group(2)}.{m.group(3)}".lower()
    if ":" in s and not s.startswith("`"):
        prefix, rest = s.split(":", 1)
        if prefix.lower() in {"bigquery", "snowflake", "databricks", "postgres", "mysql", "redshift"}:
            s = rest
    cleaned = ".".join(part.strip("`\"' ") for part in s.split(".") if part.strip("`\"' "))
    return cleaned.lower() if "." in cleaned else None


def _extract_looker_explore(
    fqn: str, entry_type: str, resource: str, display_name: str
) -> str | None:
    for candidate in (fqn, resource):
        if "::" in candidate:
            left, right = candidate.rsplit("/", 1)[-1].split("::", 1)
            return f"{left.rsplit(':', 1)[-1].rsplit('.', 1)[-1]}::{right}"
        if m := _LOOKER_EXPLORE_RE.search(candidate):
            return f"{m.group(1)}::{m.group(2)}" if m.group(1) else m.group(2)
    if "looker" in entry_type.lower() and "explore" in entry_type.lower():
        if fqn:
            return fqn.rsplit("/", 1)[-1].rsplit(".", 1)[-1]
        return display_name or None
    return None


def _collect_terms(value: object, out: list[str]) -> None:
    if isinstance(value, str) and value.strip():
        out.append(value.strip())
    elif isinstance(value, list):
        for item in value:
            _collect_terms(item, out)
    elif isinstance(value, dict):
        for k in ("displayName", "display_name", "term", "terms", "glossary_terms", "name"):
            if k in value:
                _collect_terms(value[k], out)


def _extract_cert_and_terms(
    raw: dict[str, object],
    entry: dict[str, object],
    source: dict[str, object],
) -> tuple[bool, list[str], dict[str, object]]:
    certified = bool(raw.get("certified") or entry.get("certified"))
    terms: list[str] = []
    for key in ("matched_terms", "glossary_terms"):
        if key in raw:
            _collect_terms(raw[key], terms)

    labels = source.get("labels")
    if isinstance(labels, dict) and (
        str(labels.get("certified", "")).lower() in {"true", "yes", "1"}
        or str(labels.get("status", "")).lower() in _CERTIFIED_STATUSES
    ):
        certified = True

    raw_aspects = entry.get("aspects")
    aspects: dict[str, object] = {}
    if isinstance(raw_aspects, dict):
        for ak, av in raw_aspects.items():
            ak_str = str(ak)
            data = av.get("data", av) if isinstance(av, dict) else av
            aspects[ak_str] = data
            ak_low = ak_str.lower()
            if isinstance(data, dict):
                if any(
                    tok in ak_low for tok in ("certif", "governance", "quality", "trust")
                ) and (
                    data.get("certified") is True
                    or str(
                        data.get("status") or data.get("certification_status") or ""
                    ).lower()
                    in _CERTIFIED_STATUSES
                ):
                    certified = True
                if any(tok in ak_low for tok in ("glossary", "term", "business")):
                    _collect_terms(data, terms)
    return certified, list(dict.fromkeys(terms)), aspects


def parse_kc_entry(raw: dict[str, object]) -> KcEntry:
    """Normalize a Dataplex `searchEntries` hit or pre-normalized JSON dict into `KcEntry`."""
    dp = raw.get("dataplexEntry")
    entry = dp if isinstance(dp, dict) else raw
    src = entry.get("entrySource")
    source = src if isinstance(src, dict) else {}

    fqn = str(
        entry.get("fullyQualifiedName")
        or raw.get("fqn")
        or raw.get("linkedResource")
        or entry.get("name")
        or ""
    )
    entry_type = str(entry.get("entryType") or raw.get("entry_type") or "")
    display_name = str(source.get("displayName") or raw.get("display_name") or "")
    description = str(source.get("description") or raw.get("description") or "")
    resource = str(source.get("resource") or raw.get("linkedResource") or "")

    certified, matched_terms, aspects = _extract_cert_and_terms(raw, entry, source)
    raw_le = raw.get("looker_explore")
    looker_explore = (
        str(raw_le)
        if isinstance(raw_le, str) and raw_le
        else _extract_looker_explore(fqn, entry_type, resource, display_name)
    )
    raw_tf = raw.get("table_fqn")
    table_fqn = (
        _normalize_table_fqn(raw_tf)
        if isinstance(raw_tf, str) and raw_tf
        else (_normalize_table_fqn(fqn) or _normalize_table_fqn(resource))
    )
    if looker_explore and fqn.lower().startswith("looker:"):
        table_fqn = _normalize_table_fqn(raw_tf) if isinstance(raw_tf, str) else None

    return KcEntry(
        fqn=fqn,
        entry_type=entry_type,
        display_name=display_name,
        description=description,
        certified=certified,
        aspects=aspects,
        matched_terms=matched_terms,
        looker_explore=looker_explore,
        table_fqn=table_fqn,
    )


def load_kc_entries(path: Path) -> list[KcEntry]:
    """Load pre-fetched KC entries (normalized list or raw Dataplex `searchEntries` JSON)."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        raw_items = payload.get("results") if "results" in payload else payload.get("entries")
        items = raw_items if isinstance(raw_items, list) else []
    else:
        items = []
    return [parse_kc_entry(item) for item in items if isinstance(item, dict)]


def search_kc_entries(
    query: str,
    project: str,
    *,
    location: str = "global",
    scope: str | None = None,
    page_size: int = 20,
    gcp_token: str | None = None,
    semantic_search: bool = True,
) -> list[KcEntry]:
    """Search Dataplex Universal Catalog entries via REST `searchEntries`."""
    if not _SAFE_SEGMENT_RE.match(project):
        raise ValueError(f"Invalid GCP project identifier: {project!r}")
    if not _SAFE_SEGMENT_RE.match(location):
        raise ValueError(f"Invalid Dataplex location identifier: {location!r}")
    token = resolve_gcp_token(gcp_token)
    url = (
        f"https://dataplex.googleapis.com/v1/projects/{quote(project, safe='')}"
        f"/locations/{quote(location, safe='')}:searchEntries"
    )
    body: dict[str, str | int | bool] = {
        "query": query,
        "pageSize": page_size,
        "semanticSearch": semantic_search,
    }
    if scope:
        body["scope"] = scope
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json=body,
            timeout=30,
        )
    except requests.RequestException as e:
        raise RuntimeError(f"Dataplex searchEntries request failed: {e}") from e
    if resp.status_code in (401, 403):
        detail = ""
        try:
            err_obj = resp.json()
            if isinstance(err_obj, dict) and isinstance(err := err_obj.get("error"), dict):
                detail = str(err.get("message") or "")
        except ValueError:
            detail = resp.text.strip()
        raise RuntimeError(
            f"Dataplex searchEntries auth/permission error (HTTP {resp.status_code}): "
            f"{detail or 'Access denied'}. Verify --gcp-token / gcloud auth and roles/dataplex.catalogViewer."
        )
    if resp.status_code >= 400:
        raise RuntimeError(
            f"Dataplex searchEntries failed (HTTP {resp.status_code}): {resp.text[:300]}"
        )
    try:
        data = resp.json()
    except ValueError as e:
        raise RuntimeError(
            f"Dataplex searchEntries returned invalid JSON (HTTP {resp.status_code}): {resp.text[:300]}"
        ) from e
    results = data.get("results") if isinstance(data, dict) else None
    return [
        parse_kc_entry(item)
        for item in (results if isinstance(results, list) else [])
        if isinstance(item, dict)
    ]


def rerank_explores_with_kc(
    model: str,
    explores_by_name: dict[str, dict[str, object]],
    kc_entries: Sequence[KcEntry],
) -> dict[str, KcExploreMatch]:
    """Map Knowledge Catalog hits to Looker Explores and compute deterministic score boosts."""
    if not kc_entries:
        return {}
    model_low = model.lower()
    matches: dict[str, KcExploreMatch] = {}
    for ename, edata in explores_by_name.items():
        ename_low = ename.lower()
        target_me = f"{model_low}::{ename_low}"
        exp_tables: set[str] = set()
        if t := _normalize_table_fqn(edata.get("sql_table_name")):
            exp_tables.add(t)
        raw_joins = edata.get("joins")
        for j in raw_joins if isinstance(raw_joins, list) else []:
            if isinstance(j, dict) and (jt := _normalize_table_fqn(j.get("sql_table_name"))):
                exp_tables.add(jt)

        hits: list[KcEntry] = []
        for entry in kc_entries:
            le = (entry.get("looker_explore") or "").lower()
            if le and (le == target_me or le == ename_low):
                hits.append(entry)
                continue
            tfqn = entry.get("table_fqn")
            if tfqn and any(
                tfqn == et or tfqn.endswith(f".{et}") or et.endswith(f".{tfqn}")
                for et in exp_tables
            ):
                hits.append(entry)

        if not hits:
            continue
        certified = any(h["certified"] for h in hits)
        boost = min(2.0 * len(hits), 4.0) + (3.0 if certified else 0.0)
        terms = list(dict.fromkeys(t for h in hits for t in h["matched_terms"]))
        primary_fqn = next((h["fqn"] for h in hits if h["certified"] and h["fqn"]), hits[0]["fqn"])
        matches[ename] = KcExploreMatch(
            boost=boost,
            certified=certified,
            glossary_terms=terms,
            entry_fqn=primary_fqn,
        )
    return matches
