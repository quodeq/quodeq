import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import LiveViolationsFeed from './LiveViolationsFeed.jsx';
import { withQueryClient } from '../../../test-utils/withQueryClient.jsx';
import { getEvaluationProgress } from '../../../api/index.js';

// A run waiting for the model server is not scanning: the feed's head, the
// current dimension, the latest group and the footer say it waits, and no
// dot pulses. A run that holds the server keeps today's look.
vi.mock('../../../api/index.js', () => ({ getEvaluationProgress: vi.fn() }));

const wait = { server: 'http://localhost:11434', ahead: 1, aside: false, since: 's', holder: null };
const finding = { severity: 'major', title: 'Unchecked input', file: 'a.py', principle: 'p1', line: 3 };
const progress = {
  currentDimension: 'security',
  dimensions: [{ id: 'security', state: 'running', files: { taken: 2, total: 5 } }],
};
const diffProgress = { dimensions: [
  { id: 'security', state: 'running', estimateReason: 'diff', files: { taken: 1, total: 4 }, compliance: null },
] };

function renderFeed(job, liveViolations = { security: [finding] }) {
  const QC = withQueryClient();
  return render(<QC><LiveViolationsFeed job={{ jobId: 'j', status: 'running', ...job }} liveViolations={liveViolations} /></QC>);
}

async function footer(container) {
  await waitFor(() => expect(container.querySelector('.vlive-footer')).toHaveTextContent('3 files queued'));
  return container.querySelector('.vlive-footer');
}

describe('the live feed of a run waiting for the model server', () => {
  beforeEach(() => { getEvaluationProgress.mockReset(); getEvaluationProgress.mockResolvedValue(progress); });

  it('says the run waits instead of scanning, and nothing pulses', async () => {
    const { container } = renderFeed({ queueWait: wait });
    const foot = await footer(container);
    expect(foot).toHaveTextContent('waiting · 3 files queued');
    expect(foot.querySelector('.vlive-footer__dot')).toBeNull();
    expect(container.querySelector('.vlive-counter')).toHaveTextContent('1 new · waiting');
    expect(container.querySelector('.vlive-dimension-scanning')).toBeNull();
    expect(container.querySelector('.vlive-dimension-status')).toHaveTextContent('waiting');
    expect(container.querySelector('.vticker-state--paused')).toHaveTextContent('waiting');
  });

  it('says paused for a run that stepped aside for a manual run', async () => {
    const { container } = renderFeed({ queueWait: { ...wait, aside: true } });
    const foot = await footer(container);
    expect(foot).toHaveTextContent('paused · 3 files queued');
    expect(container.querySelector('.vlive-counter')).toHaveTextContent('1 new · paused');
    expect(container.querySelector('.vlive-dimension-status')).toHaveTextContent('paused');
    expect(container.querySelector('.vticker-state--paused').textContent).toBe('paused for a manual run');
  });

  it('keeps scanning, streaming and the live dots for a run that holds the server', async () => {
    const { container } = renderFeed({});
    const foot = await footer(container);
    expect(foot).toHaveTextContent('scanning for more · 3 files queued');
    expect(foot.querySelector('.vlive-footer__dot')).not.toBeNull();
    expect(container.querySelector('.vlive-counter')).toHaveTextContent('1 new · streaming');
    expect(container.querySelector('.vlive-dimension-scanning')).toHaveTextContent('scanning');
    expect(container.querySelector('.vticker-state')).toHaveTextContent('live');
    expect(container.querySelector('.vticker-state--paused')).toBeNull();
  });
});

describe('a clean diff-review dimension while the run waits', () => {
  beforeEach(() => { getEvaluationProgress.mockReset(); getEvaluationProgress.mockResolvedValue(diffProgress); });

  it('reads waiting, still', async () => {
    renderFeed({ queueWait: wait }, {});
    const row = await screen.findByText('security');
    const label = row.closest('.vlive-dimension-label');
    expect(label.querySelector('.vlive-dimension-status')).toHaveTextContent('waiting');
    expect(label.querySelector('.vlive-dimension-scanning')).toBeNull();
  });

  it('reads paused for a run that stepped aside', async () => {
    renderFeed({ queueWait: { ...wait, aside: true } }, {});
    const row = await screen.findByText('security');
    expect(row.closest('.vlive-dimension-label').querySelector('.vlive-dimension-status')).toHaveTextContent('paused');
  });

  it('reads scanning while the run holds the server', async () => {
    renderFeed({}, {});
    const row = await screen.findByText('security');
    // Exactly what cleanDimStatus printed for a running dimension before.
    expect(row.closest('.vlive-dimension-label').querySelector('.vlive-dimension-scanning').textContent).toBe('scanning');
  });
});
