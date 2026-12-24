import assert from 'node:assert/strict';
import test from 'node:test';
import {parseDiff} from './diff.js';
import {formatDuration, formatRange, formatTokens} from './format.js';
import {parseRoute, promptHref} from './route.js';
import {parseText} from './text.js';

test('keeps line numbers across hunks', () => {
  const rows = parseDiff('@@ -4,2 +4,2 @@ function a() {\n-before\n+after\n same\n@@ -20 +20 @@\n-x\n+y\n\\ No newline at end of file\n');
  assert.deepEqual(rows.map((row) => [row.kind, row.oldLine, row.newLine, row.code]), [
    ['hunk', null, null, 'function a() {'],
    ['delete', 4, null, 'before'],
    ['add', null, 4, 'after'],
    ['context', 5, 5, 'same'],
    ['hunk', null, null, ''],
    ['delete', 20, null, 'x'],
    ['add', null, 20, 'y'],
  ]);
});

test('does not mistake changed lines for file headers', () => {
  const rows = parseDiff('@@ -1,2 +1,2 @@\n--- a comment in SQL\n+++ counter\n');
  assert.deepEqual(rows.slice(1).map((row) => [row.kind, row.code]), [['delete', '-- a comment in SQL'], ['add', '++ counter']]);
});

test('reads code, bold and headings, and leaves everything else as typed', () => {
  assert.deepEqual(parseText('# Title\nUse `npm` **now**\n\n```js\na\n\nb\n```\nend'), [
    {kind: 'heading', spans: [{kind: 'plain', text: 'Title'}]},
    {kind: 'text', spans: [{kind: 'plain', text: 'Use '}, {kind: 'code', text: 'npm'}, {kind: 'plain', text: ' '}, {kind: 'bold', text: 'now'}]},
    {kind: 'code', code: 'a\n\nb'},
    {kind: 'text', spans: [{kind: 'plain', text: 'end'}]},
  ]);
  const unsafe = '<img src=x onerror=alert(1)> ![x](https://example.com/x.png) [go](javascript:alert(1))';
  assert.deepEqual(parseText(unsafe), [{kind: 'text', spans: [{kind: 'plain', text: unsafe}]}]);
});

test('shows a code block that was never closed', () => {
  assert.deepEqual(parseText('```\nhalf'), [{kind: 'code', code: 'half'}]);
});

test('reads links, and round-trips any prompt id', () => {
  assert.deepEqual(parseRoute(''), {page: 'branch', target: null});
  assert.deepEqual(parseRoute('#/'), {page: 'branch', target: null});
  assert.deepEqual(parseRoute('#/commit/abc'), {page: 'branch', target: 'commit/abc'});
  for (const id of ['p-1', 'a/b?c#d', '100%']) assert.deepEqual(parseRoute(promptHref(id)), {page: 'prompt', id});
  for (const bad of ['#/prompt/', '#/prompt/%E0%A4%A', '#/nowhere/1']) assert.deepEqual(parseRoute(bad), {page: 'unknown'});
});

test('formats sizes and times', () => {
  assert.equal(formatTokens(1_240_000), '1.2M');
  assert.equal(formatTokens(45_000), '45K');
  assert.equal(formatDuration('2026-01-01T00:00:00Z', '2026-01-01T01:46:00Z'), '1 h 46 min');
  assert.equal(formatDuration('2026-01-01T00:00:00Z', null), '');
  assert.equal(formatRange('2026-01-01T12:00:00Z', '2026-01-03T12:00:00Z'), 'Jan 1 – Jan 3, 2026');
  assert.equal(formatRange(null, null), '');
});
