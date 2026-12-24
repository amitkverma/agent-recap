import assert from 'node:assert/strict';
import test from 'node:test';
import {buildArchive} from './archive.js';
import {buildSlots, pointKind, stepSelection} from './timeline.js';

// Noon UTC falls on the same day in nearly every time zone.
const turn = (id, day, extra) => ({id, started_at: `2026-11-${String(day).padStart(2, '0')}T12:00:00Z`, state: 'done', ...extra});
const commit = (hash, at) => ({hash, at, files: [], turns: []});
const slotsFor = (data) => buildSlots(buildArchive({version: 2, branch: {name: 'b'}, ...data}));

test('gives each Turn one slot and each commit the gap it was made in', () => {
  const slots = slotsFor({
    turns: [turn('a', 2), turn('b', 3)],
    commits: [commit('1', '2026-11-01T00:00:00Z'), commit('2', '2026-11-02T13:00:00Z'), commit('3', '2026-11-02T14:00:00Z'), commit('4', '2026-11-04T00:00:00Z')],
  });
  assert.deepEqual(slots.map((slot) => slot.turn?.id), ['a', 'b', undefined]);
  assert.deepEqual(slots.map((slot) => slot.commits.map((event) => event.commit.hash)), [['1'], ['2', '3'], ['4']]);
});

test('adds no last slot when nothing follows the last Turn', () => {
  assert.equal(slotsFor({turns: [turn('a', 2)]}).length, 1);
});

test('marks each new day once and keeps neighbouring dates on separate rows', () => {
  const slots = slotsFor({turns: [turn('a', 2), turn('b', 2), turn('c', 3), turn('d', 4), turn('e', 5), turn('f', 5), turn('g', 6)]});
  assert.deepEqual(slots.map((slot) => slot.dateRow), [0, null, 0, 1, 0, null, 0]);
});

test('handles 200 Turns', () => {
  const slots = slotsFor({turns: Array.from({length: 200}, (_, index) => turn(String(index), 1 + (index % 28)))});
  assert.equal(slots.length, 200);
});

test('steps with the arrow keys and stops at both ends', () => {
  assert.equal(stepSelection('ArrowRight', 0, 3), 1);
  assert.equal(stepSelection('ArrowRight', 2, 3), 2);
  assert.equal(stepSelection('ArrowLeft', 0, 3), 0);
  assert.equal(stepSelection('ArrowRight', 0, 1), 0);
  assert.equal(stepSelection('Home', 2, 3), 0);
  assert.equal(stepSelection('End', 0, 3), 2);
  assert.equal(stepSelection('a', 1, 3), null);
  assert.equal(stepSelection('ArrowRight', 0, 0), null);
});

test('shows an interrupted Turn as interrupted even when it changed files', () => {
  assert.equal(pointKind({state: 'interrupted', files: [{}]}), 'interrupted');
  assert.equal(pointKind({state: 'done', files: [{}]}), 'changed');
  assert.equal(pointKind({state: 'done', files: []}), 'quiet');
  assert.equal(pointKind({state: 'done', files: [], incomplete: true}), 'incomplete');
});
