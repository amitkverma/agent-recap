import assert from 'node:assert/strict';
import test from 'node:test';
import {branchFiles, featureName, initials, keyExchange} from './story.js';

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
