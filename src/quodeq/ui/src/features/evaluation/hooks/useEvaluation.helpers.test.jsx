import { it, expect } from 'vitest';
import { preparePayload } from './useEvaluation.helpers.js';

function storageOf(entries) {
  const store = new Map(entries);
  return { getItem: (k) => (store.has(k) ? store.get(k) : null) };
}

it('never sends verifyFindings, even when an old verify=false is stored', () => {
  const storage = storageOf([['cc-active-provider', 'claude'], ['cc-claude-model', 'sonnet'], ['cc-claude-verify', 'false']]);
  const result = preparePayload({ projectPath: '/p' }, storage);
  expect(result).not.toHaveProperty('verifyFindings');
});

it('sends the stored effort for the payload provider', () => {
  const storage = storageOf([['cc-active-provider', 'claude'], ['cc-claude-model', 'sonnet'], ['cc-claude-effort', 'high']]);
  expect(preparePayload({ projectPath: '/p' }, storage)).toEqual(expect.objectContaining({ aiEffort: 'high' }));
});

it('leaves effort out when none is stored, so the CLI keeps its default', () => {
  const storage = storageOf([['cc-active-provider', 'claude'], ['cc-claude-model', 'sonnet']]);
  expect(preparePayload({ projectPath: '/p' }, storage)).not.toHaveProperty('aiEffort');
});

it('sends the stored temperature as a number', () => {
  const storage = storageOf([['cc-active-provider', 'ollama'], ['cc-ollama-model', 'qwen3'], ['cc-ollama-temperature', '0.7']]);
  expect(preparePayload({ projectPath: '/p' }, storage)).toEqual(expect.objectContaining({ aiTemperature: 0.7 }));
});

it('sends a temperature of 0, which is not the default', () => {
  const storage = storageOf([['cc-active-provider', 'ollama'], ['cc-ollama-model', 'qwen3'], ['cc-ollama-temperature', '0']]);
  expect(preparePayload({ projectPath: '/p' }, storage)).toEqual(expect.objectContaining({ aiTemperature: 0 }));
});

it('leaves temperature out when none is stored, so calls keep the default', () => {
  const storage = storageOf([['cc-active-provider', 'ollama'], ['cc-ollama-model', 'qwen3']]);
  expect(preparePayload({ projectPath: '/p' }, storage)).not.toHaveProperty('aiTemperature');
});

it('sends no temperature for a provider that is not a local model server', () => {
  const storage = storageOf([['cc-active-provider', 'openrouter'], ['cc-openrouter-model', 'm'], ['cc-openrouter-temperature', '0.7']]);
  expect(preparePayload({ projectPath: '/p' }, storage)).not.toHaveProperty('aiTemperature');
});

it('sends a stored value that is not a temperature as stored, for the server to refuse', () => {
  const storage = storageOf([['cc-active-provider', 'ollama'], ['cc-ollama-model', 'qwen3'], ['cc-ollama-temperature', '5']]);
  expect(preparePayload({ projectPath: '/p' }, storage)).toEqual(expect.objectContaining({ aiTemperature: '5' }));
});
