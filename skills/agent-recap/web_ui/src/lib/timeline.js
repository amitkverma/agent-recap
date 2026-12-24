const dayOf = (value) => {
  const date = new Date(value ?? NaN);
  return Number.isNaN(date.getTime()) ? '' : date.toDateString();
};

/**
 * One slot per Turn, plus a last one for whatever came after them. `marks` are the
 * commits and outside changes that happened just before that Turn.
 */
export function buildSlots(archive) {
  const slots = [...archive.turns, null].map((turn) => ({turn, commits: [], outside: [], dateRow: null}));
  for (const event of archive.story) slots[event.slot][event.kind === 'commit' ? 'commits' : 'outside'].push(event);

  let day = '';
  let last = null;
  slots.forEach((slot, index) => {
    const next = slot.turn ? dayOf(slot.turn.started_at) : '';
    if (!next || next === day) return;
    // Slots can be narrower than a date, so dates one slot apart take turns on two rows.
    slot.dateRow = last && index - last.index < 2 && last.row === 0 ? 1 : 0;
    day = next;
    last = {index, row: slot.dateRow};
  });
  if (!slots.at(-1).commits.length && !slots.at(-1).outside.length) slots.pop();
  return slots;
}

/** Where a key takes the selection, or null when the key does nothing here. */
export function stepSelection(key, index, length) {
  if (!length) return null;
  if (key === 'ArrowLeft') return Math.max(0, index - 1);
  if (key === 'ArrowRight') return Math.min(length - 1, index + 1);
  if (key === 'Home') return 0;
  if (key === 'End') return length - 1;
  return null;
}

/** What a Turn's point looks like. */
export function pointKind(turn) {
  if (turn.state === 'interrupted') return 'interrupted';
  if (turn.incomplete) return 'incomplete';
  return turn.files.length ? 'changed' : 'quiet';
}
