import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildRow, buildDuelView } from './compareModel.js';
import { NOW, makeSummary, makeProject, DIM_SEC, DIM_USE } from './_compareModel.fixtures.js';

// Alpha's security was scored by an incomplete run (the server flags it); every other score is complete.
const partialSec = { ...DIM_SEC(6), fromRunId: 'inc', fromIncompleteRun: true };
const alpha = buildRow(makeProject({ id: 'a', name: 'alpha' }), makeSummary({ dims: [partialSec, DIM_USE(8)] }), NOW);
const beta = buildRow(makeProject({ id: 'b', name: 'beta' }), makeSummary({ dims: [DIM_SEC(7), DIM_USE(7)] }), NOW);

test('duel: a dimension from an incomplete run is partial on its own side only', () => {
  const duel = buildDuelView('a', 'b', [alpha, beta], NOW, {});
  const sec = duel.dimensions.find((d) => d.key === 'security');
  const use = duel.dimensions.find((d) => d.key === 'usability');
  assert.deepEqual([sec.partialA, sec.partialB], [true, false]);
  assert.deepEqual([use.partialA, use.partialB], [false, false]);
});

test('duel: a principle is partial with its dimension', () => {
  const duel = buildDuelView('a', 'b', [alpha, beta], NOW, {});
  const items = duel.principles.find((g) => g.key === 'security').items;
  assert.ok(items.length > 0);
  assert.ok(items.every((p) => p.partialA === true && p.partialB === false));
});

test('duel: projects fed only by complete runs carry no partial flag', () => {
  const duel = buildDuelView('b', 'a', [alpha, beta], NOW, {});
  const use = duel.dimensions.find((d) => d.key === 'usability');
  assert.deepEqual([use.partialA, use.partialB, duel.a.partialDims], [false, false, 0]);
});
