import {useId, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {VisuallyHidden} from '@astryxdesign/core/VisuallyHidden';
import {fit, inWords} from './lib/diagram.js';

const LINE = 18;
const NOTE_LINE = 16;
// The room the stylesheet leaves inside the frame, both sides together.
const FRAME = 32;

function Shape({kind, x, y, width, height}) {
  if (kind === 'decision') {
    const tip = 14;
    return <path className="shape-line" d={`M${x + tip} ${y}H${x + width - tip}L${x + width} ${y + height / 2}L${x + width - tip} ${y + height}H${x + tip}L${x} ${y + height / 2}Z`} />;
  }
  if (kind === 'store') {
    const lid = 6;
    const side = width / 2;
    return (
      <>
        <path className="shape-line" d={`M${x} ${y + lid}A${side} ${lid} 0 0 1 ${x + width} ${y + lid}V${y + height - lid}A${side} ${lid} 0 0 1 ${x} ${y + height - lid}Z`} />
        <path className="shape-line lid" d={`M${x} ${y + lid}A${side} ${lid} 0 0 0 ${x + width} ${y + lid}`} />
      </>
    );
  }
  return <rect className="shape-line" x={x} y={y} width={width} height={height} rx={kind === 'outside' ? height / 2 : 6} />;
}

function Part({part}) {
  const {x, y, width, height, names, notes, kind, change} = part;
  const tall = names.length * LINE + notes.length * NOTE_LINE;
  const top = y + (height - tall) / 2 + (kind === 'store' ? 5 : 0);
  return (
    <g className={`part ${kind} ${change}`}>
      <Shape {...part} x={x} y={y} width={width} height={height} />
      <text textAnchor="middle">
        {names.map((line, index) => <tspan key={index} className="part-name" x={x + width / 2} y={top + index * LINE + 13}>{line}</tspan>)}
        {notes.map((line, index) => <tspan key={`n${index}`} className="part-note" x={x + width / 2} y={top + names.length * LINE + index * NOTE_LINE + 12}>{line}</tspan>)}
      </text>
    </g>
  );
}

const CHANGES = [['new', 'New on this branch'], ['changed', 'Changed on this branch']];

/** The architecture as boxes and arrows, laid out for the room there is. */
export function Diagram({diagram}) {
  const box = useRef(null);
  const arrow = useId();
  const [room, setRoom] = useState(0);
  useLayoutEffect(() => {
    const measure = () => setRoom(box.current.clientWidth - FRAME);
    measure();
    const onResize = new ResizeObserver(measure);
    onResize.observe(box.current);
    return () => onResize.disconnect();
  }, []);
  const drawn = useMemo(() => (room ? fit(diagram, room) : null), [diagram, room]);
  useLayoutEffect(() => {
    // One too wide for the screen starts where the work does.
    const [first] = drawn?.parts || [];
    if (first) box.current.scrollLeft = (first.x + first.width / 2) * drawn.scale - box.current.clientWidth / 2;
  }, [drawn]);
  const isWide = Boolean(drawn) && drawn.width * drawn.scale > room;
  const changes = CHANGES.filter(([change]) => diagram.parts.some((part) => part.change === change));
  return (
    <figure className="diagram">
      <section className="diagram-frame" ref={box} tabIndex={isWide ? 0 : undefined} aria-label="Architecture diagram" data-scrolls="">
        {drawn ? (
          <svg width={drawn.width * drawn.scale} height={drawn.height * drawn.scale} viewBox={`0 0 ${drawn.width} ${drawn.height}`} aria-hidden="true">
            <defs>
              <marker id={arrow} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
                <path className="arrow" d="M0 0L8 4L0 8Z" />
              </marker>
            </defs>
            {drawn.groups.map((group) => (
              <g key={group.name} className="group">
                <rect x={group.x} y={group.y} width={group.width} height={group.height} rx="8" />
              </g>
            ))}
            {drawn.links.map((link, index) => <path key={index} className="link" d={link.path} markerEnd={`url(#${arrow})`} />)}
            {drawn.parts.map((part) => <Part key={part.id} part={part} />)}
            {drawn.groups.map((group) => <text key={group.name} className="group-name" x={group.x + 10} y={group.y + 17}>{group.name}</text>)}
            {drawn.links.map((link, index) => (link.text ? (
              <g key={index}>
                <rect className="link-back" x={link.x - link.width / 2} y={link.y - 9} width={link.width} height="18" rx="4" />
                <text className="link-text" textAnchor="middle" x={link.x} y={link.y + 4}>{link.text}</text>
              </g>
            ) : null))}
          </svg>
        ) : null}
        <VisuallyHidden as="div"><ul>{inWords(diagram).map((line, index) => <li key={index}>{line}</li>)}</ul></VisuallyHidden>
      </section>
      {changes.length || isWide ? (
        <figcaption>
          <ul className="legend">
            {changes.map(([change, name]) => <li key={change}><span className={`change-mark ${change}`} />{name}</li>)}
            {isWide ? <li>Scroll sideways to see the rest</li> : null}
          </ul>
        </figcaption>
      ) : null}
    </figure>
  );
}
