import test from 'node:test';
import assert from 'node:assert/strict';

import { queueWaitOf, queueTermName, queueShortName, queueTickerName, queueWaitSentence, serverLabel } from './queueWait.js';

const holder = { label: 'run 2026-12-03-1930', pid: 11, exclusive: true, since: '2026-12-03T18:30:00+00:00' };
const wait = { server: 'http://localhost:11434', ahead: 2, aside: false, since: '2026-12-03T18:40:00+00:00', holder };
const queued = { jobId: 'j', status: 'running', queueWait: wait };

test('queueWait: a waiting run says where, behind whom and how many go first', () => {
  assert.equal(queueTermName(queued), 'waiting for the model server');
  assert.equal(queueWaitSentence(queued),
    'Waiting for the model server at localhost:11434. In use by run 2026-12-03-1930, an exclusive run. 2 runs go first.');
});

test('queueWait: a run that stepped aside says it is paused for a manual run', () => {
  const aside = { ...queued, queueWait: { ...wait, aside: true, ahead: 0, holder: { ...holder, exclusive: false } } };
  assert.equal(queueTermName(aside), 'paused for a manual run');
  assert.equal(queueWaitSentence(aside),
    'Paused so a manual run can use the model server at localhost:11434. In use by run 2026-12-03-1930.');
});

test('queueWait: one run ahead and an unnamed holder read naturally', () => {
  const one = { ...queued, queueWait: { ...wait, ahead: 1, holder: { ...holder, label: '', exclusive: false } } };
  assert.equal(queueWaitSentence(one),
    'Waiting for the model server at localhost:11434. In use by another run. 1 run goes first.');
});

test('queueWait: a run that holds the server, or has ended, says nothing', () => {
  assert.equal(queueWaitOf({ status: 'running' }), null);
  assert.equal(queueWaitOf({ status: 'done', queueWait: wait }), null);
  assert.equal(queueWaitSentence({ status: 'running', queueWait: null }), null);
  assert.equal(queueTermName(null), null);
});

test('queueWait: the one-word name says waiting, paused for a run that stepped aside, nothing otherwise', () => {
  assert.equal(queueShortName(queued), 'waiting');
  assert.equal(queueShortName({ ...queued, queueWait: { ...wait, aside: true } }), 'paused');
  assert.equal(queueShortName({ status: 'running', queueWait: null }), null);
  assert.equal(queueShortName({ status: 'done', queueWait: wait }), null);
});

test('queueWait: the ticker never says a bare paused, its own hover pause word', () => {
  assert.equal(queueTickerName(queued), 'waiting');
  assert.equal(queueTickerName({ ...queued, queueWait: { ...wait, aside: true } }), 'paused for a manual run');
  assert.equal(queueTickerName({ status: 'running', queueWait: null }), null);
});

test('queueWait: a server key that is not a URL shows as it is', () => {
  assert.equal(serverLabel('http://127.0.0.1:8080/'), '127.0.0.1:8080');
  assert.equal(serverLabel('local-mlx'), 'local-mlx');
  assert.equal(serverLabel(undefined), '');
});
