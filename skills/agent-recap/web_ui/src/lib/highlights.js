import {count, formatMoment} from './format.js';
import {cleanHighlight, cleanIntent, cleanSummary} from './shared.js';

/** Runs of neighbouring Turns, as places on the page: Turns 1, 2 and 5 give 0–1 and 4–4. */
export function runsOf(turns) {
  const runs = [];
  for (const {index} of turns) {
    const last = runs.at(-1);
    if (last && index === last.to + 1) last.to = index;
    else runs.push({from: index, to: index});
  }
  return runs;
}

/** Links for a set of Turns, one per run: "4–6" opens prompt 4. */
export const turnRefs = (turns) => {
  const byIndex = new Map(turns.map((turn) => [turn.index, turn]));
  return runsOf(turns).map(({from, to}) => {
    const [first, last] = [byIndex.get(from), byIndex.get(to)];
    return {
      id: first.id,
      href: first.href,
      text: first === last ? String(first.number) : `${first.number}–${last.number}`,
      name: first === last ? `Prompt ${first.number}` : `Prompts ${first.number}–${last.number}, opens prompt ${first.number}`,
    };
  });
};

/** "Prompt 4" or "Prompts 4–6, 9". */
export const turnsText = (turns) =>
  `${turns.length === 1 ? 'Prompt' : 'Prompts'} ${turnRefs(turns).map((ref) => ref.text).join(', ')}`;

// `recorded` is false for the one signal the agent judges. The program works out the rest.
const SIGNALS = {
  stopped: {text: 'Stopped by the user', color: 'orange', recorded: true},
  ended_early: {text: 'Ended before finishing', color: 'orange', recorded: true},
  corrected: {text: 'User corrected the agent', color: 'purple', recorded: false},
  tests_failing: {text: 'The last test run failed', color: 'red', recorded: true},
  tests_fixed: {text: 'Tests failed, then passed', color: 'green', recorded: true},
  large_change: {text: 'Large change', color: 'gray', recorded: true},
};

/** Turn IDs as this page's Turns: in page order, each once, without the ones that are gone. */
function turnsFrom(ids, turnById) {
  const known = [...new Set(ids || [])].map((id) => turnById.get(id));
  return {
    turns: known.filter(Boolean).sort((a, b) => a.index - b.index),
    gone: known.filter((turn) => !turn).length,
  };
}

/** One entry per kind, with every Turn it was seen in. Kinds this page doesn't know are left out. */
function groupSignals(signals, turnById) {
  return Object.entries(SIGNALS).flatMap(([kind, meaning]) => {
    const found = (signals || []).filter((signal) => signal.kind === kind);
    if (!found.length) return [];
    return [{kind, ...meaning, turns: turnsFrom(found.map((signal) => signal.turn), turnById).turns}];
  });
}

/** Each file once, with every change the Turns made to it. */
function filesOf(turns) {
  const byPath = new Map();
  for (const turn of turns) {
    for (const file of turn.files) {
      const entry = byPath.get(file.path) || {path: file.path, added: 0, removed: 0, changes: []};
      entry.added += file.added || 0;
      entry.removed += file.removed || 0;
      entry.changes.push({turn, file});
      byPath.set(file.path, entry);
    }
  }
  return [...byPath.values()];
}

/** The written part of the page data, tied to this page's Turns. */
export function buildWriting(data, turnById) {
  if (data.branch.shared?.used) return buildShared(data);
  const highlights = (data.highlights || [])
    .map((highlight) => {
      const {turns, gone} = turnsFrom(highlight.turns, turnById);
      return {
        ...highlight,
        title: highlight.title || 'Untitled highlight',
        turns,
        // The program leaves missing Turns out and counts them.
        gone: (highlight.gone || 0) + gone,
        edited: highlight.edited || [],
        runs: runsOf(turns),
        signals: groupSignals(highlight.signals, turnById),
        files: filesOf(turns),
      };
    })
    .filter((highlight) => highlight.turns.length)
    .sort((a, b) => a.turns[0].index - b.turns[0].index)
    .map((highlight, index) => ({...highlight, index, number: index + 1}));

  // An ID in use beats the same ID as an old name.
  const highlightById = new Map([
    ...highlights.flatMap((highlight) => (highlight.aliases || []).map((id) => [id, highlight])),
    ...highlights.map((highlight) => [highlight.id, highlight]),
  ]);

  return {
    writing: data.writing || {state: 'none'},
    summary: data.summary || '',
    intent: (data.intent || []).map((item) => ({text: item.text, ...turnsFrom(item.turns, turnById)})),
    highlights,
    highlightById,
  };
}

/** The same from a teammate's file: no prompts to tie it to, and nothing in it is trusted. */
function buildShared(data) {
  const highlights = (Array.isArray(data.highlights) ? data.highlights : [])
    .filter(Boolean)
    .map((highlight, index) => ({...cleanHighlight(highlight), index, number: index + 1}));
  return {
    writing: data.writing || {state: 'shared'},
    summary: cleanSummary(data.summary),
    intent: cleanIntent(data.intent),
    highlights,
    highlightById: new Map(highlights.map((highlight) => [highlight.id, highlight])),
  };
}

/** How far the written text can be trusted to cover the branch, or null when there are no prompts. */
export function writingStatus({writing, summary, intent, highlights, turns, isShared}) {
  if (isShared) return {state: 'shared', text: '', detail: ''};
  if (!turns.length) return null;
  if (!summary && !intent.length && !highlights.length) {
    return {
      state: 'none',
      text: 'Not summarised yet',
      detail: writing.of === 0 ? 'No prompt here has anything to write about yet.' : 'Run /agent-recap to have a summary written.',
    };
  }
  const {covered, of, left_out: leftOut} = writing;
  if (writing.state === 'behind') {
    const hasCount = covered < of;
    return {
      state: 'behind',
      text: hasCount ? `Covers ${covered} of ${of} prompts` : 'Behind the latest prompts',
      detail: [
        'Run /agent-recap to bring it up to date.',
        // Otherwise the total would disagree with the number of prompts on the page.
        hasCount && leftOut > 0 && `${leftOut} more ${leftOut === 1 ? "isn't" : "aren't"} counted: still in progress, or a run of /agent-recap itself.`,
      ].filter(Boolean).join(' '),
    };
  }
  return {state: 'current', text: '', detail: ''};
}

/** Who wrote the summary, intent and highlights, and when. The user's summary has its own date. */
export function authorText({writing, summary}) {
  const at = formatMoment(writing.written_at);
  const agent = `from the recorded prompts and replies${at ? `, ${at}` : ''}.`;
  if (!writing.edited || !summary) return `Written by an agent ${agent}`;
  const changed = formatMoment(writing.summary_at);
  const behind = writing.summary_behind;
  return [
    `The user changed the summary${changed ? `, ${changed}` : ''}.`,
    behind > 0 && `${count(behind, 'later prompt')} ${behind === 1 ? "isn't" : "aren't"} reflected in it.`,
    `An agent wrote the rest ${agent}`,
  ].filter(Boolean).join(' ');
}

/** What the user changed in a highlight, such as "title changed by the user", or ''. */
export function editedText({edited}) {
  const parts = ['title', 'reason'].filter((part) => edited.includes(part));
  return parts.length ? `${parts.join(' and ')} changed by the user` : '';
}

/** Whose words a highlight's title and reason are. */
export function highlightAuthor({edited}) {
  const [title, reason] = [edited.includes('title'), edited.includes('reason')];
  if (title && reason) return 'The user changed the title and reason.';
  if (title) return "The user changed the title. The reason is an agent's reading of the recording.";
  if (reason) return "The user changed the reason. The title is an agent's reading of the recording.";
  return "The title and reason are an agent's reading of the recording.";
}

/** The change to show first: `{turn, file}`, or `{reason}` when there is none to show. */
export function mainChange({main, files, turns}) {
  if (main && !main.turn) return {reason: `The main change was in ${main.path}, but its prompt is no longer on this page.`};
  if (!files.length) return {reason: 'No file changes were recorded for these prompts.'};
  if (!main) return {reason: 'No single change was picked as the main one.'};
  const turn = turns.find((item) => item.id === main.turn);
  const file = turn?.files.find((item) => item.path === main.path);
  return file ? {turn, file} : {reason: 'The main change is no longer part of this recap.'};
}

/** The highlight's Turns in order, with how many Turns were skipped before each. */
export function conversation({turns}) {
  return turns.map((turn, index) => ({turn, skipped: index ? turn.index - turns[index - 1].index - 1 : 0}));
}

export const goneText = ({gone}) => {
  if (!gone) return '';
  return `${gone} of its prompts ${gone === 1 ? 'is' : 'are'} no longer on this page: deleted, or older than the period shown.`;
};
