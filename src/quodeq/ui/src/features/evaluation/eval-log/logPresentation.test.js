import test from 'node:test';
import assert from 'node:assert/strict';

import { terminalLine, JOB_STATUS_WORD } from './logPresentation.js';

test('terminalLine: a run that ended with files unread closes as incomplete, not complete', () => {
  assert.equal(terminalLine('incomplete'), '── evaluation incomplete ──');
  assert.equal(terminalLine('done'), '── evaluation complete ──');
  assert.equal(JOB_STATUS_WORD.incomplete, 'incomplete');
});
