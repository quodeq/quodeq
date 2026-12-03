"""What a run was made with, read from its ``settings.json`` record (pure).

The dashboard shows a run's provider, model(s), effort and temperature so
that two runs made with different settings never look the same. The read
follows what the record already distinguishes:

- ``models``: every model the run called, without repeats. The record's
  ``run.effort_levels`` lists them as the run resolved them (its own model
  and its pool's, with the provider default applied); a record without that
  list falls back to ``run.model`` and ``run.subagent_model``. A run made
  with several models keeps all of them, never one picked for it.
- ``effort``: the level asked for (``run.effort``), None for the default.
- ``thinking``: whether the calls switched a local model's thinking on or
  off (``api.enable_thinking``), None when not sent or not the same for
  every dimension.
- ``temperature``: the one the calls went out with, only for a provider
  that takes one (the local model servers). A record from before the run
  section held it falls back to what the calls sent (``api.temperature``).
  ``temperature_default`` is True when the record says it was the default.

A run with no record has no summary at all, so its payloads stay as they were.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from quodeq.core.run.settings import SOURCE_DEFAULT
from quodeq.core.run.temperature import takes_temperature


@dataclass(frozen=True)
class RunSettingsSummary:
    """A run's provider, models, effort and temperature, as recorded."""

    provider: str | None
    models: tuple[str, ...]
    effort: str | None
    thinking: bool | None
    temperature: float | None
    temperature_default: bool


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _distinct(values: list[str | None]) -> tuple[str, ...]:
    out: list[str] = []
    for value in values:
        if value and value not in out:
            out.append(value)
    return tuple(out)


def _models(run: Mapping[str, Any], api: Mapping[str, Any]) -> tuple[str, ...]:
    levels = run.get("effort_levels")
    if isinstance(levels, list):
        listed = _distinct([_text(_mapping(entry).get("model")) for entry in levels])
        if listed:
            return listed
    named = _distinct([_text(run.get("model")), _text(run.get("subagent_model"))])
    return named or _distinct([_text(api.get("model"))])


def _api_values(record: Mapping[str, Any], key: str) -> list[object]:
    """*key* as every dimension's calls sent it: the first dimension's, then each override."""
    values = [_mapping(record.get("api")).get(key)]
    for changed in _mapping(record.get("api_by_dimension")).values():
        if key in _mapping(changed):
            values.append(_mapping(changed)[key])
    return values


def _thinking(record: Mapping[str, Any]) -> bool | None:
    values = set(_api_values(record, "enable_thinking"))
    if len(values) != 1:
        return None
    value = values.pop()
    return value if isinstance(value, bool) else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _temperature(provider: str | None, run: Mapping[str, Any], record: Mapping[str, Any]) -> float | None:
    if not takes_temperature(provider):
        return None
    if "temperature" in run:
        return _number(run["temperature"])
    sent = {_number(v) for v in _api_values(record, "temperature")} - {None}
    return sent.pop() if len(sent) == 1 else None


def summarize_run_settings(record: Mapping[str, Any] | None) -> RunSettingsSummary | None:
    """*record*'s provider, models, effort and temperature; None without a record."""
    if not isinstance(record, Mapping):
        return None
    run = _mapping(record.get("run"))
    api = _mapping(record.get("api"))
    if not run and not api:
        return None
    provider = _text(run.get("provider"))
    temperature = _temperature(provider, run, record)
    source = _mapping(record.get("sources")).get("temperature")
    return RunSettingsSummary(
        provider=provider,
        models=_models(run, api),
        effort=_text(run.get("effort")),
        thinking=_thinking(record),
        temperature=temperature,
        temperature_default=temperature is not None and source == SOURCE_DEFAULT,
    )


def settings_wire(summary: RunSettingsSummary | None) -> dict[str, Any]:
    """The ``settings`` key an API row of a run carries; empty for a run with no record.

    ``temperature`` and ``temperatureDefault`` appear only for a provider
    that takes a temperature; ``thinking`` only when the calls sent it.
    """
    if summary is None:
        return {}
    out: dict[str, Any] = {
        "provider": summary.provider,
        "models": list(summary.models),
        "effort": summary.effort,
    }
    if summary.thinking is not None:
        out["thinking"] = summary.thinking
    if summary.temperature is not None:
        out["temperature"] = summary.temperature
        out["temperatureDefault"] = summary.temperature_default
    return {"settings": out}
