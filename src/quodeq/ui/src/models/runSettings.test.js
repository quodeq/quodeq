import test from 'node:test';
import assert from 'node:assert/strict';

import {
  runSettingsParts, settingsModelShort, settingsEffortText, settingsTemperatureText, settingsTemperatureValue,
} from './runSettings.js';

const local = { settings: { provider: 'ollama', models: ['qwen3:8b'], effort: 'low', temperature: 0.3, temperatureDefault: false } };
const byDefault = { settings: { provider: 'ollama', models: ['gemma4:26b'], effort: 'none', temperature: 0.1, temperatureDefault: true } };
const cli = { settings: { provider: 'claude', models: ['opus'], effort: null } };
const pooled = { settings: { provider: 'ollama', models: ['qwen3:8b', 'gemma4:26b'], effort: 'high', temperature: 0, temperatureDefault: false } };

test('runSettings: a recorded run lists its model, effort and temperature', () => {
  assert.deepEqual(runSettingsParts(local), ['qwen3:8b', 'low effort', 'temperature 0.3']);
  assert.deepEqual(runSettingsParts(byDefault), ['gemma4:26b', 'thinking off', 'temperature 0.1, default']);
});

test('runSettings: a provider that takes no temperature shows none, and no effort reads as the default', () => {
  assert.deepEqual(runSettingsParts(cli), ['opus', 'default effort']);
  assert.equal(settingsTemperatureValue(cli), null);
});

test('runSettings: a run made with several models names them all, or counts them when short', () => {
  assert.deepEqual(runSettingsParts(pooled), ['qwen3:8b + gemma4:26b', 'high effort', 'temperature 0']);
  assert.equal(settingsModelShort(pooled), '2 models');
});

test('runSettings: a run with no record says nothing', () => {
  const old = { runId: 'old', model: 'qwen' };
  assert.deepEqual(runSettingsParts(old), []);
  assert.equal(settingsEffortText(old), null);
  assert.equal(settingsTemperatureText(old), null);
});

test('runSettings: levels and temperatures that differ between dimensions are listed, never one picked', () => {
  const mixed = { settings: { provider: 'ollama', models: ['qwen3:8b'], effort: null, efforts: ['low', 'none'], temperatures: [0.3, 0.7] } };
  assert.deepEqual(runSettingsParts(mixed), ['qwen3:8b', 'effort varies: low, thinking off', 'temperature varies: 0.3, 0.7']);
  assert.equal(settingsTemperatureValue(mixed), null);
});

test('runSettings: a record without a model takes the fallback model', () => {
  const cliDefault = { settings: { provider: 'claude', models: [], effort: null } };
  assert.deepEqual(runSettingsParts(cliDefault, 'opus'), ['opus', 'default effort']);
  assert.deepEqual(runSettingsParts(cliDefault), ['default effort']);
});
