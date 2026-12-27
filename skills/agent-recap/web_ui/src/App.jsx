import {useEffect, useMemo, useReducer, useRef, useState} from 'react';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Button} from '@astryxdesign/core/Button';
import {HStack} from '@astryxdesign/core/HStack';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {BranchScreen} from './BranchScreen.jsx';
import {Header, isHelpOpen} from './Help.jsx';
import {Notice, PathBar} from './parts.jsx';
import {RepoPage} from './RepoPage.jsx';
import {buildArchive, dataProblem} from './lib/archive.js';
import {branchUrl, createLoader, loadJson, repoUrl} from './lib/load.js';
import {buildRepo, firstHref, repoProblem} from './lib/repo.js';
import {parseRoute, REPO_HREF} from './lib/route.js';
import {isBranchPage} from './lib/steps.js';
import {readView, writeView} from './lib/view.js';

const VIEW_KEY = 'agent-recap-view';

// A reload is how the page is brought up to date, so it must not undo what was chosen.
function savedView() {
  try {
    return readView(window.sessionStorage.getItem(VIEW_KEY));
  } catch {
    return readView(null);
  }
}

function saveView(view) {
  try {
    window.sessionStorage.setItem(VIEW_KEY, writeView(view));
  } catch {
    // Storage can be turned off. The choices then last until a reload.
  }
}

async function load(url, signal) {
  if (import.meta.env.DEV) {
    // Vite answers a missing file with the page itself. Then there is no real data in public/.
    const response = await fetch(url, {signal, cache: 'no-store'});
    if (response.headers.get('content-type')?.includes('text/html')) {
      const {loadSample} = await import('./sample-repo.js');
      return loadSample(url, signal, new URLSearchParams(window.location.search).get('sample'));
    }
  }
  return loadJson(url, {signal});
}

/** What `url` answered, as {data}, {error} or neither while it loads. Data is kept until a reload. */
function useAnswer(loader, url) {
  const [, redraw] = useReducer((times) => times + 1, 0);
  const [attempt, again] = useReducer((times) => times + 1, 0);
  useEffect(() => (url ? loader.open(url, redraw) : undefined), [loader, url, attempt]);
  const retry = () => {
    loader.forget(url);
    again();
  };
  return {...(url && loader.get(url)), retry};
}

/** A page with no branch or repo to draw: one is loading, can't be shown, or was never there. */
function NoticeScreen({name, isArrival, isBusy = false, bar = null, ...notice}) {
  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'Escape' && !event.defaultPrevented && !isHelpOpen()) window.location.hash = REPO_HREF;
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);
  useEffect(() => {
    document.title = `${name} · Agent Recap`;
    if (!isArrival) return;
    window.scrollTo(0, 0);
    document.getElementById('page-title')?.focus({preventScroll: true});
  }, [name, isArrival, isBusy]);

  return (
    <AppShell height="auto" variant="section" contentPadding={0}>
      {bar}
      <section className="page" aria-busy={isBusy}><Notice {...notice} /></section>
    </AppShell>
  );
}

function branchProblem({data, error}) {
  if (data) return dataProblem(data);
  return error ? {title: "This branch couldn't be opened", detail: error.message} : null;
}

export default function App() {
  return (
    <>
      <Header />
      <Pages />
    </>
  );
}

function Pages() {
  const [hash, setHash] = useState(window.location.hash);
  const route = useMemo(() => parseRoute(hash), [hash]);
  const [view] = useState(savedView);
  const [days, setDays] = useState(view.days);
  const [list, setList] = useState(view.list);
  const loader = useRef(null);
  loader.current ??= createLoader(load);
  // Where each page was left: how far down, what had focus, which rows were open.
  const places = useRef({repo: {scroll: view.scroll}, branches: new Map()});
  const isArrival = useRef(false);
  const last = useRef(route);

  const isRepo = route.page === 'repo';
  const repoAnswer = useAnswer(loader.current, isRepo ? repoUrl(days) : null);
  const branchAnswer = useAnswer(loader.current, route.branch ? branchUrl(route.branch) : null);
  const repoIssue = repoAnswer.data ? repoProblem(repoAnswer.data) : null;
  const branchIssue = route.branch ? branchProblem(branchAnswer) : null;
  const repo = useMemo(() => (repoAnswer.data && !repoIssue ? buildRepo(repoAnswer.data) : null), [repoAnswer.data]);
  const archive = useMemo(
    () => (branchAnswer.data && !branchIssue ? buildArchive(branchAnswer.data, route.branch) : null),
    [branchAnswer.data, route.branch],
  );
  // Opened with no link, it starts at what the branch must do. The repo's own page is `#/`.
  const start = repo && !hash ? firstHref(repo) : null;
  useEffect(() => {
    if (start) window.location.replace(start);
  }, [start]);
  const name = repo?.name || archive?.repo;
  const repoName = useRef('');
  if (name) repoName.current = name;

  const latest = useRef(null);
  latest.current = {days, list, isRepoShown: Boolean(isRepo && repo)};
  useEffect(() => {
    const onLeave = () => {
      const {isRepoShown, ...choices} = latest.current;
      saveView({...choices, scroll: isRepoShown ? window.scrollY : places.current.repo.scroll});
    };
    window.addEventListener('pagehide', onLeave);
    return () => window.removeEventListener('pagehide', onLeave);
  }, []);

  const placeOf = (branch) => {
    const {branches} = places.current;
    if (!branches.has(branch)) branches.set(branch, {});
    return branches.get(branch);
  };

  useEffect(() => {
    window.history.scrollRestoration = 'manual';
    window.history.replaceState({seen: true}, '');
    const onHashChange = () => {
      const left = last.current;
      const next = parseRoute(window.location.hash);
      if (left.page === 'repo') {
        places.current.repo = {scroll: window.scrollY, focus: document.activeElement?.id};
      } else if (isBranchPage(left.page)) {
        placeOf(left.branch).scroll = window.scrollY;
      }
      if (left.branch) places.current.repo.branch = left.branch;
      // Going back to a branch keeps its place. Opening it again from the repo starts at the top.
      const isBack = Boolean(window.history.state?.seen);
      if (next.branch && next.branch !== left.branch && !isBack) places.current.branches.delete(next.branch);
      window.history.replaceState({seen: true}, '');
      isArrival.current = true;
      last.current = next;
      setHash(window.location.hash);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  if (isRepo) {
    return (
      <RepoPage
        repo={start ? null : repo}
        name={repoName.current}
        days={days}
        onDays={setDays}
        problem={repoIssue || (repoAnswer.error && {title: "The repo couldn't be read", detail: repoAnswer.error.message})}
        onRetry={repoIssue ? null : repoAnswer.retry}
        list={list}
        onList={(change) => setList((previous) => ({...previous, ...change}))}
        place={places.current.repo}
        isArrival={isArrival.current}
      />
    );
  }
  if (archive) {
    return (
      <BranchScreen
        key={route.branch}
        archive={archive}
        route={route}
        isArrival={isArrival.current}
        memory={placeOf(route.branch)}
      />
    );
  }
  const wayOut = <Link isStandalone href={REPO_HREF}>See all branches</Link>;
  if (!route.branch) {
    return (
      <NoticeScreen
        name="Page not found"
        isArrival={isArrival.current}
        title="There is no page at this link"
        detail="The link may be incomplete, or from an older version."
      >
        <Text>{wayOut}</Text>
      </NoticeScreen>
    );
  }
  // An ID can end in the hash of a merge, which is no part of the name.
  const branchName = route.branch.replace(/~[^~]*$/, '');
  return (
    <NoticeScreen
      key={route.branch}
      name={branchName}
      isArrival={isArrival.current}
      isBusy={!branchIssue}
      bar={<PathBar repo={repoName.current} trail={[{label: branchName}]} />}
      title={branchIssue ? branchIssue.title : branchName}
      detail={branchIssue ? branchIssue.detail : <span role="status">Loading this branch…</span>}
    >
      {branchIssue ? (
        <HStack gap={4} align="center" wrap="wrap">
          {branchAnswer.data ? null : <Button size="sm" label="Try again" onClick={() => {
            // The button goes away, so focus goes to the title of whatever comes next.
            isArrival.current = true;
            branchAnswer.retry();
          }} />}
          {wayOut}
        </HStack>
      ) : null}
    </NoticeScreen>
  );
}
