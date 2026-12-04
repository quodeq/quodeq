"""Argument parser setup for the Quodeq CLI."""
from __future__ import annotations

import argparse

from quodeq import __version__
from quodeq.cli_evaluate_help import EVALUATE_EPILOG
from quodeq.cli_queue_args import add_queue_args
from quodeq.core.types.severity import SEVERITY_ORDER
from quodeq.shared.utils import get_evaluations_dir

# argparse compares the raw argv string, so the choices are the plain values.
_SEVERITY_CHOICES = [s.value for s in SEVERITY_ORDER]

_DEFAULT_N_SUBAGENTS = 5
_MODE_NUMERICAL = "numerical"
_MODE_GRADES = "grades"
_OUTPUT_FLAG = "--output"
_DRY_RUN_FLAG = "--dry-run"


def _add_output_args(parser: argparse.ArgumentParser) -> None:
    """Register output and scoring mode arguments."""
    parser.add_argument(
        "-o", _OUTPUT_FLAG, default=get_evaluations_dir(), help="Reports output directory"
    )
    parser.add_argument(
        "-m", "--mode", default=_MODE_NUMERICAL,
        choices=[_MODE_NUMERICAL, _MODE_GRADES], help="Scoring mode",
    )
    parser.add_argument(
        "--evidence-only", action="store_true",
        help="Produce evidence JSON only (skip scoring)",
    )


def _add_evaluate_run_args(parser: argparse.ArgumentParser) -> None:
    """Register evaluate arguments that control HOW a run executes (dimensions,
    turns/duration/subagent budgets, verification, consolidation, incremental)."""
    parser.add_argument(
        "-d", "--dimensions", default=None,
        help="Comma-separated dimensions to evaluate (default: all)",
    )
    parser.add_argument(
        "--max-turns", type=int, default=None,
        help="Max AI conversation turns per dimension (default: 200)",
    )
    parser.add_argument(
        "--max-duration", type=int, default=None,
        help="Max seconds per dimension before terminating (default: 1800)",
    )
    parser.add_argument(
        "--n-subagents", "--max-subagents", type=int, default=_DEFAULT_N_SUBAGENTS,
        dest="n_subagents",
        help="Max parallel subagents per dimension (default: %(default)s)",
    )
    parser.add_argument(
        "--no-verify", action="store_true",
        help="Skip post-analysis verification pass",
    )
    parser.add_argument(
        "--time-limit", "--pool-budget",
        dest="pool_budget", type=int, default=None,
        help="Total evaluation time limit in seconds (0 = unlimited; default: 600). "
             "--pool-budget is a deprecated alias.",
    )
    parser.add_argument(
        "--require-complete", action="store_true", dest="require_complete",
        help="Exit with 5 when the run leaves any file unread (time limit, failed files, "
             "dimensions not reached). Also QUODEQ_REQUIRE_COMPLETE=1.",
    )
    parser.add_argument(
        "--clean-scan", action="store_true", dest="clean_scan",
        help="Force a full re-analysis, ignoring any cached findings from prior runs. "
             "By default Quodeq carries forward findings for unchanged files.",
    )
    parser.add_argument(
        "--incremental", action="store_true", dest="legacy_incremental",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--research", action="store_true", dest="research",
        help="For experiments: one run made the same way every time. Implies --clean-scan, "
             "--require-complete and --exclusive, no time limit unless --time-limit is given, and no "
             "cap on a dimension's time unless --max-duration is given. "
             "A cut-off answer is recorded as a failure for its files instead of being sent again, "
             "and files failing in a row never stop it. It stops early only when the model server does "
             "not answer: QUODEQ_FAILURE_STREAK files in a row with no answer and nothing analysed yet "
             "(API providers only, not the CLI agents). On "
             "Ollama, llama.cpp or oMLX it does not start unless the server reports the identity of "
             "every model the run calls. Cannot be combined with "
             "--incremental or --diff-from.",
    )


def _add_evaluate_scope_args(parser: argparse.ArgumentParser) -> None:
    """Register evaluate arguments that narrow WHAT gets analyzed (branch,
    scope, dry-run, diff-from)."""
    parser.add_argument(
        "--branch", default=None,
        help="Git branch to analyze (creates a temporary worktree)",
    )
    parser.add_argument(
        "--scope", default=None,
        help="Subdirectory to analyze (relative to repo root)",
    )
    parser.add_argument(
        _DRY_RUN_FLAG,
        action="store_true",
        help="Walk the pipeline without calling a model. The last line of stdout is the "
             "resolved settings as one JSON object. Nothing is added to your evaluations: the "
             "run folder goes to ~/.quodeq/dry-runs (the last 10 per project are kept), "
             "whatever --output says",
    )
    parser.add_argument(
        "--diff-from",
        default=None,
        metavar="REF",
        help=(
            "PR mode: analyze only files changed since <ref> (e.g., "
            "origin/develop). Mutually exclusive with --incremental. "
            "Produces evidence only — no scored evaluation reports."
        ),
    )


def _add_evaluate_sarif_args(parser: argparse.ArgumentParser) -> None:
    """Register evaluate arguments controlling optional SARIF output."""
    parser.add_argument(
        "--sarif",
        default=None,
        metavar="PATH",
        help="Also write findings as a SARIF 2.1.0 file at PATH (for GitHub code scanning / GitLab).",
    )
    parser.add_argument(
        "--min-severity",
        default=None,
        choices=_SEVERITY_CHOICES,
        help="When writing SARIF, drop findings below this severity.",
    )
    parser.add_argument(
        "--with-snippets",
        action="store_true",
        dest="with_snippets",
        help="Include code snippets in SARIF output (off by default; snippets leave the machine when uploaded).",
    )


def _add_evaluate_args(parser: argparse.ArgumentParser) -> None:
    """Register arguments for the evaluate subcommand."""
    parser.add_argument("repo", help="Path or URL to the repository")
    parser.add_argument(
        "-l", "--language", default=None, help="Language (overrides auto-detection)"
    )
    _add_output_args(parser)
    parser.add_argument(
        "--no-prescan", action="store_true", help="Skip source-file counting"
    )
    _add_evaluate_run_args(parser)
    _add_evaluate_scope_args(parser)
    add_queue_args(parser)
    _add_evaluate_sarif_args(parser)


def _add_ci_subcommand(subparsers) -> None:
    """Register the `ci report` subcommand."""
    ci_parser = subparsers.add_parser("ci", help="CI integration commands")
    ci_sub = ci_parser.add_subparsers(dest="ci_action")
    report_parser = ci_sub.add_parser("report", help="Post evaluation results as PR review")
    report_parser.add_argument("--evaluation-dir", required=True, help="Path to evaluation output directory")
    report_parser.add_argument("--owner", required=True, help="GitHub repository owner")
    report_parser.add_argument("--repo", required=True, help="GitHub repository name")
    report_parser.add_argument("--pr", type=int, required=True, help="Pull request number")
    report_parser.add_argument(
        "--token",
        help="GitHub token. Prefer the GITHUB_TOKEN env var: a token passed "
             "here is visible in shell history and process listings.",
    )
    report_parser.add_argument("--duration", type=int, help="Evaluation duration in seconds")
    report_parser.add_argument(
        "--baseline-dir",
        help="Path to baseline evaluation directory for new vs. existing classification (optional)",
    )
    report_parser.add_argument(
        "--artifact-url",
        help="URL to the workflow run page where the evaluation artifact can be downloaded (optional)",
    )
    report_parser.add_argument(
        "--from-evidence",
        action="store_true",
        dest="from_evidence",
        help=(
            "Read violations from <evaluation-dir>/evidence/<dim>_evidence.jsonl "
            "instead of scored evaluation/<dim>.json reports. Use for PR diff "
            "mode runs that skip the scoring phase."
        ),
    )


def _add_export_subcommand(subparsers) -> None:
    """Register the `export sarif` subcommand."""
    export_parser = subparsers.add_parser("export", help="Export findings in machine-readable formats")
    export_parser.set_defaults(handler_command="export")
    export_sub = export_parser.add_subparsers(dest="export_format")
    sarif_parser = export_sub.add_parser("sarif", help="Export findings as a SARIF 2.1.0 file")
    sarif_parser.add_argument("--evaluation-dir", required=True, help="Directory containing evaluation/<dim>.json reports")
    sarif_parser.add_argument("-o", _OUTPUT_FLAG, required=True, help="Path to write the .sarif file")
    sarif_parser.add_argument(
        "--min-severity", default=None, choices=_SEVERITY_CHOICES,
        help="Drop findings below this severity.",
    )
    sarif_parser.add_argument(
        "--with-snippets", action="store_true", dest="with_snippets",
        help="Include code snippets (off by default; snippets leave the machine when uploaded).",
    )


def _add_review_subcommand(subparsers) -> None:
    """Register the `review` subcommand."""
    review_parser = subparsers.add_parser(
        "review",
        help="Run Quodeq locally and post findings as a PR review (uses gh CLI)",
    )
    review_parser.add_argument(
        "--pr",
        type=int,
        help="PR number to post to (default: auto-detect from current branch)",
    )
    review_parser.add_argument(
        "--dimensions",
        help=(
            "Dimensions to evaluate (comma-separated). Accepts full names or aliases: "
            "sec, rel, mnt, perf, flex, ux. Default: all dimensions."
        ),
    )
    review_parser.add_argument(
        "--time-limit", "--pool-budget",
        dest="pool_budget", type=int,
        help="Total time budget in seconds for the evaluation (default: 300). "
             "--pool-budget is a deprecated alias.",
    )
    review_parser.add_argument(
        _OUTPUT_FLAG,
        help="Evaluation output directory (default: ~/.quodeq/evaluations)",
    )
    review_parser.add_argument(
        _DRY_RUN_FLAG,
        action="store_true",
        dest="dry_run",
        help="Build the review but do not post it",
    )
    review_parser.add_argument(
        "--yes",
        action="store_true",
        dest="yes",
        help="Post without the interactive confirmation (a non-interactive run never asks)",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser with all subcommands."""
    parser = argparse.ArgumentParser(prog="quodeq")
    parser.add_argument("--version", action="version", version=f"quodeq {__version__ or 'unknown'}")
    subparsers = parser.add_subparsers(dest="command")

    dashboard_parser = subparsers.add_parser("dashboard", help="Run the dashboard")
    dashboard_parser.set_defaults(handler_command="dashboard")

    stop_parser = subparsers.add_parser(
        "stop", help="Stop the dashboard window and its API (running evaluations keep going)",
    )
    stop_parser.set_defaults(handler_command="stop")
    status_parser = subparsers.add_parser(
        "status", help="Show the dashboard window, its API and the running evaluations",
    )
    status_parser.set_defaults(handler_command="status")
    restart_parser = subparsers.add_parser(
        "restart", help="Stop the dashboard window and its API, then open them again",
    )
    restart_parser.set_defaults(handler_command="restart")
    upgrade_parser = subparsers.add_parser(
        "upgrade", help="Upgrade quodeq with the tool it was installed with (pip, pipx, uv or Homebrew)",
    )
    upgrade_parser.add_argument(
        _DRY_RUN_FLAG, action="store_true", help="Print the upgrade command without running it",
    )
    upgrade_parser.set_defaults(handler_command="upgrade")

    evaluate_parser = subparsers.add_parser(
        "evaluate", help="Run evaluation (auto-detects language)",
        epilog=EVALUATE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_evaluate_args(evaluate_parser)
    evaluate_parser.set_defaults(handler_command="evaluate")

    _add_ci_subcommand(subparsers)
    _add_export_subcommand(subparsers)
    _add_review_subcommand(subparsers)

    return parser
