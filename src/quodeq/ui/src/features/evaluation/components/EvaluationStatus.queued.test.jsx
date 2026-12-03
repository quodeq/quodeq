import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import EvaluationStatus from './EvaluationStatus.jsx';

// The header only: a running job waiting its turn on the model server.
vi.mock('./ScanProgress.jsx', () => ({ default: () => null }));
vi.mock('./JobStatStrip.jsx', () => ({ default: () => null }));
vi.mock('../../../api/index.js', () => ({
  getEvaluationProgress: vi.fn().mockResolvedValue({ state: 'running', dimensions: [] }),
}));

function renderWithClient(ui) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const wait = { server: 'http://localhost:11434', ahead: 0, aside: false, since: 's' };
const job = { jobId: 'job-1', status: 'running', source: 'internal', logs: [], dimensions: [] };

describe('the header of a queued run', () => {
  it('says it waits for the model server, with a queued pill and no pulsing dot', () => {
    renderWithClient(<EvaluationStatus job={{ ...job, queueWait: wait }} onDismiss={vi.fn()} />);
    expect(screen.getByText('waiting for the model server')).toBeTruthy();
    expect(screen.getByText('queued')).toHaveClass('eval-run-pill--neutral');
    expect(screen.queryByText('evaluating')).toBeNull();
  });

  it('says paused for a manual run when the run stepped aside', () => {
    // Scoped to the header: the live feed's ticker says it too.
    const { container } = renderWithClient(<EvaluationStatus job={{ ...job, queueWait: { ...wait, aside: true } }} onDismiss={vi.fn()} />);
    expect(container.querySelector('.page-toolbar__subject').textContent).toBe('paused for a manual run');
  });

  it('goes back to evaluating once the run holds the server', () => {
    renderWithClient(<EvaluationStatus job={job} onDismiss={vi.fn()} />);
    expect(screen.getByText('evaluating')).toBeTruthy();
    expect(screen.queryByText('queued')).toBeNull();
  });
});
