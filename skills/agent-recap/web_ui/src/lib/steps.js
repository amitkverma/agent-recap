import {branchHref, stepHref} from './route.js';

const STEPS = [
  {page: 'branch', name: 'Understanding requirements', short: 'Requirements'},
  {page: 'design', name: 'Understanding technical design decisions', short: 'Design'},
  {page: 'change', name: 'Understanding the change', short: 'Change'},
];

/** The steps a branch's story opens with, before its highlights. A branch nobody wrote up has none. */
export function stepsOf(id, {summary, intent, highlights, isShared}) {
  if (!isShared && !summary && !intent.length && !highlights.length) return [];
  return STEPS.map((step, index) => ({
    ...step, index, number: index + 1, href: step.page === 'branch' ? branchHref(id) : stepHref(id, step.page),
  }));
}

/** The step a link opens. A link to a commit opens the one about the change, where commits show. */
export function stepAt({steps}, {page, target}) {
  return steps.find((step) => step.page === (page === 'branch' && target ? 'change' : page));
}

/** Whether a page is one of the branch's own, and not one about a prompt, a highlight or its files. */
export const isBranchPage = (page) => STEPS.some((step) => step.page === page);

/** What to say where a part of the design has nothing to show. */
export function emptyText({design, isShared}) {
  if (design) return 'Nothing about this in the recording.';
  return isShared ? 'Not part of a shared recap.' : 'Not written yet.';
}
