export function formatTokens(value) {
  const compact = (amount) => String(amount >= 100 ? Math.round(amount) : Math.round(amount * 10) / 10);
  if (value >= 1e9) return `${compact(value / 1e9)}B`;
  if (value >= 1e6) return `${compact(value / 1e6)}M`;
  if (value >= 1e3) return `${compact(value / 1e3)}K`;
  return String(value || 0);
}

export function formatDuration(start, end) {
  const seconds = Math.round((Date.parse(end) - Date.parse(start)) / 1000);
  if (!(seconds > 0)) return '';
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ''}`;
}

const show = (value, options) => {
  const date = new Date(value ?? NaN);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('en-US', options);
};

export const formatDay = (value) => show(value, {month: 'short', day: 'numeric'});
export const formatMonth = (value) => show(value, new Date(value).getMonth() ? {month: 'short'} : {month: 'short', year: 'numeric'});
export const formatClock = (value) => show(value, {hour: 'numeric', minute: '2-digit'});
export const formatMoment = (value) =>
  show(value, {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
export const formatDate = (value) =>
  show(value, {month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit'});

export function formatRange(start, end) {
  const full = (value) => show(value, {month: 'short', day: 'numeric', year: 'numeric'});
  const [from, to] = [full(start), full(end)];
  if (!from || !to || from === to) return from || to;
  return from.slice(-4) === to.slice(-4) ? `${formatDay(start)} – ${to}` : `${from} – ${to}`;
}

/** The days something ran over, without the year: "Nov 3" or "Nov 3 – Nov 5". */
export const formatDays = (start, end) =>
  [...new Set([formatDay(start), formatDay(end)])].filter(Boolean).join(' – ');

export const formatNumber = (value) => (value || 0).toLocaleString('en-US');

export const count = (number, noun) => `${formatNumber(number)} ${noun}${number === 1 ? '' : noun.endsWith('ch') ? 'es' : 's'}`;
