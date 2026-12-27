import {filesName} from './story.js';

/**
 * Where the reader is on a branch, for the bar over the page: `trail` is the way here from the branch
 * down, `position` says it in words, and `previous` and `next` are the stops on either side. A written
 * story opens with its steps, and any other branch with its own page. After them come the highlights,
 * or on a prompt's page the prompts, and last the files the branch changed.
 */
export function whereabouts(archive, {turn, highlight, step, isFiles = false} = {}) {
  const {branch, href, highlights, turns, counts, steps = []} = archive;
  const isPrompts = Boolean(turn) || !highlights.length;
  const opening = steps.length
    ? steps.map((item) => ({item, href: item.href, name: `“${item.name}”`}))
    : [{item: null, href, name: 'the overview'}];
  const middle = (isPrompts ? turns : highlights).map((item) => ({item, href: item.href, name: `${isPrompts ? 'prompt' : 'highlight'} ${item.number}`}));
  const last = counts?.files ? [{item: 'files', href: archive.filesHref, name: `the ${filesName(counts.files)}`}] : [];
  const stops = [...opening, ...middle, ...last];
  const here = isFiles ? 'files' : turn || highlight || step || null;
  const at = Math.max(0, stops.findIndex(({item}) => item === here));
  const trail = [{label: branch.name, href}];
  const over = highlight || turn?.highlight;
  if (step) trail.push({label: step.name, href: step.href});
  if (over) trail.push({label: over.title, number: over.number, href: over.href});
  if (turn) trail.push({label: `Prompt ${turn.number}`, href: turn.href});
  if (isFiles) trail.push({label: filesName(counts.files), href: archive.filesHref});
  const position = () => {
    if (isFiles) return 'Last step';
    if (turn) return `Prompt ${turn.number} of ${turns.length}`;
    if (highlight) return `Highlight ${highlight.number} of ${highlights.length}`;
    return step ? `Step ${step.number} of ${steps.length}` : 'Overview';
  };
  return {trail, position: position(), previous: stops[at - 1] || null, next: stops[at + 1] || null};
}
