import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildRow } from './compareModel.js';
import { NOW, makeSummary, makeProject, DIM_SEC, DIM_USE } from './_compareModel.fixtures.js';

// Security was scored by an incomplete run (the server flags it); usability by a complete one.
const fromIncomplete = { ...DIM_SEC(6), fromRunId: 'inc', fromIncompleteRun: true, filesRead: 50, sourceFileCount: 50 };
const fromComplete = { ...DIM_USE(8), fromRunId: 'full', filesRead: 48, sourceFileCount: 50 };

test('a project with a dimension from an incomplete run has a partial score, even when that dimension read every file', () => {
  const row = buildRow(makeProject(), makeSummary({ dims: [fromIncomplete, fromComplete] }), NOW);
  assert.equal(row.partialDims, 1);
});

test('a project fed only by complete runs has no partial mark', () => {
  const row = buildRow(makeProject(), makeSummary({ dims: [fromComplete] }), NOW);
  assert.equal(row.partialDims, 0);
});
