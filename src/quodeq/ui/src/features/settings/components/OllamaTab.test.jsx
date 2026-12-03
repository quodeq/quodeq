import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { withQueryClient } from '../../../test-utils/withQueryClient.jsx';
import { ApiProvider } from '../../../api/ApiContext.jsx';
import { OllamaLogContext } from '../ollama-log/OllamaLogContext.js';
import OllamaTab from './OllamaTab.jsx';
import { findSelectOption } from '../../../test-utils/selectOption.js';

const fakeApi = {
  getOllamaModels: vi.fn(),
  testOllamaConcurrency: vi.fn(),
  // useOllamaServerStatus depends on this; return offline by default
  getOllamaServerStatus: vi.fn().mockResolvedValue({ status: 'offline' }),
  // The selected model's own levels; rejects unless a test says otherwise.
  getEffortLevels: vi.fn(),
};

const stubOllamaLog = { open: false, openLog: vi.fn(), closeLog: vi.fn() };

function makeWrapper() {
  const QueryWrapper = withQueryClient();
  return function Wrapper({ children }) {
    return (
      <QueryWrapper>
        <ApiProvider value={fakeApi}>
          <OllamaLogContext.Provider value={stubOllamaLog}>{children}</OllamaLogContext.Provider>
        </ApiProvider>
      </QueryWrapper>
    );
  };
}

describe('OllamaTab', () => {
  beforeEach(() => {
    fakeApi.getOllamaModels.mockReset();
    fakeApi.testOllamaConcurrency.mockReset();
  });

  it('lists Ollama models returned by getOllamaModels', async () => {
    fakeApi.getOllamaModels.mockResolvedValue([
      { name: 'llama3.1' },
      { name: 'qwen3' },
    ]);
    const Wrapper = makeWrapper();
    const state = { model: '', subagents: '4', 'time-limit-min': '60' };
    render(
      <Wrapper>
        <OllamaTab state={state} update={vi.fn()} />
      </Wrapper>,
    );
    expect(await findSelectOption('llama3.1')).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'qwen3' })).toBeInTheDocument();
  });

  it('shows the models error when getOllamaModels rejects', async () => {
    fakeApi.getOllamaModels.mockRejectedValue(new Error('no ollama'));
    const Wrapper = makeWrapper();
    const state = { model: '', subagents: '4', 'time-limit-min': '60' };
    const { findByText } = render(
      <Wrapper>
        <OllamaTab state={state} update={vi.fn()} />
      </Wrapper>,
    );
    expect(await findByText(/couldn(?:'|’)t load your Ollama models/i)).toBeTruthy();
  });
});

describe('OllamaTab effort', () => {
  const baseState = { model: 'qwen3', subagents: '4', 'time-limit-min': '60' };

  beforeEach(() => {
    fakeApi.getEffortLevels.mockReset();
    fakeApi.getEffortLevels.mockRejectedValue(new Error('no server'));
  });

  function renderTab(providerConfig, update = vi.fn(), state = baseState) {
    fakeApi.getOllamaModels.mockResolvedValue([{ name: 'qwen3' }]);
    const Wrapper = makeWrapper();
    render(
      <Wrapper>
        <OllamaTab state={state} update={update} providerConfig={providerConfig} />
      </Wrapper>,
    );
    return update;
  }

  it('offers Default and the provider effort levels, and stores the one picked', () => {
    const update = renderTab({ effort_levels: ['none', 'minimal', 'low'] });
    const group = screen.getByRole('group', { name: 'Effort' });
    expect(within(group).getAllByRole('button').map((b) => b.textContent)).toEqual(['Default', 'Off', 'Minimal', 'Low']);
    fireEvent.click(within(group).getByRole('button', { name: 'Low' }));
    expect(update).toHaveBeenCalledWith('effort', 'low');
  });

  it('says that Default starts with thinking off', () => {
    renderTab({ effort_levels: ['low'] });
    expect(screen.getByText(/Default starts with thinking off/)).toBeInTheDocument();
  });

  it('hides the effort row when the provider lists no levels', () => {
    renderTab({});
    expect(screen.queryByRole('group', { name: 'Effort' })).toBeNull();
  });

  it('offers the selected model its own levels when the server lists them', async () => {
    fakeApi.getEffortLevels.mockResolvedValue({ levels: ['none', 'on'], source: 'model' });
    renderTab({ effort_levels: ['none', 'minimal', 'low'] });
    const group = screen.getByRole('group', { name: 'Effort' });
    await waitFor(() => {
      expect(within(group).getAllByRole('button').map((b) => b.textContent)).toEqual(['Default', 'Off', 'On']);
    });
    expect(fakeApi.getEffortLevels).toHaveBeenCalledWith('ollama', 'qwen3');
  });

  it('keeps the provider levels when the server cannot tell', async () => {
    fakeApi.getEffortLevels.mockResolvedValue({ levels: ['none', 'minimal', 'low'], source: 'provider' });
    renderTab({ effort_levels: ['none', 'minimal', 'low'] });
    await waitFor(() => expect(fakeApi.getEffortLevels).toHaveBeenCalled());
    const group = screen.getByRole('group', { name: 'Effort' });
    expect(within(group).getAllByRole('button').map((b) => b.textContent)).toEqual(['Default', 'Off', 'Minimal', 'Low']);
  });

  it('puts a stored level the model does not offer back to Default', async () => {
    fakeApi.getEffortLevels.mockResolvedValue({ levels: ['none', 'on'], source: 'model' });
    const update = renderTab({ effort_levels: ['none', 'low'] }, vi.fn(), { ...baseState, effort: 'low' });
    await waitFor(() => expect(update).toHaveBeenCalledWith('effort', ''));
  });
});

describe('OllamaTab temperature', () => {
  function renderTab(temperature = '', update = vi.fn()) {
    fakeApi.getOllamaModels.mockResolvedValue([{ name: 'qwen3' }]);
    const Wrapper = makeWrapper();
    render(
      <Wrapper>
        <OllamaTab state={{ model: 'qwen3', subagents: '4', temperature }} update={update} providerConfig={{}} />
      </Wrapper>,
    );
    return update;
  }

  it('shows the default as the placeholder and says empty keeps it', () => {
    renderTab();
    expect(screen.getByLabelText('Temperature')).toHaveAttribute('placeholder', '0.1');
    expect(screen.getByText(/Leave it empty for the default, 0\.1\./)).toBeInTheDocument();
  });

  it('stores the temperature typed when the field is left', () => {
    const update = renderTab();
    const input = screen.getByLabelText('Temperature');
    fireEvent.change(input, { target: { value: '0.7' } });
    expect(update).not.toHaveBeenCalled();
    fireEvent.blur(input);
    expect(update).toHaveBeenCalledWith('temperature', '0.7');
  });

  it.each(['5', '-1', 'warm', '1e0'])('never saves %s: an inline error keeps the saved value', (typed) => {
    const update = renderTab('0.7');
    const input = screen.getByLabelText('Temperature');
    fireEvent.change(input, { target: { value: typed } });
    fireEvent.blur(input);
    expect(update).not.toHaveBeenCalled();
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('alert')).toHaveTextContent('Not saved. Type a number from 0 to 2 with at most two decimals, such as 0.7. Still using 0.7.');
  });

  it('names the default in the error when nothing is saved', () => {
    renderTab();
    const input = screen.getByLabelText('Temperature');
    fireEvent.change(input, { target: { value: '9' } });
    fireEvent.blur(input);
    expect(screen.getByRole('alert')).toHaveTextContent('Still using the default, 0.1.');
  });

  it('reads a decimal comma as a point, visibly, before saving', () => {
    const update = renderTab();
    const input = screen.getByLabelText('Temperature');
    fireEvent.change(input, { target: { value: '0,5' } });
    fireEvent.blur(input);
    expect(input).toHaveValue('0.5');
    expect(update).toHaveBeenCalledWith('temperature', '0.5');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('clearing the field goes back to the default', () => {
    const update = renderTab('0.5');
    const input = screen.getByLabelText('Temperature');
    expect(input).toHaveValue('0.5');
    fireEvent.change(input, { target: { value: '' } });
    fireEvent.blur(input);
    expect(update).toHaveBeenCalledWith('temperature', '');
  });
});
