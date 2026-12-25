import {useEffect, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {HStack} from '@astryxdesign/core/HStack';
import {Text} from '@astryxdesign/core/Text';
import {Tooltip} from '@astryxdesign/core/Tooltip';
import {endText, totals, whereItWent} from './lib/archive.js';
import {count, formatDay, formatDays, formatMoment} from './lib/format.js';
import {turnsText} from './lib/highlights.js';
import {commitsText, sharedFacts} from './lib/shared.js';
import {oneLine} from './lib/text.js';
import {clip, filesName} from './lib/story.js';
import {buildSlots, pointKind} from './lib/timeline.js';
import {Changes} from './parts.jsx';

const LEGEND = {
  highlight: 'Highlight',
  failing: 'Highlight whose last test run failed',
  prompt: 'Prompt',
  interrupted: 'Stopped or ended early',
  commits: 'Commit',
};

const SLOT_WIDTH = 24;
const HERE_WIDTH = 84;

const between = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));

const isFailing = (highlight) => highlight.signals.some((signal) => signal.kind === 'tests_failing');

const describe = (turn) => [
  `Prompt ${turn.number}`,
  formatMoment(turn.started_at),
  endText(turn),
  turn.incomplete && 'Changes not fully recorded',
  oneLine(turn.prompt).slice(0, 200),
].filter(Boolean).join(' · ');

const describeHighlight = (highlight) => [
  `Highlight ${highlight.number}`,
  highlight.title,
  turnsText(highlight.turns),
  ...highlight.signals.map((signal) => signal.text),
].join(' · ');

/** What a highlight is, beside its bar or its point. */
const HighlightTip = ({highlight, isEnabled, children}) => (
  <Tooltip
    content={<><b>{highlight.number}. {highlight.title}</b><br />{[turnsText(highlight.turns), ...highlight.signals.map((signal) => signal.text)].join(' · ')}</>}
    isEnabled={isEnabled}
    delay={100}
    hasHoverIndication={false}
  >
    {children}
  </Tooltip>
);

/**
 * A highlight's bar over the prompts it covers, one piece per run of neighbours, with a
 * dashed line joining the pieces. Only the first piece takes the keyboard. `isThin` leaves the words to
 * the tooltip.
 */
function Span({highlight, isOpen, holdsPrompt, isTabStop, isThin, onHover}) {
  const {runs, number, title, index} = highlight;
  const text = describeHighlight(highlight);
  const state = `span${isOpen ? ' open' : ''}${holdsPrompt ? ' holds' : ''}`;
  return (
    <li className="pieces">
      {runs.length > 1 ? (
        <span className="join" style={{gridColumn: `${runs[0].from + 1} / ${runs.at(-1).to + 2}`}} />
      ) : null}
      {runs.map((run, piece) => (
        <HighlightTip key={run.from} highlight={highlight} isEnabled={isThin}>
          <a
            id={piece ? undefined : `span-${index}`}
            className={state}
            style={{gridColumn: `${run.from + 1} / ${run.to + 2}`}}
            href={highlight.href}
            data-highlight={index}
            aria-label={piece ? undefined : text}
            aria-hidden={piece ? true : undefined}
            aria-current={isOpen && !piece ? 'page' : undefined}
            tabIndex={isTabStop && !piece ? 0 : -1}
            onMouseEnter={isThin ? undefined : () => onHover(text)}
            onMouseLeave={isThin ? undefined : () => onHover('')}
            onFocus={isThin ? undefined : () => onHover(text)}
            onBlur={isThin ? undefined : () => onHover('')}
          >
            {isThin ? null : (
              <span className="span-label">
                <span className="span-number">{number}</span>
                <span className="span-title">{title}</span>
              </span>
            )}
          </a>
        </HighlightTip>
      ))}
    </li>
  );
}

/**
 * The numbered point where a highlight began, joined to its bar. The bar is the link for the keyboard and screen readers.
 */
function Milestone({highlight, isOpen}) {
  const {number, turns} = highlight;
  return (
    <li className="pieces" aria-hidden="true">
      <a
        className={`milestone${isOpen ? ' open' : ''}${isFailing(highlight) ? ' failing' : ''}`}
        style={{gridColumn: turns[0].index + 1}}
        href={highlight.href}
        tabIndex={-1}
      >
        <HighlightTip highlight={highlight} isEnabled><span className="milestone-point">{number}</span></HighlightTip>
      </a>
    </li>
  );
}

const SmallText = ({parts}) => <span className="preview"><b>Timeline</b> · {parts.filter(Boolean).join(', ')}</span>;

const stepText = (step) => (step ? `Step ${step.number} · ${step.name}` : 'Overview');

/** Leaves only the timeline's top row, or brings the rest back. */
const SizeButton = ({isSmall, onSmall}) => (
  <Button size="sm" label={isSmall ? 'Show timeline' : 'Minimize'} aria-expanded={!isSmall} onClick={() => onSmall(!isSmall)} />
);

/** The start of the line, always in sight: what to understand before the highlights. */
function Steps({archive, step}) {
  if (!archive.steps.length) return null;
  return (
    <ol className="first-steps" aria-label="Steps">
      {archive.steps.map((item) => (
        <li key={item.page}>
          <Tooltip content={`Step ${item.number}: ${item.name}`} delay={100} hasHoverIndication={false}>
            <a className={`last-step step${item === step ? ' open' : ''}`} href={item.href} aria-label={`Step ${item.number}: ${item.name}`} aria-current={item === step ? 'page' : undefined}>
              <span className="last-label"><span className="step-name">{item.name}</span><span className="step-short">{item.short}</span></span>
              <span className="last-point" />
              <span className="last-here">{item === step ? <span className="here-tag">You are here</span> : null}</span>
            </a>
          </Tooltip>
        </li>
      ))}
    </ol>
  );
}

/** The end of the line, always in sight: the page with every file the branch changed. */
function LastStep({archive, isOpen}) {
  const {files} = archive.counts;
  if (!files) return null;
  return (
    <Tooltip content={filesName(files)} delay={100} hasHoverIndication={false}>
      <a className={`last-step${isOpen ? ' open' : ''}`} href={archive.filesHref} aria-label={`Last step: ${filesName(files)}`} aria-current={isOpen ? 'page' : undefined}>
        <span className="last-label"><span className="last-name">{count(files, 'file')}<span className="last-more"> changed</span></span></span>
        <span className="last-point" />
        <span className="last-here">{isOpen ? <span className="here-tag">You are here</span> : null}</span>
      </a>
    </Tooltip>
  );
}

function useWidth(box) {
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const measure = () => setWidth(box.current.clientWidth);
    measure();
    const onResize = new ResizeObserver(measure);
    onResize.observe(box.current);
    return () => onResize.disconnect();
  }, []);
  return width;
}

/** The commits, or the outside changes, between two prompts. One mark however many there are. */
function Mark({kind, events, onHover, onReveal}) {
  if (!events.length) return null;
  const titles = events.map(({commit, change}) => commit
    ? commit.title || commit.short
    : `Changed between prompts, outside the session, ${count(change.files.length, 'file')}`);
  const name = kind === 'commits' ? count(events.length, 'commit') : 'Between prompts';
  const text = `${kind !== 'commits' ? '' : events.length > 1 ? `${name}: ` : 'Commit: '}${titles.join('; ')}`;
  return (
    <a
      className={`mark ${kind}`}
      href={events[0].href}
      aria-label={text}
      onClick={() => onReveal(events.map((event) => event.key))}
      onMouseEnter={() => onHover(text)}
      onMouseLeave={() => onHover('')}
    >
      <span className={`shape ${kind}`} />
      <span className="mark-name">{name}</span>
    </a>
  );
}

function Card({turn}) {
  const files = turn.files.map((file) => file.path.split('/').pop());
  return (
    <span className="prompt-card">
      <Text type="supporting">{turn.number} · {formatMoment(turn.started_at)}</Text>
      <span className="said">
        <span className="prompt"><b>You</b> <span className="clamp">{clip(turn.prompt, 200) || 'Empty prompt'}</span></span>
        <span className="reply"><b>Claude</b> <span className="clamp">{clip(turn.reply, 200) || 'No reply'}</span></span>
      </span>
      <Text type="supporting">
        {[endText(turn), turn.state === 'open' && 'In progress', turn.incomplete && files.length > 0 && 'Not fully recorded', whereItWent(turn)].filter(Boolean).join(' · ')}
      </Text>
      {files.length ? (
        <span className="card-files">
          <Text type="code">{files[0]}</Text>
          {files.length > 1 ? <Text type="supporting">+{files.length - 1} more</Text> : null}
          <Changes {...totals(turn.files)} />
        </span>
      ) : <Text type="supporting">{turn.incomplete ? 'Changes not fully recorded' : 'No file changes recorded'}</Text>}
    </span>
  );
}

/** Keeps the point or bar called `inView` in sight, and lets a plain mouse wheel move the timeline sideways. */
function useScroller(scroller, inView, cards) {
  useLayoutEffect(() => {
    const box = scroller.current;
    const showSelected = () => {
      const point = document.getElementById(inView);
      if (!point) return;
      const at = point.getBoundingClientRect();
      const frame = box.getBoundingClientRect();
      const margin = Math.min(64, frame.width / 4);
      if (at.left < frame.left + margin || at.right > frame.right - margin) {
        // A bar wider than the screen shows its start.
        box.scrollLeft += at.width > frame.width - margin * 2
          ? at.left - frame.left - margin
          : at.left + at.width / 2 - frame.left - frame.width / 2;
      }
    };
    showSelected();
    const onResize = new ResizeObserver(showSelected);
    onResize.observe(box);
    return () => onResize.disconnect();
  }, [inView, cards]);

  useEffect(() => {
    const box = scroller.current;
    // A plain mouse wheel only turns one way, so let it move the timeline sideways
    // until the end is reached, then hand the page back its scrolling.
    const onWheel = (event) => {
      if (event.deltaX || event.shiftKey || event.ctrlKey) return;
      const room = event.deltaY > 0 ? box.scrollWidth - box.clientWidth - box.scrollLeft : box.scrollLeft;
      if (room < 1) return;
      event.preventDefault();
      box.scrollLeft += event.deltaY * (event.deltaMode ? 16 : 1);
    };
    box.addEventListener('wheel', onWheel, {passive: false});
    return () => box.removeEventListener('wheel', onWheel);
  }, []);
}

/**
 * `highlight` is the one whose page is open. `lastHighlight` is the one Tab reaches, and
 * `inView` the ID of the point or bar to keep in sight.
 */
export function Timeline({archive, selected, highlight, lastHighlight, inView, isOpenPage, cards, onCards, onReveal, isSmall, onSmall, isFiles, step}) {
  const slots = useMemo(() => buildSlots(archive), [archive]);
  const [hovered, setHovered] = useState('');
  const scroller = useRef(null);
  const turn = archive.turns[selected];
  // Shared highlights cover none of these prompts.
  const highlights = archive.isShared ? [] : archive.highlights;
  const current = isFiles ? `Last step · ${filesName(archive.counts.files)}` : highlight
    ? `Highlight ${highlight.number} of ${highlights.length} · ${highlight.title}`
    : isOpenPage ? describe(turn) : `${stepText(step)} · Select a point to open it`;

  const hasEnd = slots.length > archive.turns.length;
  const width = useWidth(scroller);
  // As the stylesheet lays the track out: 16 pixels at each side, and columns that share the rest.
  const column = Math.max(SLOT_WIDTH, (width - 32 - (hasEnd ? SLOT_WIDTH : 0)) / archive.turns.length);
  const total = column * archive.turns.length + (hasEnd ? SLOT_WIDTH : 0);
  const here = highlight ? highlight.turns[0].index : isOpenPage ? selected : -1;
  // The tag takes the place of a date it would touch.
  const isUnderTag = (index) => here >= 0 && Math.abs(index - here) * column < 62;

  const kinds = useMemo(() => {
    const present = new Set(archive.turns.map(pointKind));
    if (highlights.length) present.add('highlight');
    if (archive.commits.length) present.add('commits');
    if (highlights.some(isFailing)) present.add('failing');
    return Object.keys(LEGEND).filter((kind) => present.has(kind));
  }, [archive]);

  useScroller(scroller, inView, cards);

  return (
    <nav className={`timeline ${cards ? 'cards' : 'points'}${isSmall ? ' small' : ''}`} aria-label="Timeline of prompts">
      <HStack gap={2} align="center" className="controls">
        {isSmall ? <SmallText parts={[highlights.length && count(highlights.length, 'highlight'), count(archive.turns.length, 'prompt')]} /> : hovered || cards ? <span className="preview">{hovered || current}</span> : (
          <ul className="legend">
            {kinds.map((kind) => <li key={kind}><span className={`shape ${kind}`} />{LEGEND[kind]}</li>)}
          </ul>
        )}
        <HStack gap={2} align="center" wrap="wrap" className="toggles">
          {isSmall ? null : <Button size="sm" label={cards ? 'Zoom out' : 'Zoom in to every prompt'} aria-expanded={cards} onClick={() => onCards(!cards)} />}
          <SizeButton isSmall={isSmall} onSmall={onSmall} />
        </HStack>
      </HStack>
      <div className="steps-line" hidden={isSmall}>
      <Steps archive={archive} step={step} />
      <section className="scroller" ref={scroller}>
        <section className="track" style={{'--turns': archive.turns.length, '--end': hasEnd ? '24px' : '0px'}}>
          {highlights.length ? (
            <ol className="spans" aria-label="Highlights">
              {highlights.map((item) => (
                <Span
                  key={item.id}
                  highlight={item}
                  isOpen={item === highlight}
                  holdsPrompt={isOpenPage && turn.highlight === item}
                  isTabStop={item.index === lastHighlight}
                  isThin={!cards}
                  onHover={setHovered}
                />
              ))}
              {cards ? null : highlights.map((item) => (
                <Milestone key={item.id} highlight={item} isOpen={item === highlight} />
              ))}
            </ol>
          ) : null}
          <ol className="slots" aria-label="Prompts">
            {slots.map((slot, index) => (
              <li
                key={slot.turn?.id ?? 'end'}
                className={`slot${slot.turn ? '' : ' end'}${slot.turn?.highlight ? ' held' : ''}${slot.turn && slot.turn.highlight === highlight && highlight ? ' lit' : ''}`}
                style={{gridColumn: index + 1}}
              >
                {slot.commits.length || (cards && slot.outside.length) ? (
                  <span className="marks">
                    <Mark kind="commits" events={slot.commits} onHover={setHovered} onReveal={onReveal} />
                    {cards ? <Mark kind="outside" events={slot.outside} onHover={setHovered} onReveal={onReveal} /> : null}
                  </span>
                ) : null}
                {slot.turn ? (
                  <a
                    id={`point-${index}`}
                    className="point"
                    href={slot.turn.href}
                    aria-label={cards ? undefined : describe(slot.turn)}
                    aria-current={index === selected && isOpenPage ? 'page' : undefined}
                    tabIndex={index === selected ? 0 : -1}
                    onMouseEnter={() => setHovered(describe(slot.turn))}
                    onMouseLeave={() => setHovered('')}
                    onFocus={() => setHovered(describe(slot.turn))}
                    onBlur={() => setHovered('')}
                  >
                    {cards ? <Card turn={slot.turn} /> : <span className={`shape ${pointKind(slot.turn)}`} />}
                  </a>
                ) : null}
                {!cards && index === here ? (
                  <span className="here-tag" aria-hidden="true" style={{left: between((index + 0.5) * column - HERE_WIDTH / 2, 0, total - HERE_WIDTH) - index * column, width: HERE_WIDTH}}>You are here</span>
                ) : null}
                {slot.dateRow == null || cards || (slot.dateRow === 0 && isUnderTag(index)) ? null : (
                  <span className={`date row-${slot.dateRow}`}>{formatDay(slot.turn.started_at)}</span>
                )}
              </li>
            ))}
          </ol>
        </section>
      </section>
      <LastStep archive={archive} isOpen={isFiles} />
      </div>
    </nav>
  );
}

const describeShared = (highlight) => [`Highlight ${highlight.number}`, highlight.title, ...sharedFacts(highlight), commitsText(highlight)].join(' · ');

/** Shared highlights in order. They came without prompts, so there is nothing to lay them over. */
export function HighlightStrip({archive, highlight, lastHighlight, inView, isSmall, onSmall, isFiles, step}) {
  const {highlights} = archive;
  const scroller = useRef(null);
  const [hovered, setHovered] = useState('');
  const current = highlight || highlights[lastHighlight] || highlights[0];
  useScroller(scroller, inView, false);
  return (
    <nav className={`timeline points strip${isSmall ? ' small' : ''}`} aria-label="Timeline of shared highlights">
      <HStack gap={2} align="center" className="controls">
        {isSmall ? <SmallText parts={[count(highlights.length, 'highlight')]} />
          : <span className="preview">{hovered || (isFiles ? `Last step · ${filesName(archive.counts.files)}` : highlight ? describeShared(highlight) : `${stepText(step)} · Select a highlight to open it`)}</span>}
        <SizeButton isSmall={isSmall} onSmall={onSmall} />
      </HStack>
      <div className="steps-line" hidden={isSmall}>
      <Steps archive={archive} step={step} />
      <section className="scroller" ref={scroller}>
        <ol className="track" style={{'--turns': highlights.length}} aria-label="Shared highlights">
          {highlights.map((item) => (
            <li key={item.id}>
              <a
                id={`span-${item.index}`}
                className={`span${item === highlight ? ' open' : ''}`}
                href={item.href}
                data-highlight={item.index}
                aria-label={describeShared(item)}
                aria-current={item === highlight ? 'page' : undefined}
                tabIndex={item === current ? 0 : -1}
                onMouseEnter={() => setHovered(describeShared(item))}
                onMouseLeave={() => setHovered('')}
              >
                <span className="span-label">
                  <span className="span-number">{item.number}</span>
                  <span className="span-title">{item.title}</span>
                </span>
              </a>
              <span className="strip-date" aria-hidden="true">{item === highlight ? <b>You are here</b> : null}{formatDays(item.started_at, item.ended_at)}</span>
            </li>
          ))}
        </ol>
      </section>
      <LastStep archive={archive} isOpen={isFiles} />
      </div>
    </nav>
  );
}
