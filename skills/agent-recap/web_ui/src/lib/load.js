import {encode} from './route.js';

const REPO_PATH = './repo.json';

export const repoUrl = (days) => `${REPO_PATH}?days=${days}`;
export const branchUrl = (id) => `./branch.json?id=${encode(id)}`;

/** A failed load, in words for the page. */
export class LoadError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.status = status;
  }
}

/** The server explains a refusal in one sentence. Anything else gets a sentence of ours. */
export async function loadJson(url, {signal, fetcher = fetch} = {}) {
  let response;
  try {
    response = await fetcher(url, {cache: 'no-store', signal});
  } catch (reason) {
    if (reason.name === 'AbortError') throw reason;
    throw new LoadError('The recap server is not answering. Run /agent-recap again to start it.');
  }
  let body = null;
  try {
    body = await response.json();
  } catch (reason) {
    if (reason.name === 'AbortError') throw reason;
  }
  if (!response.ok) {
    const said = typeof body?.error === 'string' && body.error.trim();
    throw new LoadError(said || `The recap server answered with an error (${response.status}).`, response.status);
  }
  if (body === null) throw new LoadError('The recap server sent something this page can\'t read.', response.status);
  return body;
}

/**
 * Answers by address. An answer is only ever stored under the address it was asked for, so a
 * slow one can't replace what is on screen. `load(url, signal)` does the asking.
 */
export function createLoader(load, limit = 12) {
  const answers = new Map();
  return {
    get: (url) => answers.get(url),
    forget: (url) => answers.delete(url),
    /** Asks unless there is already data. Returns a function that gives up on the request. */
    open(url, onChange) {
      if (answers.get(url)?.data) return () => {};
      const controller = new AbortController();
      const settle = (answer) => {
        if (controller.signal.aborted) return;
        answers.set(url, answer);
        // Branches can be large, so only the latest few are kept. The repo always is: its page is
        // where every branch leads back to, and it needs the data to find its place again.
        const branches = [...answers.keys()].filter((key) => !key.startsWith(REPO_PATH));
        if (branches.length > limit) answers.delete(branches[0]);
        onChange();
      };
      load(url, controller.signal).then((data) => settle({data}), (error) => settle({error}));
      return () => {
        controller.abort();
        // An error is not worth keeping: coming back asks again.
        if (answers.get(url)?.error) answers.delete(url);
      };
    },
  };
}
