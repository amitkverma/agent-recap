import assert from 'node:assert/strict';
import test from 'node:test';
import {arrange, fit, inWords, wrap} from './diagram.js';

const parts = ['a', 'b', 'c'].map((id) => ({id, name: `Part ${id}`, text: '', group: id === 'c' ? '' : 'Server', kind: 'step', change: ''}));
const diagram = {parts, links: [{from: 'a', to: 'b', text: 'photo'}, {from: 'b', to: 'c', text: ''}, {from: 'b', to: 'a', text: 'again'}]};
const holds = (outer, inner) => outer.x <= inner.x && outer.y <= inner.y && outer.x + outer.width >= inner.x + inner.width && outer.y + outer.height >= inner.y + inner.height;

test('places every part in its group and in the picture', () => {
  for (const direction of ['TB', 'LR']) {
    const drawn = arrange(diagram, direction);
    const [a, b, c] = drawn.parts;
    assert.ok(drawn.groups.length === 1 && holds(drawn.groups[0], a) && holds(drawn.groups[0], b) && !holds(drawn.groups[0], c));
    assert.ok([a, b, c].every((part) => holds({x: 0, y: 0, width: drawn.width, height: drawn.height}, part)));
    assert.ok(direction === 'TB' ? b.y > a.y + a.height : b.x > a.x + a.width);
    assert.ok(drawn.links.every((link) => /^M[\d. ]+C/.test(link.path)));
  }
});

test('runs across when that fits and is less tall, and down the page otherwise', () => {
  assert.equal(fit(diagram, 2000).height, arrange(diagram, 'LR').height);
  assert.equal(fit(diagram, 200).height, arrange(diagram, 'TB').height);
});

test('shrinks a little to fit, but not until the text is hard to read', () => {
  const {width} = arrange(diagram, 'TB');
  assert.equal(fit(diagram, width * 0.8).scale.toFixed(2), '0.80');
  assert.deepEqual([fit(diagram, width * 0.5).scale, fit(diagram, 2000).scale], [1, 1]);
});

test('takes a line past the parts in between', () => {
  const row = {parts, links: [{from: 'a', to: 'b', text: ''}, {from: 'b', to: 'c', text: ''}, {from: 'a', to: 'c', text: ''}]};
  const drawn = arrange(row, 'TB');
  const numbers = drawn.links[2].path.match(/[\d.]+/g).map(Number);
  const b = drawn.parts[1];
  const beside = numbers.filter((_, index) => index % 2 === 0).filter((x, index) => numbers[index * 2 + 1] > b.y && numbers[index * 2 + 1] < b.y + b.height);
  assert.ok(beside.length && beside.every((x) => x < b.x || x > b.x + b.width));
});

test('draws nothing from nothing, and leaves out a link to nowhere', () => {
  for (const empty of [null, undefined, {}, {parts: [], links: []}]) assert.equal(fit(empty, 900), null);
  assert.equal(arrange({parts, links: [{from: 'a', to: 'gone', text: ''}]}).links.length, 0);
  assert.equal(arrange({parts: [parts[0]], links: [{from: 'a', to: 'a', text: 'again'}]}).links.length, 1);
});

test('gives a part linked to itself a loop beside it, inside the picture', () => {
  const again = {parts: [parts[0], parts[1]], links: [{from: 'a', to: 'b', text: ''}, {from: 'b', to: 'b', text: 'failed, try again'}]};
  for (const direction of ['TB', 'LR']) {
    const {parts: [, b], links: [, link], width, height, groups} = arrange(again, direction);
    const label = {x: link.x - link.width / 2, y: link.y - 9, width: link.width, height: 18};
    assert.ok(direction === 'TB' ? label.x > b.x + b.width : label.y > b.y + b.height);
    assert.ok(holds({x: 0, y: 0, width, height}, label) && holds(groups[0], label), direction);
  }
});

test('breaks a long name at its joints', () => {
  assert.deepEqual(wrap('CreateOrUpdatePhotoAlbumWorkflow', 26), ['CreateOrUpdatePhotoAlbum', 'Workflow']);
  assert.deepEqual(wrap('checks the size of a photo', 14), ['checks the', 'size of a', 'photo']);
  assert.deepEqual(wrap('x'.repeat(30), 26).map((line) => line.length), [26, 4]);
});

test('says the links in words', () => {
  assert.deepEqual(inWords(diagram), ['Part a to Part b: photo', 'Part b to Part c', 'Part b to Part a: again']);
});
