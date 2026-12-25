import assert from 'node:assert/strict';
import test from 'node:test';

import {requirements} from './summary.js';

test('reads one requirement a line, and which are not finished', () => {
  assert.deepEqual(requirements('The app must save.\n\nNot finished: The app must sync.'), [
    {text: 'The app must save.', isFinished: true}, {text: 'The app must sync.', isFinished: false},
  ]);
});

test('leaves a paragraph as it is', () => {
  for (const summary of ['It works. It is done.', '', null, undefined]) assert.equal(requirements(summary), null);
});
