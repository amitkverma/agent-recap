import {useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Heading} from '@astryxdesign/core/Heading';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {VisuallyHidden} from '@astryxdesign/core/VisuallyHidden';
import {VStack} from '@astryxdesign/core/VStack';
import {BranchPage} from './BranchPage.jsx';
import {HighlightPage} from './HighlightPage.jsx';
import {PromptPage} from './PromptPage.jsx';
import {Timeline} from './Timeline.jsx';
import {buildArchive, dataProblem} from './lib/archive.js';
import {BRANCH_HREF, highlightHref, parseRoute, promptHref} from './lib/route.js';
import {stepSelection} from './lib/timeline.js';

const DATA = './data.json';

const NOT_FOUND = {
  prompt: {
    title: 'This prompt is not in the recap',
    detail: 'It may belong to another branch, be older than the period shown, or have been deleted.',
  },
  highlight: {
    title: 'This highlight is not in the recap',
    detail: 'It may belong to another branch, have been rewritten, or have no prompts left on this page.',
  },
  unknown: {title: 'There is no page at this link', detail: 'The link may be incomplete.'},
};

function Notice({title, detail, children}) {
  return (
    <VStack gap={3} maxWidth="60ch">
      <Heading level={1} id="page-title" tabIndex={-1}>{title}</Heading>
      <Text color="secondary" display="block">{detail}</Text>
      {children}
    </VStack>
  );
}

function ArchiveScreen({archive}) {
  const {turns, highlights} = archive;
  const [hash, setHash] = useState(window.location.hash);
  const [lastSelected, setLastSelected] = useState(Math.max(0, turns.length - 1));
  const [open, setOpen] = useState(() => new Set());
  const [cards, setCards] = useState(false);
  const route = useMemo(() => parseRoute(hash), [hash]);
  const turn = route.page === 'prompt' ? archive.turnById.get(route.id) : undefined;
  const selected = turn ? turn.index : lastSelected;
  const highlight = route.page === 'highlight' ? archive.highlightById.get(route.id) : undefined;
  const [lastHighlight, setLastHighlight] = useState(0);
  // What the timeline keeps in sight: the last point or bar chosen.
  const [inView, setInView] = useState(`point-${selected}`);
  const wasOnHighlight = useRef(false);
  // Where focus goes once the next page is drawn. Null means the usual place.
  const focusNext = useRef(null);
  const branchScroll = useRef(0);
  const isFirstDraw = useRef(true);

  const toggle = useCallback((key, isOpen) => setOpen((previous) => {
    const next = new Set(previous);
    if (isOpen) next.add(key);
    else next.delete(key);
    return next;
  }), []);

  const reveal = useCallback((keys) => {
    setOpen((previous) => new Set([...previous, ...keys]));
    // Clicking the link of the page already open changes no address, so go there by hand.
    if (window.location.hash === `#/${keys[0]}`) goToRow(keys[0]);
  }, []);

  useEffect(() => {
    window.history.scrollRestoration = 'manual';
    const onHashChange = () => {
      if (document.querySelector('[data-page="branch"]')) branchScroll.current = window.scrollY;
      setHash(window.location.hash);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  useLayoutEffect(() => {
    if (turn) {
      setLastSelected(turn.index);
      setInView(`point-${turn.index}`);
      if (turn.highlight) setLastHighlight(turn.highlight.index);
    }
    if (highlight) {
      setLastSelected(highlight.turns[0].index);
      setLastHighlight(highlight.index);
      setInView(`span-${highlight.index}`);
    }
    if (route.target) toggle(route.target, true);
  }, [route, turn, highlight, toggle]);

  useEffect(() => {
    const isFirst = isFirstDraw.current;
    isFirstDraw.current = false;
    const wanted = focusNext.current;
    focusNext.current = null;
    const cameFromHighlight = wasOnHighlight.current;
    wasOnHighlight.current = Boolean(highlight);
    if (route.target) {
      goToRow(route.target);
      return;
    }
    if (isFirst) return;
    window.scrollTo(0, route.page === 'branch' ? branchScroll.current : 0);
    if (wanted === 'keep' && document.activeElement !== document.body) return;
    const back = cameFromHighlight ? `span-${lastHighlight}` : `point-${selected}`;
    const place = document.getElementById(wanted || (route.page === 'branch' ? back : 'page-title')) || document.getElementById('page-title');
    place?.focus({preventScroll: true});
    // Only a change of page moves focus. `selected` and `lastHighlight` are read, not watched.
  }, [route]);

  const select = useCallback((index, moveFocus = false) => {
    if (turn) {
      focusNext.current = moveFocus ? `point-${index}` : 'keep';
      if (index !== turn.index) window.location.replace(promptHref(turns[index].id));
      else focusNext.current = null;
    } else {
      setLastSelected(index);
      setInView(`point-${index}`);
    }
    if (moveFocus) document.getElementById(`point-${index}`)?.focus({preventScroll: true});
  }, [turn, turns]);

  /** Opens another highlight from a highlight's page. Elsewhere it only moves along the bars. */
  const selectHighlight = useCallback((index, moveFocus = false) => {
    if (highlight && index !== highlight.index) {
      focusNext.current = moveFocus ? `span-${index}` : 'keep';
      window.location.replace(highlightHref(highlights[index].id));
    }
    setLastHighlight(index);
    setInView(`span-${index}`);
    if (moveFocus) document.getElementById(`span-${index}`)?.focus({preventScroll: true});
  }, [highlight, highlights]);

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.key === 'Escape') {
        if (cards) setCards(false);
        else if (route.page !== 'branch') window.location.hash = BRANCH_HREF;
        return;
      }
      // Diffs scroll sideways with the same keys.
      if (event.target.closest?.('[data-scrolls]')) return;
      const inTimeline = event.target.closest?.('.timeline');
      if (!inTimeline && !event.key.startsWith('Arrow')) return;
      // On a highlight's page the arrows move between highlights, unless a prompt's point has focus.
      const onHighlights = event.target.closest?.('[data-highlight]')
        || (highlight && !event.target.closest?.('.point'));
      const next = onHighlights
        ? stepSelection(event.key, lastHighlight, highlights.length)
        : stepSelection(event.key, selected, turns.length);
      if (next == null) return;
      event.preventDefault();
      if (onHighlights) selectHighlight(next, true);
      else select(next, true);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [cards, route, selected, select, turns.length, highlight, highlights.length, lastHighlight, selectHighlight]);

  useEffect(() => {
    const name = turn ? `Prompt ${turn.number}` : highlight?.title;
    document.title = name ? `${name} · ${archive.branch.name}` : `${archive.branch.name} · Agent Recap`;
  }, [turn, highlight, archive]);

  let page;
  if (turn) {
    page = <PromptPage archive={archive} turn={turn} onStep={() => { focusNext.current = 'keep'; }} />;
  } else if (highlight) {
    page = (
      <HighlightPage
        archive={archive}
        highlight={highlight}
        isOldLink={highlight.id !== route.id}
        onStep={() => { focusNext.current = 'keep'; }}
      />
    );
  } else if (route.page === 'branch') {
    const missing = route.target && !archive.story.some((event) => event.key === route.target);
    page = <BranchPage archive={archive} open={open} onToggle={toggle} onReveal={reveal} missingTarget={missing} />;
  } else {
    page = (
      <Notice
        {...(NOT_FOUND[route.page] || NOT_FOUND.unknown)}
      >
        <Link isStandalone href={BRANCH_HREF}>Go to {archive.branch.name}</Link>
      </Notice>
    );
  }

  return (
    <AppShell height="auto" variant="section" contentPadding={0}>
      <section className="app">
        <section className="page" data-page={route.page}>{page}</section>
        <VisuallyHidden as="div" role="status">
          {turn ? `Prompt ${turn.number} of ${turns.length}` : highlight ? `Highlight ${highlight.number} of ${highlights.length}: ${highlight.title}` : ''}
        </VisuallyHidden>
        {turns.length ? (
          <Timeline
            archive={archive}
            selected={selected}
            highlight={highlight}
            lastHighlight={lastHighlight}
            inView={inView}
            isOpenPage={Boolean(turn)}
            cards={cards}
            onCards={setCards}
            onSelect={select}
            onSelectHighlight={selectHighlight}
            onReveal={reveal}
          />
        ) : null}
      </section>
    </AppShell>
  );
}

function goToRow(key) {
  // Rows open first, then are measured.
  requestAnimationFrame(() => {
    const row = document.getElementById(key);
    row?.scrollIntoView({block: 'start'});
    row?.querySelector('button')?.focus({preventScroll: true});
  });
}

async function loadData(signal) {
  const response = await fetch(DATA, {cache: 'no-store', signal});
  // Vite answers a missing file with the page itself.
  const isMissing = !response.ok || response.headers.get('content-type')?.includes('text/html');
  if (isMissing && import.meta.env.DEV) return (await import('./sample-data.json')).default;
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  return response.json();
}

export default function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal).then(setData, (reason) => {
      if (reason.name !== 'AbortError') setError(reason);
    });
    return () => controller.abort();
  }, []);

  const problem = error
    ? {title: "The recap data couldn't be loaded", detail: `Run /agent-recap again to rebuild it. (${error.message})`}
    : data && dataProblem(data);
  const archive = useMemo(() => (data && !problem ? buildArchive(data) : null), [data]);

  if (archive) return <ArchiveScreen archive={archive} />;
  return (
    <AppShell height="auto" variant="section" contentPadding={5}>
      {problem ? <Notice {...problem} /> : <Text color="secondary">Loading the recap…</Text>}
    </AppShell>
  );
}
