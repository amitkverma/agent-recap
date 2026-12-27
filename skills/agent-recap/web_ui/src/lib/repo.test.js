import assert from 'node:assert/strict';
import test from 'node:test';
import {loadSample, sampleRepo} from '../sample-repo.js';
import {buildArchive} from './archive.js';
import {
  agoText,
  buildRepo,
  countsText,
  describeMain,
  describeBranch,
  describeMark,
  featuredBranch,
  firstHref,
  fetchedText,
  filterBranches,
  mainText,
  noMatchText,
  olderText,
  ownerText,
  repoNotices,
  repoProblem,
} from './repo.js';

const NOW = '2026-11-09T12:00:00Z';
const build = (state, days = 30) => buildRepo(sampleRepo(days, state));
const kinds = (repo) => repoNotices(repo).map((notice) => notice.kind);
const find = (repo, id) => repo.branches.find((branch) => branch.id === id);

test('accepts the current version and explains every other one', () => {
  assert.equal(repoProblem(sampleRepo()), null);
  assert.match(repoProblem({...sampleRepo(), version: 2}).title, /version 2/);
  for (const broken of [null, [], 'text', {}, {...sampleRepo(), since: null}]) assert.match(repoProblem(broken).title, /incomplete/);
});

test('says how current the page is', () => {
  const fetched = (at, remote = true) => fetchedText({remote, fetched_at: at, generated_at: NOW});
  assert.equal(fetched('2026-11-07T11:00:00Z'), 'Last fetched 2 days ago');
  assert.equal(fetched(null), 'No fetch is recorded on this machine');
  assert.match(fetched(null, false), /^No remote/);
});

test('counts time in the largest unit that fits', () => {
  assert.deepEqual(
    ['2026-11-09T12:00:30Z', '2026-11-09T11:59:00Z', '2026-11-09T10:59:00Z', '2026-11-08T12:00:00Z', '2026-06-09T12:00:00Z', null].map((at) => agoText(at, NOW)),
    ['just now', '1 minute ago', '1 hour ago', '1 day ago', '5 months ago', ''],
  );
});

test('names the owner and how many others helped', () => {
  assert.equal(ownerText({owner: 'Priya', others: 2}), 'Priya + 2 others');
  assert.equal(ownerText({owner: 'Priya', others: 1}), 'Priya + 1 other');
  assert.equal(ownerText({owner: 'Priya', others: 0}), 'Priya');
  assert.equal(ownerText({owner: null, others: 0}), 'Owner unknown');
});

test('puts every status in words', () => {
  const repo = build();
  const text = (id) => find(repo, id).statusText;
  assert.equal(text('feature/photo-sizes'), 'Open');
  assert.equal(text('feature/shared-albums'), 'Quiet for 19 days');
  assert.match(text('fix/sideways-photos'), /^Merged Oct \d+$/);
  assert.match(text('perf/faster-search'), /^Merged as one commit, /);
  assert.equal(text('spike/face-groups'), 'Deleted, no merge found');
});

test('tells two uses of one name apart', () => {
  const twins = build().branches.filter((branch) => branch.name === 'fix/sideways-photos');
  assert.deepEqual(twins.map((branch) => branch.nameNote), ['', 'An earlier use of this name']);
  assert.notEqual(twins[0].href, twins[1].href);
});

test('searches name, owner, summary and highlights, with the status', () => {
  const {branches} = build();
  const found = (query, status) => filterBranches(branches, {query, status}).map((branch) => branch.id);
  assert.deepEqual(found('SHARED album'), ['feature/shared-albums']);
  assert.deepEqual(found('memory cache'), ['feature/photo-sizes']);
  assert.ok(found('mei tan', 'quiet').includes('feature/print-shop'));
  assert.deepEqual(found('mei tan', 'deleted'), []);
  assert.equal(found('  ').length, branches.length);
});

test('explains a repo with little in it', () => {
  assert.deepEqual(kinds(build()), []);
  assert.deepEqual(kinds(build('empty')), ['empty']);
  assert.deepEqual(kinds(build('no-main')), ['no-main']);
  assert.deepEqual(kinds(build('unrecorded')), ['unrecorded']);
  assert.deepEqual(kinds(build('only-main')), []);
});

test('counts the branches shown and the older ones left out', () => {
  assert.equal(countsText(build('one')), '1 open branch');
  assert.match(countsText(build()), /^15 branches: 4 open, 3 quiet, 7 merged, 1 deleted$/);
  assert.equal(olderText({older: 0, days: 30}), '');
  assert.equal(olderText({older: 1, days: 7}), '1 older branch is not shown: nothing happened on it in the last 7 days.');
  assert.match(olderText({older: 1400, days: 365}), /^1,400 older branches .* in the last year\.$/);
});

test('names a branch in full for screen readers', () => {
  const text = describeBranch(find(build(), 'feature/shared-albums'));
  for (const part of ['feature/shared-albums', 'Quiet for 19 days', 'Priya Nair + 1 other', 'Recorded, 31 prompts', 'Paused over who may delete a photo']) assert.ok(text.includes(part), part);
});

test('lists a few of the things behind one mark and counts the rest', () => {
  const items = ['a', 'b', 'c', 'd', 'e'].map((name) => ({name, at: NOW}));
  assert.equal(describeMark('merge', items), '5 merges · a, b, c and 2 more · Nov 9');
  assert.equal(describeMark('merge', items.slice(0, 1)), 'Merged · a · Nov 9');
});

test('survives a branch about which almost nothing is known', () => {
  const data = sampleRepo();
  data.branches = [{id: 'x', name: 'x', status: 'quiet', drawn: true}];
  const [branch] = buildRepo(data).branches;
  assert.equal(branch.statusText, 'Quiet');
  assert.equal(branch.activeText, 'Last activity unknown');
  assert.ok(describeBranch(branch));
});

const withMain = (change) => {
  const data = sampleRepo(7, 'empty');
  return buildRepo({...data, main: {...data.main, ...change}});
};

test("drops main's highlights from before the period, so they can't hide that nothing happened", () => {
  assert.equal(sampleRepo(7).main.highlights.length, 1);
  assert.equal(build('', 7).main.highlights.length, 0);
  assert.equal(build('', 30).main.highlights.length, 1);
  assert.deepEqual(kinds(build('empty', 7)), ['empty']);
});

test('counts prompts on main as something that happened', () => {
  assert.deepEqual(kinds(withMain({prompts: 3})), []);
  assert.match(repoNotices(withMain({prompts: 0}))[0].detail, /prompts/);
  // When the data doesn't say, neither does the page.
  assert.doesNotMatch(repoNotices(withMain({prompts: undefined}))[0].detail, /prompts/);
});

test('says nothing was ever recorded only when that is known', () => {
  const data = sampleRepo(30, 'unrecorded');
  const title = (recorded, main) => repoNotices(buildRepo({...data, repo: {name: 'x', recorded}, main: {...data.main, ...main}}))[0]?.title;
  assert.equal(title(false), 'Nothing here has been recorded yet');
  assert.equal(title(true), 'Nothing was recorded in the last 30 days');
  assert.equal(title(undefined), 'Nothing was recorded in the last 30 days');
  assert.equal(title(true, {recorded: true, prompts: 0}), 'Nothing was recorded in the last 30 days');
  assert.equal(title(true, {recorded: true, prompts: 1}), undefined);
});

test('calls a use of a name earlier only when another clearly came after it', () => {
  const data = sampleRepo();
  const day = (number) => `2026-11-0${number}T00:00:00Z`;
  const use = (id, from, to) => ({id, name: 'x', status: 'merged', started_at: from && day(from), ended_at: to && day(to), merged_at: to && day(to)});
  const notes = (...branches) => buildRepo({...data, branches}).branches.map((branch) => branch.nameNote);
  const [earlier, other] = ['An earlier use of this name', 'Another branch with this name'];
  assert.deepEqual(notes(use('x~2', 4, 5), use('x~1', 1, 2)), ['', earlier]);
  assert.deepEqual(notes(use('x', 6, 8), use('x~2', 4, 5), use('x~1', 1, 2)), ['', earlier, earlier]);
  // Someone else's branch, merged while the user's own was open.
  assert.deepEqual(notes(use('x', 1, 8), use('x~1', 2, 4)), ['', other]);
  assert.deepEqual(notes(use('x', null, null), use('x~1', 2, 4)), ['', other]);
  assert.deepEqual(notes(use('x~1', 2, 4)), ['']);
  assert.match(describeBranch(buildRepo({...data, branches: [use('x', 1, 8), use('x~1', 2, 4)]}).branches[1]), /Another branch with this name/);
});

test("keeps the number a highlight has on its branch's page", () => {
  const data = sampleRepo();
  const highlights = [{id: 'a', number: 3, title: 'A', at: data.generated_at}, {id: 'b', title: 'B', at: data.generated_at}];
  data.branches = [{...data.branches[0], highlights}];
  data.main.highlights = highlights.slice(0, 1);
  const repo = buildRepo(data);
  assert.deepEqual(repo.branches[0].highlights.map((item) => item.number), [3, 2]);
  assert.equal(repo.main.highlights[0].number, 3);
});

test('warns that a shallow clone can make merged branches look open', () => {
  assert.match(build('shallow').fetched, /^Last fetched 2 days ago\. This clone holds only part of the history, so some merged branches may look open\.$/);
  assert.equal(build().fetched, 'Last fetched 2 days ago');
});

test('counts merges with the commits on main', () => {
  assert.equal(mainText({total: 12, commits: []}), '12 commits and merges');
  assert.equal(mainText({total: 1, commits: []}), '1 commit or merge');
  assert.equal(mainText({total: 0, commits: []}), 'No commits or merges');
  assert.match(describeMain(build().main), /\d+ commits and merges in this period/);
});

test('mentions the direct commits hidden behind a merge', () => {
  assert.equal(
    describeMark('merge', [{name: 'a', at: NOW}], [{at: NOW}, {at: NOW}]),
    'Merged · a · 2 commits made directly on the main branch · Nov 9',
  );
});

test('names every release behind one mark', () => {
  const items = ['v1', 'v2', 'v3', 'v4', 'v5'].map((name) => ({name, at: NOW}));
  assert.equal(describeMark('release', items), '5 releases · v1, v2, v3, v4, v5 · Nov 9');
});

test('says who shared a branch where it would say it was recorded', () => {
  const data = sampleRepo();
  const text = (change) => buildRepo({...data, branches: [{...data.branches[0], recorded: false, shared: false, prompts: 0, owner: 'Priya Nair', ...change}]}).branches[0].recordedText;
  assert.equal(text({shared: true, shared_by: 'Mei Tan'}), 'Shared by Mei Tan');
  assert.equal(text({shared: true, shared_by: ''}), "From a file that isn't committed yet");
  // The owner may be someone else, so nobody is named without `shared_by`.
  assert.equal(text({shared: true, shared_by: undefined}), 'From a shared file');
  assert.equal(text({shared: true, shared_by: null}), 'Not recorded · Also shared');
  assert.equal(text({shared: true, recorded: true, prompts: 3}), 'Recorded, 3 prompts · Also shared');
  assert.equal(text({}), 'Not recorded');
  assert.match(describeBranch(find(build(), 'feature/map-view')), /Shared by Mei Tan/);
});

test('says whose words the summary and highlights are, also beside a recording', () => {
  const data = sampleRepo();
  const branch = (change) => buildRepo({...data, branches: [{...data.branches[0], recorded: true, prompts: 3, shared: true, ...change}]}).branches[0];
  assert.equal(branch({shared_by: 'Asha'}).recordedText, 'Recorded, 3 prompts · Summary shared by Asha');
  assert.equal(branch({shared_by: 'Asha', summary: null}).recordedText, 'Recorded, 3 prompts · Highlights shared by Asha');
  assert.equal(branch({shared_by: ''}).recordedText, "Recorded, 3 prompts · Summary from a file that isn't committed yet");
  assert.equal(branch({shared_by: null}).recordedText, 'Recorded, 3 prompts · Also shared');
  assert.equal(branch({recorded: false, prompts: 0, owner: 'Ben', shared_by: 'Asha'}).recordedText, 'Shared by Asha');
  assert.match(describeBranch(branch({shared_by: 'Asha'})), / · Highlights shared by Asha: Multi-size photo/);
  assert.match(describeBranch(branch({shared_by: null})), / · Highlights: Multi-size photo/);
  assert.match(describeBranch(branch({recorded: false, owner: 'Ben', shared_by: undefined})), / · Highlights from a shared file: Multi-size photo/);
  const main = (change) => describeMain(buildRepo({...data, main: {...data.main, shared: true, ...change}}).main);
  assert.match(main({recorded: true, shared_by: 'Asha'}), /Recorded, 2 prompts · .*Highlights shared by Asha: Confirmation/);
  assert.match(main({recorded: true, shared_by: null}), / · Highlights: Confirmation/);
});

test('says whose words a highlight mark shows', () => {
  const data = sampleRepo();
  const mark = (change) => {
    const repo = buildRepo({...data, main: {...data.main, ...change}, branches: [{...data.branches[0], ...change}]});
    return [repo.main, repo.branches[0]].map((item) => describeMark('highlight', item.highlights.slice(0, 1)));
  };
  for (const text of mark({shared: true, shared_by: 'Asha'})) assert.match(text, /^Highlight 1 shared by Asha · /);
  for (const text of mark({shared: true, shared_by: null})) assert.match(text, /^Highlight 1 · /);
});

test("says when main's highlights come from a shared file", () => {
  const data = sampleRepo();
  const text = (change) => describeMain(buildRepo({...data, main: {...data.main, prompts: 0, ...change}}).main);
  assert.match(text({recorded: false, shared: true}), / · Highlights from a shared file: Confirmation before album/);
  assert.match(text({recorded: true, shared: false}), / · Highlights: Confirmation before album/);
});

test("doesn't call shared text something git knows", () => {
  const data = sampleRepo(30, 'unrecorded');
  const detail = (shared) => repoNotices(buildRepo({...data, branches: [{...data.branches[0], shared}]}))[0].detail;
  assert.match(detail(false), /^This is what git knows\./);
  assert.match(detail(true), /^This is what git knows and what shared files say\./);
});

test('says what was looked for when nothing matches', () => {
  assert.equal(noMatchText({query: ' x ', status: 'all'}), 'No branch matches “x”.');
  assert.equal(noMatchText({query: 'x', status: 'quiet'}), 'No quiet branch matches “x”.');
});

test('every highlight and prompt count in the sample repo leads to a page that has them', async () => {
  const repo = build('', 30);
  for (const item of [repo.main, ...repo.branches]) {
    const page = buildArchive(await loadSample(`./branch.json?id=${encodeURIComponent(item.id)}`), item.id);
    for (const highlight of item.highlights) assert.ok(page.highlightById.has(highlight.id), `${item.id}: ${highlight.title}`);
    if (item.recorded) assert.equal(page.turns.length, item.prompts, item.id);
  }
});

test('offers the current branch as the place to start, or else the latest one with something to read', () => {
  assert.deepEqual([featuredBranch(build()).title, featuredBranch(build()).branch.name], ['Your current branch', 'feature/photo-sizes']);
  const others = build();
  others.branches = others.branches.filter((branch) => !branch.current);
  assert.equal(featuredBranch(others).branch.name, 'feature/map-view');
  assert.equal(featuredBranch(others).title, 'Latest write-up');
  assert.equal(featuredBranch(build('unrecorded')).branch.name, 'feature/photo-sizes');
  assert.equal(featuredBranch(build('only-main')), null);
  assert.equal(firstHref(build()), '#/branch/feature%2Fphoto-sizes');
  assert.equal(firstHref(others), '#/branch/feature%2Fmap-view');
  assert.equal(firstHref(build('only-main')), null);
});
