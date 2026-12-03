// Mirror of src/quodeq/core/run/completeness.py:IncompleteReason (why a
// finished run left files unread; `incompleteReason` on run payloads).
export const INCOMPLETE_REASON = Object.freeze({
  TIME_LIMIT: 'time_limit', STOPPED: 'stopped', FAILURES: 'failures',
});
// The word a finished run's log stream ends on when the run is incomplete
// (core/run/completeness.py:INCOMPLETE_END). Not a run state: the run is done.
export const INCOMPLETE_END = 'incomplete';
