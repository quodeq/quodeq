import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildRow } from './compareModel.js';
import { NOW, makeSummary, makeProject, DIM_SEC, DIM_USE } from './_compareModel.fixtures.js';

// Security comes from a run that left files unread; usability from a complete one.
const trend = [
  { runId: 'inc', dateISO: '2026-12-02T10:00:00Z', incompleteReason: 'time_limit' },
  { runId: 'full', dateISO: '2026-12-01T10:00:00Z' },
];
const partialSec = { ...DIM_SEC(6), fromRunId: 'inc', filesRead: 29, sourceFileCount: 50 };
const shortUse = { ...DIM_USE(8), fromRunId: 'full', filesRead: 48, sourceFileCount: 50 };

test('a project with a dimension from an incomplete run that read part of its files has a partial score', () => {
  const row = buildRow(makeProject(), makeSummary({ dims: [partialSec, shortUse], trend }), NOW);
  assert.equal(row.partialDims, 1);
});

test('a project fed only by complete runs has no partial mark', () => {
  const row = buildRow(makeProject(), makeSummary({ dims: [shortUse], trend: trend.slice(1) }), NOW);
  assert.equal(row.partialDims, 0);
});
