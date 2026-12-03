import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseTemperature, readTemperature, takesTemperature } from './temperature.js';

test('readTemperature reads plain decimals, a decimal comma as a point, blank as the default', () => {
  const cases = [['0', '0'], ['0.7', '0.7'], [' 2 ', '2'], ['.5', '0.5'], ['0,5', '0.5'], ['', '']];
  for (const [raw, value] of cases) assert.deepEqual(readTemperature(raw), { value }, raw);
});

test('readTemperature never changes text that is not a temperature into a value', () => {
  for (const raw of ['5', '2.01', '-0', '-1', '1e0', '0_1', 'warm', 'Infinity', '1,2,3']) {
    assert.deepEqual(readTemperature(raw), { error: true }, raw);
  }
});

test('parseTemperature is a number, or null when blank or not a temperature', () => {
  assert.deepEqual([parseTemperature('0'), parseTemperature(''), parseTemperature('5')], [0, null, null]);
});

test('only the local model servers take a temperature', () => {
  const takes = ['ollama', 'llamacpp', 'omlx', 'openrouter', 'custom', 'claude'].map(takesTemperature);
  assert.deepEqual(takes, [true, true, true, false, false, false]);
});
