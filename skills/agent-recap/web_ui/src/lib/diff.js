/** Rows of a unified diff made only of hunks, each starting at "@@". */
export function parseDiff(diff = '') {
  if (!diff) return [];
  const rows = [];
  let oldLine = 1;
  let newLine = 1;
  for (const raw of diff.replace(/\n$/, '').split('\n')) {
    const hunk = raw.match(/^@@+ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@+ ?(.*)$/);
    if (hunk) {
      oldLine = Number(hunk[1]);
      newLine = Number(hunk[2]);
      rows.push({kind: 'hunk', oldLine: null, newLine: null, code: hunk[3]});
    } else if (raw.startsWith('+')) {
      rows.push({kind: 'add', oldLine: null, newLine: newLine++, code: raw.slice(1)});
    } else if (raw.startsWith('-')) {
      rows.push({kind: 'delete', oldLine: oldLine++, newLine: null, code: raw.slice(1)});
    } else if (!raw.startsWith('\\')) {
      rows.push({kind: 'context', oldLine: oldLine++, newLine: newLine++, code: raw.slice(1)});
    }
  }
  return rows;
}
