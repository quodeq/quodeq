"""The settings a run actually ran with, as recorded in ``settings.json`` (pure).

A run writes the record once when it starts (``run``: provider, model,
effort, pool size, time limit...) and adds what its model calls send when the
first dimension builds them (``api``: model as sent, server, output cap,
thinking knobs, context size, read timeout, batching). A later dimension that
sends something different is kept under ``api_by_dimension`` with only the
values that differ, so a setting that changes mid-run is on the record.

``sources`` says where a value came from when that is cheap to know:
``flag``, ``env`` or ``default``. ``run.effort_levels`` lists, for each
model the run calls, the levels the effort was chosen from and whose they
are: the model's (``model``, read from its server) or the provider's
(``provider``).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit, urlunsplit

SETTINGS_FILENAME = "settings.json"
SETTINGS_SCHEMA_VERSION = 1

SOURCE_FLAG = "flag"
SOURCE_ENV = "env"
SOURCE_DEFAULT = "default"


def redact_api_base(url: str | None) -> str | None:
    """*url* without user info, query or fragment, so no credential reaches the record."""
    if not url:
        return url
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port is not None:
        host = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def value_source(*, flag: bool, env: bool) -> str:
    """``flag`` when the command line set the value, else ``env``, else ``default``."""
    if flag:
        return SOURCE_FLAG
    return SOURCE_ENV if env else SOURCE_DEFAULT


def new_record(run: Mapping[str, Any], sources: Mapping[str, str]) -> dict[str, Any]:
    """The record a run writes when it starts."""
    return {"schema_version": SETTINGS_SCHEMA_VERSION, "run": dict(run), "sources": dict(sources)}


def with_api_settings(
    record: Mapping[str, Any] | None, dimension: str | None, api: Mapping[str, Any],
) -> dict[str, Any] | None:
    """*record* with one dimension's call settings added, or None when nothing changes.

    The first dimension sets ``api``; a later one is recorded under
    ``api_by_dimension`` only with the values that differ from it.
    """
    updated: dict[str, Any] = dict(record) if record else {"schema_version": SETTINGS_SCHEMA_VERSION}
    base = updated.get("api")
    if not isinstance(base, Mapping):
        updated["api"] = dict(api)
        return updated
    changed = {k: v for k, v in api.items() if base.get(k) != v}
    if not changed or not dimension:
        return None
    by_dim = dict(updated.get("api_by_dimension") or {})
    if by_dim.get(dimension) == changed:
        return None
    by_dim[dimension] = changed
    updated["api_by_dimension"] = by_dim
    return updated
