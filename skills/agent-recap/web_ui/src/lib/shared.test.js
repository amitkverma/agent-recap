import assert from 'node:assert/strict';
import test from 'node:test';
import {loadSample} from '../sample-repo.js';
import {buildArchive, noPromptsNotice} from './archive.js';
import {writingStatus} from './highlights.js';
import {
  alsoShared, commitsText, excerptTitle, isHighlightStrip, noSharedCommitsReason, notFoundText, ownPromptsText, sharedFacts, sharedNote,
} from './shared.js';

const ID = 'feature/map-view';
const data = await loadSample(`./branch.json?id=${encodeURIComponent(ID)}`);
const sample = (change = {}) => buildArchive({...structuredClone(data), ...change}, ID);
const withShared = (change, more) => sample({branch: {...data.branch, shared: {...data.branch.shared, ...change}}, ...more});
const TURN = {id: 't1', number: 1, state: 'done', prompt: 'x', started_at: '2026-11-07T00:00:00Z'};

test('keeps shared highlights, which have no prompts, in the order they came', () => {
  const {highlights, highlightById, isShared, turns} = sample();
  assert.equal(isShared, true);
  assert.equal(turns.length, 0);
  assert.deepEqual(highlights.map((item) => item.number), highlights.map((_, index) => index + 1));
  assert.deepEqual(highlights.map((item) => item.id), data.highlights.map((item) => item.id));
  assert.equal(highlightById.get(highlights[1].id).href, `#/branch/feature%2Fmap-view/highlight/${highlights[1].id}`);
});

test('still drops a local highlight whose prompts are all gone', () => {
  assert.equal(withShared({used: false}).highlights.length, 0);
});

test('ties a shared highlight to the commits found here, and says when there are none', () => {
  const {highlights} = sample();
  const [found, none] = [highlights.find((item) => item.commits.length), highlights.find((item) => !item.commits.length)];
  assert.match(found.commits[0].href, /\/commit\//);
  assert.ok(found.commits[0].title);
  assert.match(commitsText(found), /^\d commits? found here$/);
  assert.equal(commitsText(none), 'no commits found here');
  assert.match(noSharedCommitsReason(none), /^No commits .* were found in this clone/);
  assert.match(noSharedCommitsReason({...none, paths: []}), /names no files/);
});

test('lists a commit that is found here but not on this page by its hash', () => {
  const highlights = [{...data.highlights[0], commits: ['abcdef1234567890']}];
  const [{commits}] = sample({highlights}).highlights;
  assert.deepEqual(commits, [{hash: 'abcdef1234567890', short: 'abcdef1'}]);
});

test('says who shared it and when, that an agent wrote it, and that nothing was checked', () => {
  const note = sharedNote(sample());
  assert.match(note, /^Shared by Mei Tan, Nov \d+, /);
  assert.match(note, /An agent wrote it from 14 prompts/);
  assert.match(note, /weren't shared/);
  assert.match(note, /haven't been checked/);
  assert.match(note, /The shared file says the last test run had 41 passed and 1 failed\./);
  assert.match(sharedNote(withShared({prompts: 1})), /from 1 prompt, which wasn't shared/);
  const bare = sharedNote(withShared({by: null, at: null, prompts: 0, tests: null}, {highlights: []}));
  assert.match(bare, /^Shared by someone git doesn't name\. An agent wrote it from prompts that weren't shared\./);
  assert.doesNotMatch(bare, /null|undefined|test run|excerpt/);
});

test("names nobody for a file that isn't committed yet", () => {
  const note = sharedNote(withShared({committed: false, by: null, at: null}));
  assert.match(note, /^From a file that isn't committed yet\. An agent wrote it from 14 prompts/);
  assert.match(note, /The file says the last test run had 41 passed and 1 failed\./);
  assert.match(note, /haven't been checked/);
  assert.doesNotMatch(note, /shared by|null/i);
  const own = withShared({committed: false, by: null, at: null, used: false});
  assert.equal(alsoShared(own), "There is also a recap of this branch in a file that isn't committed yet. This page shows the one made on this machine.");
});

test('leaves out a test run without both counts', () => {
  for (const tests of [{}, {passed: 3}, {failed: 1}, {passed: '3', failed: 0}, {passed: null, failed: 1}, 'x']) {
    assert.doesNotMatch(sharedNote(withShared({tests})), /test run/, JSON.stringify(tests));
  }
  assert.match(sharedNote(withShared({tests: {passed: 0, failed: 0}})), /0 passed and 0 failed/);
});

test('never credits the user, or says anything was recorded', () => {
  const archive = sample();
  const words = [sharedNote(archive), ...archive.highlights.flatMap((item) => [...sharedFacts(item), commitsText(item)])].join(' ');
  assert.doesNotMatch(words, /\bthe user\b|\byou(r)?\b|recorded/i);
  assert.equal(noPromptsNotice(archive), null);
  assert.equal(writingStatus(archive).state, 'shared');
});

test("shows the user's own text when there is any, and mentions the shared file", () => {
  const own = sample({
    branch: {...data.branch, recorded: true, shared: {...data.branch.shared, used: false}},
    writing: {state: 'current', covered: 1, of: 1}, turns: [TURN], highlights: [{id: 'a', title: 'Mine', turns: ['t1']}],
  });
  assert.equal(own.isShared, false);
  assert.equal(writingStatus(own).state, 'current');
  assert.match(alsoShared(own), /^A recap of this branch was also shared by Mei Tan, Nov .*This page shows the one made on this machine\.$/);
  assert.equal(alsoShared(sample()), '');
  assert.equal(alsoShared(buildArchive({version: 2, branch: {name: 'b'}})), '');
});

test('keeps recorded prompts apart from shared text above them', () => {
  const both = withShared({}, {turns: [TURN]});
  assert.equal(both.isShared, true);
  assert.equal(both.turns[0].highlight, undefined);
  assert.match(ownPromptsText(both), /^1 prompt was recorded on this machine, and is not part of this text\./);
  assert.equal(ownPromptsText(sample()), '');
  // The bottom timeline shows whatever the arrow keys step through.
  assert.equal(isHighlightStrip(both, null), false);
  assert.equal(isHighlightStrip(both, both.highlights[0]), true);
  assert.equal(isHighlightStrip(sample(), null), true);
  assert.equal(isHighlightStrip(sample({highlights: []}), null), false);
});

test('explains a link into a shared branch that leads nowhere', () => {
  assert.match(notFoundText(sample(), 'prompt').detail, /weren't shared/);
  assert.match(notFoundText(sample(), 'highlight').detail, /left out/);
  assert.match(notFoundText(withShared({used: false}), 'highlight').detail, /rewritten/);
  assert.match(notFoundText(sample(), 'other').title, /no page/);
});

test('takes only text from a shared file, without characters that reorder it', () => {
  const archive = sample({
    summary: 'safe\u202Eevil\u0007 text\nnext', intent: [{text: {a: 1}}, {text: 'ok'}],
    highlights: [{id: 'h', title: ['x'], reason: 5, files: ['a.js', null, 7], commits: 'no', excerpts: [{from: 'prompt', text: '**bold** <b>x</b>'}, {from: 'reply'}, null]}],
  });
  assert.equal(archive.summary, 'safeevil text\nnext');
  assert.deepEqual(archive.intent.map((item) => item.text), ['ok']);
  const [highlight] = archive.highlights;
  assert.deepEqual([highlight.title, highlight.reason, highlight.paths, highlight.commits], ['Untitled highlight', '', ['a.js'], []]);
  assert.deepEqual(highlight.excerpts, [{from: 'prompt', text: '**bold** <b>x</b>'}]);
});

test('names where an excerpt is quoted from', () => {
  assert.equal(excerptTitle({from: 'prompt'}), 'Quoted from a prompt');
  assert.equal(excerptTitle({from: 'reply'}), "Quoted from an agent's reply");
});
