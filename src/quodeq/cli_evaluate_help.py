"""The epilog of ``quodeq evaluate --help``: progress-line legend and exit codes."""
from __future__ import annotations

# Spells out the single-letter counters in the progress lines the scan emits.
# They are abbreviated there to keep the line readable at a glance.
EVALUATE_EPILOG = """\
progress lines:
  [security] 1m30s | 13 v · 316 c · 4 s · 2 u | files 105/200 | 5 agents

  v  violations found so far
  c  compliance findings found so far
  s  suppressed: findings you already dismissed or deleted, not counted in v
  u  unmapped: findings quarantined for naming a principle outside the
     standard, not counted in v either

  s and u only appear when non-zero.

exit codes:
  0  the run finished; a run cut by --time-limit keeps what it read
  1  the run could not start or failed, or gave up waiting for the
     model server (--queue-timeout)
  2  bad arguments, or an AI_EFFORT, AI_TEMPERATURE, AI_SEED or
     QUODEQ_FILES_PER_CALL the provider does not take
  4  a dimension stopped after files failed in a row; its report covers
     only the files read before that
  5  --require-complete: the run left files unread (time limit, failed
     files or dimensions not reached)
"""
