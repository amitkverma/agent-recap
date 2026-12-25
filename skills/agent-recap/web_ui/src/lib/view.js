import {PERIODS, STATUSES} from './repo.js';

/** What a reload must bring back on the repo page: period, search, filter and how far down it was. */
export function readView(text) {
  let saved = null;
  try {
    saved = JSON.parse(text);
  } catch {
    // Not ours, so it starts afresh.
  }
  const {query, status, isLong} = saved?.list || {};
  return {
    days: PERIODS.includes(saved?.days) ? saved.days : 30,
    list: {
      query: typeof query === 'string' ? query : '',
      status: STATUSES.includes(status) ? status : 'all',
      isLong: isLong === true,
    },
    scroll: saved?.scroll > 0 ? saved.scroll : 0,
  };
}

export const writeView = ({days, list, scroll}) => JSON.stringify({days, list, scroll});
