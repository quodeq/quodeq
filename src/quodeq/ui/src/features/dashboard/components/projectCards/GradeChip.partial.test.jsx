import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import { GradeChip } from './ProjectCardParts.jsx';

describe('GradeChip: partial score on the repositories card', () => {
  it('sets a score an incomplete run fed in italics with the counted tooltip', () => {
    const { container } = render(<GradeChip grade="Good" score="7.4" partialDims={2} />);
    expect(container.firstChild).toHaveClass('score--partial');
    expect(container.firstChild).toHaveAttribute('title', 'Partial score: 2 dimensions come from incomplete runs');
  });

  it('leaves a score fed only by complete runs as it always was', () => {
    const { container } = render(<GradeChip grade="Good" score="7.4" />);
    expect(container.firstChild).not.toHaveClass('score--partial');
    expect(container.firstChild).not.toHaveAttribute('title');
    expect(container.firstChild.className).toBe('projects-grade projects-grade--good');
  });

  it('keeps the updating note while the warm-up rebuilds a partial card', () => {
    const { container } = render(<GradeChip grade="Good" score="7.4" pending partialDims={1} />);
    expect(container.firstChild.title).toBe('Last known grade, updating\nPartial score: 1 dimension comes from an incomplete run');
  });
});
