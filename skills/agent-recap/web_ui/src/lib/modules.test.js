import assert from 'node:assert/strict';
import test from 'node:test';
import {moduleTree} from './modules.js';

const file = (path, status = 'modified') => ({path, status, added: 1, removed: 0, omitted: null});
const commits = (...files) => [{files}];
const short = (items) => items.map(({name, text, status, children}) => [name, text || status, ...(children.length ? [short(children)] : [])]);

test('joins the changed files and the described modules in one tree, folders first', () => {
  const design = {modules: [{name: 'src/lib/', text: 'the rules'}, {name: './src/a.js', text: 'the page'}, {name: 'old', text: 'not a file here'}]};
  assert.deepEqual(short(moduleTree({commits: commits(file('readme.md'), file('src/a.js'), file('src/lib/b.js', 'added')), design}).items), [
    ['src/', '', [['lib/', 'the rules', [['b.js', 'New']]], ['a.js', 'the page']]],
    ['old', 'not a file here'],
    ['readme.md', ''],
  ]);
});

test('joins folders that hold only a folder', () => {
  const {items} = moduleTree({commits: commits(file('a/b/c/d.js'), file('a/b/c/e.js')), design: null});
  assert.deepEqual([items[0].name, items[0].id, items[0].children[0].id], ['a/b/c/', 'a/b/c', 'a/b/c/d.js']);
});

test('shows only the described files of a large branch', () => {
  const many = Array.from({length: 60}, (_, index) => file(`f${index}.js`));
  const {items, left} = moduleTree({commits: commits(...many), design: {modules: [{name: 'f3.js', text: 'three'}]}});
  assert.deepEqual([short(items), left], [[['f3.js', 'three']], 59]);
});

test('has nothing for a branch with no files', () => {
  assert.deepEqual(moduleTree({commits: [], design: null}), {items: [], left: 0});
});
