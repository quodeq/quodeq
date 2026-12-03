import { test } from 'node:test';
import assert from 'node:assert/strict';
import { formatTemperature, parseTemperature, readTemperature, takesTemperature } from './temperature.js';

test('readTemperature reads plain decimals, a decimal comma as a point, blank as the default', () => {
  const cases = [['0', '0'], ['0.7', '0.7'], [' 2 ', '2'], ['.5', '0.5'], ['0,5', '0.5'], ['0.25', '0.25'], ['0.10', '0.1'], ['', '']];
  for (const [raw, value] of cases) assert.deepEqual(readTemperature(raw), { value }, raw);
});

test('readTemperature never changes text that is not a temperature into a value', () => {
  for (const raw of ['5', '2.01', '-0', '-1', '1e0', '0_1', 'warm', 'Infinity', '1,2,3', '0.001', '0.0000001', '0.7000001', '1e-7']) {
    assert.deepEqual(readTemperature(raw), { error: true }, raw);
  }
});

test('every accepted temperature reads back as a plain decimal, never in exponent form', () => {
  const steps = Array.from({ length: 201 }, (_, step) => (step / 100).toFixed(2));
  const read = steps.map((text) => readTemperature(text).value);
  assert.deepEqual(read.filter((value) => !/^\d+(\.\d{1,2})?$/.test(value)), []);
});

test('parseTemperature is a number, or null when blank or not a temperature', () => {
  assert.deepEqual([parseTemperature('0'), parseTemperature(''), parseTemperature('5')], [0, null, null]);
});

test('only the local model servers take a temperature', () => {
  const takes = ['ollama', 'llamacpp', 'omlx', 'openrouter', 'custom', 'claude'].map(takesTemperature);
  assert.deepEqual(takes, [true, true, true, false, false, false]);
});

test('formatTemperature writes a recorded temperature as Settings saves it, and nothing for a non-temperature', () => {
  assert.deepEqual([0, 0.1, 0.25, 2].map(formatTemperature), ['0', '0.1', '0.25', '2']);
  assert.deepEqual([null, undefined, NaN, 1e-7, '0.1'].map(formatTemperature), [null, null, null, null, null]);
});
