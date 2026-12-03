"""Cache-key composition and provenance tracking for the dimension cache.

Split out of ``dimension_helpers.py``: this module owns the fingerprint ->
key formula (``build_cache_key_for_file``) and the provenance drift
comparison (``current_provenance`` / ``accumulate_drift`` /
``format_provenance_drift``) that lets ``dimension_helpers.classify_files_via_cache``
report how many reused findings predate the current model / standards /
prompts.

Moves here MUST be verbatim: this is the formula that determines whether a
cache entry is reused or invalidated. Any behavior drift silently
invalidates users' caches.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from quodeq.analysis.run_types import RunConfig
from quodeq.analysis.cache.entry import quodeq_version
from quodeq.analysis.cache.key import SCHEMA_VERSION, CacheKey, compute_key
from quodeq.core.run.files_per_call import call_file_cap
from quodeq.core.run.temperature import DEFAULT_TEMPERATURE, temperature_text
from quodeq.analysis.fingerprint import (
    hash_file,
    hash_prompts_map,
    hash_standards,
    stat_key,
    dimension_params_state,
)

# The schema constant and its history live with the key formula in
# ``data/cache_store/key.py``.


# Provenance fields compared at classify time, in display order.
_PROV_FIELDS = ("model_id", "standards_hash", "prompts_hash", "quodeq_version")
# Fields whose values are human-readable enough to show in a summary; hashes
# are not (an opaque SHA helps no one).
_PROV_HUMAN_VALUE = frozenset({"model_id", "quodeq_version"})
_PROV_LABELS = {
    "model_id": "model",
    "standards_hash": "standards",
    "prompts_hash": "prompts",
    "quodeq_version": "quodeq version",
}


def current_provenance(config: RunConfig, dimension: str) -> dict:
    """The provenance the current run would stamp on a fresh entry."""
    standards_hash = (
        hash_standards(config.standards_dir, dimension, config.standards_settings)
        if config.standards_dir else ""
    ) or ""
    return {
        "model_id": model_id_from(config),
        "standards_hash": standards_hash,
        "prompts_hash": hash_prompts_combined(config.prompts_dir),
        "quodeq_version": quodeq_version(),
    }


def accumulate_drift(drift: dict, entry_provenance: dict, current: dict) -> None:
    """Count, per provenance field, hits whose recorded value differs from the
    current run. Unknown (blank/missing) entry values are skipped — we only
    claim drift we can prove, so legacy/empty-provenance entries are quiet."""
    for fname in _PROV_FIELDS:
        old = entry_provenance.get(fname)
        if not old:
            continue
        new = current.get(fname, "")
        if old != new:
            record = drift.setdefault(fname, {"count": 0, "from": old, "to": new})
            record["count"] += 1


def format_provenance_drift(drift: dict, *, reused: int) -> str:
    """One-line summary of how many reused findings predate the current
    model / standards / prompts. Empty string when nothing drifted."""
    if not drift or reused <= 0:
        return ""
    parts: list[str] = []
    for fname in _PROV_FIELDS:
        record = drift.get(fname)
        if not record:
            continue
        label = _PROV_LABELS[fname]
        if fname in _PROV_HUMAN_VALUE:
            parts.append(
                f"{record['count']} across {label} change "
                f"({record['from']} -> {record['to']})"
            )
        else:
            parts.append(f"{record['count']} across {label} change")
    return ", ".join(parts)


def hash_prompts_combined(prompts_dir: Path | None) -> str:
    """Hash all rules-bearing prompts into a single SHA-256.

    The fingerprint module stores a per-file map for selective
    invalidation; here we collapse it to one string so the cache key
    stays simple. Any prompt change still invalidates correctly.

    *prompts_dir* is required: callers resolve ``default_paths().prompts_dir``
    (composition-root concern, not this module's).
    """
    pmap = hash_prompts_map(prompts_dir) or {}
    if not pmap:
        return ""
    h = hashlib.sha256()
    for name in sorted(pmap):
        h.update(name.encode())
        h.update(pmap[name].encode())
    return h.hexdigest()


def model_id_from(config: RunConfig) -> str:
    """Pick the most specific model identifier available.

    A set effort, a temperature other than the default, a set seed and a
    file count per call other than the default are part of the identifier:
    the same model at another effort, temperature or seed answers
    differently, and a file judged alone gets other verdicts than one judged
    with others in the same call, so their cached results must not be
    reused. The default temperature, no seed and the usual batching add
    nothing, so keys from before any of them could be set still match.
    """
    opts = config.options
    model = opts.subagent_model or opts.ai_model or "unknown"
    model_id = f"{model}@{opts.ai_effort}" if opts.ai_effort else model
    temperature = getattr(opts, "ai_temperature", None)
    if temperature is not None and temperature != DEFAULT_TEMPERATURE:
        model_id = f"{model_id} temp={temperature_text(temperature)}"
    seed = getattr(opts, "ai_seed", None)
    if seed is not None:
        model_id = f"{model_id} seed={seed}"
    file_cap = call_file_cap(getattr(opts, "files_per_call", None))
    return model_id if file_cap is None else f"{model_id} files_per_call={file_cap}"


def content_hash_for(
    resolved: Path, stashed_hash: str | None, stashed_stamp: tuple[int, int] | None,
) -> str:
    """The content hash to key one file's cache entry on.

    Both write paths (``cache_writer._write_cache_entry`` and
    ``dimension_helpers._build_cache_entry_for_file``) go through here so
    they key entries on the same rules.

    Classify computes its hashes at run start, before any dimension is
    dispatched, so a file edited in between is analysed with the new content
    and would be cached under the old hash. Reuse is therefore conditional on
    the file still being the one classify hashed: the stamp is its
    ``stat_key`` (size, mtime_ns), and a stat is cheap where a second SHA
    over the file is exactly what the reuse saves. A missing or empty stashed
    hash means "unknown" and is hashed here, as both paths did before the
    reuse existed -- an entry keyed on "" is never adoptable and misses
    forever.
    """
    if stashed_hash and stashed_stamp is not None and stat_key(resolved) == stashed_stamp:
        return stashed_hash
    return hash_file(resolved) or ""


def _content_hash(config: RunConfig, file_path: str) -> str:
    """The file's content hash, through ``config.content_hash_memo`` when set."""
    memo = config.content_hash_memo
    if memo is None:
        return hash_file(config.src / file_path) or ""
    cached = memo.get(file_path)
    if cached is None:
        cached = memo[file_path] = hash_file(config.src / file_path) or ""
    return cached


def build_cache_key_struct(config: RunConfig, file_path: str, dimension: str) -> CacheKey:
    """The ``CacheKey`` for a (file, dimension) pair under ``config``.

    Exposed as a struct (not only the hash) so classify can reuse the
    content hash and params hash for adoption lookups without hashing the
    file twice. The key is permissive: it depends only on the real per-unit
    inputs (file content, path, dimension, non-default threshold params), so
    a model switch, a language-detection flip or a quodeq/standards update
    reuses the cached result. The volatile context is recorded on the entry's
    provenance at write time.

    MUST stay byte-for-byte identical to the keys built in
    ``cache_writer._write_cache_entry`` and ``cache.runner._key_for`` --
    ``CacheKey`` is the single source of truth and all three populate exactly
    its fields.
    """
    content_hash = _content_hash(config, file_path)
    params_hash, _ = dimension_params_state(config.standards_dir, dimension, config.standards_settings)
    return CacheKey(
        schema_version=SCHEMA_VERSION,
        file_content_hash=content_hash,
        file_path=file_path,
        dimension=dimension,
        params_hash=params_hash,
    )


def build_cache_key_for_file(config: RunConfig, file_path: str, dimension: str) -> str:
    """Compute the cache key for a (file, dimension) pair under ``config``.

    Returns a 64-char hex SHA-256. See ``build_cache_key_struct``.
    """
    return compute_key(build_cache_key_struct(config, file_path, dimension))
