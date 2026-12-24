import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {
  buildArchive,
  creditText,
  endText,
  dataProblem,
  labelName,
  missingDiffReason,
  noCommitFilesReason,
  noCommitsReason,
  noFilesReason,
  noPromptsNotice,
  periodText,
  labelMeaning,
  noReplyReason,
  whereItWent,
} from './archive.js';

const sample = () => JSON.parse(
  fs.readFileSync(new URL('../sample-data.json', import.meta.url), 'utf8'),
);

test('accepts the current version and explains every other one', () => {
  assert.equal(dataProblem(sample()), null);
  assert.match(dataProblem({branch: 'old-shape'}).title, /no version number/);
  assert.match(dataProblem({...sample(), version: 3}).title, /version 3/);
  assert.match(dataProblem({version: 2}).title, /no branch/);
  for (const broken of [null, [], 'text']) assert.ok(dataProblem(broken));
});

test('counts the branch from its commits and Turns', () => {
  const {counts} = buildArchive(sample());
  assert.deepEqual(
    {files: counts.files, commits: counts.commits, prompts: counts.prompts, sessions: counts.sessions},
    {files: 12, commits: 8, prompts: 16, sessions: 3},
  );
  assert.equal(counts.added, sample().commits.reduce((sum, commit) => sum + commit.added, 0));
});

test('links Turns and commits both ways, including one Turn in two commits', () => {
  const archive = buildArchive(sample());
  const split = archive.turnById.get('turn-04');
  assert.equal(split.commits.length, 2);
  for (const commit of split.commits) assert.ok(commit.turns.includes(split));
  assert.equal(whereItWent(split), `In ${split.commits[0].short}, ${split.commits[1].short}`);
});

test('lists unmatched Turns under their commit, or apart when there is none', () => {
  const archive = buildArchive(sample());
  assert.deepEqual(archive.commits[1].nearby.map((turn) => turn.id), ['turn-05']);
  assert.deepEqual(archive.loose.map((turn) => turn.id), ['turn-12', 'turn-13', 'turn-14', 'turn-15', 'turn-16']);
});

test('drops links to commits that are gone', () => {
  const data = sample();
  data.turns[1].commits = ['rewritten'];
  data.turns[4].under = 'rewritten';
  const archive = buildArchive(data);
  assert.deepEqual(archive.turns[1].commits, []);
  assert.equal(archive.turns[4].under, null);
});

test('puts outside changes between the commits and Turns around them', () => {
  const archive = buildArchive(sample());
  assert.deepEqual(archive.story.map((event) => event.kind), ['commit', 'commit', 'outside', 'commit', 'commit', 'commit', 'commit', 'commit', 'commit']);
  assert.equal(archive.outside[0].slot, archive.turnById.get('turn-07').index);
});

test('keeps git order for commits even when their dates disagree', () => {
  const data = sample();
  data.commits[0].at = '2030-01-01T00:00:00Z';
  assert.deepEqual(buildArchive(data).commits.map((commit) => commit.hash), data.commits.map((commit) => commit.hash));
});

test('copes with a branch that has only commits, or nothing', () => {
  const only = buildArchive({...sample(), turns: [], outside: []});
  assert.equal(only.counts.prompts, 0);
  assert.equal(only.counts.commits, 8);
  const empty = buildArchive({version: 2, branch: {name: 'new'}});
  assert.deepEqual([empty.story, empty.turns, empty.counts.files], [[], [], 0]);
});

test('says why nothing is shown', () => {
  const file = {status: 'modified', omitted: null, diff: ''};
  assert.match(missingDiffReason({...file, omitted: 'binary'}), /binary/);
  assert.match(missingDiffReason({...file, omitted: 'large'}), /too large/);
  assert.match(missingDiffReason({...file, omitted: 'secret'}), /secrets/);
  assert.match(missingDiffReason({...file, omitted: 'something new'}), /left out/);
  assert.match(missingDiffReason({...file, status: 'renamed'}), /renamed/);
  assert.equal(missingDiffReason({...file, diff: '@@ -1 +1 @@'}), '');

  const turn = {files: [], state: 'done', source: 'live', reply: null};
  assert.match(noFilesReason({...turn, state: 'interrupted'}), /^Ended before finishing, and no file changes/);
  assert.match(noFilesReason({...turn, state: 'interrupted', ended_by: 'user'}), /^Stopped by the user, and/);
  assert.match(noFilesReason({...turn, state: 'open'}), /not finished/);
  assert.match(noFilesReason({...turn, source: 'recovered'}), /some may be missing/);
  assert.equal(noFilesReason({...turn, files: [file]}), '');
  assert.match(noReplyReason({...turn, state: 'interrupted'}), /^Ended before finishing/);
  assert.match(noReplyReason({...turn, state: 'interrupted', ended_by: 'user'}), /^Stopped by the user/);
  assert.equal(noReplyReason({...turn, reply: 'Done.'}), '');
});

test('says the user stopped a prompt only when that was recorded', () => {
  const {turnById} = buildArchive(sample());
  assert.equal(endText(turnById.get('turn-05')), 'Stopped by the user');
  assert.equal(endText(turnById.get('turn-07')), 'Ended before finishing');
  assert.equal(endText(turnById.get('turn-01')), '');
});

test('names labels and credit in words, and stays quiet about unknown ones', () => {
  assert.deepEqual(['discussion', 'reworked', 'not_committed', null].map(labelName), ['Discussion', 'Reworked', 'No commit found', '']);
  assert.deepEqual(['agent', 'prompt', 'shared', undefined].map(creditText), [
    'made by the agent', 'changed during this prompt', 'shared with another session', '',
  ]);
});

test('never claims a prompt changed nothing, only that nothing was recorded', () => {
  const {turnById} = buildArchive(sample());
  assert.match(noFilesReason(turnById.get('turn-14')), /could not be fully recorded/);
  assert.match(noFilesReason(turnById.get('turn-15')), /^No file changes were recorded\..*git ignores are left out/);
  assert.equal(noFilesReason(turnById.get('turn-13')), 'No file changes were recorded.');
  assert.match(noFilesReason({files: [], incomplete: true, state: 'interrupted'}), /could not be fully recorded/);
  assert.equal(labelMeaning('not_committed'), 'No commit on this branch matches its changes.');
});

test('explains merges and commits too large to show', () => {
  const {commits} = buildArchive(sample());
  const merge = commits.find((commit) => commit.merge);
  const cut = commits.find((commit) => commit.cut);
  assert.equal(noCommitFilesReason(merge), 'This merge added no changes of its own.');
  assert.match(noCommitFilesReason({}), /changed no files/);
  assert.match(missingDiffReason(cut.files[0], cut), /the commit is too large/);
  assert.match(missingDiffReason(cut.files[0]), /this file, or the whole change, is too large/);
});

test('says which period of the main branch is shown, and when it is empty', () => {
  const build = (branch, rest) => buildArchive({version: 2, generated_at: '2026-11-09T09:43:00Z', branch: {name: 'main', ...branch}, ...rest});
  const since = '2026-10-10T09:43:00Z';
  const commits = [{hash: 'a', at: '2026-11-01T00:00:00Z'}];

  assert.equal(periodText(build({since})), 'Last 30 days');
  assert.equal(periodText(build({since: null})), '');
  assert.match(noPromptsNotice(build({since, recorded: true})).title, /No commits or recorded prompts in this period/);
  assert.match(noPromptsNotice(build({since, recorded: true}, {commits})).title, /No recorded prompts in this period/);
  assert.match(noPromptsNotice(build({recorded: false}, {commits})).title, /Nothing was recorded/);
  assert.equal(noPromptsNotice(buildArchive(sample())), null);
  assert.equal(noCommitsReason(build({since})), 'No commits in this period.');
  assert.equal(noCommitsReason(build({})), 'No commits were found for this branch.');
});
