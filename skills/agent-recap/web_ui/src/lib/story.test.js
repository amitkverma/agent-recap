import assert from 'node:assert/strict';
import test from 'node:test';
import {branchFiles, featureName, fitsBar, initials, keyExchange, placeTitles} from './story.js';

test('says a branch name the way people do', () => {
  assert.deepEqual(
    ['feature/photo-sizes', 'fix/dark_mode--icons', 'main', 'user/fix/login', 'odd/'].map(featureName),
    ['Photo sizes', 'Dark mode icons', 'Main', 'Login', 'odd/'],
  );
  assert.deepEqual(['Priya Nair', 'Mei', 'Ana de Souza', null, ''].map(initials), ['PN', 'M', 'AS', '?', '?']);
});

const turn = (id, added, extra) => ({id, prompt: `ask ${id}`, reply: `answer ${id}`, files: added ? [{path: 'a', added, removed: 0}] : [], ...extra});

test('quotes the exchange that says most about a highlight', () => {
  const turns = [turn('a', 0), turn('b', 9), turn('c', 2)];
  assert.equal(keyExchange({turns, main: {turn: 'c'}}).turn.id, 'c');
  assert.equal(keyExchange({turns, main: {turn: 'gone'}}).turn.id, 'b');
  assert.equal(keyExchange({turns: [turn('a', 0), turn('b', 0)], main: null}).turn.id, 'a');
  assert.equal(keyExchange({turns: [], main: null}), null);
  const long = keyExchange({turns: [turn('a', 1, {prompt: 'word '.repeat(99), reply: null})]});
  assert.ok(long.prompt.length <= 181 && long.prompt.endsWith('word…'));
  assert.equal(long.reply, '');
  assert.equal(keyExchange({turns: [turn('a', 1, {reply: 'Done:\n```js\nx()\n```\nIt **works**.'})]}).reply, 'Done: It works.');
});

test('lists each file of a branch once, the most changed first', () => {
  const files = branchFiles([
    {hash: '1', files: [{path: 'a', added: 1, removed: 0}, {path: 'b', added: 5, removed: 5}]},
    {hash: '2', files: [{path: 'a', added: 2, removed: 1}, {path: 'c', omitted: 'binary'}]},
  ]);
  assert.deepEqual(files.map(({path, added, removed, changes}) => [path, added, removed, changes.map(({commit}) => commit.hash).join()]),
    [['b', 5, 5, '1'], ['a', 3, 1, '1,2'], ['c', 0, 0, '2']]);
});

test('knows which titles go in their bar', () => {
  const runs = [{from: 0, to: 0}, {from: 4, to: 6}];
  assert.equal(fitsBar({title: 'x'.repeat(80), runs}, 50), true);
  assert.equal(fitsBar({title: 'x'.repeat(10), runs}, 40), true);
  assert.equal(fitsBar({title: 'x'.repeat(20), runs}, 40), false);
  assert.equal(fitsBar({title: '写'.repeat(10), runs}, 40), false);
  assert.equal(fitsBar({title: 'Tests', runs: runs.slice(0, 1)}, 24), false);
});

test('never lets two titles touch or leave the line, and always shows the open one', () => {
  const centers = Array.from({length: 40}, (_, index) => 12 + index * 24);
  const placed = placeTitles(centers, {width: 150, total: 960, first: 17});
  assert.ok(placed[17].tier >= 0);
  for (const [index, one] of placed.entries()) {
    assert.ok(one.left >= 0 && one.left + 150 <= 960);
    for (const other of placed.slice(index + 1)) {
      if (one.tier >= 0 && one.tier === other.tier) assert.ok(Math.abs(one.left - other.left) >= 162);
    }
  }
  assert.deepEqual(placeTitles([20, 300, 690], {width: 150, total: 700}).map((one) => one.align), ['start', 'center', 'end']);
  assert.deepEqual(placeTitles([100, 200, 600], {width: 150, total: 700}).map((one) => one.tier), [0, 1, 0]);
});
