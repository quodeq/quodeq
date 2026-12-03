"""Composition/wiring: the one sanctioned place services import data concretions.

Convention (documented in ARCHITECTURE.md): services import data-layer
functions from this module instead of reaching into ``quodeq.data.*``
directly, so every services -> data edge is visible in one place.
tests/tools/test_services_data_imports.py enforces it as a shrink-only
ratchet over today's edges. Contents are plain re-exports grouped by
concern; the Protocols services accept as injected seams live in
``services/ports.py``, never here. A few re-exports (the filesystem report
parser, the shared-results git plumbing) pull in a fair amount of the data
layer; keeping every edge visible here outweighs staying thin.
"""
from __future__ import annotations

# Per-project JSON artifacts: repository_info.json, scan.json.
from quodeq.data.fs.project_files import (  # noqa: F401
    list_project_dirs, project_dir_exists,
    read_repository_info,
    read_scan_json,
    read_scan_total_files,
    remove_project_dir,
    repository_info_exists,
    scan_json_exists,
    write_repository_info,
)

# Per-project deleted.json suppression store (format + lock).
from quodeq.data.fs.deleted_store import (  # noqa: F401
    FILENAME as DELETED_FILENAME,
    locked_deleted_store,
    read_deleted_entries,
    write_deleted_entries,
)

# Per-dimension report file builder + writer.
from quodeq.data.fs.dimension_report.report_io import write_dimension_report  # noqa: F401

# NOTE: LocalFileBackend (data.cache_store.local) is deliberately NOT
# re-exported here. Its module (via CacheEntry.quodeq_version) reaches the
# top-level ``quodeq`` package, whose ``main()`` deferred-imports
# ``quodeq.cli`` -- which pulls httpx/pydantic. This module is imported by
# nearly every services module (including services/scoring, itself reached
# from tests/core), so adding the edge here would make httpx/pydantic
# transitively reachable from inner-layer test files
# (tests/tools/test_no_framework_transitivity.py). evaluation_mixin.py keeps
# a narrowly-scoped deferred import instead (see its ``open_cache``).

# Run-directory readers and discard-time cleanup mechanics.
from quodeq.data.fs.run_files import (  # noqa: F401
    count_eval_files,
    dimension_evidence_file, dimension_queue_file,
    dimension_report_exists,
    evidence_file_size, file_mtime,
    has_fingerprint_files,
    list_dimension_evidence,
    queue_file_exists,
    read_dispatched_cache_keys,
    read_queue_files_count, read_queue_state,
    read_run_manifest,
    read_run_state,
    read_run_status_json,
    remove_matching_files,
    run_fingerprint, run_settings_stamp,
    tail_run_log,
)

# Run-directory removal (rmtree) and reports-root fallback scanning.
from quodeq.data.fs.run_dirs import (  # noqa: F401
    only_legacy_dry_runs, project_run_dirs, remove_run_directory, run_dimension_ids, run_listing_stamp, scan_reports_root_for_run,
)
from quodeq.data.fs.standards_scan import file_stamp, scoring_content_hash, standard_files  # noqa: F401

# Run-artifact copy/replace mechanics (shared-repo publish staging).
from quodeq.data.fs.run_artifacts import (  # noqa: F401
    copy_file_if_exists,
    copy_matching_files, copy_reports_plain,
    ensure_dir,
    read_json_object,
    replace_json_file,
)

# Repo-identity index (.repo_index.json) raw JSON read/write mechanics.
from quodeq.data.fs.repo_index_store import read_repo_index, write_repo_index  # noqa: F401

# Agent stream files.
from quodeq.data.fs.stream_files import (  # noqa: F401
    count_active_agent_streams, count_files_in_stream, decode_jsonl_objects, iter_stream_lines,
    latest_dim_activity_mtime,
)

# Legacy per-run evaluation/*.json finding details (SQL twin:
# quodeq.data.sqlite.findings_queries.read_finding_details).
from quodeq.data.fs.report_files import list_report_files, read_report_json, report_file  # noqa: F401
from quodeq.data.fs.report_parser.finding_details import (  # noqa: F401
    eval_report_dimensions, iter_eval_reports,
    iter_readable_eval_reports,
    read_eval_report,
    read_finding_details_from_json_eval,
)

# Git clone subprocess invocation.
from quodeq.data.fs.repo_clone import clone_repo  # noqa: F401
from quodeq.data.fs.git_access_probe import ProbeResult, probe_remote  # noqa: F401
from quodeq.data.fs.git_pin import pinned_git_config  # noqa: F401
from quodeq.data.fs.repo_refresh import RefreshResult, refresh_working_copy  # noqa: F401

# Per-run findings-table reads (SQL stays in the adapter) and their row-dict → Finding mapper.
from quodeq.data.sqlite.findings_queries import (  # noqa: F401
    find_dismissed_matching,
    read_active_findings,
    read_finding_details,
)
from quodeq.data.sqlite.findings_queries import read_run_key_sets as read_run_key_sets_from_db  # noqa: F401

# A run's finding identity keys from its evaluation reports (the twin of
# ``read_run_key_sets_from_db`` for a run without an evaluation.db), and the
# check that decides between the two.
from quodeq.data.fs.report_parser import has_evaluation_db, read_report_key_sets  # noqa: F401
from quodeq.data.sqlite.row_mappers import row_to_finding  # noqa: F401
from quodeq.data.sqlite.connection import evaluation_db_stamp  # noqa: F401

# Custom-standard file mechanics (see StandardsStore in services/ports.py).
from quodeq.data.fs.standards_store import (  # noqa: F401
    compiled_exists, ensure_evaluators_dir,
    read_standard_payload,
    standard_modified_date,
    remove_standard,
    resolve_jailed_standard_path,
    standard_exists,
    standard_path,
    write_standard_payload,
)

# Project action log (dismiss/verify events) + legacy dismissed.json fold-in.
from quodeq.data.actions_log import (  # noqa: F401
    ACTIONS_LOG_FILENAME,
    ActionLogWriter,
    merge_action_log_files,
    read_action_events,
)
from quodeq.data.migrations.dismissed_json_to_actions_log import migrate_if_needed  # noqa: F401

# Per-project suppression_rules.json pattern store.
from quodeq.data.fs.suppression_rules import SUPPRESSION_RULES_FILENAME, load_suppression_rules  # noqa: F401

# Evaluator req-id -> principle-name mapping, compiled-refs lookup, and the
# closed-dimension-set check.
from quodeq.data.fs.standards_loader import (  # noqa: F401
    build_req_refs_lookup, is_known_dimension, load_compiled_refs, read_req_to_principle_map,
)

# Per-project standards-visibility preferences.
from quodeq.data.fs.standards_prefs import load_project_standards, remove_project_settings, settings_reports_root  # noqa: F401

# Filesystem report parser: JSON/markdown eval-report parsing.
from quodeq.data.fs.report_parser import OVERALL_PRINCIPLE, parse_eval_from_json, parse_eval_markdown  # noqa: F401

# Event Log reader.
from quodeq.data.events.reader import EventLogReader  # noqa: F401

# SQLite run index (module, for its attribute-style callers) + the specific
# names services import by name, plus the store that owns the index connection.
from quodeq.data.sqlite import run_index  # noqa: F401
from quodeq.data.sqlite.run_index import (  # noqa: F401
    RunRow,
    list_runs_for_project,
    open_index,
    sync_index,
)
from quodeq.data.sqlite.run_index_store import RunIndexStore  # noqa: F401

# External (CLI-started) run liveness resolution: safe run-id segment check
# and the .pid file read.
from quodeq.data.fs.report_parser.external_pid import (  # noqa: F401
    is_safe_run_segment,
    resolve_external_pid,
)

# AI client discovery: CLI ``/models`` subprocess + Anthropic HTTP API.
from quodeq.data.cli_models import CatalogUnavailable, fetch_cli_model_catalog, run_cli_models_command, supports_model_catalog  # noqa: F401,E501
from quodeq.data.copilot_models import fetch_copilot_models  # noqa: F401

# Run discovery + report aggregation (filesystem report parser).
from quodeq.data.fs.report_parser.runs import (  # noqa: F401
    RunInfo,
    list_runs,
    read_run_data,
    read_run_scalars,
    safe_read_dir,
)

# Which grade formula a run's grade tables embody (score cache versions).
from quodeq.data.fs.grades_stamp_store import read_grades_stamp  # noqa: F401

# Repo-URL validation + child-project discovery.
from quodeq.data.fs.repo_handler import is_valid_repo_url  # noqa: F401
from quodeq.data.fs.children import find_children  # noqa: F401

# Shared-results repo: clone lifecycle, git, layout/format checks, paths, URL validation.
from quodeq.data.fs.shared_repo import (  # noqa: F401
    DEFAULT_GIT_TIMEOUT_S,
    MARKER_FILENAME,
    PUBLISHED_META_FILENAME,
    ProgressCallback,
    ProgressUpdate,
    RepoFormat,
    bootstrap_repo_layout,
    check_repo_format,
    clone_lock,
    ensure_shared_clone,
    last_synced_at,
    published_meta,
    read_state,
    refresh_shared_clone,
    remove_clone_dir,
    run_git,
    stage_publish_paths,
    shared_cache_dir,
    shared_evaluations_root,
    shared_index_db_path,
    shared_score_cache_path,
    sync_shared_index,
    validate_remote_url,
)

# Run status + dim-state file names and readers.
from quodeq.data.fs.report_parser.run_dates import project_run_dates  # noqa: F401
from quodeq.data.git_cli import GIT_FLAG_C, remote_origin_url_raw, run_git as git_stdout  # noqa: F401
from quodeq.data.fs.run_status_store import (  # noqa: F401
    STATUS_FILENAME,
    UnsupportedSchemaError,
    read_status,
)
from quodeq.data.fs.dimensions_state_store import (  # noqa: F401
    FILENAME as DIMENSIONS_FILENAME,
    read_dimensions,
)

# SQL grade tables + findings projection.
from quodeq.data.sqlite.state_store import SQLiteStateStore  # noqa: F401
from quodeq.data.sqlite.findings_repository import SqliteFindingsRepository  # noqa: F401
# Score-cache store (connection + row-level reads/writes).
from quodeq.data.sqlite.score_cache_db import (  # noqa: F401
    CACHE_WRITER_EPOCH,
    open_score_cache,
    score_cache_path_override,
    score_cache_session,
)
from quodeq.data.sqlite.score_cache_rows import row_dimension, scalar_dimension  # noqa: F401
from quodeq.data.sqlite.score_cache_store import (  # noqa: F401
    load_map_snapshots, load_run_changes, load_run_key_sets, read_cached_project_summary, read_cached_rows,
    read_last_project_summary_cached, read_project_summary_or_last, save_map_snapshots, store_run_keys,
    write_cached_project_summary, write_cached_rows,
)
# Connection-owning score-cache operations: services never open the cache or catch driver errors.
from quodeq.data.sqlite.score_cache_access import (  # noqa: F401
    RunKeyStore, ScoreCacheError, forget_project_scores, persisted_run_key_sets, read_project_rows,
    read_project_summary, run_key_store, save_run_change, save_run_keys, take_run_changes, write_project_summary,
    write_run_rows,
)

# Live evidence tally (heartbeat + scan-progress counters).
from quodeq.data.fs.evidence_tally import FindingTally, IncrementalTally, classify_finding, tally_unique_findings  # noqa: F401
from quodeq.services._process_owners import DEFAULT_LIVE_TALLY_MEMO, DEFAULT_SINGLE_FLIGHT, DEFAULT_WALK_CACHE, LiveTallyMemo, SingleFlight, WalkCache  # noqa: F401

# Local git repo statistics.
from quodeq.data.fs.git_stats import checked_out_branch, count_commits_since, last_fetched_mtime  # noqa: F401

# Project-identity index (project_index.json): load/save + the identity key
# a project resolves to. The api layer reaches this via the public facade
# ``services/project_index.py`` instead of importing this module directly
# (an api module must not import a services underscore module); services
# code (e.g. project_registration.py, for ProjectIdentity) imports it here.
from quodeq.data.fs.project_index import (  # noqa: F401
    ProjectIdentity,
    ProjectRepository,
    index_key,
    load_index,
    save_index,
)

# Project registration: remote-url resolution + validation.
from quodeq.data.fs.project_resolver import resolve_project_uuid  # noqa: F401
from quodeq.data.fs.repo_validation import validate_remote_url  # noqa: F401

# Grade-formula params file + grade recomputation over a run's event log.
from quodeq.data.fs.grade_formula_store import (  # noqa: F401
    clear_rescore_pending,
    grade_formula_path,
    is_custom,
    load_params,
    mark_rescore_pending,
    rescore_marker_path,
    rescore_pending,
    reset_params,
    save_params,
)
from quodeq.data.projection.grade_projector import (  # noqa: F401
    GradeInputs, compute_run_grades, load_grade_inputs, recompute_grades,
)
