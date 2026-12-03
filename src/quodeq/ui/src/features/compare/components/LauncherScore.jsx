import { scoreColorClass } from '../../../utils/formatters.js';
import { partialScoreClass, partialDimensionsTitle } from '../../../models/runCompleteness.js';
import { score1 } from '../compareFormatters.js';

/**
 * A project's score, tinted by its grade band. `partialDims`: how many of the
 * project's dimensions an incomplete run fed; any sets it in italics with the
 * Partial score tooltip, none leaves it plain.
 */
export function ProjectScore({ className, score, partialDims = 0 }) {
  return (
    <span className={`${className} ${scoreColorClass(score)}${partialScoreClass(partialDims)}`} title={partialDimensionsTitle(partialDims) ?? undefined}>
      {score1(score)}
    </span>
  );
}

/** A score shown beside a menu entry. */
export default function LauncherScore({ score, partialDims = 0 }) {
  return <ProjectScore className="compare-dueltrigger__itemScore" score={score} partialDims={partialDims} />;
}
