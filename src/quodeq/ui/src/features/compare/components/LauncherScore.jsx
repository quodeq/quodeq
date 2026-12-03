import { scoreColorClass } from '../../../utils/formatters.js';
import { partialScoreClass, partialDimensionsTitle } from '../../../models/runCompleteness.js';
import { score1 } from '../compareFormatters.js';

/**
 * A score shown beside a menu entry, tinted by its grade band. `partialDims`:
 * how many of the project's dimensions an incomplete run fed (italic when any).
 */
export default function LauncherScore({ score, partialDims = 0 }) {
  return (
    <span
      className={`compare-dueltrigger__itemScore ${scoreColorClass(score)}${partialScoreClass(partialDims)}`}
      title={partialDimensionsTitle(partialDims) ?? undefined}
    >
      {score1(score)}
    </span>
  );
}
