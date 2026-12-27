import assert from 'node:assert/strict';
import test from 'node:test';
import {emptyText, stepAt, stepsOf} from './steps.js';

const written = {summary: 'It works.', intent: [], highlights: []};

test('opens a written story with three steps, and any other branch with none', () => {
  assert.deepEqual(stepsOf('a/b', written).map((step) => step.href), ['#/branch/a%2Fb', '#/branch/a%2Fb/design', '#/branch/a%2Fb/change']);
  assert.deepEqual(stepsOf('a', {...written, summary: ''}), []);
  assert.equal(stepsOf('a', {...written, summary: '', isShared: true}).length, 3);
});

test('finds the step a link opens', () => {
  const archive = {steps: stepsOf('a', written)};
  const number = (route) => stepAt(archive, route)?.number;
  assert.deepEqual([{page: 'branch', target: null}, {page: 'design'}, {page: 'change'}, {page: 'branch', target: 'commit/abc'}, {page: 'prompt', id: '1'}].map(number), [1, 2, 3, 3, undefined]);
  assert.equal(stepAt({steps: []}, {page: 'design'}), undefined);
});

test('says why a part is empty', () => {
  assert.equal(emptyText({design: {}}), 'Nothing about this in the recording.');
  assert.equal(emptyText({design: null}), 'Not written yet.');
  assert.equal(emptyText({design: null, isShared: true}), 'Not part of a shared recap.');
});
