import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import RunFilters from './RunFilters.jsx';
import RunningLine from './RunningLine.jsx';

const rows = [
  { runId: 'a', model: 'm1', origin: { kind: 'ci', workflow: 'Quodeq Nightly' } },
  { runId: 'b', model: 'm2', origin: { kind: 'app' } },
  { runId: 'c', model: 'm2', origin: { kind: 'app' } },
];
const OFF = { origin: 'all', model: 'all', effort: 'all', temperature: 'all' };
const on = (patch) => ({ ...OFF, ...patch });
const recorded = (runId, effort, temperature) => ({
  runId, model: 'qwen', origin: { kind: 'app' },
  settings: { provider: 'ollama', models: ['qwen'], effort, temperature, temperatureDefault: false },
});

describe('RunFilters', () => {
  it('lists the models with their run counts and reports the pick', () => {
    const onChange = vi.fn();
    render(<RunFilters rows={rows} filters={OFF} onChange={onChange} shown={3} />);
    fireEvent.click(screen.getByRole('button', { name: 'filter by model' }));
    expect(screen.getByRole('menuitemradio', { name: /all/ })).toHaveAttribute('aria-checked', 'true');
    fireEvent.click(screen.getByRole('menuitemradio', { name: /m2/ }));
    expect(onChange).toHaveBeenCalledWith('model', 'm2');
  });

  it('keeps a filter that is on visible even when it has fewer than two options', () => {
    const one = [{ runId: 'a', model: 'm1', origin: { kind: 'app' } }];
    render(<RunFilters rows={one} filters={on({ model: 'm2' })} onChange={vi.fn()} shown={0} />);
    expect(screen.getByRole('button', { name: 'filter by model' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'filter by origin' })).toBeNull();
  });

  it('shows how many runs survive once a filter is on', () => {
    render(<RunFilters rows={rows} filters={on({ origin: 'app' })} onChange={vi.fn()} shown={2} />);
    expect(screen.getByText('2 of 3 runs')).toBeInTheDocument();
  });
});

describe('RunFilters on run settings', () => {
  it('offers only the efforts the runs recorded, and reports the pick', () => {
    const onChange = vi.fn();
    const runs = [recorded('a', 'low', 0.1), recorded('b', 'none', 0.1), ...rows];
    render(<RunFilters rows={runs} filters={OFF} onChange={onChange} shown={5} />);
    fireEvent.click(screen.getByRole('button', { name: 'filter by effort' }));
    expect(screen.getAllByRole('menuitemradio').map((el) => el.textContent)).toEqual(['✓ all2', 'low effort1', 'thinking off1']);
    fireEvent.click(screen.getByRole('menuitemradio', { name: /thinking off/ }));
    expect(onChange).toHaveBeenCalledWith('effort', 'thinking off');
  });

  it('shows a temperature filter only when the temperatures differ', () => {
    const same = [recorded('a', 'low', 0.1), recorded('b', 'high', 0.1)];
    const { rerender } = render(<RunFilters rows={same} filters={OFF} onChange={vi.fn()} shown={2} />);
    expect(screen.queryByRole('button', { name: 'filter by temperature' })).toBeNull();
    rerender(<RunFilters rows={[...same, recorded('c', 'low', 0.7)]} filters={OFF} onChange={vi.fn()} shown={3} />);
    expect(screen.getByRole('button', { name: 'filter by temperature' })).toBeInTheDocument();
  });

  it('offers no effort filter when no run recorded its settings', () => {
    render(<RunFilters rows={rows} filters={OFF} onChange={vi.fn()} shown={3} />);
    expect(screen.queryByRole('button', { name: 'filter by effort' })).toBeNull();
  });
});

describe('RunningLine', () => {
  it('renders nothing without a job and offers evaluate with one', () => {
    const onNavigate = vi.fn();
    const { container, rerender } = render(<RunningLine job={null} onNavigate={onNavigate} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<RunningLine job={{ model: 'm1', currentDimension: 'security', startedAt: '2026-10-11T00:45:04+00:00' }} onNavigate={onNavigate} />);
    expect(screen.getByText(/on security/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /open in evaluate/ }));
    expect(onNavigate).toHaveBeenCalledTimes(1);
  });
});
