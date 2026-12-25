import assert from 'node:assert/strict';
import test from 'node:test';
import {COMMANDS, STEPS, stepOf} from './help.js';

test('every kind of page is one of the steps', () => {
  const known = STEPS.map((step) => step.page);
  for (const page of ['repo', 'branch', 'highlight', 'prompt', 'unknown']) assert.ok(known.includes(stepOf(page)), page);
});

test('every command can be pasted into Claude Code as it is', () => {
  for (const {text, does} of COMMANDS) {
    assert.match(text, /^\/agent-recap( [a-z0-9 ]+)?$/);
    assert.ok(does);
  }
});
