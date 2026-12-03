import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { RunHistoryTooltip } from './RunHistoryPanel.jsx';

const point = { dateLabel: '2 Dec', numericAverage: 7.1, overallGrade: 'Good', majors: 0, openTypes: 1, dimensionsCount: 7, accumulatedDimensionsCount: 7 };
const coverage = { filesTotal: 50, filesRead: 29, filesFailed: 0, filesNotReached: 21, filesExcluded: 0 };

describe('RunHistoryTooltip incomplete runs', () => {
  it('says a point from an incomplete run is a partial score, with its coverage and reason', () => {
    render(<RunHistoryTooltip active payload={[{ payload: { ...point, incompleteReason: 'time_limit', coverage } }]} />);
    expect(screen.getByText('Partial score · 29 of 50 files, time limit')).toBeInTheDocument();
  });

  it('adds nothing for a complete run', () => {
    render(<RunHistoryTooltip active payload={[{ payload: point }]} />);
    expect(screen.queryByText(/Partial score/)).toBeNull();
  });
});
