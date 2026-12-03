import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import RunList from './RunList.jsx';

const base = { dims: ['security'], score: 7.1, grade: 'Good', origin: null, startedAt: '2026-12-02T10:00:00+00:00', counts: null, pending: false };
const coverage = { filesTotal: 50, filesRead: 29, filesFailed: 0, filesNotReached: 21, filesExcluded: 0 };
const incomplete = { ...base, runId: 'i', partial: false, status: 'done', incompleteReason: 'time_limit', coverage };
const complete = { ...base, runId: 'd', partial: false, status: 'done', score: 8.4, startedAt: '2026-12-01T10:00:00+00:00' };

describe('RunList incomplete runs', () => {
  it('an incomplete run reads its coverage and reason, and its score reads as partial', () => {
    render(<RunList rows={[incomplete]} selectedId="i" onSelect={vi.fn()} hoverId={null} onHover={vi.fn()} />);
    expect(screen.getByText(/incomplete · 29 of 50 files, time limit/)).toBeInTheDocument();
    expect(screen.getByText('7.1')).toHaveClass('rl-row__score--partial');
    expect(screen.getByText('7.1')).toHaveAttribute('title', expect.stringMatching(/^Partial score/));
  });

  it('a complete run adds no scope and no partial mark', () => {
    render(<RunList rows={[complete]} selectedId="d" onSelect={vi.fn()} hoverId={null} onHover={vi.fn()} />);
    expect(screen.queryByText(/incomplete/)).toBeNull();
    expect(screen.getByText('8.4')).not.toHaveClass('rl-row__score--partial');
    expect(screen.getByText('8.4')).not.toHaveAttribute('title');
  });
});
