import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import RunDetail from './RunDetail.jsx';
import { run, baseline, diff } from './runDetail.fixtures.js';

const renderDetail = (over) => render(
  <RunDetail run={{ ...run, ...over }} baseline={baseline} diff={diff} throughput={null} tab="dimensions"
    onTab={vi.fn()} onOpenRun={vi.fn()} onOpenFinding={vi.fn()} onOpenDimension={vi.fn()} onDelete={vi.fn()} />,
);

describe('RunDetail run settings', () => {
  it('the head reads origin, model, effort and temperature for a recorded run', () => {
    renderDetail({ settings: { provider: 'ollama', models: ['qwen3:8b'], effort: 'low', temperature: 0.1, temperatureDefault: true } });
    expect(screen.getByText('nightly · qwen3:8b · low effort · temperature 0.1, default')).toBeInTheDocument();
  });

  it('a record that names no model keeps the run log\'s model in the head', () => {
    renderDetail({ model: 'opus', settings: { provider: 'claude', models: [], effort: null } });
    expect(screen.getByText('nightly · opus · default effort')).toBeInTheDocument();
  });

  it('a run with no record keeps the head it had', () => {
    renderDetail({ model: 'qwen' });
    expect(screen.getByText('nightly · qwen')).toBeInTheDocument();
  });
});
