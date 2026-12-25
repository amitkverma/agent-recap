import assert from 'node:assert/strict';
import test from 'node:test';
import {whereabouts} from './path.js';

const highlights = [0, 1].map((index) => ({index, number: index + 1, title: `Title ${index + 1}`, href: `#h${index + 1}`}));
const turns = [0, 1, 2].map((index) => ({index, number: index + 1, href: `#p${index + 1}`, highlight: highlights[index]}));
const archive = {branch: {name: 'feature/a'}, href: '#b', highlights, turns};
const short = ({trail, position, previous, next}) => [trail.map((item) => item.label).join(' / '), position, previous?.href, next?.href];

test('walks from the overview through the highlights and stops at both ends', () => {
  assert.deepEqual(short(whereabouts(archive)), ['feature/a', 'Overview', undefined, '#h1']);
  assert.deepEqual(short(whereabouts(archive, {highlight: highlights[0]})), ['feature/a / Title 1', 'Highlight 1 of 2', '#b', '#h2']);
  assert.deepEqual(short(whereabouts(archive, {highlight: highlights[1]})), ['feature/a / Title 2', 'Highlight 2 of 2', '#h1', undefined]);
  assert.equal(whereabouts(archive, {highlight: highlights[0]}).previous.name, 'the overview');
});

test('walks through the prompts on a prompt, naming the highlight each is part of', () => {
  assert.deepEqual(short(whereabouts(archive, {turn: turns[1]})), ['feature/a / Title 2 / Prompt 2', 'Prompt 2 of 3', '#p1', '#p3']);
  assert.deepEqual(short(whereabouts(archive, {turn: turns[2]})), ['feature/a / Prompt 3', 'Prompt 3 of 3', '#p2', undefined]);
});

test('goes from the overview to the prompts when there are no highlights, or nowhere', () => {
  assert.equal(whereabouts({...archive, highlights: []}).next.href, '#p1');
  assert.deepEqual(short(whereabouts({...archive, highlights: [], turns: []})), ['feature/a', 'Overview', undefined, undefined]);
});

test('ends at the files changed, from the highlights, the prompts or the overview', () => {
  const full = {...archive, counts: {files: 12}, filesHref: '#files'};
  assert.equal(whereabouts(full, {highlight: highlights[1]}).next.href, '#files');
  assert.equal(whereabouts(full, {turn: turns[2]}).next.href, '#files');
  assert.deepEqual(short(whereabouts(full, {isFiles: true})), ['feature/a / 12 files changed', 'Last step', '#h2', undefined]);
  const bare = {...full, highlights: [], turns: []};
  assert.equal(whereabouts(bare).next.href, '#files');
  assert.equal(whereabouts(bare, {isFiles: true}).previous.href, '#b');
});

test('starts a written story with its steps', () => {
  const steps = [1, 2, 3].map((number) => ({number, name: `Step name ${number}`, href: `#s${number}`}));
  const full = {...archive, steps};
  assert.deepEqual(short(whereabouts(full, {step: steps[0]})), ['feature/a / Step name 1', 'Step 1 of 3', undefined, '#s2']);
  assert.deepEqual(short(whereabouts(full, {step: steps[2]})), ['feature/a / Step name 3', 'Step 3 of 3', '#s2', '#h1']);
  assert.equal(whereabouts(full, {highlight: highlights[0]}).previous.href, '#s3');
  assert.equal(whereabouts(full, {turn: turns[0]}).previous.href, '#s3');
});
