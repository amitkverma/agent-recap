import {count, formatDays, formatMoment} from './format.js';

/**
 * Text from a file someone else committed. It was made on another machine, so it is only ever
 * shown as plain text, always says where it came from, and is never put beside facts as one.
 */

// Control characters, and those that make text read in another order than it is written.
const UNSAFE = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/g;

const clean = (value) => (typeof value === 'string' ? value.replace(UNSAFE, '') : '');
const listOf = (value) => (Array.isArray(value) ? value : []);

export const cleanSummary = clean;
export const cleanIntent = (intent) => listOf(intent).map((item) => ({text: clean(item?.text), turns: [], gone: 0})).filter((item) => item.text);

/** A shared highlight in the shape of a local one. It has no prompts, and its files are only names. */
export function cleanHighlight(highlight) {
  return {
    id: String(highlight.id),
    title: clean(highlight.title) || 'Untitled highlight',
    reason: clean(highlight.reason),
    started_at: highlight.started_at,
    ended_at: highlight.ended_at,
    prompts: Number(highlight.prompts) || 0,
    paths: listOf(highlight.files).map(clean).filter(Boolean),
    excerpts: listOf(highlight.excerpts)
      .map((excerpt) => ({from: excerpt?.from === 'reply' ? 'reply' : 'prompt', text: clean(excerpt?.text)}))
      .filter((excerpt) => excerpt.text),
    hashes: listOf(highlight.commits).filter((hash) => typeof hash === 'string'),
    turns: [],
    runs: [],
    signals: [],
    files: [],
    edited: [],
    gone: 0,
  };
}

/** `name` is whoever last committed the file, as git has it. */
export const sharedBy = (name) => `Shared by ${clean(name) || "someone git doesn't name"}`;

const withDate = (text, at) => [text, formatMoment(at)].filter(Boolean).join(', ');

const UNCOMMITTED = "a file that isn't committed yet";

/**
 * Where text on the repo page comes from. `name` is '' for a file that isn't committed, so git
 * names nobody, and undefined when the data doesn't say.
 */
export function sourceText(name) {
  if (name === undefined) return 'from a shared file';
  return name ? sharedBy(name).replace('S', 's') : `from ${UNCOMMITTED}`;
}

const isCount = (value) => Number.isInteger(value) && value >= 0;

/** Where the shared text comes from and how far it can be trusted. */
export function sharedNote({branch: {shared}, highlights}) {
  const source = shared.prompts > 0
    ? `${count(shared.prompts, 'prompt')}, which ${shared.prompts === 1 ? "wasn't" : "weren't"} shared`
    : "prompts that weren't shared";
  const isQuoted = highlights.some((highlight) => highlight.excerpts.length);
  const {tests} = shared;
  const isCommitted = shared.committed !== false;
  return [
    isCommitted ? `${withDate(sharedBy(shared.by), shared.at)}.` : `From ${UNCOMMITTED}.`,
    `An agent wrote it from ${source}${isQuoted ? ', apart from the excerpts quoted in its highlights' : ''}.`,
    "Its claims haven't been checked here.",
    isCount(tests?.passed) && isCount(tests.failed)
      && `The ${isCommitted ? 'shared ' : ''}file says the last test run had ${tests.passed} passed and ${tests.failed} failed.`,
  ].filter(Boolean).join(' ');
}

/** One line for a branch that has text of its own and a shared file too, or ''. */
export function alsoShared({branch: {shared}, isShared}) {
  if (!shared || isShared) return '';
  const other = shared.committed === false
    ? `There is also a recap of this branch in ${UNCOMMITTED}`
    : `A recap of this branch was also ${withDate(sharedBy(shared.by).replace('S', 's'), shared.at)}`;
  return `${other}. This page shows the one made on this machine.`;
}

/** Prompts recorded here, where nobody has written them up and shared text stands in. */
export function ownPromptsText({isShared, turns}) {
  if (!isShared || !turns.length) return '';
  const [were, are] = turns.length === 1 ? ['was', 'is'] : ['were', 'are'];
  return `${count(turns.length, 'prompt')} ${were} recorded on this machine, and ${are} not part of this text. Run /agent-recap to have a summary written from ${turns.length === 1 ? 'it' : 'them'}.`;
}

export const sharedFacts = ({started_at: from, ended_at: to, prompts, paths}) => [
  formatDays(from, to),
  prompts > 0 && `${count(prompts, 'prompt')}, not shared`,
  paths.length > 0 && count(paths.length, 'file'),
].filter(Boolean);

export const commitsText = ({commits}) => (commits.length ? `${count(commits.length, 'commit')} found here` : 'no commits found here');

export function noSharedCommitsReason({paths}) {
  const none = 'No commits for this highlight were found in this clone.';
  return paths.length
    ? `${none} They may not have been fetched, or their lines may have changed since.`
    : `${none} It names no files, so it may be a decision that changed none.`;
}

export const excerptTitle = ({from}) => (from === 'reply' ? "Quoted from an agent's reply" : 'Quoted from a prompt');

/** Whether the timeline at the bottom shows shared highlights. They have no place among prompts. */
export const isHighlightStrip = ({isShared, turns, highlights}, highlight) =>
  Boolean(isShared && highlights.length && (!turns.length || highlight));

const NOT_FOUND = {
  prompt: {
    title: 'This prompt is not in the recap',
    detail: 'It may belong to another branch, be older than the period shown, or have been deleted.',
  },
  highlight: {
    title: 'This highlight is not in the recap',
    detail: 'It may belong to another branch, have been rewritten, or have no prompts left on this page.',
  },
};

/** What to say when a link leads to nothing on this branch. */
export function notFoundText({isShared, turns}, page) {
  if (!Object.hasOwn(NOT_FOUND, page)) return {title: 'There is no page at this link', detail: 'The link may be incomplete.'};
  if (isShared && page === 'highlight') {
    return {...NOT_FOUND.highlight, detail: 'This branch shows a shared recap. The highlight may have been left out of it, or rewritten since.'};
  }
  if (isShared && !turns.length) {
    return {...NOT_FOUND.prompt, detail: "This branch shows a shared recap, and its prompts weren't shared."};
  }
  return NOT_FOUND[page];
}
