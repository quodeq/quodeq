import { describe, it, expect, vi } from 'vitest';
import { render, fireEvent } from '@testing-library/react';
import LatestGroup from './LatestGroup.jsx';

// The ticker's hover pause reads "paused". A run that stepped aside for a
// manual run must not read the same: it says what it is paused for, and the
// hover pause still reads "paused" over it.
const finding = { severity: 'major', title: 'Unchecked input', file: 'a.py', principle: 'p1', line: 3 };

// Hovering the rows is what pauses the ticker.
function ticker(waitName) {
  const { container } = render(
    <LatestGroup liveViolations={{ security: [finding] }} isRunning waitName={waitName} open onToggle={vi.fn()} />,
  );
  return { group: container.querySelector('.vlatest-rows'), state: () => container.querySelector('.vticker-state') };
}

describe('the latest ticker of a run that stepped aside', () => {
  it('says paused for a manual run, and paused while hovered', () => {
    const { group, state } = ticker('paused for a manual run');
    expect(state().textContent).toBe('paused for a manual run');
    fireEvent.pointerEnter(group);
    expect(state().textContent).toBe('paused');
    fireEvent.pointerLeave(group);
    expect(state().textContent).toBe('paused for a manual run');
  });

  it('says live, and paused while hovered, when the run is not waiting', () => {
    const { group, state } = ticker(null);
    expect(state().textContent).toBe('live');
    expect(state().className).not.toContain('vticker-state--paused');
    fireEvent.pointerEnter(group);
    expect(state().textContent).toBe('paused');
  });
});
