import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {buildArchive} from './archive.js';
import {branchHref, eventHref, filesHref, highlightHref, parseRoute, promptHref, REPO_HREF, stepHref} from './route.js';

test('opens the repo when the link names nothing', () => {
  for (const hash of ['', '#', '#/', REPO_HREF]) assert.deepEqual(parseRoute(hash), {page: 'repo'});
});

test('carries any branch name through its link', () => {
  for (const id of ['main', 'feature/a/b', 'fix/x~0123456789ab', 'a%2Fb', 'wéird #?& name', '分支']) {
    assert.deepEqual(parseRoute(branchHref(id)), {page: 'branch', branch: id, target: null});
    assert.deepEqual(parseRoute(filesHref(id)), {page: 'files', branch: id});
    assert.deepEqual(parseRoute(stepHref(id, 'design')), {page: 'design', branch: id});
    assert.deepEqual(parseRoute(stepHref(id, 'change')), {page: 'change', branch: id});
    assert.deepEqual(parseRoute(promptHref(id, 'p/1')), {page: 'prompt', branch: id, id: 'p/1'});
    assert.deepEqual(parseRoute(highlightHref(id, 'h-1')), {page: 'highlight', branch: id, id: 'h-1'});
    assert.deepEqual(parseRoute(eventHref(id, 'commit/abc')), {page: 'branch', branch: id, target: 'commit/abc'});
  }
  assert.equal(branchHref('feature/a'), '#/branch/feature%2Fa');
  assert.doesNotThrow(() => branchHref('broken\udcff'));
});

test('gives everything on a branch a link under the ID it was opened by', () => {
  const sample = JSON.parse(fs.readFileSync(new URL('../sample-data.json', import.meta.url), 'utf8'));
  const archive = buildArchive(sample, 'x~0123456789ab');
  const all = [...archive.turns, ...archive.highlights, ...archive.commits, ...archive.story];
  assert.ok(all.length && all.every((item) => parseRoute(item.href).branch === 'x~0123456789ab'));
});

test('says so when there is no such page, and keeps the branch when it is known', () => {
  assert.deepEqual(parseRoute('#/prompt/old-link'), {page: 'unknown'});
  assert.deepEqual(parseRoute('#/branch/%E0%A4%A'), {page: 'unknown'});
  assert.deepEqual(parseRoute('#/branch/'), {page: 'unknown'});
  assert.deepEqual(parseRoute('#/branch/a/constructor/b'), {page: 'unknown', branch: 'a'});
  assert.deepEqual(parseRoute('#/branch/a/prompt'), {page: 'unknown', branch: 'a'});
  assert.deepEqual(parseRoute('#/branch/a/prompt/b/c'), {page: 'unknown', branch: 'a'});
});
