import assert from 'node:assert/strict';
import test from 'node:test';
import {sampleRepo} from '../sample-repo.js';
import {buildRepo} from './repo.js';
import {assignLanes, cluster, dateTicks, layoutRepo} from './repo-timeline.js';

const WIDTHS = [343, 704, 1296];
const layoutOf = (state, width, days = 30) => layoutRepo(buildRepo(sampleRepo(days, state)), width);
const everyLayout = () => WIDTHS.flatMap((width) => [7, 30, 90, 365].flatMap((days) =>
  ['', 'many', 'one', 'only-main', 'no-main', 'unrecorded'].map((state) => layoutOf(state, width, days))));

const noneTouch = (marks) => marks.every((mark, index) => !index
  || marks[index - 1].x + marks[index - 1].width / 2 <= mark.x - mark.width / 2 + 0.001);

test('joins points that would touch, and keeps all of them', () => {
  const marks = cluster([50, 1, 3, 52, 90].map((x) => ({x})), {size: (items) => items.length * 10});
  assert.deepEqual(marks.map((mark) => mark.items.length), [2, 2, 1]);
  assert.ok(noneTouch(marks));
});

test('keeps joining when a wider mark reaches the next one', () => {
  assert.equal(cluster([0, 9, 24].map((x) => ({x})), {size: (items) => (items.length > 1 ? 40 : 10)}).length, 1);
});

test('puts 500 points at one moment into one mark', () => {
  assert.equal(cluster(Array.from({length: 500}, () => ({x: 5})), {size: () => 7}).length, 1);
});

test('uses the lane with fewest curves behind a label', () => {
  const span = (low, high, ...drops) => ({low, high, drops});
  assert.deepEqual(assignLanes([span(0, 10), span(50, 60)]), [0, 0]);
  assert.deepEqual(assignLanes([span(0, 10), span(5, 60)]), [0, 1]);
  // Free in the first lane, but two lines already pass through there on their way down.
  assert.deepEqual(assignLanes([span(80, 200, 90), span(40, 200, 45, 60), span(20, 62, 20)]), [0, 1, 2]);
});

test('never lets two lines or labels touch, or anything leave the box', () => {
  for (const layout of everyLayout()) {
    for (const [index, line] of layout.lines.entries()) {
      assert.ok(line.low >= 0 && line.high <= layout.width + 0.001, line.branch.id);
      assert.ok(line.y < layout.height);
      for (const other of layout.lines.slice(index + 1)) {
        assert.ok(line.lane !== other.lane || line.high < other.low || other.high < line.low, `${line.branch.id} and ${other.branch.id}`);
      }
      assert.ok(noneTouch(line.highlights) && noneTouch(line.commits));
    }
    if (layout.main) for (const marks of Object.values(layout.main)) assert.ok(noneTouch(marks));
    assert.ok(noneTouch(layout.releases));
    for (const mark of layout.releases) assert.ok(mark.x - mark.width / 2 >= 0 && mark.x + mark.width / 2 <= layout.width);
  }
});

test('draws at most the branches marked as drawn, in the order the keys move through', () => {
  const {lines} = layoutOf('many', 1296);
  assert.equal(lines.length, 12);
  assert.deepEqual(lines.map((line) => line.lane), lines.map((line) => line.lane).toSorted((a, b) => a - b));
});

test('returns a merged branch to the main line and runs a quiet one on to now', () => {
  const {lines, right, mainY, main} = layoutOf('', 1296);
  const line = (id) => lines.find(({branch}) => branch.id === id);
  assert.ok(line('fix/sideways-photos').curves.endsWith(` ${mainY}`));
  assert.ok(main.merges.some((mark) => mark.items.some((item) => item.name === 'fix/sideways-photos')));
  assert.equal(line('feature/shared-albums').tail, right);
  assert.equal(line('feature/photo-sizes').tail, null);
  // Began before the period, so it comes in from the edge without a curve.
  assert.equal(line('feature/print-shop').flatFrom, 0);
  assert.equal(line('feature/print-shop').joins, false);
  assert.equal(line('import-old-albums').joins, false);
});

test('leaves out points from before the period', () => {
  const line = layoutOf('', 1296).lines.find(({branch}) => branch.id === 'feature/print-shop');
  assert.equal(line.commits.flatMap((mark) => mark.items).length, 1);
});

test('shows commit points only where there are no highlights', () => {
  for (const line of layoutOf('', 1296).lines) assert.ok(!line.highlights.length || !line.commits.length);
});

test('keeps numbers on highlights, as a range when they touch', () => {
  const texts = (width) => layoutOf('one', width).lines[0].highlights.map((mark) => mark.text);
  assert.deepEqual(texts(1296), ['1', '2–3', '4']);
  assert.deepEqual(texts(343), ['1–4']);
});

test('survives missing and impossible times', () => {
  const data = sampleRepo();
  const base = {...data.branches[0], highlights: [], points: []};
  data.branches = [
    {...base, id: 'none', from: null, started_at: null, ended_at: null},
    {...base, id: 'end', from: null, started_at: null},
    {...base, id: 'future', started_at: '2030-01-01T00:00:00Z', ended_at: '2030-01-01T00:00:00Z', from: null},
    {...base, id: 'backwards', status: 'merged', merged_at: data.since, points: [data.generated_at, 'nonsense']},
  ];
  const {lines, width} = layoutRepo(buildRepo(data), 343);
  assert.deepEqual(lines.map((line) => line.branch.id).sort(), ['backwards', 'end', 'future']);
  for (const line of lines) assert.ok(line.start >= 0 && line.end <= width && !/NaN|Infinity/.test(line.path + line.curves));
});

test('leaves room for every date', () => {
  const to = Date.parse('2026-11-09T09:43:00Z');
  for (const width of WIDTHS) {
    for (const days of [7, 30, 90, 365]) {
      const ticks = dateTicks(to - days * 86_400_000, to, width);
      assert.ok(ticks.length >= 2 && ticks.length <= width / 50, `${days} days in ${width}`);
    }
  }
});

const things = (marks) => marks.flatMap((mark) => mark.items);

test('accounts for every direct commit on main, marked or behind a merge', () => {
  for (const state of ['', 'many', 'only-main']) {
    for (const width of WIDTHS) {
      const {main} = layoutOf(state, width);
      const behind = main.merges.flatMap((mark) => mark.direct);
      assert.equal(things(main.commits).length + behind.length, 6, `${state} at ${width}`);
    }
  }
  assert.ok(layoutOf('', 1296).main.commits.length > 2);
  assert.ok(layoutOf('many', 343).main.merges.some((mark) => mark.direct.length));
});

test('marks each merge once, whether or not its branch is drawn', () => {
  const repo = buildRepo(sampleRepo(30, 'many'));
  const merged = repo.branches.filter((branch) => branch.merged_at);
  assert.ok(merged.some((branch) => !branch.drawn));
  assert.deepEqual(
    things(layoutRepo(repo, 1296).main.merges).map((item) => item.href).sort(),
    merged.map((branch) => branch.href).sort(),
  );
});

test('links a mark to the one thing it stands for, and a shared one to its line', () => {
  const repo = buildRepo(sampleRepo(30));
  const seen = {one: 0, shared: 0};
  for (const width of WIDTHS) {
    const {lines, main} = layoutRepo(repo, width);
    const groups = [[main.merges, repo.main.href], [main.highlights, repo.main.href], ...lines.map((line) => [line.highlights, line.branch.href])];
    for (const [marks, line] of groups) {
      for (const mark of marks) {
        const isShared = mark.items.length > 1;
        seen[isShared ? 'shared' : 'one'] += 1;
        assert.equal(mark.href, isShared ? line : mark.items[0].href);
        assert.match(mark.href, /^#\/branch\/./);
      }
    }
    assert.match(main.highlights[0].href, /\/highlight\//);
  }
  assert.ok(seen.one && seen.shared);
});

test('leaves out highlights from before the period', () => {
  const data = sampleRepo(7);
  data.branches = [{...data.branches[0], started_at: '2026-10-01T00:00:00Z', highlights: [
    {id: 'old', number: 1, title: 'Old', at: '2026-10-01T00:00:00Z'},
    {id: 'new', number: 2, title: 'New', at: data.generated_at},
  ]}];
  const {lines, main} = layoutRepo(buildRepo(data), 1296);
  assert.deepEqual(lines[0].highlights.map((mark) => mark.text), ['2']);
  assert.deepEqual(main.highlights, []);
});
