import {useCallback, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Link} from '@astryxdesign/core/Link';
import {VisuallyHidden} from '@astryxdesign/core/VisuallyHidden';
import {BranchPage} from './BranchPage.jsx';
import {FilesPage} from './FilesPage.jsx';
import {isHelpOpen} from './Help.jsx';
import {HighlightPage} from './HighlightPage.jsx';
import {Notice, PathBar, useRemembered} from './parts.jsx';
import {PromptPage} from './PromptPage.jsx';
import {SharedHighlightPage} from './SharedHighlightPage.jsx';
import {HighlightStrip, Timeline} from './Timeline.jsx';
import {whereabouts} from './lib/path.js';
import {REPO_HREF} from './lib/route.js';
import {isHighlightStrip, notFoundText} from './lib/shared.js';
import {filesName} from './lib/story.js';
import {isBranchPage, stepAt} from './lib/steps.js';
import {stepSelection} from './lib/timeline.js';

/**
 * One branch and the pages under it. `isArrival` is false only when the page was opened here, and
 * `memory` keeps the branch's open rows and place for coming back.
 */
export function BranchScreen({archive, route, isArrival, memory}) {
  const {turns, highlights} = archive;
  const [lastSelected, setLastSelected] = useState(Math.max(0, turns.length - 1));
  const [open, setOpen] = useState(() => new Set(memory.open));
  // One mark on the timeline can stand for several commits.
  const [revealed, setRevealed] = useState([]);
  const [cards, setCards] = useState(false);
  const [isSmall, resize] = useRemembered('agent-recap-timeline-small');
  const turn = route.page === 'prompt' ? archive.turnById.get(route.id) : undefined;
  const selected = turn ? turn.index : lastSelected;
  const highlight = route.page === 'highlight' ? archive.highlightById.get(route.id) : undefined;
  const isFiles = route.page === 'files' && archive.counts.files > 0;
  const step = stepAt(archive, route);
  const isStrip = isHighlightStrip(archive, highlight);
  const [lastHighlight, setLastHighlight] = useState(0);
  // What the timeline keeps in sight: the last point or bar chosen. The story starts at its first highlight.
  const [inView, setInView] = useState(`point-${isBranchPage(route.page) && highlights.length ? 0 : selected}`);
  const wasOnHighlight = useRef(false);
  const wasOnBranchPage = useRef(false);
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
    setRevealed(keys);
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
    // Coming back from a prompt or highlight keeps the place. Going from step to step starts at the top.
    const isBack = isBranchPage(route.page) && !wasOnBranchPage.current;
    wasOnBranchPage.current = isBranchPage(route.page);
    if (route.target) {
      goToRow(route.target);
      return;
    }
    if (isFirst) return;
    window.scrollTo(0, isBack ? memory.scroll || 0 : 0);
    if (wanted === 'keep' && document.activeElement !== document.body) return;
    const back = cameFromHighlight ? `span-${lastHighlight}` : `point-${selected}`;
    document.getElementById(wanted || (isBack ? back : 'page-title'))?.focus({preventScroll: true});
    // That place may not be there, or be in a minimized timeline.
    if (document.activeElement === document.body) document.getElementById('page-title')?.focus({preventScroll: true});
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

  const isKnown = Boolean(turn || highlight || isFiles || isBranchPage(route.page));
  const where = isKnown ? whereabouts(archive, {turn, highlight, step, isFiles}) : {trail: [{label: archive.branch.name, href: archive.href}, {label: 'Not found'}]};

  /** Opens a stop beside this one. Steps from one stop to the next replace each other, so Back leaves them all. */
  const walk = (stop) => {
    if (!stop) return;
    focusNext.current = 'keep';
    if (turn || highlight || isFiles) window.location.replace(stop.href);
    else window.location.hash = stop.href;
  };

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.defaultPrevented || isHelpOpen() || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.key === 'Escape') {
        if (cards && !isSmall) setCards(false);
        else window.location.hash = isBranchPage(route.page) ? REPO_HREF : archive.storyHref;
        return;
      }
      // Diffs scroll sideways with the same keys.
      if (event.target.closest?.('[data-scrolls]')) return;
      const inTimeline = event.target.closest?.('.timeline') && !event.target.closest('.last-step');
      if (!inTimeline) {
        const stop = {ArrowLeft: where.previous, ArrowRight: where.next}[event.key];
        if (!stop) return;
        event.preventDefault();
        walk(stop);
        return;
      }
      const onHighlights = isStrip || event.target.closest?.('[data-highlight]');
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
  });

  useEffect(() => {
    const name = turn ? `Prompt ${turn.number}` : isFiles ? filesName(archive.counts.files) : highlight?.title || step?.name;
    document.title = name ? `${name} · ${archive.branch.name}` : `${archive.branch.name} · Agent Recap`;
  }, [turn, highlight, step, isFiles, archive]);

  let page;
  if (turn) {
    page = <PromptPage archive={archive} turn={turn} />;
  } else if (highlight && archive.isShared) {
    page = <SharedHighlightPage archive={archive} highlight={highlight} />;
  } else if (highlight) {
    page = (
      <HighlightPage
        archive={archive}
        highlight={highlight}
        isOldLink={highlight.id !== route.id}
      />
    );
  } else if (isFiles) {
    page = <FilesPage archive={archive} onReveal={reveal} />;
  } else if (isBranchPage(route.page)) {
    const missing = route.target && !archive.story.some((event) => event.key === route.target);
    const linked = revealed.includes(route.target) ? revealed : [route.target];
    page = <BranchPage archive={archive} step={step} open={open} onToggle={toggle} linked={linked} missingTarget={missing} />;
  } else {
    page = (
      <Notice
        {...notFoundText(archive, route.page)}
      >
        <Link isStandalone href={archive.href}>Go to {archive.branch.name}</Link>
      </Notice>
    );
  }

  return (
    <AppShell height="auto" variant="section" contentPadding={0}>
      <section className="app">
        <PathBar repo={archive.repo} {...where} onStep={walk} />
        <section className="page" data-page={route.page}>{page}</section>
        <VisuallyHidden as="div" role="status">
          {turn ? `Prompt ${turn.number} of ${turns.length}` : highlight ? `Highlight ${highlight.number} of ${highlights.length}: ${highlight.title}` : step ? `${where.position}: ${step.name}` : ''}
        </VisuallyHidden>
        {isStrip ? (
          <HighlightStrip
            archive={archive}
            highlight={highlight}
            lastHighlight={lastHighlight}
            inView={inView}
            isSmall={isSmall}
            onSmall={resize}
            isFiles={isFiles}
            step={step}
          />
        ) : turns.length ? (
          <Timeline
            archive={archive}
            selected={selected}
            highlight={highlight}
            lastHighlight={lastHighlight}
            inView={inView}
            isSmall={isSmall}
            onSmall={resize}
            isFiles={isFiles}
            step={step}
            isOpenPage={Boolean(turn)}
            cards={cards}
            onCards={setCards}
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
