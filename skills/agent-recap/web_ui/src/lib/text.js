/**
 * Prompts and replies are untrusted, so this knows only code, bold and headings,
 * and returns plain data for React to escape. Links and images stay as typed:
 * nothing in a recording can load a file or become clickable.
 */
export function parseText(text = '') {
  const blocks = [];
  let lines = [];
  let fence = null;

  const flush = () => {
    const body = lines.join('\n').replace(/^\n+|\s+$/g, '');
    if (body) for (const part of body.split(/\n{2,}/)) blocks.push({kind: 'text', spans: parseSpans(part)});
    lines = [];
  };

  for (const line of String(text).split('\n')) {
    const mark = line.match(/^\s*(`{3,}|~{3,})(.*)$/);
    if (fence) {
      if (mark && mark[1].startsWith(fence) && !mark[2].trim()) {
        blocks.push({kind: 'code', code: lines.join('\n')});
        lines = [];
        fence = null;
      } else {
        lines.push(line);
      }
      continue;
    }
    if (mark && !mark[2].includes('`')) {
      flush();
      fence = mark[1];
      continue;
    }
    const heading = line.match(/^#{1,6}\s+(.+)$/);
    if (heading) {
      flush();
      blocks.push({kind: 'heading', spans: parseSpans(heading[1])});
      continue;
    }
    lines.push(line);
  }
  if (fence) blocks.push({kind: 'code', code: lines.join('\n')});
  else flush();
  return blocks;
}

function parseSpans(text) {
  return text
    .split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/)
    .filter(Boolean)
    .map((part) => {
      if (part.length > 2 && part.startsWith('`') && part.endsWith('`')) return {kind: 'code', text: part.slice(1, -1)};
      if (part.length > 4 && part.startsWith('**') && part.endsWith('**')) return {kind: 'bold', text: part.slice(2, -2)};
      return {kind: 'plain', text: part};
    });
}

export const oneLine = (text = '') => String(text ?? '').replace(/\s+/g, ' ').trim();
