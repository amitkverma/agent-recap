import {formatNumber} from './format.js';
import {oneLine} from './text.js';

/** "feature/photo-sizes" as people say it: "Photo sizes". What comes before the last slash is a kind, not a name. */
export function featureName(name) {
  const words = name.split('/').at(-1).replace(/[-_]+/g, ' ').trim();
  return words ? words[0].toUpperCase() + words.slice(1) : name;
}

/** "PN" for Priya Nair, for a small round picture. */
export const initials = (owner) => (owner || '?').trim().split(/\s+/).filter((_, index, all) => index === 0 || index === all.length - 1)
  .map((word) => [...word][0].toUpperCase()).join('');

/** The start of a message as one plain line, without its marks for bold and code. */
export const clip = (text, most) => {
  // A block of code says little once it is squeezed onto one line.
  const line = oneLine((text || '').replace(/```[\s\S]*?(```|$)/g, ' ').replace(/\*\*|`/g, ''));
  return line.length > most ? `${line.slice(0, line.lastIndexOf(' ', most) > most / 2 ? line.lastIndexOf(' ', most) : most)}…` : line;
};

/** The one exchange that says most about a highlight: its main change, else its largest one, else its first prompt. */
export function keyExchange({turns, main}) {
  const turn = turns.find((item) => item.id === main?.turn)
    || [...turns].sort((a, b) => sizeOf(b) - sizeOf(a))[0];
  return turn ? {turn, prompt: clip(turn.prompt, 180), reply: clip(turn.reply, 220)} : null;
}

const sizeOf = (turn) => turn.files.reduce((sum, file) => sum + (file.added || 0) + (file.removed || 0), 0);

/** Whether any change to a file can be shown. */
export const isShown = ({changes}) => changes.some(({file}) => !file.omitted);

/** Each file of a branch once, those that can be shown first and then the most changed, with every commit that changed it. */
export function branchFiles(commits) {
  const byPath = new Map();
  for (const commit of commits) {
    for (const file of commit.files) {
      const entry = byPath.get(file.path) || {path: file.path, added: 0, removed: 0, changes: []};
      entry.added += file.added || 0;
      entry.removed += file.removed || 0;
      entry.changes.push({commit, file});
      byPath.set(file.path, entry);
    }
  }
  return [...byPath.values()].sort((a, b) => isShown(b) - isShown(a) || b.added + b.removed - a.added - a.removed || a.path.localeCompare(b.path));
}

export const filesName = (files) => (files === 1 ? '1 file changed' : `${formatNumber(files)} files changed`);

// Letters outside Latin scripts can be twice as wide.
const letters = (text) => [...text].reduce((sum, letter) => sum + (letter.codePointAt(0) > 0x2e7f ? 2 : 1), 0);

// From here on a bar's two lines show as much of a title as there would be room for above it.
const WIDE_BAR = 132;

/** Whether a highlight's title goes in its bar, over prompts `column` pixels wide each. */
export function fitsBar({title, runs}, column) {
  const width = Math.max(...runs.map((run) => run.to - run.from + 1)) * column;
  return width >= WIDE_BAR || letters(title) * 7 + 34 <= width;
}

/**
 * Where the titles over the line go. `centers` are the points they belong to, `total` the length of
 * the line. Titles that would touch take turns on `tiers` rows. One with no room left has tier -1,
 * and `first` is placed before all others so it always has room.
 */
export function placeTitles(centers, {width, total, tiers = 2, gap = 12, first = -1}) {
  const rows = Array.from({length: tiers}, () => []);
  const placed = centers.map(() => null);
  const order = centers.map((_, index) => index).sort((a, b) => (b === first) - (a === first) || a - b);
  for (const index of order) {
    const left = Math.max(0, Math.min(centers[index] - width / 2, total - width));
    const tier = rows.findIndex((row) => row.every((other) => Math.abs(other - left) >= width + gap));
    if (tier >= 0) rows[tier].push(left);
    // At either end the title can't be centred on its point, so it lines up with the edge instead.
    const align = left > centers[index] - width / 2 ? 'start' : left < centers[index] - width / 2 ? 'end' : 'center';
    placed[index] = {left, tier, align};
  }
  return placed;
}
