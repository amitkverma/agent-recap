const PAGES = {prompt: 'prompt', highlight: 'highlight', commit: 'branch', outside: 'branch'};

export const REPO_HREF = '#/';
// A branch name git holds can carry bytes that are no real text. Those can't be encoded as they are.
export const encode = (part) => encodeURIComponent(String(part).toWellFormed());
export const branchHref = (id) => `#/branch/${encode(id)}`;
export const promptHref = (branch, id) => `${branchHref(branch)}/prompt/${encode(id)}`;
export const highlightHref = (branch, id) => `${branchHref(branch)}/highlight/${encode(id)}`;
export const filesHref = (branch) => `${branchHref(branch)}/files`;
/** `page` is `design` or `change`. The first step is the branch's own page. */
export const stepHref = (branch, page) => `${branchHref(branch)}/${page}`;
/** `key` is `commit/<hash>` or `outside/<number>`, a row on the branch's page. */
export const eventHref = (branch, key) => `${branchHref(branch)}/${key}`;

/** `#/` is the repo and `#/branch/<id>` a branch. What follows the branch is a page under it,
 * or a row to open on it. */
export function parseRoute(hash = '') {
  const parts = hash.replace(/^#?\/?/, '').split('/');
  if (parts.length === 1 && !parts[0]) return {page: 'repo'};
  let kind;
  let branch;
  let id;
  try {
    [, branch, kind, id] = parts.map(decodeURIComponent);
  } catch {
    return {page: 'unknown'};
  }
  if (parts[0] !== 'branch' || !branch) return {page: 'unknown'};
  if (parts.length === 2 || (parts.length === 3 && !kind)) return {page: 'branch', branch, target: null};
  if (parts.length === 3 && ['design', 'change', 'files'].includes(kind)) return {page: kind, branch};
  if (!Object.hasOwn(PAGES, kind) || !id || parts.length > 4) return {page: 'unknown', branch};
  return PAGES[kind] === 'branch'
    ? {page: 'branch', branch, target: `${kind}/${id}`}
    : {page: PAGES[kind], branch, id};
}
