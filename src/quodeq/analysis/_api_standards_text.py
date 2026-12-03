"""Source-file gathering and compiled-standards text for the API prompt.

Repository scanning that selects which source files get inlined into a
direct-API prompt, and rendering compiled standards JSON into the compact
grouped-JSON text sent to API models. None of these functions are
mock.patch targets.
"""
from __future__ import annotations

import functools
import json as _json
import logging
import os
from collections.abc import Iterator
from pathlib import Path

from quodeq.analysis import dispatch_policy
from quodeq.analysis._ignore import is_ignored, load_ignore_patterns
from quodeq.config.analysis_env import max_api_prompt_chars, max_standards_chars

_log = logging.getLogger(__name__)


def _load_skip_dirs() -> frozenset[str]:
    """Load skip_dirs from detection.json (shared with manifest builder)."""
    try:
        det_path = Path(__file__).resolve().parent.parent / "data" / "config" / "detection.json"
        data = _json.loads(det_path.read_text(encoding="utf-8"))
        return frozenset(data.get("skip_dirs", []))
    except (OSError, _json.JSONDecodeError):
        return frozenset({"node_modules", ".git", "__pycache__", "venv", ".venv", "dist", "build"})


@functools.cache
def skip_dirs() -> frozenset[str]:
    """Skip dirs from detection.json (shared with manifest builder), read once."""
    return _load_skip_dirs()


_SKIP_DIRS_OLD_NAME = "SKIP_DIRS"  # __getattr__ shim for the old module-level constant


def __getattr__(name: str):
    if name == _SKIP_DIRS_OLD_NAME:
        return skip_dirs()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# Code files first, style/markup last
_CODE_EXTS = frozenset({".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rs", ".rb", ".php", ".c", ".cpp", ".h", ".cs", ".swift", ".kt"})
_MARKUP_EXTS = frozenset({".html", ".css", ".scss", ".vue", ".svelte"})


def _walk_source_files(work_dir: Path, exts: frozenset[str]) -> Iterator[Path]:
    """Source files under *work_dir*, never descending into skip dirs or dot dirs.

    Applies ``.quodeqignore`` like the manifest walk does, and skips
    symlinked files: their text is inlined into the prompt, and reading a
    link follows it out of the repo.
    """
    ignore_patterns = load_ignore_patterns(work_dir)
    for root, dirs, files in os.walk(work_dir):
        dirs[:] = [d for d in dirs if d not in skip_dirs() and not d.startswith(".")]
        for name in files:
            if name.startswith(".") or os.path.splitext(name)[1] not in exts:
                continue
            path = Path(root, name)
            if os.path.islink(path):
                continue
            if ignore_patterns and is_ignored(path.relative_to(work_dir).as_posix(), ignore_patterns):
                continue
            yield path


def gather_source_files(work_dir: Path) -> list[Path]:
    """Collect source files from work_dir for API prompt assembly.

    Prioritizes code files over markup/styles and caps total size to
    fit within local model context limits.
    """
    _ALL_EXTS = _CODE_EXTS | _MARKUP_EXTS
    # Cache stat results to avoid repeated syscalls on the same files. The
    # walk itself prunes skip dirs and dot dirs, so stat() is only issued
    # for files that already survived that pruning.
    stat_cache: dict[Path, int] = {}
    for f in _walk_source_files(work_dir, _ALL_EXTS):
        try:
            stat_cache[f] = f.stat().st_size
        except OSError as exc:
            _log.debug("source file skipped while gathering standards text: %s", exc)

    # Env-derived caps: read once per call, not once per candidate file.
    size_cap = dispatch_policy.api_file_size_cap()
    char_budget = api_prompt_char_budget()
    # Filter out empty files and oversized files (skip dirs/dotdirs already pruned above)
    filtered = [f for f, size in stat_cache.items() if 0 < size < size_cap]
    # Prioritize code files over markup
    code_files = [f for f in filtered if f.suffix in _CODE_EXTS]
    markup_files = [f for f in filtered if f.suffix in _MARKUP_EXTS]
    # Within each group, largest first, ties by path: the walk's listing
    # order is not stable, and this order decides which files share a call.

    def _size_then_path(f: Path) -> tuple[int, str]:
        return -stat_cache[f], f.relative_to(work_dir).as_posix()

    code_files.sort(key=_size_then_path)
    markup_files.sort(key=_size_then_path)

    # Fill up to the prompt char budget
    selected: list[Path] = []
    total_chars = 0
    for f in code_files + markup_files:
        size = stat_cache[f]
        if total_chars + size > char_budget:
            continue
        selected.append(f)
        total_chars += size

    _log.debug("Selected %d files (%d chars) from %d candidates for API prompt",
              len(selected), total_chars, len(filtered))
    return selected


def api_prompt_char_budget(env: dict[str, str] | None = None) -> int:
    """Max bytes of file content to inline per model call.

    *env* lets subprocess.py pass the process environment explicitly; the
    ``None`` default resolves in the config layer, so nothing here reads
    os.environ. Raised together with QUODEQ_MAX_API_FILE_SIZE for
    larger-context models.
    """
    return max_api_prompt_chars(env)


def standards_char_budget(env: dict[str, str] | None = None) -> int:
    """Max chars of standards text to include in an API prompt.

    Read per call (not at import) so QUODEQ_MAX_STANDARDS_CHARS can be
    raised together with QUODEQ_MAX_API_PROMPT_CHARS / QUODEQ_CONTEXT_SIZE
    when running larger-context models. Malformed values fall back to the
    default instead of raising.
    """
    return max_standards_chars(env)


_TRUNCATION_MARKER = "\n\n[... standards truncated for context limits ...]"  # tells the model the list is partial


def _truncate(text: str, limit: int) -> str:
    """Cut *text* to *limit* characters and append the truncation marker when it is longer."""
    if len(text) > limit:
        return text[:limit] + _TRUNCATION_MARKER
    return text


def load_standards_text(
    compiled_dir: Path | None,
    dimension: str | None,
    overrides: dict | None = None,
    *,
    max_chars: int | None = None,
) -> str:
    """Load compiled standards as structured JSON for the API prompt.

    Renders from the compiled JSON as a compact JSON array grouped by principle,
    so API models see explicit structure instead of a flat requirement list.
    Falls back to the .md file if JSON is unavailable.

    *overrides* is the per-project threshold override map read from the
    project's machine settings file (``load_overrides_file``).  When
    supplied, placeholder templates in requirement text are resolved before
    the text is sent to the model.

    Truncates to *max_chars* (default :func:`standards_char_budget`) to keep
    prompts within context limits.
    """
    limit = max_chars if max_chars is not None else standards_char_budget()
    if not compiled_dir or not dimension:
        return ""
    json_path = compiled_dir / f"{dimension}.json"
    if json_path.exists():
        try:
            data = _json.loads(json_path.read_text(encoding="utf-8"))
            text = render_standards_grouped(data, overrides=overrides)
            if text:
                if len(text) > limit:
                    _log.info("Truncating %s standards from %d to %d chars for API prompt",
                              dimension, len(text), limit)
                return _truncate(text, limit)
        except (OSError, _json.JSONDecodeError) as exc:
            _log.warning(
                "compiled standards file skipped for dimension %s (%s): %s",
                dimension, json_path, exc,
            )
    md_path = compiled_dir / f"{dimension}.md"
    if md_path.exists():
        try:
            return _truncate(md_path.read_text(encoding="utf-8"), limit)
        except (OSError, UnicodeDecodeError) as exc:
            _log.warning("standards text file unreadable: %s", exc)
    return ""


def render_standards_grouped(data: object, overrides: dict | None = None) -> str:
    """Render standards as a compact JSON array grouped by principle.

    *data* is the parsed compiled-standards JSON, which comes from a file on
    disk and is not guaranteed to have the expected shape; anything other
    than a dict with a list ``principles`` renders as an empty string, and
    malformed principles or requirements within it are skipped rather than
    raising.

    The explicit structure helps local models give attention to ALL principle
    groups instead of fixating on the first ones in a flat list.

    *overrides* is the per-project ``{req_id: {param: value}}`` map read
    from the project's machine settings file (``load_overrides_file``).  When
    present, each requirement's text template is resolved before being emitted
    so that models never receive raw ``{placeholder}`` strings.
    """
    from quodeq.analysis.prompts.severity_advice import advised_severity  # noqa: PLC0415
    from quodeq.core.standards.overrides import resolve_requirement_text  # noqa: PLC0415

    if not isinstance(data, dict):
        return ""
    principles = data.get("principles")
    if not isinstance(principles, list) or not principles:
        return ""
    checklist = []
    for p in principles:
        if not isinstance(p, dict):
            continue
        requirements = []
        raw_requirements = p.get("requirements")
        if not isinstance(raw_requirements, list):
            raw_requirements = []
        for r in raw_requirements:
            if not isinstance(r, dict) or not isinstance(r.get("id"), str):
                continue
            entry = {
                "id": r["id"],
                "rule": resolve_requirement_text(r, (overrides or {}).get(r["id"])),
            }
            advised = advised_severity(r, (overrides or {}).get(r["id"]))
            if advised:
                entry["severity"] = advised
            requirements.append(entry)
        checklist.append({
            "principle": p.get("name", "Unknown"),
            "requirements": requirements,
        })
    return _json.dumps(checklist, separators=(",", ":"))
