import test from 'node:test';
import assert from 'node:assert/strict';

import { isIncompleteRun, incompleteReasonLabel, incompleteCoverageLabel, incompleteSummary } from './runCompleteness.js';

const coverage = { filesTotal: 50, filesRead: 29, filesFailed: 2, filesNotReached: 19, filesExcluded: 0 };
const incomplete = { runId: 'r', status: 'done', incompleteReason: 'time_limit', coverage };

test('runCompleteness: an incomplete run reads its coverage and reason in plain words', () => {
  assert.equal(isIncompleteRun(incomplete), true);
  assert.equal(incompleteCoverageLabel(incomplete), '29 of 50 files');
  assert.equal(incompleteSummary(incomplete), '29 of 50 files, time limit');
});

test('runCompleteness: each reason has its words; an unknown one has none', () => {
  assert.equal(incompleteReasonLabel('stopped'), 'stopped after failures in a row');
  assert.equal(incompleteReasonLabel('failures'), 'some files or dimensions failed');
  assert.equal(incompleteReasonLabel('bogus'), null);
});

test('runCompleteness: a complete run says nothing', () => {
  const done = { runId: 'r', status: 'done', coverage };
  assert.equal(isIncompleteRun(done), false);
  assert.equal(incompleteSummary(done), null);
  assert.equal(incompleteCoverageLabel(done), null);
  assert.equal(isIncompleteRun(null), false);
});

test('runCompleteness: an incomplete run without counts still says it is incomplete', () => {
  assert.equal(incompleteSummary({ status: 'done', incompleteReason: 'unknown' }), 'incomplete');
  assert.equal(incompleteSummary({ status: 'done', incompleteReason: 'stopped' }), 'stopped after failures in a row');
});
