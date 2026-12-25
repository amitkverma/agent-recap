import {LoadError} from './lib/load.js';

/**
 * Invented data for `npm run dev` and the tests: a repo with every state a branch can be in.
 * `?sample=` in the address shows the page in another state. See README.md.
 */
export const SAMPLE_STATES = ['many', 'one', 'only-main', 'empty', 'no-main', 'unrecorded', 'shallow', 'loading', 'error'];

const NOW = Date.parse('2026-11-09T09:43:00Z');
const DAY = 86_400_000;
const ago = (days) => (days == null ? null : new Date(NOW - days * DAY).toISOString());
const hashOf = (seed) => [...Array(40)].map((_, index) => ((seed * 7 + index * (seed + 3)) % 16).toString(16)).join('');

/** Times are days before the page was built. `at` gives the commit points. */
function branch(name, {status = 'open', from, at = [], merged = null, how = null, highlights = [], prompts = 0, ...rest}) {
  const times = [...at, ...highlights.map(([, days]) => days)];
  return {
    id: name, name, status, how,
    current: false, recorded: prompts > 0, shared: false, shared_by: null, mine: false, drawn: true,
    owner: 'Priya Nair', others: 0, summary: null,
    highlights: highlights.map(([title, days, id], index) => ({id: id || `h-${name}-${index + 1}`, number: index + 1, title, at: ago(days)})),
    points: at.map(ago), commits: at.length, prompts,
    from: ago(from), started_at: ago(Math.max(...times)), ended_at: ago(merged ?? Math.min(...times)),
    merged_at: ago(merged), merge: merged == null ? null : hashOf(Math.round(merged * 100)),
    ...rest,
  };
}

/** What a teammate's shared file says. Nobody here can check it. */
const SHARED = {
  summary: 'Photos that know where they were taken now show on a map. Photos taken close together share one pin, so a holiday album no longer fills the screen with hundreds of them. Places are read on the phone and never sent anywhere.',
  intent: ['Let people find a photo by where it was taken.', 'Never send a place to a map company.'],
  highlights: [
    {
      id: 'sh-pins', title: 'Close photos share one pin', prompts: 5, commits: [0, 1, 3], files: ['src/map/pins.js', 'src/map/view.jsx', 'tests/pins.test.js'],
      reason: 'One pin per photo made the map slow and hard to read. Pins closer than a thumb now join, and the number on the pin says how many photos it holds.',
      excerpts: [
        {from: 'prompt', text: 'The map is unusable with my Lisbon album, there are 400 pins on one street.\nCan nearby ones be joined?\n\n**Not** by city, please: <b>by distance on the screen</b>.'},
        {from: 'reply', text: 'Pins closer than 44 pixels now join into one. Zooming in splits them again.'},
      ],
    },
    {
      id: 'sh-private', title: 'Places are read on the phone only', prompts: 2, commits: [], files: ['src/map/tiles.js'], excerpts: [],
      reason: 'The first map service wanted every place sent to it. The map is now drawn from tiles kept with the app.',
    },
    {
      id: 'sh-long', title: 'Photos without a place are listed under the map instead of being left out, after people asked where their older photos and scanned prints had gone', prompts: 7, commits: [5, 6],
      files: ['src/map/without-a-place/list-of-photos-that-do-not-know-where-they-were-taken-and-need-help-from-a-person.jsx', 'src/map/view.jsx', 'docs/map.md'], excerpts: [],
      reason: 'Older cameras save no place, and scanned prints never had one. Leaving them out without a word looked as if photos had been lost, which is the worst thing a photo album can suggest. They now sit in a list under the map with a count, and a place can be given to many of them at once. Guessing a place from photos taken on the same day was tried and dropped, because a wrong guess is harder to notice than a missing one.',
    },
  ],
};

const BRANCHES = [
  branch('feature/photo-sizes', {
    from: 7.2, at: [6.9, 5.8, 3.1, 0.2], current: true, mine: true, prompts: 16, shared: true,
    summary: 'The app must save each photo at three widths, so that adding one is quick.\nThe app must try a failed upload again by itself.\nThe app must accept photos of up to 20 MB.\nNot finished: The app must show a blurred preview while a photo loads.',
    highlights: [['One photo became three sizes', 6.9, 'h-three-widths'], ['Dropped the memory cache and retried uploads instead', 5.1, 'h-retry'], ['Tests now use real photos', 4.9, 'h-samples'], ['A blurred preview was tried', 0.3, 'h-preview']],
  }),
  branch('feature/shared-albums', {
    status: 'quiet', from: 26, at: [25, 24.6, 23, 19], mine: true, prompts: 31, others: 1,
    summary: 'Lets two people add photos to the same album. It stopped at the question of who may delete a photo.',
    highlights: [['Albums can have more than one owner', 24.8], ['Paused over who may delete a photo', 19]],
  }),
  branch('fix/sideways-photos', {
    status: 'merged', how: 'merge', from: 21, merged: 16.4, at: [20.7, 18.2, 16.6], mine: true, prompts: 9,
    summary: 'Photos taken with the phone on its side now show the right way up.',
    highlights: [['Read the direction the camera saved', 20.5], ['Fixed old photos too', 17]],
  }),
  branch('perf/faster-search', {
    status: 'merged', how: 'squash', from: 13.5, merged: 9.8, at: [13, 12.7, 11, 10.1], prompts: 22, owner: 'Tom Okafor', others: 2,
    summary: 'Search answers while you type, because names are now looked up in one place.',
    highlights: [['Looked up names in one place', 12.8], ['Search as you type', 10.3]],
  }),
  branch('spike/face-groups', {
    status: 'deleted', from: 17, at: [16.5, 15.2], mine: true, prompts: 7,
    summary: 'Tried grouping photos by face. It was too slow on a phone, so it was dropped.',
    highlights: [['Too slow to use on a phone', 15.2]],
  }),
  branch('docs/a-much-longer-guide-to-uploading-sharing-and-printing-photos-for-people-who-are-new-to-it', {
    from: 2.6, at: [2.5, 1.2, 0.9], owner: 'Maximiliana Featherstonehaugh-Cholmondeley', others: 4,
  }),
  branch('chore/node-24', {status: 'merged', how: 'other', from: 5.5, merged: 5.2, at: [5.4, 5.3], owner: 'Tom Okafor'}),
  branch('feature/print-shop', {status: 'quiet', from: 40, at: [39, 36, 12], owner: 'Mei Tan'}),
  branch('fix/dark-mode-icons', {status: 'merged', how: 'merge', from: 8.8, merged: 7.9, at: [8.6, 8.55, 8.5, 8.1], owner: 'Mei Tan'}),
  // Recorded, but its text was never written and nobody can say where it left the main branch.
  branch('import-old-albums', {from: null, at: [1.6], prompts: 3, owner: null}),
  // Not recorded here: its text comes from a file a teammate committed.
  branch('feature/map-view', {
    from: 3.4, at: [3.3, 3.28, 3.26, 3.2, 1.9, 1.88, 0.4], owner: 'Mei Tan', others: 1, shared: true, shared_by: 'Mei Tan',
    summary: SHARED.summary, highlights: SHARED.highlights.map(({id, title}, index) => [title, [3.3, 1.9, 0.4][index], id]),
  }),
  branch('fix/typo-on-help-page', {status: 'merged', how: 'merge', from: 1.02, merged: 1, at: [1.01], owner: 'Tom Okafor'}),
  branch('chore/update-icons', {status: 'merged', how: 'merge', from: 4.2, merged: 4, at: [4.1], owner: 'Tom Okafor', drawn: false}),
  branch('experiment/video-clips', {status: 'quiet', from: 30, at: [29, 14], owner: 'Mei Tan', drawn: false}),
];
// The same name, used again after the first use was merged.
BRANCHES.push({...branch('fix/sideways-photos', {status: 'merged', how: 'merge', from: 29, merged: 27.5, at: [28.8, 28], owner: 'Tom Okafor', drawn: false}), id: `fix/sideways-photos~${hashOf(2750).slice(0, 12)}`});

const MAIN_ONLY = [['Raise the size limit in the help text', 28.4], ['Tidy the release notes', 22], ['Fix a broken link on the front page', 14.3], ['Warn before deleting an album', 14.25], ['Speed up the test run', 6.1], ['Reword the welcome email', 2.2]];

function many(total) {
  const names = ['login-form', 'export-to-pdf', 'slow-start', 'photo-captions', 'album-covers', 'backup-reminder', 'email-digest', 'empty-trash'];
  const people = ['Priya Nair', 'Tom Okafor', 'Mei Tan', 'Lars Holm', 'Ana Souza'];
  return [...Array(total)].map((_, index) => {
    const start = 1 + ((index * 7.3) % 28);
    const status = ['merged', 'open', 'merged', 'quiet', 'merged'][index % 5];
    const end = status === 'open' ? (index * 0.37) % Math.min(6, start) : status === 'quiet' ? Math.min(start, 7.5 + (index % 12)) : Math.max(0.05, start - 1 - (index % 6));
    const from = Math.max(start, end + 0.2);
    return branch(`${['feature', 'fix', 'chore'][index % 3]}/${names[index % names.length]}-${index + 1}`, {
      status, how: status === 'merged' ? 'merge' : null, from, merged: status === 'merged' ? end : null,
      at: [from - 0.05, (from + end) / 2, end], owner: people[index % people.length], others: index % 4 === 0 ? 2 : 0,
    });
  });
}

function mainOf(branches, days) {
  const commits = [
    ...MAIN_ONLY.map(([title, at], index) => ({title, at, branch: null, hash: hashOf(index + 1), author: 'Priya Nair'})),
    ...branches.filter((item) => item.merged_at && item.how !== 'other').map((item) => ({
      title: item.how === 'squash' ? item.summary : `Merge branch '${item.name}'`,
      at: (NOW - Date.parse(item.merged_at)) / DAY, branch: item.id, hash: item.merge, author: item.owner,
    })),
  ].filter((commit) => commit.at <= days).sort((a, b) => a.at - b.at);
  return {
    id: 'main', name: 'main', recorded: true, prompts: days >= 15 ? 2 : 0, summary: 'Small fixes made directly on the main branch.',
    // Always from the last 30 days, like main's own page, whatever the period.
    highlights: [{id: 'h-main-1', number: 1, title: 'People are warned before an album is deleted', at: ago(14.25)}],
    commits: commits.map((commit) => ({...commit, short: commit.hash.slice(0, 7), at: ago(commit.at)})),
    total: commits.length,
  };
}

export function sampleRepo(days = 30, state = '') {
  const since = ago(days);
  let branches = BRANCHES;
  if (state === 'many') branches = [...BRANCHES, ...many(135).map((item) => ({...item, drawn: false}))];
  if (state === 'one') branches = BRANCHES.slice(0, 1);
  if (['only-main', 'empty'].includes(state)) branches = [];
  branches = branches.filter((item) => item.current || item.ended_at >= since);
  if (state === 'unrecorded') {
    branches = branches.filter((item) => item.status !== 'deleted' && item.how !== 'squash').map((item) => ({...item, recorded: false, shared: false, shared_by: null, prompts: 0, highlights: [], summary: null}));
  }
  const main = mainOf(branches, days);
  if (state === 'unrecorded') Object.assign(main, {recorded: false, prompts: 0, summary: null, highlights: []});
  if (state === 'empty') Object.assign(main, {commits: [], prompts: 0, highlights: days < 14 ? main.highlights : [], total: 0});
  const releases = [['v2.3.0', 0.95], ['v2.2.1', 9], ['v2.2.0', 9.4], ['v2.1.0', 27]].map(([name, at]) => ({name, at: ago(at)}));
  return {
    version: 1, generated_at: ago(0), repo: {name: 'photo-album', recorded: state !== 'unrecorded', shallow: state === 'shallow'}, days, since,
    start: branches[0]?.id ?? null,
    remote: state !== 'only-main', fetched_at: ['unrecorded', 'only-main'].includes(state) ? null : ago(2.1),
    main: state === 'no-main' ? null : main,
    releases: ['empty', 'no-main'].includes(state) ? [] : releases.filter((item) => item.at >= since),
    branches: state === 'no-main'
      ? branches.filter((item) => item.status !== 'merged').map((item) => ({...item, from: null}))
      : branches,
    older: 38,
  };
}

/** A branch git knows and nothing more, for the branches that have no sample of their own. */
function gitOnly(item, isMain) {
  const points = isMain ? item.commits : item.points.map((at, index) => ({at, title: `Step ${index + 1} of ${item.name}`, hash: hashOf(index + 5), author: item.owner}));
  const commits = [...points].sort((a, b) => a.at.localeCompare(b.at));
  return {
    version: 2, generated_at: ago(0), repo: {name: 'photo-album'},
    branch: {
      name: item.name, base: isMain ? null : 'main', owner: item.owner ?? null, recorded: false, recovered: false,
      since: isMain ? ago(30) : null, started_at: commits[0]?.at ?? null, ended_at: commits.at(-1)?.at ?? null,
    },
    summary: null, intent: null, highlights: [], turns: [], outside: [],
    commits: commits.map(({hash, title, author, at}) => ({hash, short: hash.slice(0, 7), title, body: '', author, at, added: 0, removed: 0, files: [], turns: []})),
  };
}

// What was asked, answered and changed for each highlight: [reason, prompt, reply, file].
const STORIES = {
  'Albums can have more than one owner': ['Two people planning one trip kept sending each other photos to add.', 'My sister and I want to fill the same album. How should that work?', 'An album now holds a list of owners instead of one. Every owner can add photos.', 'src/albums/owners.js'],
  'Paused over who may delete a photo': ['Letting everyone delete felt risky, and asking every time felt slow. Nobody has decided yet.', 'Who should be allowed to delete a photo someone else added?', 'There are two fair answers: only the person who added it, or any owner. I stopped here so you can choose.', 'docs/deleting.md'],
  'Read the direction the camera saved': ['The camera already notes which way up it was held. The app ignored that note.', 'Photos from my phone lie on their side. Why?', 'The camera saves the direction beside the photo. The app now reads it and turns the photo to match.', 'src/photos/direction.js'],
  'Fixed old photos too': ['Fixing only new uploads would have left years of sideways photos behind.', 'Does this help the photos that are already there?', 'Not yet. I added a job that turns old photos once and skips the ones already right.', 'src/jobs/turn-old-photos.js'],
  'Looked up names in one place': ['Three parts of the app each searched in their own way, and the slowest one decided the speed.', 'Search takes four seconds. Find out where the time goes.', 'Most of it is three separate lookups. They now share one list of names.', 'src/search/names.js'],
  'Search as you type': ['Once an answer took a tenth of a second, waiting for Enter no longer made sense.', 'Can it show results while I am still typing?', 'Yes. It waits for a short pause in typing, then shows the first ten matches.', 'src/search/box.jsx'],
  'Too slow to use on a phone': ['Sorting 200 photos took over a minute, and the phone grew warm.', 'Try grouping photos by the faces in them, on the phone itself.', 'It works, but 200 photos took 70 seconds on a two-year-old phone. I would not ship this.', 'src/spike/faces.js'],
  'People are warned before an album is deleted': ['Someone lost an album with one tap, and nothing had asked them first.', 'Ask before deleting an album, and say how many photos go with it.', 'Deleting an album now asks first and names the number of photos.', 'src/albums/delete.jsx'],
};
const SMALL_TALK = ['Run the tests again and tell me what fails.', 'Show me what has changed so far.', 'Does this still work on an old phone?', 'Make that simpler. There are too many steps.', 'Name these better, I had to read them twice.', 'Good. Commit this.'];

/** The page data of a branch recorded here, invented to agree with what the repo page says of it. */
function recordedBranch(item, isMain) {
  const page = gitOnly(item, isMain);
  const [first, last] = [page.commits[0].at, page.commits.at(-1).at].map(Date.parse);
  const total = item.prompts;
  const turns = [...Array(total)].map((_, index) => {
    const at = first - 3_600_000 + ((last - first) * index) / Math.max(1, total - 1);
    return {
      id: `turn-${index + 1}`, number: index + 1, state: 'done', session: `session-${Math.floor(index / 8) + 1}`, source: 'recorded',
      prompt: SMALL_TALK[index % SMALL_TALK.length], reply: 'Done.',
      started_at: new Date(at).toISOString(), ended_at: new Date(at + 240_000).toISOString(),
      tools: {Read: 2}, subagents: [], tests: [], files: [], commits: [], label: 'discussion', under: null, model: null, tokens: null, shared: false,
    };
  });
  const highlights = item.highlights.map(({id, title}, index) => {
    const turn = turns[Math.floor((index * total) / item.highlights.length)];
    const [reason, prompt, reply, path] = STORIES[title];
    Object.assign(turn, {prompt, reply, label: null, tools: {Read: 4, Edit: 1}, files: [{
      path, old_path: null, status: 'added', added: 2, removed: 0, omitted: null, credit: 'agent', diff: `@@ -0,0 +1,2 @@\n+// ${title}\n+// Invented for the sample.\n`,
    }]});
    const covered = [turn, turns[turn.number]].filter((one) => one && !one.files.length === (one !== turn));
    return {id, title, reason, turns: covered.map((one) => one.id), signals: [], main: {turn: turn.id, path}, pinned: false, gone: 0, edited: []};
  });
  // Each commit goes to the last change made before it.
  for (const commit of page.commits) {
    const turn = turns.filter((one) => one.files.length && one.started_at < commit.at).at(-1);
    if (!turn) continue;
    turn.commits.push(commit.hash);
    Object.assign(commit, {turns: [turn.id], files: turn.commits.length === 1 ? turn.files : [], added: turn.commits.length === 1 ? 2 : 0});
  }
  return {
    ...page,
    branch: {...page.branch, recorded: true},
    writing: item.summary ? {state: 'current', written_at: page.commits.at(-1).at, covered: total, of: total} : {state: 'none', of: total},
    summary: item.summary, highlights, turns,
  };
}

/** The page data of a branch known only from git and a teammate's shared file. */
function sharedBranch(item) {
  const page = gitOnly(item, false);
  const hashes = page.commits.map((commit) => commit.hash);
  return {
    ...page,
    branch: {...page.branch, shared: {by: 'Mei Tan', at: ago(0.3), committed: true, used: true, prompts: 14, tests: {passed: 41, failed: 1}}},
    writing: {state: 'shared'},
    summary: SHARED.summary,
    intent: SHARED.intent.map((text) => ({text, turns: []})),
    highlights: SHARED.highlights.map((highlight, index) => ({
      ...highlight, turns: [], signals: [], main: null, commits: highlight.commits.map((place) => hashes[place]),
      started_at: ago([3.35, 2.6, 1.95][index]), ended_at: ago([3.2, 2.5, 0.4][index]),
    })),
  };
}

async function sampleBranch(id, state) {
  if (id === BRANCHES[0].id) {
    // Node wants the file's type named, and Vite's dev server refuses it.
    const file = import.meta.env ? import('./sample-data.json') : import(/* @vite-ignore */ './sample-data.json', {with: {type: 'json'}});
    return (await file).default;
  }
  const {main, branches} = sampleRepo(365, state);
  const found = id === 'main' ? main : branches.find((item) => item.id === id);
  if (!found) throw new LoadError(`There is no branch called ${id} here.`, 404);
  if (found.recorded && found.prompts) return recordedBranch(found, id === 'main');
  if (found.shared) return sharedBranch(found);
  return gitOnly(found, id === 'main');
}

const wait = (ms, signal) => new Promise((resolve, reject) => {
  const timer = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => {
    clearTimeout(timer);
    reject(new DOMException('Stopped', 'AbortError'));
  });
});

/** Stands in for the server, and takes about as long. */
export async function loadSample(url, signal, state = '') {
  const {pathname, searchParams} = new URL(url, 'http://sample/');
  await wait(state === 'loading' ? 1e9 : 300, signal);
  if (state === 'error') throw new LoadError('Git could not read this repo.', 500);
  return pathname === '/repo.json' ? sampleRepo(Number(searchParams.get('days')), state) : sampleBranch(searchParams.get('id'), state);
}
