import assert from 'node:assert/strict';
import test from 'node:test';
import {readView, writeView} from './view.js';

const START = {days: 30, list: {query: '', status: 'all', isLong: false}, scroll: 0};

test('brings back the view a reload interrupted', () => {
  const view = {days: 90, list: {query: 'priya', status: 'quiet', isLong: true}, scroll: 420};
  assert.deepEqual(readView(writeView(view)), view);
});

test('starts afresh when what was saved makes no sense', () => {
  for (const text of [null, '', 'nonsense', '[]', '7', 'null', '{"days": 12, "list": {"query": 5, "status": "x"}, "scroll": "y"}']) {
    assert.deepEqual(readView(text), START, String(text));
  }
});
