import {useLayoutEffect, useMemo, useRef, useState} from 'react';
import {Text} from '@astryxdesign/core/Text';
import {count, formatRange} from './lib/format.js';
import {branchTip, describeBranch, describeMain, describeMark, lastPeriod, mainText} from './lib/repo.js';
import {layoutRepo} from './lib/repo-timeline.js';
import {featureName, initials} from './lib/story.js';
import {stepSelection} from './lib/timeline.js';

const LEGEND = {
  highlight: 'Highlight',
  commit: 'Commit',
  merge: 'Merged',
  open: 'Open, latest activity',
  quiet: 'Gone quiet',
  deleted: 'Deleted, no merge found',
  release: 'Release',
};

const KEYS = {ArrowUp: 'ArrowLeft', ArrowDown: 'ArrowRight'};

/** The name and one line of facts under a line. The link around it covers the line too. */
function Label({name, owner, status, detail, left, width}) {
  return (
    <span className={owner == null ? 'lane-label' : 'lane-label owned'} style={{left, width}}>
      {owner == null ? null : <span className="avatar">{initials(owner)}</span>}
      <span className="lane-name">{name}</span>
      <span className="lane-detail">
        {status ? <><span className={`lane-status ${status.kind}`}>{status.text}</span>{' · '}</> : null}
        {detail}
      </span>
    </span>
  );
}

/** Marks can be clicked, but Tab doesn't stop at them: each line's link names what is on it. */
function Mark({kind, mark, y, href = mark.href, onTip, children}) {
  const text = describeMark(kind, mark.items, mark.direct);
  return (
    <a
      className={`lane-mark ${kind}${mark.items.length > 1 ? ' many' : ''}`}
      style={{left: mark.x, top: y, width: mark.width}}
      href={href}
      tabIndex={-1}
      aria-hidden="true"
      onMouseEnter={() => onTip({text, x: mark.x, y})}
      onMouseLeave={() => onTip(null)}
    >
      {children}
    </a>
  );
}

const Highlights = ({marks, y, onTip}) => marks.map((mark) => (
  <Mark key={mark.items[0].id} kind="highlight" mark={mark} y={y} onTip={onTip}>
    {mark.text}
  </Mark>
));

// Git allows no colon in a branch name, so this can't be the ID of one.
const releaseId = (mark) => `release:${mark.items[0].name}`;

function Drawing({repo, layout}) {
  const {main} = repo;
  const {lines, mainY} = layout;
  // The line under the mouse, or else the one with keyboard focus.
  const [hovered, setHovered] = useState(null);
  const [focused, setFocused] = useState(null);
  const active = hovered ?? focused;
  const [tip, setTip] = useState(null);
  // One stop for Tab, as on a branch's timeline. The arrows move between releases and lines.
  const ids = [...layout.releases.map(releaseId), main?.id, ...lines.map(({branch}) => branch.id)].filter((id) => id != null);
  const [stop, setStop] = useState(repo.start);
  const tabStop = [stop, main?.id, ids[0]].find((id) => ids.includes(id));

  const stopProps = (id, text, about) => ({
    id: `line-${id}`,
    tabIndex: id === tabStop ? 0 : -1,
    'aria-label': text,
    onMouseEnter: () => { setHovered(id); setTip(about); },
    onMouseLeave: () => { setHovered(null); setTip(null); },
    onFocus: () => { setStop(id); setFocused(id); setTip(about); },
    onBlur: () => { setFocused(null); setTip(null); },
  });

  // The one in hand is drawn last, over the lines it crosses.
  const inOrder = [...lines].sort((a, b) => (a.branch.id === active) - (b.branch.id === active));

  const onKeyDown = (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const next = stepSelection(KEYS[event.key] || event.key, ids.indexOf(tabStop), ids.length);
    if (next == null) return;
    event.preventDefault();
    document.getElementById(`line-${ids[next]}`)?.focus();
  };

  return (
    <section className="lanes" style={{height: layout.height}} onKeyDown={onKeyDown}>
      <svg className="lane-lines" width={layout.width} height={layout.height} aria-hidden="true">
        {layout.ticks.map((tick) => <path key={tick.at} className="grid" d={`M${tick.x} 22V${layout.height}`} />)}
        {inOrder.map((line) => <path key={line.branch.id} className={line.branch.id === active ? 'curves active' : 'curves'} d={line.curves} />)}
        {main ? <path className={`main${main.id === active ? ' active' : ''}`} d={`M0 ${mainY}H${layout.width}`} /> : null}
        {inOrder.map((line) => (
          <g key={line.branch.id} className={line.branch.id === active ? 'active' : undefined}>
            <path d={line.path} />
            {line.tailPath ? <path className="silence" d={line.tailPath} /> : null}
          </g>
        ))}
      </svg>
      {layout.ticks.map((tick) => (
        <span key={tick.at} className="tick" style={{left: tick.x}} aria-hidden="true">{tick.text}</span>
      ))}
      {layout.releases.length ? (
        <ol className="slots" aria-label="Releases">
          {layout.releases.map((mark) => (
            <li key={mark.items[0].name}>
              {/* Focus shows the names above. Safari gives a clicked button none. */}
              <button
                type="button"
                className="release-chip"
                style={{left: mark.x, top: layout.releaseY, width: mark.width}}
                onClick={(event) => event.currentTarget.focus()}
                {...stopProps(releaseId(mark), describeMark('release', mark.items), {text: describeMark('release', mark.items), x: mark.x, y: layout.releaseY})}
              >
                {mark.text}
              </button>
            </li>
          ))}
        </ol>
      ) : null}
      <ol className="slots" aria-label="Branches on the timeline">
        {main ? (
          <li>
            <a className="lane" href={main.href} style={{left: 0, top: mainY - 12, width: layout.width}} {...stopProps(main.id, describeMain(main), null)}>
              <Label name={main.name} detail={`Main branch · ${mainText(main)}`} left={0} />
            </a>
            {layout.main.commits.map((mark) => <Mark key={mark.x} kind="commit" mark={mark} y={mainY} href={main.href} onTip={setTip} />)}
            {layout.main.merges.map((mark) => (
              <Mark key={mark.x} kind="merge" mark={mark} y={mainY} onTip={setTip}>
                {mark.items.length > 1 ? mark.items.length : null}
              </Mark>
            ))}
            <Highlights marks={layout.main.highlights} y={mainY - 18} onTip={setTip} />
          </li>
        ) : null}
        {lines.map((line) => {
          const {branch, y} = line;
          const left = Math.min(line.flatFrom, line.labelAt);
          return (
            <li key={branch.id}>
              <a
                className="lane"
                href={branch.href}
                style={{left, top: y - 12, width: Math.max(line.flatTo, line.tail ?? 0, line.labelAt + line.label) - left}}
                {...stopProps(branch.id, describeBranch(branch), {text: branchTip(branch), x: line.labelAt + 20, y, isLeft: true})}
              >
                <Label
                  name={featureName(branch.name)}
                  owner={branch.owner || ''}
                  status={{kind: branch.status, text: branch.current ? `Current · ${branch.statusShort}` : branch.statusShort}}
                  detail={branch.ownerText}
                  left={line.labelAt - left}
                  width={line.label}
                />
              </a>
              {line.commits.map((mark) => <Mark key={mark.x} kind="commit" mark={mark} y={y} href={branch.href} onTip={setTip} />)}
              {line.returns ? null : <span className={`end ${branch.status}`} style={{left: line.end, top: y}} />}
              <Highlights marks={line.highlights} y={y} onTip={setTip} />
            </li>
          );
        })}
      </ol>
      {tip ? (
        <span
          className="tip"
          aria-hidden="true"
          // Near an edge it hangs to the side that has room.
          style={{left: tip.x, top: tip.y - 14, transform: `translate(${tip.isLeft && tip.x < layout.width - 330 || tip.x < 170 ? '-16px' : tip.x > layout.width - 170 ? 'calc(-100% + 16px)' : '-50%'}, -100%)`}}
        >
          {tip.text}
        </span>
      ) : null}
    </section>
  );
}

function kindsIn({main, releases}, layout) {
  const {lines} = layout;
  const has = {
    highlight: main?.highlights.length || lines.some((line) => line.highlights.length),
    commit: layout.main?.commits.length || lines.some((line) => line.commits.length),
    merge: layout.main?.merges.length,
    release: releases.length,
  };
  for (const status of ['open', 'quiet', 'deleted']) has[status] = lines.some(({branch}) => branch.status === status);
  return Object.keys(LEGEND).filter((kind) => has[kind]);
}

// Coming back to the page draws at the same width at once, so its place can be found again.
let lastWidth = 0;

export function RepoTimeline({repo}) {
  const box = useRef(null);
  const [width, setWidth] = useState(lastWidth);
  useLayoutEffect(() => {
    const measure = () => {
      lastWidth = Math.floor(box.current.clientWidth);
      setWidth(lastWidth);
    };
    measure();
    const onResize = new ResizeObserver(measure);
    onResize.observe(box.current);
    return () => onResize.disconnect();
  }, []);
  const layout = useMemo(() => (width ? layoutRepo(repo, width) : null), [repo, width]);
  const total = repo.branches.length;
  const drawn = layout ? layout.lines.length : 0;
  const summary = [
    formatRange(repo.since, repo.generatedAt),
    total > 0 && (drawn < total ? `${drawn} of ${count(total, 'branch')} drawn` : count(total, 'branch')),
  ].filter(Boolean).join(' · ');

  return (
    <nav className="repo-timeline" aria-label={`Timeline of ${lastPeriod(repo.days)}`}>
      <Text type="supporting" display="block">{summary}</Text>
      {layout ? (
        <ul className="legend shown">
          {kindsIn(repo, layout).map((kind) => (
            <li key={kind}><span className={`key ${kind}`} aria-hidden="true" /><Text type="supporting">{LEGEND[kind]}</Text></li>
          ))}
        </ul>
      ) : null}
      <section ref={box}>
        {layout ? <Drawing repo={repo} layout={layout} /> : null}
      </section>
    </nav>
  );
}
