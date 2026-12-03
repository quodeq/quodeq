import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import EvaluationStatus from './EvaluationStatus.jsx';

// The header only: a finished job whose run left files unread.
vi.mock('./ScanProgress.jsx', () => ({ default: () => null }));
vi.mock('./JobStatStrip.jsx', () => ({ default: () => null }));
vi.mock('../../../api/index.js', () => ({
  getEvaluationProgress: vi.fn().mockResolvedValue({
    state: 'done', incompleteReason: 'time_limit', dimensions: [],
    coverage: { filesTotal: 50, filesRead: 29, filesFailed: 0, filesNotReached: 21, filesExcluded: 0 },
  }),
}));

function renderWithClient(ui) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const job = { jobId: 'job-1', status: 'done', source: 'internal', logs: [], dimensions: [] };

describe('the header of an incomplete run', () => {
  it('says incomplete with the files read and why, never complete', async () => {
    renderWithClient(<EvaluationStatus job={job} onDismiss={vi.fn()} />);
    expect(await screen.findByText('29 of 50 files, time limit')).toHaveClass('eval-run-pill--neutral');
    expect(screen.getByText('evaluation incomplete')).toBeTruthy();
    expect(screen.queryByLabelText('complete')).toBeNull();
    expect(screen.getByRole('button', { name: /view results/i })).toBeTruthy();
  });
});
