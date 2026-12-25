import {count, formatDate, formatDay, formatNumber} from './format.js';
import {branchHref, highlightHref} from './route.js';
import {sourceText} from './shared.js';

export const REPO_VERSION = 1;
export const PERIODS = [7, 30, 90, 365];
export const STATUSES = ['open', 'quiet', 'merged', 'deleted'];
const STATUS_NAMES = {open: 'Open', quiet: 'Quiet', merged: 'Merged', deleted: 'Deleted'};
const DAY = 86_400_000;

const time = (value) => Date.parse(value ?? '');
const known = (value) => !Number.isNaN(time(value));

export const statusName = (status) => STATUS_NAMES[status] || 'Unknown';
export const periodName = (days) => (days === 365 ? '1 year' : count(days, 'day'));
export const lastPeriod = (days) => (days === 365 ? 'the last year' : `the last ${count(days, 'day')}`);

/** Why this data can't be shown, or null when it can. */
export function repoProblem(data) {
  const isRepo = data && typeof data === 'object' && !Array.isArray(data) && data.version != null;
  if (isRepo && data.version === REPO_VERSION && known(data.generated_at) && known(data.since)) return null;
  if (isRepo && data.version !== REPO_VERSION) {
    return {
      title: `This page can't read version ${data.version} of the repo data`,
      detail: `It reads version ${REPO_VERSION}. Update agent-recap, then run /agent-recap again.`,
    };
  }
  return {title: 'The repo data is incomplete', detail: 'Run /agent-recap again to rebuild it.'};
}

/** How long before `now` something happened. A clock that runs ahead counts as just now. */
export function agoText(at, now) {
  if (!known(at)) return '';
  const passed = time(now) - time(at);
  const hours = Math.floor(passed / 3_600_000);
  const days = Math.floor(passed / DAY);
  if (hours < 1) return passed < 60_000 ? 'just now' : `${count(Math.floor(passed / 60_000), 'minute')} ago`;
  if (days < 1) return `${count(hours, 'hour')} ago`;
  return days < 60 ? `${count(days, 'day')} ago` : `${count(Math.round(days / 30), 'month')} ago`;
}

/** How current the page can be. Nothing is ever fetched for it. */
export function fetchedText({remote, fetched_at: fetchedAt, generated_at: now, repo}) {
  let text = remote ? 'No fetch is recorded on this machine' : 'No remote, so only work on this machine is shown';
  if (known(fetchedAt)) text = `Last fetched ${agoText(fetchedAt, now)}`;
  return repo?.shallow
    ? `${text}. This clone holds only part of the history, so some merged branches may look open.`
    : text;
}

export const ownerText = ({owner, others}) =>
  [owner || 'Owner unknown', others > 0 && `+ ${count(others, 'other')}`].filter(Boolean).join(' ');

function statusText(branch, now) {
  if (branch.status === 'quiet') {
    const days = Math.floor((time(now) - time(branch.ended_at)) / DAY);
    return days > 0 ? `Quiet for ${count(days, 'day')}` : 'Quiet';
  }
  if (branch.status === 'merged') {
    const day = formatDay(branch.merged_at);
    if (branch.how === 'squash') return `Merged as one commit${day && `, ${day}`}`;
    return `Merged ${day}`.trim();
  }
  return branch.status === 'deleted' ? 'Deleted, no merge found' : statusName(branch.status);
}

/**
 * Whose words the summary and highlights are: null when they were written here, otherwise what
 * `sourceText` takes. Never the owner, who may be someone else.
 */
const authorOf = ({recorded, shared, shared_by: name}) =>
  (name === undefined && (recorded || !shared) ? null : name);

/** "Highlights", or "Highlights shared by Asha". */
const attributed = (noun, author) => (author === null ? noun : `${noun} ${sourceText(author)}`);

const listHighlights = (item, author) => item.highlights.length > 0
  && `${attributed('Highlights', author)}: ${item.highlights.map((highlight) => highlight.title).join('; ')}`;

const recordedText = (branch) => {
  const {recorded, prompts, shared, summary} = branch;
  const author = authorOf(branch);
  if (!recorded && author !== null) return sourceText(author).replace(/^./, (letter) => letter.toUpperCase());
  const own = !recorded ? 'Not recorded' : prompts ? `Recorded, ${count(prompts, 'prompt')}` : 'Recorded';
  return [own, author === null ? shared && 'Also shared' : attributed(summary ? 'Summary' : 'Highlights', author)].filter(Boolean).join(' · ');
};

const plain = (text) => String(text ?? '').toLowerCase();

const numbered = (branch) => (branch.highlights || []).map((highlight, index) => ({
  ...highlight,
  author: authorOf(branch),
  // As on the branch's own page.
  number: highlight.number ?? index + 1,
  href: highlightHref(branch.id, highlight.id),
}));

const isAfter = (later, earlier) => time(later.started_at) >= time(earlier.merged_at || earlier.ended_at);

/** Sets apart a branch that shares its name, `twins` being all of that name. Its ID isn't its name. */
function nameNote(branch, twins) {
  const others = twins.filter((other) => other !== branch);
  if (branch.id === branch.name || !others.length) return '';
  if (others.some((other) => isAfter(other, branch))) return 'An earlier use of this name';
  return others.every((other) => isAfter(branch, other)) ? '' : 'Another branch with this name';
}

/** Repo data in, everything the repo page says out. */
export function buildRepo(data) {
  const now = data.generated_at;
  const uses = Map.groupBy(data.branches || [], (branch) => branch.name);
  const branches = (data.branches || []).map((branch, index) => ({
    ...branch,
    index,
    href: branchHref(branch.id),
    points: branch.points || [],
    highlights: numbered(branch),
    ownerText: ownerText(branch),
    statusText: statusText(branch, now),
    // Where there is little room.
    statusShort: statusText({...branch, how: null}, now),
    nameNote: nameNote(branch, uses.get(branch.name)),
    recordedText: recordedText(branch),
    activeText: known(branch.ended_at) ? `Active ${agoText(branch.ended_at, now)}` : 'Last activity unknown',
    search: plain([
      branch.name, branch.owner, branch.summary, ...(branch.highlights || []).map((highlight) => highlight.title),
    ].join(' ')),
  }));
  const main = data.main && {
    ...data.main,
    href: branchHref(data.main.id),
    commits: data.main.commits || [],
    // These cover main's own 30 days, whatever the period.
    highlights: numbered(data.main).filter((highlight) => time(highlight.at) >= time(data.since)),
  };
  return {
    name: data.repo?.name || 'This repo',
    recorded: data.repo?.recorded,
    days: data.days,
    since: data.since,
    generatedAt: now,
    start: data.start,
    older: data.older || 0,
    releases: data.releases || [],
    fetched: fetchedText(data),
    fetchedAt: known(data.fetched_at) ? data.fetched_at : null,
    main,
    branches,
    statuses: STATUSES
      .map((status) => ({status, name: statusName(status), total: branches.filter((branch) => branch.status === status).length}))
      .filter(({total}) => total),
  };
}

/** The branch most people came for: the one checked out, or else the latest with a summary. */
export function featuredBranch({branches}) {
  const current = branches.find((branch) => branch.current);
  if (current) return {title: 'Your current branch', branch: current};
  const [latest] = branches.filter((branch) => branch.summary && known(branch.ended_at))
    .sort((a, b) => time(b.ended_at) - time(a.ended_at));
  return latest ? {title: 'Latest write-up', branch: latest} : null;
}

/** The page to open on when no link says which: what the featured branch must do. Null without one. */
export const firstHref = (repo) => featuredBranch(repo)?.branch.href ?? null;

/** What stands out about the whole repo and would otherwise look like a fault. */
export function repoNotices({recorded, main, branches, days, releases}) {
  const hasMainWork = Boolean(main?.commits.length || main?.prompts || main?.highlights.length || releases.length);
  const isEmpty = !branches.length && !hasMainWork;
  const notices = [];
  if (!main) {
    notices.push({
      kind: 'no-main',
      title: 'No main branch was found',
      detail: "Without one, the page can't tell which work was merged or where each branch began.",
    });
  }
  if (isEmpty) {
    notices.push({
      kind: 'empty',
      title: `Nothing happened here in ${lastPeriod(days)}`,
      detail: main?.prompts === 0 ? 'There were no commits, prompts or merges.' : 'There were no commits or merges.',
    });
  } else if (!(main?.prompts ?? main?.recorded) && !branches.some((branch) => branch.recorded)) {
    notices.push({
      kind: 'unrecorded',
      title: recorded === false ? 'Nothing here has been recorded yet' : `Nothing was recorded in ${lastPeriod(days)}`,
      detail: `This is what git knows${branches.some((branch) => branch.shared) ? ' and what shared files say' : ''}. Type /agent-recap in Claude Code to see the prompts behind the work. It asks before recording, and brings in past sessions it can still find.`,
    });
  }
  return notices;
}

/** Branches that have every word of `query` somewhere, and the status when one is given. */
export function filterBranches(branches, {query = '', status = 'all'}) {
  const words = plain(query).split(/\s+/).filter(Boolean);
  return branches.filter((branch) =>
    (status === 'all' || branch.status === status) && words.every((word) => branch.search.includes(word)));
}

export function noMatchText({query, status}) {
  const kind = status === 'all' ? 'branch' : `${statusName(status).toLowerCase()} branch`;
  return query.trim() ? `No ${kind} matches “${query.trim()}”.` : `There is no ${kind}.`;
}

/** "15 branches: 4 open, 11 merged", or just "4 open branches" when they are all alike. */
export function countsText({branches, statuses}) {
  if (statuses.length === 1) return count(branches.length, `${statuses[0].name.toLowerCase()} branch`);
  return `${count(branches.length, 'branch')}: ${statuses.map(({name, total}) => `${formatNumber(total)} ${name.toLowerCase()}`).join(', ')}`;
}

export function olderText({older, days}) {
  if (!older) return '';
  return `${formatNumber(older)} older ${older === 1 ? 'branch is' : 'branches are'} not shown: nothing happened on ${older === 1 ? 'it' : 'them'} in ${lastPeriod(days)}.`;
}

const listed = (items, most = 3) => (items.length > most
  ? `${items.slice(0, most).join(', ')} and ${items.length - most} more`
  : items.join(', '));

const daysOf = (ats) => {
  const sorted = ats.filter(known).sort((a, b) => time(a) - time(b));
  return [...new Set([sorted[0], sorted.at(-1)].map(formatDay))].filter(Boolean).join(' – ');
};

/** One line about a branch, for the preview and for screen readers. */
export function describeBranch(branch) {
  return [
    branch.name,
    branch.current && 'Current branch',
    branch.nameNote,
    branch.statusText,
    branch.ownerText,
    branch.status !== 'merged' && branch.status !== 'quiet' && branch.activeText,
    count(branch.commits || 0, 'commit'),
    branch.recordedText,
    listHighlights(branch, authorOf(branch)),
  ].filter(Boolean).join(' · ');
}

/** The same for the eye: its real name, what it is about, and where it stands. */
export const branchTip = (branch) => [
  branch.name,
  branch.summary,
  [branch.statusText, branch.ownerText, branch.recordedText].join(' · '),
].filter(Boolean).join('\n');

const mainTotal = (main) => main.total ?? main.commits.length;

/** Main's own page leaves merges out, so the two counts differ. This one says what it counts. */
export function mainText(main) {
  const total = mainTotal(main);
  if (!total) return 'No commits or merges';
  return total === 1 ? '1 commit or merge' : `${formatNumber(total)} commits and merges`;
}

export function describeMain(main) {
  const total = mainTotal(main);
  return [
    main.name,
    'Main branch',
    `${mainText(main)} in this period`,
    main.prompts > 0 && recordedText({recorded: true, prompts: main.prompts}),
    total > main.commits.length && `The newest ${formatNumber(main.commits.length)} are marked`,
    listHighlights(main, authorOf(main)),
  ].filter(Boolean).join(' · ');
}

/**
 * What one mark on the timeline stands for. It may be several things too close to tell apart.
 * `direct` are the commits on the main branch that a merge mark covers.
 */
export function describeMark(kind, items, direct = []) {
  const when = daysOf([...items, ...direct].map((item) => item.at));
  if (kind === 'highlight') {
    const name = items.length === 1 ? `Highlight ${items[0].number}` : count(items.length, 'highlight');
    return [attributed(name, items[0].author), listed(items.map((item) => item.title)), when].filter(Boolean).join(' · ');
  }
  if (kind === 'merge') {
    const name = items.length === 1 ? 'Merged' : count(items.length, 'merge');
    const covered = direct.length && `${count(direct.length, 'commit')} made directly on the main branch`;
    return [name, listed(items.map((item) => item.name)), covered, when].filter(Boolean).join(' · ');
  }
  if (kind === 'release') {
    return [items.length === 1 ? 'Release' : count(items.length, 'release'), items.map((item) => item.name).join(', '), when].filter(Boolean).join(' · ');
  }
  return [items.length === 1 ? 'Commit' : count(items.length, 'commit'), listed(items.map((item) => item.title).filter(Boolean)), when].filter(Boolean).join(' · ');
}

export const builtText = (repo) => `Built ${formatDate(repo.generatedAt)}`;
