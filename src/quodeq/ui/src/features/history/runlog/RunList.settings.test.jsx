import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import RunList from './RunList.jsx';

const base = { dims: ['security'], score: 7.1, grade: 'Good', origin: null, startedAt: '2026-12-02T10:00:00+00:00', counts: null, pending: false, partial: false, status: 'done' };
const settings = { provider: 'ollama', models: ['qwen3:8b'], effort: 'low', temperature: 0.1, temperatureDefault: true };
const pooled = { ...settings, models: ['qwen3:8b', 'gemma4:26b'], effort: null };

const list = (rows) => render(<RunList rows={rows} selectedId={rows[0].runId} onSelect={vi.fn()} hoverId={null} onHover={vi.fn()} />);

describe('RunList run settings', () => {
  it('a recorded run reads its model, effort and temperature, with the full words in the tooltip', () => {
    list([{ ...base, runId: 'r', settings }]);
    const line = screen.getByText('low effort · temp 0.1 · qwen3:8b');
    expect(line).toHaveAttribute('title', 'qwen3:8b · low effort · temperature 0.1, default');
  });

  it('a run made with several models counts them and names them in the tooltip', () => {
    list([{ ...base, runId: 'p', settings: pooled }]);
    expect(screen.getByText('default effort · temp 0.1 · 2 models')).toHaveAttribute('title', expect.stringMatching(/^qwen3:8b \+ gemma4:26b · /));
  });

  it('a run whose dimensions sent different temperatures lists them, never one', () => {
    list([{ ...base, runId: 't', settings: { ...settings, temperature: undefined, temperatures: [0.3, 0.7] } }]);
    expect(screen.getByText('low effort · temp 0.3/0.7 · qwen3:8b')).toHaveAttribute('title', 'qwen3:8b · low effort · temperature varies: 0.3, 0.7');
  });

  it('a record that names no model keeps the run log\'s model', () => {
    list([{ ...base, runId: 'c', model: 'opus', settings: { provider: 'claude', models: [], effort: null } }]);
    expect(screen.getByText('default effort · opus')).toBeInTheDocument();
  });

  it('a run with no record shows no settings line', () => {
    const { container } = list([{ ...base, runId: 'o', model: 'qwen' }]);
    expect(container.querySelector('.rl-row__settings')).toBeNull();
  });
});
