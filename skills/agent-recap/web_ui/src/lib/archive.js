const META_LINE = /^(index |old mode |new mode |new file mode |deleted file mode |similarity index |dissimilarity index |rename from |rename to |copy from |copy to |Binary files |GIT binary patch)/;

export const isCommitEntry = (entry) =>
  Boolean(entry && (entry.intent || entry.files || entry.transcript || entry.diff));

export function parseTokens(value) {
  if (value == null || value === '') return 0;
  if (typeof value === 'number') return Math.max(0, Math.round(value));
  const match = String(value).replace(/[,\s_]/g, '').match(/^(\d+(?:\.\d+)?)([kmb])?/i);
  if (!match) return 0;
  return Math.round(
    Number(match[1]) * ({k: 1e3, m: 1e6, b: 1e9}[match[2]?.toLowerCase()] || 1),
  );
}

export function parseDuration(value) {
  if (value == null || value === '') return 0;
  if (typeof value === 'number') return Math.max(0, value * 60);

  let seconds = 0;
  for (const match of String(value).matchAll(/(\d+(?:\.\d+)?)\s*([a-z]+)?/gi)) {
    const amount = Number(match[1]);
    const unit = (match[2] || 'm')[0].toLowerCase();
    seconds += unit === 'h' ? amount * 3600 : unit === 's' ? amount : amount * 60;
  }
  return seconds;
}

function roundCompact(value) {
  return String(value >= 100 ? Math.round(value) : Math.round(value * 10) / 10);
}

export function formatTokens(value) {
  if (value >= 1e9) return `${roundCompact(value / 1e9)}B`;
  if (value >= 1e6) return `${roundCompact(value / 1e6)}M`;
  if (value >= 1e3) return `${roundCompact(value / 1e3)}K`;
  return String(value || 0);
}

export function formatDuration(seconds) {
  if (!seconds) return '';
  let hours = Math.floor(seconds / 3600);
  let minutes = Math.round((seconds % 3600) / 60);
  if (minutes === 60) {
    hours += 1;
    minutes = 0;
  }
  if (hours && minutes) return `${hours} h ${minutes} min`;
  if (hours) return `${hours} h`;
  if (minutes) return `${minutes} min`;
  return `${Math.round(seconds)} s`;
}

export function formatTimestamp(value) {
  if (!value) return '';
  const timestamp = new Date(value);
  if (Number.isNaN(timestamp.getTime())) return value;
  return timestamp.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatDateRange(entries) {
  const dates = entries.map((entry) => entry.at).filter(Boolean);
  if (!dates.length) return '';
  const formatDay = (value) => {
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? value
      : date.toLocaleDateString('en-US', {month: 'short', day: 'numeric'});
  };
  const start = formatDay(dates[0]);
  const end = formatDay(dates.at(-1));
  return start === end ? start : `${start} – ${end}`;
}

export function toolEntries(value) {
  if (!value) return [];
  const entries = Array.isArray(value)
    ? value.map((name) => [name, 0])
    : Object.entries(value);
  return entries.sort((a, b) => (b[1] || 0) - (a[1] || 0));
}

export function parsePatch(code = '') {
  if (!String(code).trim()) return [];
  const lines = String(code).replace(/\n$/, '').split('\n');
  const groups = [];
  let current = null;
  let oldLine = 1;
  let newLine = 1;

  const openGroup = (file) => {
    current = {file: file || null, rows: []};
    groups.push(current);
    return current;
  };

  for (let index = 0; index < lines.length; index += 1) {
    const raw = lines[index];
    if (raw.startsWith('diff --git ')) {
      const match = raw.match(/ b\/(.+)$/);
      openGroup(match?.[1]);
      continue;
    }
    if (META_LINE.test(raw) || raw.startsWith('\\')) continue;

    if (raw.startsWith('--- ') && (lines[index + 1] || '').startsWith('+++ ')) {
      const match = lines[index + 1].match(/^\+\+\+ (?:b\/)?(.+)$/);
      const file = match?.[1] === '/dev/null' ? null : match?.[1];
      if (current && !current.rows.length) current.file ||= file;
      else openGroup(file);
      index += 1;
      continue;
    }

    const hunk = raw.match(/^@@+ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunk) {
      oldLine = Number(hunk[1]);
      newLine = Number(hunk[2]);
      continue;
    }

    const rows = (current || openGroup(null)).rows;
    const marker = raw[0];
    if (marker === '+') {
      rows.push({kind: 'add', oldLine: null, newLine, code: raw.slice(1)});
      newLine += 1;
    } else if (marker === '-') {
      rows.push({kind: 'delete', oldLine, newLine: null, code: raw.slice(1)});
      oldLine += 1;
    } else {
      rows.push({kind: 'context', oldLine, newLine, code: raw.slice(1)});
      oldLine += 1;
      newLine += 1;
    }
  }

  return groups.filter((group) => group.file || group.rows.length);
}

function groupsFrom(diff) {
  const groups = parsePatch(diff?.code || '');
  if (groups.length === 1 && !groups[0].file) groups[0].file = diff?.file || null;
  return groups;
}

function mergeCommits(entries) {
  const files = {};
  const intent = [];
  const transcript = [];
  const groups = [];
  const tools = {};
  const skills = {};
  const agents = {};
  let tokens = 0;
  let seconds = 0;

  const addCounts = (target, source) => {
    toolEntries(source).forEach(([name, count]) => {
      target[name] = (target[name] || 0) + (count || 0);
    });
  };

  entries.forEach((entry) => {
    addCounts(tools, entry.session?.tools);
    addCounts(skills, entry.session?.skills);
    addCounts(agents, entry.session?.agents);
    tokens += parseTokens(entry.session?.tokens);
    seconds += parseDuration(entry.session?.duration);

    Object.entries(entry.files || {}).forEach(([path, counts]) => {
      const previous = files[path] || [0, 0];
      files[path] = [previous[0] + (counts[0] || 0), previous[1] + (counts[1] || 0)];
    });
    intent.push(...(entry.intent || []).map((item) => ({...item, from: entry.label})));
    transcript.push(...(entry.transcript || []).map((turn) => ({...turn, from: entry.label})));
    groupsFrom(entry.diff).forEach((group) => groups.push({...group, from: entry.label}));
  });

  return {files, intent, transcript, groups, tools, skills, agents, tokens, seconds};
}

export function buildArchive(data = {}) {
  const authoredTimeline = Array.isArray(data.timeline) ? data.timeline : [];
  const hasAuthoredTimeline = authoredTimeline.length > 0;
  const timeline = hasAuthoredTimeline
    ? authoredTimeline
    : [{label: 'Branch summary', at: '', tone: 'seed'}];
  const scoped = timeline.some(isCommitEntry);
  const commitEntries = scoped ? timeline.filter(isCommitEntry) : authoredTimeline;
  const commitCount = commitEntries.length;
  const whole = scoped
    ? mergeCommits(commitEntries)
    : {
        intent: data.intent || [],
        files: data.files || {},
        transcript: data.transcript || [],
        groups: groupsFrom(data.diff),
        open: data.diff?.file,
        tools: data.session?.tools || {},
        skills: data.session?.skills || {},
        agents: data.session?.agents || {},
        tokens: parseTokens(data.session?.tokens),
        seconds: parseDuration(data.session?.duration),
      };

  whole.session = {
    ...(data.session || {}),
    ...(Object.keys(whole.tools || {}).length ? {tools: whole.tools} : {}),
    ...(Object.keys(whole.skills || {}).length ? {skills: whole.skills} : {}),
    ...(Object.keys(whole.agents || {}).length ? {agents: whole.agents} : {}),
    ...(whole.tokens ? {tokens: whole.tokens} : {}),
    ...(whole.seconds ? {duration: formatDuration(whole.seconds)} : {}),
  };
  whole.stats = data.stats;

  const sessions = [];
  let commitNumber = 0;
  const views = timeline.map((entry, index) => {
    const isCommit = scoped ? isCommitEntry(entry) : hasAuthoredTimeline;
    if (isCommit) commitNumber += 1;
    const session = {...pickSessionIdentity(data.session), ...(entry.session || {})};
    if (scoped && isCommit) {
      sessions.push({
        index,
        label: entry.label,
        tone: entry.tone,
        ...session,
        tokens: parseTokens(session.tokens),
        seconds: parseDuration(session.duration),
      });
    }
    const work = scoped && isCommit
      ? {
          intent: entry.intent || [],
          files: entry.files || {},
          transcript: entry.transcript || [],
          groups: groupsFrom(entry.diff),
          open: entry.diff?.file,
          session,
          stats: entry.stats,
        }
      : whole;
    return {
      ...work,
      index,
      number: isCommit ? commitNumber : 0,
      label: entry.label || `Point ${index + 1}`,
      description: entry.description || '',
      at: entry.at || '',
      tone: entry.tone || 'commit',
    };
  });

  return {
    branch: data.branch || 'Untitled branch',
    status: data.status || 'open',
    summary: data.summary || 'No branch summary was provided.',
    timeline,
    views,
    sessions,
    scoped,
    commitCount,
    dateRange: formatDateRange(timeline),
  };
}

function pickSessionIdentity(session = {}) {
  return {tool: session.tool, model: session.model};
}

export function tallyView(view, commitCount, scoped) {
  const fileEntries = Object.entries(view.files || {});
  const transcript = view.transcript || [];
  return {
    added: fileEntries.reduce((sum, [, counts]) => sum + (counts[0] || 0), 0),
    removed: fileEntries.reduce((sum, [, counts]) => sum + (counts[1] || 0), 0),
    files: fileEntries.length,
    commits: scoped && view.number ? 1 : commitCount,
    prompts: transcript.filter((turn) => 'user' in turn).length,
    responses: transcript.filter((turn) => !('user' in turn)).length,
    ...(view.stats || {}),
  };
}

export const samePath = (left, right) =>
  Boolean(left && right) &&
  (left === right || left.endsWith(`/${right}`) || right.endsWith(`/${left}`));

export function chooseInitialFile(view, previousPath = '') {
  const paths = Object.keys(view.files || {});
  return (
    paths.find((path) => path === previousPath) ||
    (view.open && paths.find((path) => samePath(path, view.open))) ||
    paths.find((path) => view.groups?.some((group) => samePath(group.file, path))) ||
    paths[0] ||
    view.open ||
    view.groups?.[0]?.file ||
    ''
  );
}

export function selectDiffGroups(view, selectedPath) {
  return (view.groups || []).filter(
    (group) => group.rows.length && samePath(group.file, selectedPath),
  );
}
