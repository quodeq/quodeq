import { describe, it, expect, vi } from 'vitest';
import { render, within } from '@testing-library/react';
import CompareDuelVerdict from './CompareDuelVerdict.jsx';
import CompareDuelTable from './CompareDuelTable.jsx';
import CompareFleetMatrix from './CompareFleetMatrix.jsx';
import LauncherScore from './LauncherScore.jsx';

const PARTIAL = 'score--partial';
const row = (over) => ({ id: over.name, name: over.name, score: 7, partialDims: 0, dims: [], ...over });

// Alpha's security came from an incomplete run; beta is complete throughout.
function makeDuel() {
  return {
    a: row({ name: 'alpha', score: 7.5, partialDims: 1 }),
    b: row({ name: 'beta', score: 6.5 }),
    ready: true,
    gap: 1,
    dimensions: [
      { key: 'security', label: 'security', a: 7, b: 6, gap: 1, shared: true, partialA: true, partialB: false },
      { key: 'usability', label: 'usability', a: 8, b: 7, gap: 1, shared: true, partialA: false, partialB: false },
    ],
    sharedCount: 2,
    principles: [],
    trend: { a: [], b: [] },
  };
}

describe('Compare duel: partial scores', () => {
  it('the verdict sets a partial project score in italics with the counted tooltip', () => {
    const { container } = render(<CompareDuelVerdict duel={makeDuel()} onOpenProject={vi.fn()} />);
    const [a, b] = container.querySelectorAll('.compare-duel-verdict__score');
    expect(a).toHaveClass(PARTIAL);
    expect(a).toHaveAttribute('title', 'Partial score: 1 dimension comes from an incomplete run');
    expect(b).not.toHaveClass(PARTIAL);
    expect(b).not.toHaveAttribute('title');
  });

  it('the table marks only the side and dimension an incomplete run fed', () => {
    const { container } = render(<CompareDuelTable duel={makeDuel()} />);
    const rows = [...container.querySelectorAll('.compare-duel-table__row')];
    const sec = rows.find((r) => within(r).queryByText('security'));
    const use = rows.find((r) => within(r).queryByText('usability'));
    const [secA, secB] = sec.querySelectorAll('.compare-duel-table__score');
    expect(secA).toHaveClass(PARTIAL);
    expect(secA).toHaveAttribute('title', 'Partial score: it comes from an incomplete run');
    expect(secB).not.toHaveClass(PARTIAL);
    expect(use.querySelectorAll(`.${PARTIAL}`)).toHaveLength(0);
  });
});

describe('Compare fleet: partial scores', () => {
  const board = [{ key: 'security', label: 'security' }];
  const rows = [
    row({ name: 'alpha', partialDims: 1, dims: [{ key: 'security', label: 'security', score: 6, fromIncompleteRun: true }] }),
    row({ name: 'beta', dims: [{ key: 'security', label: 'security', score: 8, fromIncompleteRun: false }] }),
  ];

  it('the matrix marks the partial overall score and dimension tile, and nothing else', () => {
    const { container } = render(<CompareFleetMatrix rows={rows} board={board} fleetScore={7} onOpenProject={vi.fn()} onOpenProjectDimension={vi.fn()} />);
    const overall = [...container.querySelectorAll('.compare-heat__overall')];
    const tiles = [...container.querySelectorAll('.compare-heat__tile')];
    expect(overall.filter((el) => el.classList.contains(PARTIAL))).toHaveLength(1);
    expect(tiles.filter((el) => el.classList.contains(PARTIAL))).toHaveLength(1);
    expect(tiles.find((el) => el.classList.contains(PARTIAL)).title).toContain('Partial score: it comes from an incomplete run');
    expect(tiles.find((el) => !el.classList.contains(PARTIAL)).title).not.toContain('Partial');
  });

  it('a launcher score is marked only when an incomplete run fed it', () => {
    const { container, rerender } = render(<LauncherScore score={6} partialDims={2} />);
    expect(container.firstChild).toHaveClass(PARTIAL);
    expect(container.firstChild).toHaveAttribute('title', 'Partial score: 2 dimensions come from incomplete runs');
    rerender(<LauncherScore score={6} />);
    expect(container.firstChild).not.toHaveClass(PARTIAL);
    expect(container.firstChild).not.toHaveAttribute('title');
  });
});
