import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {
  buildArchive,
  chooseInitialFile,
  parseDuration,
  parsePatch,
  parseTokens,
  selectDiffGroups,
  tallyView,
} from './archive.js';

const sampleData = JSON.parse(
  fs.readFileSync(new URL('../../public/sample-data.json', import.meta.url), 'utf8'),
);

test('parses compact token and duration values', () => {
  assert.equal(parseTokens('1.2M'), 1_200_000);
  assert.equal(parseTokens('45K'), 45_000);
  assert.equal(parseDuration('1 h 46 min'), 6_360);
});

test('builds aggregate marker views and scoped commit views from sample data', () => {
  const archive = buildArchive(sampleData);

  assert.equal(archive.branch, 'perf/image-pipeline');
  assert.equal(archive.views.length, 8);
  assert.equal(archive.sessions.length, 6);
  assert.equal(archive.commitCount, 6);
  assert.equal(archive.views[0].number, 0);
  assert.equal(archive.views[1].number, 1);
  assert.equal(archive.views.at(-1).number, 0);

  assert.deepEqual(tallyView(archive.views[0], archive.commitCount, archive.scoped), {
    added: 1204,
    removed: 538,
    files: 19,
    commits: 6,
    prompts: 17,
    responses: 18,
  });
});

test('treats the synthetic empty-data summary as zero commits', () => {
  const archive = buildArchive({});

  assert.equal(archive.commitCount, 0);
  assert.equal(archive.views.length, 1);
  assert.equal(archive.views[0].number, 0);
  assert.equal(tallyView(archive.views[0], archive.commitCount, archive.scoped).commits, 0);
});

test('keeps files selectable and preserves source line metadata across a multi-file diff', () => {
  const groups = parsePatch(`diff --git a/src/a.js b/src/a.js\n--- a/src/a.js\n+++ b/src/a.js\n@@ -1,2 +1,2 @@\n-old\n+new\n same\ndiff --git a/src/b.js b/src/b.js\n--- a/src/b.js\n+++ b/src/b.js\n@@ -4 +4 @@\n-before\n+after`);
  const view = {
    files: {'src/a.js': [1, 1], 'src/b.js': [1, 1]},
    groups,
    open: 'src/b.js',
  };

  assert.equal(chooseInitialFile(view), 'src/b.js');
  assert.deepEqual(selectDiffGroups(view, 'src/b.js')[0].rows, [
    {kind: 'delete', oldLine: 4, newLine: null, code: 'before'},
    {kind: 'add', oldLine: null, newLine: 4, code: 'after'},
  ]);
  assert.deepEqual(selectDiffGroups(view, 'src/a.js')[0].rows, [
    {kind: 'delete', oldLine: 1, newLine: null, code: 'old'},
    {kind: 'add', oldLine: null, newLine: 1, code: 'new'},
    {kind: 'context', oldLine: 2, newLine: 2, code: 'same'},
  ]);
});
