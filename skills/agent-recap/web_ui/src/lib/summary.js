const UNFINISHED = /^not finished:\s*/i;

/**
 * The functional requirements in a summary, one a line, or null for a summary that is a plain
 * paragraph, as older ones and some of the user's own are.
 */
export function requirements(summary) {
  const lines = (summary || '').split('\n').map((line) => line.trim()).filter(Boolean);
  if (lines.length < 2) return null;
  return lines.map((line) => ({text: line.replace(UNFINISHED, ''), isFinished: !UNFINISHED.test(line)}));
}
