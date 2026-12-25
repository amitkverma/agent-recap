import {useCallback, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Link} from '@astryxdesign/core/Link';
import {VisuallyHidden} from '@astryxdesign/core/VisuallyHidden';
import {BranchPage} from './BranchPage.jsx';
import {isHelpOpen} from './Help.jsx';
import {HighlightPage} from './HighlightPage.jsx';
import {Notice, Path} from './parts.jsx';
import {PromptPage} from './PromptPage.jsx';
import {SharedHighlightPage} from './SharedHighlightPage.jsx';
import {HighlightStrip, Timeline} from './Timeline.jsx';
import {REPO_HREF} from './lib/route.js';
import {isHighlightStrip, notFoundText} from './lib/shared.js';
import {stepSelection} from './lib/timeline.js';

/**
 * One branch and the pages under it. `isArrival` is false only when the page was opened here, and
 * `memory` keeps the branch's open rows and place for coming back.
 */
export function BranchScreen({archive, route, isArrival, memory}) {
  const {turns, highlights} = archive;
  const [lastSelected, setLastSelected] = useState(Math.max(0, turns.length - 1));
  const [open, setOpen] = useState(() => new Set(memory.open));
  const [cards, setCards] = useState(false);
  const turn = route.page === 'prompt' ? archive.turnById.get(route.id) : undefined;
  const selected = turn ? turn.index : lastSelected;
  const highlight = route.page === 'highlight' ? archive.highlightById.get(route.id) : undefined;
  const isStrip = isHighlightStrip(archive, highlight);
  const [lastHighlight, setLastHighlight] = useState(0);
  // What the timeline keeps in sight: the last point or bar chosen.
  const [inView, setInView] = useState(`point-${selected}`);
  const wasOnHighlight = useRef(false);
  // Where focus goes once the next page is drawn. Null means the usual place.
  const focusNext = useRef(isArrival ? 'page-title' : null);
  const isFirstDraw = useRef(!isArrival);

  const toggle = useCallback((key, isOpen) => setOpen((previous) => {
    const next = new Set(previous);
    if (isOpen) next.add(key);
    else next.delete(key);
    return next;
  }), []);

  const reveal = useCallback((keys) => {
    setOpen((previous) => new Set([...previous, ...keys]));
    // Clicking the link of the page already open changes no address, so go there by hand.
    if (window.location.hash === `${archive.href}/${keys[0]}`) goToRow(keys[0]);
  }, [archive]);

  useEffect(() => {
    memory.open = open;
  }, [open, memory]);

  useLayoutEffect(() => {
    if (turn) {
      setLastSelected(turn.index);
      setInView(`point-${turn.index}`);
      if (turn.highlight) setLastHighlight(turn.highlight.index);
    }
    if (highlight) {
      // A shared highlight has no prompts to select.
      if (highlight.turns.length) setLastSelected(highlight.turns[0].index);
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
    window.scrollTo(0, route.page === 'branch' ? memory.scroll || 0 : 0);
    if (wanted === 'keep' && document.activeElement !== document.body) return;
    const back = cameFromHighlight ? `span-${lastHighlight}` : `point-${selected}`;
    const place = document.getElementById(wanted || (route.page === 'branch' ? back : 'page-title')) || document.getElementById('page-title');
    place?.focus({preventScroll: true});
    // Only a change of page moves focus. `selected` and `lastHighlight` are read, not watched.
  }, [route]);

  const select = useCallback((index, moveFocus = false) => {
    if (turn) {
      focusNext.current = moveFocus ? `point-${index}` : 'keep';
      if (index !== turn.index) window.location.replace(turns[index].href);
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
      window.location.replace(highlights[index].href);
    }
    setLastHighlight(index);
    setInView(`span-${index}`);
    if (moveFocus) document.getElementById(`span-${index}`)?.focus({preventScroll: true});
  }, [highlight, highlights]);

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.defaultPrevented || isHelpOpen() || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.key === 'Escape') {
        if (cards) setCards(false);
        else window.location.hash = route.page === 'branch' ? REPO_HREF : archive.href;
        return;
      }
      // Diffs scroll sideways with the same keys.
      if (event.target.closest?.('[data-scrolls]')) return;
      const inTimeline = event.target.closest?.('.timeline');
      if (!inTimeline && !event.key.startsWith('Arrow')) return;
      // On a highlight's page, or where there are only highlights, the arrows move between highlights, unless a prompt's point has focus.
      const onHighlights = isStrip || event.target.closest?.('[data-highlight]')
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
  }, [cards, route, selected, select, turns.length, highlight, highlights.length, lastHighlight, selectHighlight, isStrip]);

  useEffect(() => {
    const name = turn ? `Prompt ${turn.number}` : highlight?.title;
    document.title = name ? `${name} · ${archive.branch.name}` : `${archive.branch.name} · Agent Recap`;
  }, [turn, highlight, archive]);

  let page;
  if (turn) {
    page = <PromptPage archive={archive} turn={turn} onStep={() => { focusNext.current = 'keep'; }} />;
  } else if (highlight && archive.isShared) {
    page = <SharedHighlightPage archive={archive} highlight={highlight} onStep={() => { focusNext.current = 'keep'; }} />;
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
        path={<Path repo={archive.repo} branch={{name: archive.branch.name, href: archive.href}}>Not found</Path>}
        {...notFoundText(archive, route.page)}
      >
        <Link isStandalone href={archive.href}>Go to {archive.branch.name}</Link>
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
        {isStrip ? (
          <HighlightStrip
            archive={archive}
            highlight={highlight}
            lastHighlight={lastHighlight}
            inView={inView}
            onSelectHighlight={selectHighlight}
          />
        ) : turns.length ? (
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
