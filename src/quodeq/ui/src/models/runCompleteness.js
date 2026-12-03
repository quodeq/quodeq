/**
 * What the UI says about a run that ran to its end but left files unread.
 * Such a run is `done` like any finished one, and still feeds the Overview,
 * the trend and Compare; its payloads add `incompleteReason` and `coverage`
 * (file analyses: files x dimensions). A complete run carries neither, so
 * everything here returns null for it and adds no chrome.
 */
import { t } from '../strings/index.js';
import { pluralKey } from '../utils/plural.js';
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

/** The class that sets a partial score in italics, as History and Compare do. */
const PARTIAL_SCORE_CLASS = 'score--partial';

/** ` score--partial` to append to a score's classes when `partial`; '' otherwise. */
export function partialScoreClass(partial) {
  return partial ? ` ${PARTIAL_SCORE_CLASS}` : '';
}

/**
 * `Partial score: 2 dimensions come from incomplete runs`, for a score an
 * incomplete run fed `count` dimensions of; null for 0 (no mark).
 */
export function partialDimensionsTitle(count) {
  if (!count) return null;
  return t(pluralKey(count, 'compare.partialScoreOne', 'compare.partialScore'), { count });
}

/** `Partial score: it comes from an incomplete run`, for one dimension's or principle's score. */
export function partialFromRunTitle() {
  return t('compare.partialFromRun');
}
