const PAGES = {prompt: 'prompt', highlight: 'highlight', commit: 'branch', outside: 'branch'};

/** `#/` is the branch, `#/prompt/<id>` a prompt and `#/highlight/<id>` a highlight.
 * `#/commit/<hash>` and `#/outside/<number>` are the branch with that row open. */
export function parseRoute(hash = '') {
  const [, kind, rest] = hash.match(/^#?\/?([^/]*)\/?(.*)$/s) || [];
  if (!kind) return {page: 'branch', target: null};
  if (!PAGES[kind] || !rest) return {page: 'unknown'};
  let id;
  try {
    id = decodeURIComponent(rest);
  } catch {
    return {page: 'unknown'};
  }
  return PAGES[kind] === 'branch' ? {page: 'branch', target: `${kind}/${id}`} : {page: PAGES[kind], id};
}

export const BRANCH_HREF = '#/';
export const promptHref = (id) => `#/prompt/${encodeURIComponent(id)}`;
export const highlightHref = (id) => `#/highlight/${encodeURIComponent(id)}`;
export const eventHref = (key) => `#/${key}`;
