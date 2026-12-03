import test from 'node:test';
import assert from 'node:assert/strict';
import { buildJobStatCells } from './buildJobStatCells.js';

// The first running tile names what the run does. A run waiting for the
// model server is not analyzing: it says "waiting" or "paused", in the
// default tone, and keeps the dimension it is on and the files it read.
const inputs = {
  overallPct: 40, takenFiles: 2, totalFiles: 5, elapsedS: 30, liveCount: 1,
  dimCycle: { current: 'security', index: 1, count: 1, next: null },
};

test('buildJobStatCells: a waiting run says waiting instead of analyzing', () => {
  const [phase, files] = buildJobStatCells('running', { ...inputs, queueName: 'waiting' });
  assert.equal(phase.label, 'waiting');
  assert.equal(phase.value, 'security');
  assert.equal(phase.hint, 'dim 1/1');
  assert.equal(phase.tone, 'default');
  assert.equal(files.value, 2);
});

test('buildJobStatCells: a run that stepped aside says paused', () => {
  const [phase] = buildJobStatCells('running', { ...inputs, queueName: 'paused' });
  assert.equal(phase.label, 'paused');
  assert.equal(phase.tone, 'default');
});

test('buildJobStatCells: a run that holds the server keeps analyzing in the accent', () => {
  for (const queueName of [undefined, null]) {
    const [phase] = buildJobStatCells('running', { ...inputs, queueName });
    assert.equal(phase.label, 'analyzing');
    assert.equal(phase.tone, 'accent');
  }
});
