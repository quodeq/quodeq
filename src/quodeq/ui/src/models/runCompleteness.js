/**
 * What the UI says about a run that ran to its end but left files unread.
 * Such a run is `done` like any finished one, and still feeds the Overview,
 * the trend and Compare; its payloads add `incompleteReason` and `coverage`
 * (file analyses: files x dimensions). A complete run carries neither, so
 * everything here returns null for it and adds no chrome.
 */
import { t } from '../strings/index.js';
import { INCOMPLETE_REASON } from '../vocab/incompleteReason.js';

const REASON_KEYS = Object.freeze({
  [INCOMPLETE_REASON.TIME_LIMIT]: 'run.incompleteReasonTimeLimit',
  [INCOMPLETE_REASON.STOPPED]: 'run.incompleteReasonStopped',
  [INCOMPLETE_REASON.FAILURES]: 'run.incompleteReasonFailures',
});

/** True for a run that ran to its end with files unread. */
export function isIncompleteRun(run) {
  return Boolean(run?.incompleteReason);
}

/** Why the run left files unread, in plain words; null when unknown. */
export function incompleteReasonLabel(reason) {
  const key = REASON_KEYS[reason];
  return key ? t(key) : null;
}

/** `29 of 50 files`; null when the run is complete or recorded no coverage. */
export function incompleteCoverageLabel(run) {
  const c = isIncompleteRun(run) ? run.coverage : null;
  if (!c || !Number.isFinite(c.filesRead) || !Number.isFinite(c.filesTotal)) return null;
  return t('run.incompleteCoverage', { read: c.filesRead, total: c.filesTotal });
}

/** `29 of 50 files, time limit`; null for a complete run. */
export function incompleteSummary(run) {
  if (!isIncompleteRun(run)) return null;
  const parts = [incompleteCoverageLabel(run), incompleteReasonLabel(run.incompleteReason)].filter(Boolean);
  return parts.length ? parts.join(t('run.incompleteSeparator')) : t('run.incompleteLabel');
}
