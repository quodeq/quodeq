import { gradeLetter } from '../../../../utils/formatters.js';
import { t } from '../../../../strings/index.js';
import { partialScoreClass, partialDimensionsTitle } from '../../../../models/runCompleteness.js';

/**
 * `partialDims`: the shown dimensions an incomplete run (files left unread)
 * scored; any sets the chip in italics with the partial tooltip, as Compare
 * and History mark such a score. 0 leaves the chip as it always was.
 */
export function GradeChip({ grade, score, pending = false, partialDims = 0 }) {
  if (pending && !grade && score == null) {
    return <span className="projects-grade projects-grade--pending" aria-label={t('projects.gradePending')} />;
  }
  if (!grade && score == null) return null;
  const cls = grade ? `projects-grade--${grade.toLowerCase()}` : 'projects-grade--x';
  // A pending card with a grade is the last known one, computed under the
  // previous formula or version: shown dimmed while the warm-up rebuilds it.
  const updating = pending ? ' projects-grade--updating' : '';
  const title = [pending && t('projects.gradeUpdating'), partialDimensionsTitle(partialDims)].filter(Boolean).join('\n');
  return (
    <span className={`projects-grade ${cls}${updating}${partialScoreClass(partialDims)}`} title={title || undefined} aria-busy={pending || undefined}>
      {score != null ? `${score} ` : ''}{gradeLetter(grade)}
    </span>
  );
}
