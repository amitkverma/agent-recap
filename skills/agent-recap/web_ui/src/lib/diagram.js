import {Graph, layout} from '@dagrejs/dagre';

// In pixels, for the sizes the stylesheet gives the text. Widths are guessed, a little wide.
const LINE = 18;
const NOTE_LINE = 16;
const PAD = 14;
const LOOP = 28;
const wide = (text, letter) => [...text].reduce((sum, char) => sum + (char.codePointAt(0) > 0x2e7f ? 2 : 1), 0) * letter;

/** `text` in lines of about `most` letters. A longer word is cut where a name has its joints, or else anywhere. */
export function wrap(text, most) {
  const pieces = text.split(' ').flatMap((word, index) => {
    const parts = word.length <= most ? [word] : word.match(new RegExp(`.{1,${most - 1}}(?:[/._-]|(?=[A-Z(]))|.{1,${most}}`, 'gu'));
    return parts.map((part, at) => ({part, space: index && !at ? ' ' : ''}));
  });
  const lines = [''];
  for (const {part, space} of pieces) {
    const last = lines.at(-1);
    if (last && last.length + space.length + part.length > most) lines.push(part);
    else lines[lines.length - 1] = last + space + part;
  }
  return lines;
}

/** Where everything in a diagram goes when it runs `direction` 'LR' or 'TB', or null for one with nothing to draw. */
export function arrange(diagram, direction = 'TB') {
  const parts = diagram?.parts || [];
  if (!parts.length) return null;
  const graph = new Graph({compound: true, multigraph: true});
  graph.setGraph({rankdir: direction, nodesep: 28, ranksep: 44, edgesep: 16, marginx: 12, marginy: 12});
  const groups = [...new Set(parts.map((part) => part.group).filter(Boolean))];
  groups.forEach((group, index) => graph.setNode(`group:${index}`, {}));
  const drawn = parts.map((part) => {
    const names = wrap(part.name, 26);
    const notes = part.text ? wrap(part.text, 32) : [];
    const width = Math.max(96, ...names.map((line) => wide(line, 7.8)), ...notes.map((line) => wide(line, 6.6))) + 2 * PAD;
    const height = names.length * LINE + notes.length * NOTE_LINE + 2 * PAD - 6;
    graph.setNode(part.id, {width: width + (part.kind === 'decision' ? 20 : 0), height: height + (part.kind === 'store' ? 12 : 0)});
    if (part.group) graph.setParent(part.id, `group:${groups.indexOf(part.group)}`);
    return {...part, names, notes};
  });
  const known = new Set(parts.map((part) => part.id));
  const links = (diagram.links || []).filter((link) => known.has(link.from) && known.has(link.to));
  links.forEach((link, index) => {
    const label = {width: link.text ? wide(link.text, 6.6) + 10 : 0, height: link.text ? 20 : 0, labelpos: 'c'};
    // A part linked to itself needs room beside it for the loop.
    if (link.from === link.to) Object.assign(label, direction === 'TB' ? {width: label.width + LOOP + 8} : {height: label.height + LOOP + 8});
    graph.setEdge(link.from, link.to, label, String(index));
  });
  layout(graph);
  const {width, height} = graph.graph();
  return {
    width, height,
    parts: drawn.map((part) => ({...part, ...boxOf(graph.node(part.id))})),
    // The name of a group goes in the room over its parts.
    groups: groups.map((name, index) => ({name, ...boxOf(graph.node(`group:${index}`))})),
    links: links.map((link, index) => {
      const size = {width: wide(link.text || '', 6.6) + 10};
      if (link.from === link.to) return {...link, ...size, ...loop(boxOf(graph.node(link.from)), size.width, direction)};
      const {points, x, y} = graph.edge(link.from, link.to, String(index));
      return {...link, ...size, path: curve(boxOf(graph.node(link.from)), boxOf(graph.node(link.to)), points, direction), x, y};
    }),
  };
}

const boxOf = ({x, y, width, height}) => ({x: x - width / 2, y: y - height / 2, width, height});

/** From a part back to itself: out at its right, or under it when the diagram runs across. */
function loop(box, width, direction) {
  const [middleX, middleY] = [box.x + box.width / 2, box.y + box.height / 2];
  if (direction === 'TB') {
    const edge = box.x + box.width;
    return {path: `M${edge} ${middleY - 10}C${edge + LOOP} ${middleY - 18} ${edge + LOOP} ${middleY + 18} ${edge} ${middleY + 10}`, x: edge + LOOP + width / 2 - 2, y: middleY};
  }
  const edge = box.y + box.height;
  return {path: `M${middleX - 10} ${edge}C${middleX - 18} ${edge + LOOP} ${middleX + 18} ${edge + LOOP} ${middleX + 10} ${edge}`, x: middleX, y: edge + LOOP + 6};
}

const between = (value, low, high) => Math.max(low, Math.min(high, value));

/** The place on the side of `box` that faces `point`, up or down for 'TB', where a line meets it. */
function port(box, point, direction) {
  const middle = {x: box.x + box.width / 2, y: box.y + box.height / 2};
  return direction === 'TB'
    ? {x: between(point.x, box.x + box.width * 0.25, box.x + box.width * 0.75), y: point.y > middle.y ? box.y + box.height : box.y}
    : {x: point.x > middle.x ? box.x + box.width : box.x, y: between(point.y, box.y + box.height * 0.25, box.y + box.height * 0.75)};
}

/** A line that leaves and arrives straight, and turns between the rows, so that it goes past the parts and not over them. */
function curve(from, to, points, direction) {
  const inner = points.slice(1, -1);
  const stops = [port(from, inner[0], direction), ...inner, port(to, inner.at(-1), direction)];
  const round = (number) => Math.round(number * 10) / 10;
  return stops.map(({x, y}, index) => {
    if (!index) return `M${round(x)} ${round(y)}`;
    const last = stops[index - 1];
    const turn = direction === 'TB' ? round((last.y + y) / 2) : round((last.x + x) / 2);
    const bend = direction === 'TB' ? `${round(last.x)} ${turn} ${round(x)} ${turn}` : `${turn} ${round(last.y)} ${turn} ${round(y)}`;
    return `C${bend} ${round(x)} ${round(y)}`;
  }).join('');
}

// Any smaller and the text is hard to read, so then it scrolls sideways instead.
const SMALLEST = 0.7;

/** The way that fits in `room` pixels and is least tall, or down the page when neither fits, with the `scale` to draw it at. */
export function fit(diagram, room) {
  const down = arrange(diagram, 'TB');
  if (!down) return null;
  const across = arrange(diagram, 'LR');
  const drawn = across.width <= room && (down.width > room || across.height < down.height) ? across : down;
  return {...drawn, scale: room / drawn.width >= SMALLEST ? Math.min(1, room / drawn.width) : 1};
}

/** The diagram in words, one line a link, for those who can't see it. */
export function inWords({parts, links}) {
  const names = new Map(parts.map((part) => [part.id, part.name]));
  return links.map((link) => `${names.get(link.from)} to ${names.get(link.to)}${link.text ? `: ${link.text}` : ''}`);
}
