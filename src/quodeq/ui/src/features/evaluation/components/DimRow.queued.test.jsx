import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import DimRow from './DimRow.jsx';

// The running dimension's dot pulses while the run reads files and rests
// while it waits for the model server (or stepped aside for a manual run:
// the details panel passes the same flag for both).
const running = { id: 'security', state: 'running', files: { taken: 2, total: 5 } };

describe('DimRow of the running dimension', () => {
  it('rests the dot while the run waits', () => {
    const { container } = render(<DimRow dim={running} waiting />);
    expect(container.querySelector('.scan-progress__dim-dot--running')).toBeNull();
    expect(container.querySelector('.scan-progress__dim-dot')).not.toBeNull();
  });

  it('pulses the dot when the run is not waiting', () => {
    const { container } = render(<DimRow dim={running} />);
    expect(container.querySelector('.scan-progress__dim-dot--running')).not.toBeNull();
  });
});
