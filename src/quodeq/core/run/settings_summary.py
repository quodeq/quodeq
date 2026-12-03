"""What a run was made with, read from its ``settings.json`` record (pure).

The dashboard shows a run's provider, model(s), effort and temperature so
that two runs made with different settings never look the same. What the
calls sent wins over what the run asked for, and a value that differs
between dimensions is never shown as if it were the whole run's:

- ``models``: every model the run called, without repeats: the run's own and
  its pool's (``run.effort_levels``, else ``run.model`` / ``run.subagent_model``)
  plus any a dimension's calls sent (``api.model``, ``api_by_dimension``).
- ``effort``: the level the calls sent (``api.reasoning_effort``) when every
  dimension sent the same; a run without call settings (a CLI agent) falls
  back to the level asked (``run.effort``, None for the default). When the
  dimensions sent different levels, ``effort`` is None and ``efforts`` lists
  them. ``effort_asked`` keeps ``run.effort`` (an unset effort is sent to a
  local server as ``none``: thinking off).
- ``thinking``: whether the calls switched a local model's thinking on or
  off (``api.enable_thinking``), None when not sent or not the same for
  every dimension.
- ``temperature``: only for a provider that takes one (the local model
  servers): the one every dimension's calls sent, else ``run.temperature``
  for a run without call settings. When dimensions sent different ones,
  ``temperature`` is None and ``temperatures`` lists them.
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
    effort_asked: str | None = None
    efforts: tuple[str, ...] = ()
    temperatures: tuple[float, ...] = ()


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _distinct(values: list) -> tuple:
    out: list = []
    for value in values:
        if value is not None and value != "" and value not in out:
            out.append(value)
    return tuple(out)


def _api_values(record: Mapping[str, Any], key: str) -> list[object]:
    """*key* as every dimension's calls sent it: the first dimension's, then
    each dimension's override; empty for a run with no call settings."""
    api = record.get("api")
    if not isinstance(api, Mapping):
        return []
    values = [api.get(key)]
    for changed in _mapping(record.get("api_by_dimension")).values():
        if key in _mapping(changed):
            values.append(_mapping(changed)[key])
    return values


def _models(run: Mapping[str, Any], record: Mapping[str, Any]) -> tuple[str, ...]:
    levels = run.get("effort_levels")
    listed = [_text(_mapping(entry).get("model")) for entry in levels] if isinstance(levels, list) else []
    named = listed or [_text(run.get("model")), _text(run.get("subagent_model"))]
    return _distinct(named + [_text(v) for v in _api_values(record, "model")])


def _thinking(record: Mapping[str, Any]) -> bool | None:
    values = set(_api_values(record, "enable_thinking"))
    if len(values) != 1:
        return None
    value = values.pop()
    return value if isinstance(value, bool) else None


def _efforts(run: Mapping[str, Any], record: Mapping[str, Any]) -> tuple[str, ...]:
    """The levels the calls sent; the level asked for a run without call settings."""
    sent = _distinct([_text(v) for v in _api_values(record, "reasoning_effort")])
    return sent or _distinct([_text(run.get("effort"))])


def _temperatures(provider: str | None, run: Mapping[str, Any], record: Mapping[str, Any]) -> tuple[float, ...]:
    if not takes_temperature(provider):
        return ()
    sent = _distinct([_number(v) for v in _api_values(record, "temperature")])
    return sent or _distinct([_number(run.get("temperature"))])


def _one(values: tuple):
    """The single value, or None when there is none or several."""
    return values[0] if len(values) == 1 else None


def summarize_run_settings(record: Mapping[str, Any] | None) -> RunSettingsSummary | None:
    """*record*'s provider, models, effort and temperature; None without a record."""
    if not isinstance(record, Mapping):
        return None
    run = _mapping(record.get("run"))
    if not run and not isinstance(record.get("api"), Mapping):
        return None
    provider = _text(run.get("provider"))
    efforts = _efforts(run, record)
    temperatures = _temperatures(provider, run, record)
    temperature = _one(temperatures)
    source = _mapping(record.get("sources")).get("temperature")
    return RunSettingsSummary(
        provider=provider,
        models=_models(run, record),
        effort=_one(efforts),
        thinking=_thinking(record),
        temperature=temperature,
        temperature_default=temperature is not None and source == SOURCE_DEFAULT,
        effort_asked=_text(run.get("effort")),
        efforts=efforts if len(efforts) > 1 else (),
        temperatures=temperatures if len(temperatures) > 1 else (),
    )


def settings_wire(summary: RunSettingsSummary | None) -> dict[str, Any]:
    """The ``settings`` key an API row of a run carries; empty for a run with no record.

    ``effort`` is the level the run went out with (None: the default, or
    several, listed in ``efforts``); ``effortAsked`` appears when the level
    asked differs from it. ``temperature`` and ``temperatureDefault`` appear
    only for a provider that takes a temperature, ``temperatures`` instead
    when dimensions sent different ones; ``thinking`` only when the calls sent it.
    """
    if summary is None:
        return {}
    out: dict[str, Any] = {
        "provider": summary.provider,
        "models": list(summary.models),
        "effort": summary.effort,
    }
    if summary.efforts:
        out["efforts"] = list(summary.efforts)
    if summary.effort_asked != summary.effort and not summary.efforts:
        out["effortAsked"] = summary.effort_asked
    if summary.thinking is not None:
        out["thinking"] = summary.thinking
    if summary.temperature is not None:
        out["temperature"] = summary.temperature
        out["temperatureDefault"] = summary.temperature_default
    elif summary.temperatures:
        out["temperatures"] = list(summary.temperatures)
    return {"settings": out}
