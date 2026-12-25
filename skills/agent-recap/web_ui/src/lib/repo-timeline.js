import {formatDay, formatMonth} from './format.js';
import {featureName} from './story.js';

/** Sizes in pixels. The stylesheet draws to the same ones. */
export const EDGE = 16;
export const LANE = 60;
const BEND = 40;
const GAP = 16;
const MARK = {highlight: 18, highlights: 34, commit: 7, merge: 12, end: 12};
const DAY = 86_400_000;

const time = (value) => Date.parse(value ?? '');
const between = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));

/**
 * Joins points that would touch into one mark, until none do. `size` gives a mark's width from
 * the things it holds. A mark sits in the middle of them, kept between `low` and `high`.
 */
export function cluster(points, {size, gap = 2, low = -Infinity, high = Infinity}) {
  const marks = [];
  const place = (items) => {
    const middle = items.reduce((sum, item) => sum + item.x, 0) / items.length;
    return {items, width: size(items), x: between(middle, low, high)};
  };
  for (const point of [...points].sort((a, b) => a.x - b.x)) {
    let mark = place([point]);
    while (marks.length) {
      const last = marks.at(-1);
      if (last.x + last.width / 2 + gap <= mark.x - mark.width / 2) break;
      mark = place([...marks.pop().items, ...mark.items]);
    }
    marks.push(mark);
  }
  return marks;
}

// How much worse each is than sitting one lane further down.
const CROSSING = 8;
const NEW_LANE = 10;

/**
 * Gives each span a lane where it touches nothing. `drops` are the places where its curves come
 * down from the main line. Of the free lanes it takes the one where the fewest curves pass behind
 * a label, then the one nearest the main line.
 */
export function assignLanes(spans, gap = GAP) {
  const lanes = [];
  const passes = (drops, {low, high}) => drops.filter((x) => x > low && x < high).length;
  return spans.map((span) => {
    const costs = [...lanes, []].map((taken, lane) => {
      if (taken.some((other) => span.low < other.high + gap && other.low < span.high + gap)) return Infinity;
      const above = lanes.slice(0, lane).flat().reduce((sum, other) => sum + passes(span.drops, other), 0);
      const below = lanes.slice(lane + 1).flat().reduce((sum, other) => sum + passes(other.drops, span), 0);
      return lane + (above + below) * CROSSING + (lane === lanes.length ? NEW_LANE : 0);
    });
    const lane = costs.indexOf(Math.min(...costs));
    (lanes[lane] ??= []).push(span);
    return lane;
  });
}

// Letters outside Latin scripts can be twice as wide.
const letters = (text) => [...text].reduce((sum, letter) => sum + (letter.codePointAt(0) > 0x2e7f ? 2 : 1), 0);

/** Room for a two-line label beside the owner's initials. A long name is cut. */
const labelWidth = (name, detail, width) =>
  Math.ceil(Math.min(Math.max(letters(name) * 7.6, letters(detail) * 6.6) + 38, 300, width * 0.72));

/** Midnights to mark, counted back from the end, far enough apart to label. */
export function dateTicks(from, to, width) {
  const room = width / ((to - from) / DAY);
  const ticks = [];
  const day = new Date(to);
  day.setHours(0, 0, 0, 0);
  if (room * 14 < 64) {
    const step = [1, 2, 3, 6].find((months) => room * 30 * months >= 64) || 12;
    day.setDate(1);
    for (; day.getTime() >= from; day.setMonth(day.getMonth() - step)) ticks.push({at: day.getTime(), text: formatMonth(day)});
  } else {
    const step = [1, 2, 7, 14].find((days) => room * days >= 64);
    for (; day.getTime() >= from; day.setDate(day.getDate() - step)) ticks.push({at: day.getTime(), text: formatDay(day)});
  }
  return ticks.reverse();
}

/** Where everything on the repo's timeline goes, for a box `width` pixels wide. */
export function layoutRepo(repo, width) {
  const {main} = repo;
  const [from, to] = [time(repo.since), time(repo.generatedAt)];
  const [left, right] = [EDGE, width - EDGE];
  // Clocks disagree, so nothing may fall outside the period.
  const place = (at) => left + between((time(at) - from) / (to - from), 0, 1) * (right - left);

  const drawn = repo.branches.filter((branch) => branch.drawn).map((branch) => {
    const began = [branch.from, branch.started_at].map(time).filter((at) => !Number.isNaN(at));
    const startAt = began.length ? Math.min(...began) : time(branch.ended_at);
    if (Number.isNaN(startAt)) return null;
    const joins = Boolean(main && branch.from && startAt >= from);
    const returns = Boolean(main && branch.status === 'merged' && branch.merged_at);
    const highlights = branch.highlights.filter((highlight) => time(highlight.at) >= from);
    const points = branch.points.filter((at) => time(at) >= from);
    // A short branch is drawn a little longer than it lasted, or its marks would not fit.
    const widest = highlights.length > 1 ? MARK.highlights : highlights.length ? MARK.highlight : MARK.commit;
    // Keeps the last mark clear of the sign for how the branch ended.
    const inset = returns ? 0 : (widest + MARK.end) / 2 + 3;
    const flat = widest + inset;
    const bends = Number(joins) + Number(returns);
    const least = flat + bends * 12;
    let end = place(returns ? branch.merged_at : branch.ended_at || startAt);
    // Work from before the period comes in from the very edge.
    const start = startAt < from ? 0 : Math.max(left, Math.min(place(new Date(startAt).toISOString()), end - least));
    end = Math.max(end, start + least);
    const bend = bends ? Math.min(BEND, (end - start - flat) / bends) : 0;
    const [flatFrom, flatTo] = [start + (joins ? bend : 0), end - (returns ? bend : 0)];
    const tail = branch.status === 'quiet' ? right : null;
    const detail = `${branch.statusShort} · ${branch.ownerText}`;
    const label = labelWidth(featureName(branch.name), branch.current ? `Current · ${detail}` : detail, width);
    const labelAt = between(flatFrom - 2, 0, width - label);
    return {
      branch, highlights, points, inset, start, end, bend, joins, returns, flatFrom, flatTo, tail, label, labelAt,
      drops: [joins && flatFrom, returns && flatTo].filter((x) => x !== false),
      low: Math.min(start, labelAt),
      high: Math.max(end, tail ?? 0, labelAt + label),
    };
  }).filter(Boolean);

  // The latest to begin sits nearest the main line, so a branch leaves without crossing the ones above it.
  drawn.sort((a, b) => b.start - a.start || a.branch.index - b.branch.index);
  const lanes = assignLanes(drawn);

  const releases = cluster(repo.releases.map((release) => ({...release, x: place(release.at)})), {
    size: (items) => Math.min(120, letters(releaseText(items)) * 7 + 18),
    gap: 6, low: left, high: right,
  }).map((mark) => ({...mark, text: releaseText(mark.items)}));
  // A chip near an edge moves in, so it is never cut off.
  for (const mark of releases) mark.x = between(mark.x, mark.width / 2, width - mark.width / 2);

  const mainHighlights = marksOf(main?.highlights || [], main?.href, place, left, right);
  const rows = {release: 36, mainY: 40 + (releases.length ? 26 : 0) + (mainHighlights.length ? 24 : 0)};
  const mainY = main ? rows.mainY : rows.mainY - 44;

  const lines = drawn.map((line, index) => {
    const {highlights, points, inset, start, end, bend, joins, returns, flatFrom, flatTo, tail} = line;
    const y = mainY + (lanes[index] + 1) * LANE;
    const [near, far] = [bend * 0.55, bend * 0.45];
    const last = flatTo - inset;
    return {
      ...line,
      y,
      lane: lanes[index],
      path: `M${flatFrom} ${y}H${flatTo}`,
      curves: [
        joins && `M${start} ${mainY}C${start + near} ${mainY} ${start + far} ${y} ${flatFrom} ${y}`,
        returns && `M${flatTo} ${y}C${end - far} ${y} ${end - near} ${mainY} ${end} ${mainY}`,
      ].filter(Boolean).join(''),
      tailPath: tail && tail > end ? `M${end} ${y}H${tail}` : '',
      // Points stay on the level part, so one made just after branching isn't left beside the curve.
      highlights: marksOf(highlights, line.branch.href, place, flatFrom, last),
      commits: highlights.length ? [] : cluster(
        points.map((at) => ({at, x: between(place(at), flatFrom, last)})),
        {size: () => MARK.commit, low: flatFrom, high: last},
      ),
    };
  }).sort((a, b) => a.lane - b.lane || a.start - b.start);

  return {
    width,
    height: mainY + (Math.max(-1, ...lanes) + 1) * LANE + (LANE - 8),
    mainY,
    left,
    right,
    releaseY: rows.release,
    releases,
    ticks: dateTicks(from, to, right - left).map((tick) => ({...tick, x: place(new Date(tick.at).toISOString())})),
    lines,
    main: main && {highlights: mainHighlights, ...mainMarks(repo, lines, place)},
  };
}

const releaseText = (items) => (items.length > 1 ? `${items.at(-1).name} +${items.length - 1}` : items[0].name);

/** A mark opens the one thing it stands for. One that stands for several opens the line it is on. */
const hrefOf = (items, line) => (items.length > 1 ? line : items[0].href);

/** Highlights keep their numbers. Neighbours that touch become one mark, such as "2–4". */
function marksOf(highlights, line, place, low, high) {
  return cluster(
    highlights.filter((highlight) => time(highlight.at)).map((highlight) => ({...highlight, x: between(place(highlight.at), low, high)})),
    {size: (items) => (items.length > 1 ? MARK.highlights : MARK.highlight), low, high},
  ).map((mark) => {
    const numbers = mark.items.map((item) => item.number).sort((a, b) => a - b);
    return {...mark, href: hrefOf(mark.items, line), text: numbers.length > 1 ? `${numbers[0]}–${numbers.at(-1)}` : String(numbers[0])};
  });
}

/** Merges come first. A commit gets no mark of its own where a merge covers the spot: that mark counts it. */
function mainMarks(repo, lines, place) {
  const branchById = new Map(repo.branches.map((branch) => [branch.id, branch]));
  const joined = new Map(lines.filter((line) => line.returns).map((line) => [line.branch.id, line]));
  const merges = [...joined.values()].map(({branch, end}) => ({x: end, at: branch.merged_at, name: branch.name, href: branch.href}));
  const commits = [];
  for (const commit of repo.main.commits) {
    const branch = commit.branch ? branchById.get(commit.branch) : undefined;
    if (branch && joined.has(branch.id)) continue;
    if (branch) merges.push({x: place(commit.at), at: commit.at, name: branch.name, href: branch.href});
    else if (time(commit.at)) commits.push({x: place(commit.at), at: commit.at, title: commit.title});
  }
  const mergeMarks = cluster(merges, {size: (items) => (items.length > 1 ? 12 + String(items.length).length * 7 : MARK.merge)})
    .map((mark) => ({...mark, direct: [], href: hrefOf(mark.items, repo.main.href)}));
  const free = cluster(commits, {size: () => MARK.commit}).filter((mark) => {
    const cover = mergeMarks.find((merge) => Math.abs(merge.x - mark.x) < (merge.width + mark.width) / 2);
    cover?.direct.push(...mark.items);
    return !cover;
  });
  return {merges: mergeMarks, commits: free};
}
