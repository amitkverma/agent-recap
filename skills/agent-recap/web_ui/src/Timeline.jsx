import {useEffect, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {HStack} from '@astryxdesign/core/HStack';
import {Icon} from '@astryxdesign/core/Icon';
import {IconButton} from '@astryxdesign/core/IconButton';
import {Text} from '@astryxdesign/core/Text';
import {totals, whereItWent} from './lib/archive.js';
import {count, formatDay, formatMoment} from './lib/format.js';
import {eventHref, promptHref} from './lib/route.js';
import {oneLine} from './lib/text.js';
import {buildSlots, pointKind} from './lib/timeline.js';
import {Changes} from './parts.jsx';

const NAMES = {
  changed: 'Changed files',
  quiet: 'No file changes recorded',
  incomplete: 'Changes not fully recorded',
  interrupted: 'Interrupted',
  commits: 'Commit',
  outside: 'Changed between prompts, outside the session',
};

// The legend has little room on a phone.
const LEGEND = {...NAMES, incomplete: 'Not fully recorded', outside: 'Between prompts'};

const describe = (turn) => [
  `Prompt ${turn.number}`,
  formatMoment(turn.started_at),
  turn.state === 'interrupted' && 'Interrupted',
  turn.incomplete && NAMES.incomplete,
  oneLine(turn.prompt).slice(0, 200),
].filter(Boolean).join(' · ');

/** The commits, or the outside changes, between two prompts. One mark however many there are. */
function Mark({kind, events, onHover, onReveal}) {
  if (!events.length) return null;
  const titles = events.map(({commit, change}) => commit
    ? commit.title || commit.short
    : `${NAMES.outside}, ${count(change.files.length, 'file')}`);
  const name = kind === 'commits' ? count(events.length, 'commit') : 'Between prompts';
  const text = `${kind !== 'commits' ? '' : events.length > 1 ? `${name}: ` : 'Commit: '}${titles.join('; ')}`;
  return (
    <a
      className={`mark ${kind}`}
      href={eventHref(events[0].key)}
      aria-label={text}
      // Every commit is also a row on the page, so Tab need not stop at each mark.
      tabIndex={-1}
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
      <span className="card-text">{oneLine(turn.prompt).slice(0, 300) || 'Empty prompt'}</span>
      <Text type="supporting">
        {[turn.state === 'interrupted' && 'Interrupted', turn.state === 'open' && 'In progress', turn.incomplete && files.length > 0 && 'Not fully recorded', whereItWent(turn)].filter(Boolean).join(' · ')}
      </Text>
      {files.length ? (
        <span className="card-files">
          <Text type="code">{files[0]}</Text>
          {files.length > 1 ? <Text type="supporting">+{files.length - 1} more</Text> : null}
          <Changes {...totals(turn.files)} />
        </span>
      ) : <Text type="supporting">{turn.incomplete ? NAMES.incomplete : NAMES.quiet}</Text>}
    </span>
  );
}

export function Timeline({archive, selected, isOpenPage, cards, onCards, onSelect, onReveal}) {
  const slots = useMemo(() => buildSlots(archive), [archive]);
  const [hovered, setHovered] = useState('');
  const scroller = useRef(null);
  const turn = archive.turns[selected];

  const kinds = useMemo(() => {
    const present = new Set(archive.turns.map(pointKind));
    if (archive.commits.length) present.add('commits');
    if (archive.outside.length) present.add('outside');
    return Object.keys(NAMES).filter((kind) => present.has(kind));
  }, [archive]);

  useLayoutEffect(() => {
    const box = scroller.current;
    const showSelected = () => {
      const point = document.getElementById(`point-${selected}`);
      if (!point) return;
      const at = point.getBoundingClientRect();
      const frame = box.getBoundingClientRect();
      const margin = Math.min(64, frame.width / 4);
      if (at.left < frame.left + margin || at.right > frame.right - margin) {
        box.scrollLeft += at.left + at.width / 2 - frame.left - frame.width / 2;
      }
    };
    showSelected();
    const onResize = new ResizeObserver(showSelected);
    onResize.observe(box);
    return () => onResize.disconnect();
  }, [selected, cards]);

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

  return (
    <nav className={`timeline ${cards ? 'cards' : 'points'}`} aria-label="Timeline of prompts">
      <HStack gap={2} align="center" className="controls">
        <IconButton size="sm" label="Select previous prompt" icon={<Icon icon="chevronLeft" />} isDisabled={selected <= 0} onClick={() => onSelect(selected - 1)} />
        <IconButton size="sm" label="Select next prompt" icon={<Icon icon="chevronRight" />} isDisabled={selected >= archive.turns.length - 1} onClick={() => onSelect(selected + 1)} />
        <span className="preview">{hovered || (cards ? `Prompt ${turn.number} of ${archive.turns.length}` : describe(turn))}</span>
        <Button size="sm" label={cards ? 'Hide prompts' : 'Show prompts'} aria-expanded={cards} onClick={() => onCards(!cards)} />
      </HStack>
      <section className="scroller" ref={scroller}>
        <ol className="track">
          {slots.map((slot, index) => (
            <li key={slot.turn?.id ?? 'end'} className={slot.turn ? 'slot' : 'slot end'}>
              {slot.commits.length || slot.outside.length ? (
                <span className="marks">
                  <Mark kind="commits" events={slot.commits} onHover={setHovered} onReveal={onReveal} />
                  <Mark kind="outside" events={slot.outside} onHover={setHovered} onReveal={onReveal} />
                </span>
              ) : null}
              {slot.turn ? (
                <a
                  id={`point-${index}`}
                  className="point"
                  href={promptHref(slot.turn.id)}
                  aria-label={cards ? undefined : describe(slot.turn)}
                  aria-current={index === selected ? (isOpenPage ? 'page' : 'true') : undefined}
                  tabIndex={index === selected ? 0 : -1}
                  onMouseEnter={() => setHovered(describe(slot.turn))}
                  onMouseLeave={() => setHovered('')}
                >
                  {cards ? <Card turn={slot.turn} /> : <span className={`shape ${pointKind(slot.turn)}`} />}
                </a>
              ) : null}
              {slot.dateRow == null || cards ? null : (
                <span className={`date row-${slot.dateRow}`}>{formatDay(slot.turn.started_at)}</span>
              )}
            </li>
          ))}
        </ol>
      </section>
      {cards ? null : (
        <ul className="legend">
          {kinds.map((kind) => <li key={kind}><span className={`shape ${kind}`} />{LEGEND[kind]}</li>)}
        </ul>
      )}
    </nav>
  );
}
