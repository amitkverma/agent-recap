import {formatDay} from './format.js';
import {buildWriting} from './highlights.js';
import {stepsOf} from './steps.js';
import {branchHref, eventHref, highlightHref, promptHref, filesHref} from './route.js';

export const DATA_VERSION = 2;

/** Why this data can't be shown, or null when it can. */
export function dataProblem(data) {
  const isRecap = data && typeof data === 'object' && !Array.isArray(data);
  if (!isRecap || data.version == null) {
    return {
      title: 'This recap has no version number',
      detail: 'It was probably made by an older agent-recap. Run /agent-recap again to rebuild it.',
    };
  }
  if (data.version !== DATA_VERSION) {
    return {
      title: `This page can't read version ${data.version} of the recap data`,
      detail: `It reads version ${DATA_VERSION}. Update agent-recap, then run /agent-recap again.`,
    };
  }
  if (!data.branch?.name) {
    return {
      title: 'This recap names no branch',
      detail: 'The data file is incomplete. Run /agent-recap again to rebuild it.',
    };
  }
  return null;
}

const time = (value) => Date.parse(value ?? '');

export const totals = (files) => ({
  added: files.reduce((sum, file) => sum + (file.added || 0), 0),
  removed: files.reduce((sum, file) => sum + (file.removed || 0), 0),
});

/** How many Turns had started by `at`. Unknown times count as after everything. */
function turnsBefore(turns, at) {
  const moment = time(at);
  if (Number.isNaN(moment)) return turns.length;
  return turns.filter((turn) => time(turn.started_at) < moment).length;
}

/** Page data in, everything the pages show out. `id` is what the links call this branch. */
export function buildArchive(data, id = data.branch.name) {
  const turns = (data.turns || []).map((turn, index) => ({
    ...turn,
    href: promptHref(id, turn.id),
    index,
    number: turn.number ?? index + 1,
    files: turn.files || [],
  }));
  const turnById = new Map(turns.map((turn) => [turn.id, turn]));

  const commits = (data.commits || []).map((commit) => {
    const linked = new Set(commit.turns || []);
    return {
      ...commit,
      href: eventHref(id, `commit/${commit.hash}`),
      files: commit.files || [],
      slot: turnsBefore(turns, commit.at),
      turns: turns.filter((turn) => linked.has(turn.id)),
    };
  });
  const commitByHash = new Map(commits.map((commit) => [commit.hash, commit]));

  for (const turn of turns) {
    turn.commits = (turn.commits || []).map((hash) => commitByHash.get(hash)).filter(Boolean);
    turn.under = commitByHash.get(turn.under) || null;
  }

  const written = buildWriting(data, turnById);
  for (const highlight of written.highlights) {
    highlight.href = highlightHref(id, highlight.id);
    for (const turn of highlight.turns) turn.highlight = highlight;
    // A shared highlight names the commits found in this clone. One may be on another branch's page.
    if (highlight.hashes) highlight.commits = highlight.hashes.map((hash) => commitByHash.get(hash) || {hash, short: hash.slice(0, 7)});
  }

  // `to` is when the next prompt's hook noticed the change, just after that prompt
  // began. `from` is when the previous one ended, so it gives the right gap.
  const outside = (data.outside || []).map((change, index) => ({
    ...change,
    id: String(index + 1),
    files: change.files || [],
    slot: turnsBefore(turns, change.from || change.to),
  }));

  const events = [
    ...commits.map((commit) => ({kind: 'commit', key: `commit/${commit.hash}`, at: commit.at, slot: commit.slot, commit})),
    ...outside.map((change) => ({kind: 'outside', key: `outside/${change.id}`, at: change.to || change.from, slot: change.slot, change})),
  ].map((event) => ({...event, href: eventHref(id, event.key)}));

  const steps = stepsOf(id, {...written, isShared: Boolean(data.branch.shared?.used)});
  return {
    id,
    href: branchHref(id),
    filesHref: filesHref(id),
    steps,
    // Where the highlights are listed, to go back to from one of them.
    storyHref: steps.at(-1)?.href || branchHref(id),
    branch: data.branch,
    isShared: Boolean(data.branch.shared?.used),
    repo: data.repo?.name || '',
    generatedAt: data.generated_at,
    documents: data.documents,
    commits,
    turns,
    outside,
    ...written,
    turnById,
    commitByHash,
    // Commits keep git's order, whatever their dates say; outside changes slot in between.
    story: weave(events),
    counts: {
      ...totals(commits),
      files: new Set(commits.flatMap((commit) => commit.files.map((file) => file.path))).size,
      commits: commits.length,
      prompts: turns.length,
      sessions: new Set(turns.map((turn) => turn.session)).size,
    },
  };
}

function weave(events) {
  const woven = events.filter((event) => event.kind === 'commit');
  for (const event of events.filter((item) => item.kind === 'outside')) {
    const next = woven.findIndex((item) => time(item.at) > time(event.at));
    woven.splice(next < 0 ? woven.length : next, 0, event);
  }
  return woven;
}

const LABELS = {
  // The file list already says that no changes were recorded.
  discussion: ['Discussion', ''],
  reworked: ['Reworked', 'Its lines were replaced by later changes.'],
  not_committed: ['No commit found', 'No commit on this branch matches its changes.'],
};

export const labelName = (label) => LABELS[label]?.[0] || '';
export const labelMeaning = (label) => LABELS[label]?.[1] || '';

const CREDITS = {
  agent: 'made by the agent',
  prompt: 'changed during this prompt',
  shared: 'shared with another session',
};

export const creditText = (credit) => CREDITS[credit] || '';

const OMITTED = {
  missing: 'Git does not have the contents of this file on this machine.',
  binary: 'This is a binary file, so there are no lines to show.',
  // Small files are left out too when the prompt's whole change is too big.
  large: 'Left out because this file, or the whole change, is too large to show.',
  secret: 'This file may hold secrets, so its contents were left out.',
};

/** Why a file has no diff, or '' when it has one. */
export function missingDiffReason(file, commit) {
  // Every file in such a commit is marked large, however small it is.
  if (file.omitted === 'large' && commit?.cut) return 'Left out because the commit is too large to show in full.';
  if (file.omitted) return OMITTED[file.omitted] || 'The contents of this file were left out.';
  if (file.diff) return '';
  if (file.status === 'renamed') return 'The file was renamed. Its contents did not change.';
  if (file.status === 'added') return 'An empty file was added.';
  return 'No changed lines were recorded for this file.';
}

/** How an interrupted Turn ended, or '' for any other. Only `ended_by` proves the user stopped it. */
export function endText(turn) {
  if (turn.state !== 'interrupted') return '';
  return turn.ended_by === 'user' ? 'You stopped it' : 'Ended before finishing';
}

const EDIT_TOOLS = ['Edit', 'MultiEdit', 'Write', 'NotebookEdit'];

/** Why a Turn lists no files, or '' when it does. */
export function noFilesReason(turn) {
  if (turn.files.length) return '';
  if (turn.incomplete) return "This prompt's changes could not be fully recorded, so none are listed.";
  const ignored = EDIT_TOOLS.some((tool) => turn.tools?.[tool])
    ? ' It used an edit tool, but changes to files git ignores are left out.'
    : '';
  if (turn.state === 'interrupted') {
    return `${endText(turn)}, and no file changes were recorded.${ignored}`;
  }
  if (turn.state === 'open') return 'This prompt had not finished when the page was built.';
  if (turn.source === 'recovered') {
    return 'No file changes were found. This session was recovered afterwards, so some may be missing.';
  }
  return `No file changes were recorded.${ignored}`;
}

export function noReplyReason(turn) {
  if (turn.reply) return '';
  if (turn.state === 'interrupted') return `${endText(turn)}, so there is no reply.`;
  if (turn.state === 'open') return 'No reply yet. This prompt had not finished when the page was built.';
  return 'No reply was recorded.';
}

/** Where a Turn's work ended up, in a few words. */
export function whereItWent(turn) {
  if (turn.commits.length) return `In ${turn.commits.map((commit) => commit.short).join(', ')}`;
  return labelName(turn.label);
}

/** The part of the main branch shown, such as "Last 30 days", or '' for a whole branch. */
export function periodText({branch, generatedAt}) {
  if (!branch.since) return '';
  const days = Math.round((time(generatedAt) - time(branch.since)) / 86_400_000);
  if (!(days > 0)) return `Since ${formatDay(branch.since)}`;
  return days === 1 ? 'Last day' : `Last ${days} days`;
}

/** What to say when there are no prompts to show, or null when there are some. */
export function noPromptsNotice({branch, turns, commits, isShared}) {
  // Shared text says itself that its prompts weren't shared.
  if (turns.length || isShared) return null;
  const rest = commits.length ? 'Only its commits are shown.' : '';
  if (branch.since && !commits.length) return {title: 'No commits or recorded prompts in this period', detail: 'Older work is not shown.'};
  if (branch.since && branch.recorded) return {title: 'No recorded prompts in this period', detail: `${rest} Older prompts are not shown.`};
  if (branch.recorded) return {title: 'There are no recorded prompts to show', detail: rest};
  return {title: 'Nothing was recorded for this branch', detail: rest};
}

/** The page can't tell a branch without commits from one whose commits can't be found. */
export const noCommitsReason = ({branch}) =>
  branch.since ? 'No commits in this period.' : 'No commits were found for this branch.';

export const noCommitFilesReason = (commit) =>
  commit.merge ? 'This merge added no changes of its own.' : 'This commit changed no files.';
