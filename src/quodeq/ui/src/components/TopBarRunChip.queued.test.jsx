import { describe, it, expect, vi } from 'vitest';
import { render } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { TopBarRunChip } from './TopBarRunChip.jsx';

// The topbar chip names the dimension with a pulsing dot while the run reads
// files; while it waits for the model server it says so and the dot goes.
function chip(runProgress) {
  const { container } = render(<TopBarRunChip onEvaluate={vi.fn()} evaluating runProgress={runProgress} />);
  return container.querySelector('.topbar-run-chip');
}

describe('TopBarRunChip for a queued run', () => {
  it('says waiting with no pulsing dot', () => {
    const el = chip({ dimension: 'security', percent: 40, waiting: 'waiting' });
    expect(el.querySelector('.topbar-run-chip__dim')).toHaveTextContent('waiting');
    expect(el.querySelector('.topbar-run-chip__dot')).toBeNull();
    expect(el.querySelector('.topbar-run-chip__pct')).toHaveTextContent('40%');
  });

  it('says paused for a run that stepped aside', () => {
    const el = chip({ dimension: 'security', percent: 40, waiting: 'paused' });
    expect(el.querySelector('.topbar-run-chip__dim')).toHaveTextContent('paused');
    expect(el.querySelector('.topbar-run-chip__dot')).toBeNull();
  });

  it('names the dimension with a pulsing dot when the run is not waiting', () => {
    const el = chip({ dimension: 'security', percent: 40, waiting: null });
    expect(el.querySelector('.topbar-run-chip__dim')).toHaveTextContent('security');
    expect(el.querySelector('.topbar-run-chip__dot')).not.toBeNull();
  });
});
