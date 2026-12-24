import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {buildArchive} from './archive.js';
import {
  authorText, conversation, editedText, goneText, highlightAuthor, mainChange, runsOf, turnRefs, turnsText, writingStatus,
} from './highlights.js';
import {highlightHref, parseRoute} from './route.js';

const sample = () => JSON.parse(fs.readFileSync(new URL('../sample-data.json', import.meta.url), 'utf8'));

/** A branch of `count` Turns named t1, t2 and so on, each changing one file. */
const branchOf = (count, extra) => buildArchive({
  version: 2,
  branch: {name: 'b'},
  turns: Array.from({length: count}, (_, index) => ({
    id: `t${index + 1}`,
    number: index + 1,
    started_at: new Date(Date.UTC(2026, 10, 1, index)).toISOString(),
    state: 'done',
    files: [{path: 'src/a.py', added: 2, removed: 1, status: 'modified', diff: '@@ -1 +1 @@'}],
  })),
  ...extra,
});

test('reads prompts that are not next to each other as separate runs', () => {
  const {turns} = branchOf(9);
  const picked = [turns[0], turns[3], turns[4], turns[5], turns[8]];
  assert.deepEqual(runsOf(picked), [{from: 0, to: 0}, {from: 3, to: 5}, {from: 8, to: 8}]);
  assert.equal(turnsText(picked), 'Prompts 1, 4–6, 9');
  assert.equal(turnsText([turns[2]]), 'Prompt 3');
  assert.deepEqual(turnRefs(picked)[1], {id: 't4', text: '4–6', name: 'Prompts 4–6, opens prompt 4'});
});

test('numbers highlights in page order and ties each Turn to its own', () => {
  const archive = branchOf(200, {
    highlights: [
      {id: 'late', title: 'Late', turns: ['t150', 't120']},
      {id: 'early', title: 'Early', turns: ['t2', 't3', 't200']},
    ],
  });
  assert.deepEqual(archive.highlights.map(({id, number}) => [id, number]), [['early', 1], ['late', 2]]);
  assert.deepEqual(archive.highlights[1].turns.map((turn) => turn.id), ['t120', 't150']);
  assert.equal(archive.turnById.get('t200').highlight.id, 'early');
  assert.equal(archive.turnById.get('t50').highlight, undefined);
});

test('opens a merged highlight under its old ID, unless that ID is in use', () => {
  const {highlightById} = branchOf(3, {
    highlights: [
      {id: 'a', aliases: ['old', 'b'], title: 'A', turns: ['t1']},
      {id: 'b', aliases: [], title: 'B', turns: ['t2']},
    ],
  });
  assert.equal(highlightById.get('old').title, 'A');
  assert.equal(highlightById.get('b').title, 'B');
  assert.equal(highlightById.get('nope'), undefined);
});

test('keeps what is left of a highlight, and drops one with no prompts left', () => {
  const {highlights, intent} = branchOf(3, {
    intent: [{text: 'Lost its prompts', turns: ['gone']}],
    highlights: [
      {id: 'part', title: 'Part', turns: ['gone', 't2'], signals: [{kind: 'stopped', turn: 'gone'}], main: {turn: 'gone', path: 'src/a.py'}},
      {id: 'empty', title: 'Empty', turns: ['gone']},
    ],
  });
  assert.deepEqual(highlights.map((highlight) => highlight.id), ['part']);
  assert.match(goneText(highlights[0]), /^1 of its prompts is no longer/);
  // The fact stays even when its prompt can't be linked.
  assert.deepEqual(highlights[0].signals.map(({text, turns}) => [text, turns.length]), [['Stopped by the user', 0]]);
  assert.match(mainChange(highlights[0]).reason, /no longer part/);
  assert.deepEqual([intent[0].text, intent[0].turns, intent[0].gone], ['Lost its prompts', [], 1]);
});

test('puts signals in words, once per kind, and marks which one is a judgement', () => {
  const kinds = ['large_change', 'tests_fixed', 'corrected', 'stopped', 'tests_failing', 'stopped', 'something_new'];
  const {highlights: [highlight]} = branchOf(7, {
    highlights: [{id: 'a', title: 'A', turns: ['t1', 't2', 't3', 't4', 't5', 't6', 't7'], signals: kinds.map((kind, index) => ({kind, turn: `t${index + 1}`}))}],
  });
  assert.deepEqual(highlight.signals.map(({text, recorded, turns}) => [text, recorded, turns.map((turn) => turn.number)]), [
    ['Stopped by the user', true, [4, 6]],
    ['User corrected the agent', false, [3]],
    ['The last test run failed', true, [5]],
    ['Tests failed, then passed', true, [2]],
    ['Large change', true, [1]],
  ]);
});

test('finds the main change, or says why there is none', () => {
  const {highlights} = branchOf(4, {
    highlights: [
      {id: 'a', title: 'A', turns: ['t1', 't2'], main: {turn: 't2', path: 'src/a.py'}},
      {id: 'b', title: 'B', turns: ['t3'], main: {turn: 't3', path: 'src/other.py'}},
      {id: 'c', title: 'C', turns: ['t4'], main: null},
    ],
  });
  const main = mainChange(highlights[0]);
  assert.deepEqual([main.turn.id, main.file.path], ['t2', 'src/a.py']);
  assert.match(mainChange(highlights[1]).reason, /no longer part/);
  assert.match(mainChange(highlights[2]).reason, /No single change was picked/);
  assert.match(mainChange({files: [], turns: []}).reason, /No file changes were recorded/);
});

test('lists each file once with every change made to it', () => {
  const {highlights: [{files}]} = branchOf(3, {highlights: [{id: 'a', title: 'A', turns: ['t1', 't3']}]});
  assert.deepEqual(files.map(({path, added, removed, changes}) => [path, added, removed, changes.map(({turn}) => turn.id)]), [['src/a.py', 4, 2, ['t1', 't3']]]);
});

test('says how many prompts were skipped inside a conversation', () => {
  const {highlights: [highlight]} = branchOf(9, {highlights: [{id: 'a', title: 'A', turns: ['t1', 't2', 't6']}]});
  assert.deepEqual(conversation(highlight).map(({turn, skipped}) => [turn.id, skipped]), [['t1', 0], ['t2', 0], ['t6', 3]]);
});

test('says when a branch is not summarised, behind or up to date', () => {
  const written = {summary: 'Done.'};
  const at = (writing, rest) => writingStatus(branchOf(3, {writing, ...rest}));
  assert.equal(at(undefined).text, 'Not summarised yet');
  assert.match(at({state: 'none', covered: 0, of: 0}).detail, /No prompt here/);
  assert.equal(at({state: 'behind', covered: 40, of: 52}, written).text, 'Covers 40 of 52 prompts');
  // The counts can agree while a covered prompt has been replaced by a new one.
  assert.equal(at({state: 'behind', covered: 3, of: 3}, written).text, 'Behind the latest prompts');
  assert.equal(at({state: 'current', covered: 3, of: 3}, written).state, 'current');
  assert.equal(writingStatus(buildArchive({version: 2, branch: {name: 'b'}})), null);
});

test('shows the sample as written but behind', () => {
  const archive = buildArchive(sample());
  assert.equal(writingStatus(archive).text, 'Covers 13 of 15 prompts');
  assert.equal(archive.highlights.length, 4);
  assert.equal(turnsText(archive.highlights[1].turns), 'Prompts 5–6, 9');
  assert.match(writingStatus(archive).detail, /1 more isn't counted/);
  assert.deepEqual(archive.highlights.map((highlight) => highlight.gone), [0, 0, 0, 1]);
});

test("uses the program's count of missing prompts and says where a lost main change was", () => {
  const {highlights} = branchOf(3, {
    highlights: [
      {id: 'a', title: 'A', turns: ['t1'], gone: 2, main: {turn: null, path: 'src/lost.py'}},
      {id: 'b', title: 'B', turns: ['t2'], main: null},
    ],
  });
  assert.match(goneText(highlights[0]), /^2 of its prompts are no longer/);
  assert.match(mainChange(highlights[0]).reason, /was in src\/lost\.py, but its prompt is no longer/);
  assert.match(mainChange({...highlights[0], files: []}).reason, /src\/lost\.py/);
  assert.equal(goneText(highlights[1]), '');
});

test('marks text the user changed, and takes older data as unchanged', () => {
  const {highlights} = branchOf(4, {
    highlights: [undefined, ['title'], ['reason'], ['reason', 'title']].map((edited, index) => ({id: `h${index}`, title: 'H', turns: [`t${index + 1}`], edited})),
  });
  assert.deepEqual(highlights.map(editedText), ['', 'title changed by the user', 'reason changed by the user', 'title and reason changed by the user']);
  assert.match(highlightAuthor(highlights[0]), /^The title and reason are an agent's/);
  assert.match(highlightAuthor(highlights[1]), /The reason is an agent's/);
  assert.match(highlightAuthor(highlights[2]), /The title is an agent's/);
  assert.doesNotMatch(highlightAuthor(highlights[3]), /agent/);
});

test("dates the user's summary by their change, and says when later prompts passed it by", () => {
  const written_at = '2026-11-09T12:00:00Z';
  const summary_at = '2026-11-03T12:00:00Z';
  const text = (writing, summary = 'S') => authorText({writing: {written_at, ...writing}, summary});
  assert.match(text({}), /^Written by an agent .*, Nov 9, /);
  assert.match(text({edited: true, summary_at, summary_behind: 0}), /^The user changed the summary, Nov 3, [^.]*\. An agent wrote the rest .*Nov 9, /);
  assert.match(text({edited: true, summary_at, summary_behind: 1}), /1 later prompt isn't reflected in it\./);
  assert.match(text({edited: true, summary_at, summary_behind: 3}), /3 later prompts aren't reflected in it\./);
  // Older data has neither field. The agent's date must not stand in for the user's.
  assert.match(text({edited: true}), /^The user changed the summary\. An agent/);
  assert.match(text({edited: true}, ''), /^Written by an agent/);
});

test('says the user stopped a prompt only for that signal', () => {
  const {highlights: [{signals}]} = branchOf(2, {
    highlights: [{id: 'a', title: 'A', turns: ['t1', 't2'], signals: [{kind: 'ended_early', turn: 't1'}, {kind: 'stopped', turn: 't2'}]}],
  });
  assert.deepEqual(signals.map(({text, recorded, turns}) => [text, recorded, turns[0].id]), [
    ['Stopped by the user', true, 't2'], ['Ended before finishing', true, 't1'],
  ]);
});

test('explains the prompt count only when some prompts are left out of a count it shows', () => {
  const detail = (writing) => writingStatus(branchOf(3, {summary: 'S', writing})).detail;
  assert.match(detail({state: 'behind', covered: 1, of: 2, left_out: 2}), /2 more aren't counted/);
  assert.doesNotMatch(detail({state: 'behind', covered: 1, of: 3, left_out: 0}), /counted/);
  assert.doesNotMatch(detail({state: 'behind', covered: 1, of: 3}), /counted/);
  assert.equal(detail({state: 'current', covered: 2, of: 2, left_out: 1}), '');
});

test('gives a highlight its own link, whatever its ID holds', () => {
  const id = 'a/b #1%';
  assert.deepEqual(parseRoute(highlightHref(id)), {page: 'highlight', id});
  assert.deepEqual(parseRoute('#/highlight/'), {page: 'unknown'});
  assert.deepEqual(parseRoute('#/commit/abc'), {page: 'branch', target: 'commit/abc'});
});
