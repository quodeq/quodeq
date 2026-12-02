import { test } from 'node:test';
import assert from 'node:assert/strict';
import { effortLabel, effortSummary } from './effortLabels.js';

test('a model server level reads as its name, minimal included', () => {
  assert.deepEqual(['none', 'minimal', 'low'].map(effortLabel), ['Off', 'Minimal', 'Low']);
});

test('effort none reads as thinking off in a summary, other levels as named effort', () => {
  assert.equal(effortSummary('none', 'evaluate.modelEffortNamed'), 'thinking off');
  assert.equal(effortSummary('minimal', 'evaluate.modelEffortNamed'), 'minimal effort');
});

test('a switch-only model reads as thinking off and on', () => {
  assert.equal(effortLabel('on'), 'On');
  assert.equal(effortSummary('on', 'evaluate.modelEffortNamed'), 'thinking on');
});
