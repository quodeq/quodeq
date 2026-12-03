import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildRow, buildDimensionView } from './compareModel.js';
import { dimensionRows } from './compareDimensionOverview.js';
import { NOW, makeSummary, makeProject, DIM_SEC, DIM_USE } from './_compareModel.fixtures.js';

// Alpha's security was scored by an incomplete run (the server flags it); every other score is complete.
const partialSec = { ...DIM_SEC(6), fromRunId: 'inc', fromIncompleteRun: true };
const alpha = buildRow(makeProject({ id: 'a', name: 'alpha' }), makeSummary({ dims: [partialSec, DIM_USE(8)] }), NOW);
const beta = buildRow(makeProject({ id: 'b', name: 'beta' }), makeSummary({ dims: [DIM_SEC(7), DIM_USE(7)] }), NOW);

test('dimension view: a row is partial only when that dimension came from an incomplete run', () => {
  const rows = dimensionRows(buildDimensionView('usability', [alpha, beta], NOW, {}));
  assert.deepEqual(rows.map((r) => [r.id, r.partialDims]).sort(), [['a', 0], ['b', 0]]);
  const secRows = dimensionRows(buildDimensionView('security', [alpha, beta], NOW, {}));
  assert.deepEqual(secRows.map((r) => [r.id, r.partialDims]).sort(), [['a', 1], ['b', 0]]);
});

test('dimension view: a partial dimension\'s principles are partial with it', () => {
  const rows = dimensionRows(buildDimensionView('security', [alpha, beta], NOW, {}));
  const byId = Object.fromEntries(rows.map((r) => [r.id, r.dims.map((d) => d.fromIncompleteRun)]));
  assert.ok(byId.a.length > 0 && byId.a.every(Boolean));
  assert.ok(byId.b.every((v) => v === false));
});
