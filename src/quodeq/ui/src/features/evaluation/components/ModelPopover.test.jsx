import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { invalidateDimensionCache } from '../hooks/usePluginDimensions.js';
import { makeFakeApi, renderCard } from './_reEvaluateCard.fixtures.jsx';

const INFO = { name: 'demo', path: '/repos/myproj', location: 'local', ephemeral: false, evaluable: true };
const CATALOG = [
  { id: 'opus', label: 'Opus', efforts: ['low', 'high'], defaultEffort: 'low', isDefault: false },
  { id: 'sonnet', label: 'Sonnet', efforts: ['low', 'high'], defaultEffort: 'low', isDefault: true },
];
const CLIENTS = [
  { id: 'ollama', label: 'Ollama', installed: true },
  { id: 'codex', label: 'Codex CLI', installed: false },
  { id: 'claude', label: 'Claude Code', installed: true },
];
const TITLE = 'Who reviews this run';

function setup(overrides = {}) {
  const onStart = vi.fn();
  const onGoToSettings = vi.fn();
  const api = makeFakeApi({
    getProjectInfo: vi.fn().mockResolvedValue(INFO),
    listPlugins: vi.fn().mockResolvedValue([{ dimensions: [{ id: 'security', label: 'Security' }] }]),
    getAiClients: vi.fn().mockResolvedValue({ clients: CLIENTS }),
    getClientModels: vi.fn().mockResolvedValue({ catalog: CATALOG }),
    getOllamaModels: vi.fn().mockResolvedValue([{ name: 'qwen3:8b' }]),
    getOllamaStatus: vi.fn().mockResolvedValue({ status: 'online' }),
    ...overrides,
  });
  renderCard({ project: 'p-popover', projectInfo: INFO, api, onStart, onGoToSettings, preselectDims: ['security'] });
  return { onStart, onGoToSettings };
}

async function openPopover() {
  fireEvent.click(await screen.findByRole('button', { name: 'choose model' }));
  return screen.findByRole('dialog', { name: TITLE });
}

describe('ModelPopover on Evaluate', () => {
  beforeEach(() => { invalidateDimensionCache(); localStorage.clear(); });

  it('model cell opens the popover, not settings', async () => {
    const { onGoToSettings } = setup();
    const dialog = await openPopover();
    expect(dialog).toHaveFocus();
    expect(onGoToSettings).not.toHaveBeenCalled();
    expect(await screen.findByRole('tab', { name: 'Claude Code' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Codex CLI' })).toHaveAttribute('aria-disabled', 'true');
  });

  it('lists providers in the neutral order', async () => {
    setup();
    await openPopover();
    await screen.findByRole('tab', { name: 'Claude Code' });
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual(['Claude Code', 'Codex CLI', 'Ollama']);
  });

  it('use writes the choice and closes', async () => {
    setup();
    await openPopover();
    fireEvent.click(await screen.findByRole('button', { name: 'use Sonnet' }));
    expect(screen.queryByRole('dialog', { name: TITLE })).toBeNull();
    expect(localStorage.getItem('cc-active-provider')).toBe('claude');
    expect(localStorage.getItem('cc-claude-model')).toBe('sonnet');
    const cell = screen.getByRole('button', { name: /claude.*sonnet/ });
    expect(cell).toHaveTextContent('claude · sonnet · default effort');
    expect(cell).toHaveFocus();
    expect(cell.closest('.eval-identity__cell')).not.toHaveClass('eval-identity__cell--attention');
  });

  it('shows the chosen effort in the model cell', async () => {
    localStorage.setItem('cc-active-provider', 'claude');
    localStorage.setItem('cc-claude-model', 'opus');
    localStorage.setItem('cc-claude-effort', 'high');
    setup();
    expect(await screen.findByRole('button', { name: /claude.*opus/ })).toHaveTextContent('claude · opus · high effort');
  });

  it('says thinking off for a model server at effort none', async () => {
    localStorage.setItem('cc-active-provider', 'ollama');
    localStorage.setItem('cc-ollama-model', 'qwen3:8b');
    localStorage.setItem('cc-ollama-effort', 'none');
    setup();
    expect(await screen.findByRole('button', { name: /ollama.*qwen3/ })).toHaveTextContent('ollama · qwen3:8b · thinking off');
  });

  it('all model settings navigates to settings', async () => {
    const { onGoToSettings } = setup();
    await openPopover();
    fireEvent.click(screen.getByRole('button', { name: 'all model settings' }));
    expect(onGoToSettings).toHaveBeenCalledTimes(1);
  });

  it('esc closes without writing', async () => {
    setup();
    await openPopover();
    await screen.findByRole('button', { name: 'use Sonnet' });
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: TITLE })).toBeNull();
    expect(localStorage.getItem('cc-active-provider')).toBeNull();
    expect(screen.getByRole('button', { name: 'choose model' })).toHaveFocus();
  });

  it('an outside click closes without writing', async () => {
    setup();
    await openPopover();
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole('dialog', { name: TITLE })).toBeNull();
    expect(localStorage.getItem('cc-claude-model')).toBeNull();
  });

  it('switching provider shows that provider choice, nothing is written', async () => {
    localStorage.setItem('cc-ollama-model', 'qwen3:8b');
    setup();
    await openPopover();
    fireEvent.click(await screen.findByRole('tab', { name: 'Ollama' }));
    expect(await screen.findByRole('button', { name: 'use qwen3:8b' })).toBeInTheDocument();
    expect(localStorage.getItem('cc-active-provider')).toBeNull();
  });

  it('a local provider offers its effort levels and keeps the stored one', async () => {
    localStorage.setItem('cc-ollama-model', 'qwen3:8b');
    localStorage.setItem('cc-ollama-effort', 'low');
    setup({ getProviderConfigs: vi.fn().mockResolvedValue({ ollama: { effort_levels: ['none', 'low'] } }) });
    await openPopover();
    fireEvent.click(await screen.findByRole('tab', { name: 'Ollama' }));
    expect(await screen.findByLabelText('Effort')).toHaveTextContent('Low');
    fireEvent.click(screen.getByRole('button', { name: 'use qwen3:8b' }));
    expect(localStorage.getItem('cc-active-provider')).toBe('ollama');
    expect(localStorage.getItem('cc-ollama-effort')).toBe('low');
  });

  it('a local model is asked for its own levels, and a stored level it lacks is saved as Default', async () => {
    localStorage.setItem('cc-ollama-model', 'qwen3:8b');
    localStorage.setItem('cc-ollama-effort', 'low');
    const getEffortLevels = vi.fn().mockResolvedValue({ levels: ['none', 'on'], source: 'model' });
    setup({
      getProviderConfigs: vi.fn().mockResolvedValue({ ollama: { type: 'api', effort_levels: ['none', 'low'] } }),
      getEffortLevels,
    });
    await openPopover();
    fireEvent.click(await screen.findByRole('tab', { name: 'Ollama' }));
    await waitFor(() => expect(screen.getByLabelText('Effort')).toHaveTextContent('Default'));
    expect(getEffortLevels).toHaveBeenCalledWith('ollama', 'qwen3:8b');
    fireEvent.click(screen.getByRole('button', { name: 'use qwen3:8b' }));
    expect(localStorage.getItem('cc-ollama-effort') || '').toBe('');
  });

  it('a local provider takes a temperature, saved with the choice', async () => {
    localStorage.setItem('cc-ollama-model', 'qwen3:8b');
    setup({ getProviderConfigs: vi.fn().mockResolvedValue({ ollama: { type: 'api' }, claude: { type: 'cli' } }) });
    await openPopover();
    fireEvent.click(await screen.findByRole('tab', { name: 'Ollama' }));
    const input = await screen.findByLabelText('Temperature');
    expect(input.closest('label')).toHaveTextContent('Temperature');
    fireEvent.change(input, { target: { value: '0.4' } });
    fireEvent.blur(input);
    fireEvent.click(screen.getByRole('button', { name: 'use qwen3:8b' }));
    expect(localStorage.getItem('cc-ollama-temperature')).toBe('0.4');
  });

  it('a CLI provider shows no temperature', async () => {
    setup({ getProviderConfigs: vi.fn().mockResolvedValue({ ollama: { type: 'api' }, claude: { type: 'cli' } }) });
    await openPopover();
    fireEvent.click(await screen.findByRole('tab', { name: 'Ollama' }));
    await screen.findByLabelText('Temperature');
    fireEvent.click(screen.getByRole('tab', { name: 'Claude Code' }));
    await waitFor(() => expect(screen.queryByLabelText('Temperature')).toBeNull());
  });

  it('popover never starts a scan', async () => {
    const { onStart } = setup();
    await openPopover();
    fireEvent.click(await screen.findByRole('button', { name: 'use Sonnet' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: TITLE })).toBeNull());
    expect(onStart).not.toHaveBeenCalled();
  });

  it('a failed client list shows the same error line as Settings', async () => {
    setup({ getAiClients: vi.fn().mockRejectedValue(new Error('down')) });
    const dialog = await openPopover();
    const alert = await screen.findByRole('alert');
    expect(dialog).toContainElement(alert);
    expect(alert).toHaveClass('settings-error');
    expect(alert).toHaveTextContent("We couldn't load your AI providers.");
  });
});
