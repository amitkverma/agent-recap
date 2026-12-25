import {defineTheme} from '@astryxdesign/core/theme';
import {neutralTheme} from '@astryxdesign/theme-neutral';

const SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';

/**
 * Minimal and direct: large type, open space in place of rules and boxes, soft corners, no shadows,
 * and one accent for what to press and where you are. Everything not named here stays as the neutral
 * theme has it.
 * After a change run `npm run theme`, which writes the other files in this folder.
 */
export const recapTheme = defineTheme({
  name: 'recap',
  extends: neutralTheme,
  tokens: {
    // [light, dark]
    '--color-background-surface': ['#ffffff', '#0f0f0f'],
    '--color-background-body': ['#ffffff', '#0f0f0f'],
    '--color-background-card': ['#ffffff', '#0f0f0f'],
    '--color-background-popover': ['#ffffff', '#1a1a1a'],
    '--color-background-muted': ['#f6f6f6', '#1c1c1c'],
    '--color-text-primary': ['#111111', '#f2f2f2'],
    '--color-text-secondary': ['#595959', '#b3b3b3'],
    '--color-icon-primary': ['#111111', '#f2f2f2'],
    '--color-icon-secondary': ['#6b6b6b', '#a0a0a0'],
    '--color-border': ['#e5e5e5', '#2e2e2e'],
    '--color-border-emphasized': ['#858585', '#7a7a7a'],

    // The one accent: what is chosen, where you are, and what can be pressed.
    '--color-accent': ['#456aa5', '#a6bde0'],
    '--color-accent-muted': ['#eef2f8', '#232d3e'],
    '--color-text-accent': ['#456aa5', '#a6bde0'],
    '--color-icon-accent': ['#456aa5', '#a6bde0'],
    '--color-on-accent': ['#ffffff', '#0f0f0f'],
    '--color-background-blue': ['#eef2f8', '#232d3e'],
    '--color-border-blue': ['#456aa5', '#a6bde0'],
    '--color-text-blue': ['#456aa5', '#a6bde0'],
    '--color-icon-blue': ['#456aa5', '#a6bde0'],

    // Marks in the timelines: quiet, but still 3:1 against the page.
    '--color-icon-green': ['#5b8765', '#8fb596'],
    '--color-icon-red': ['#a5575c', '#d9a3a3'],
    '--color-icon-orange': ['#a9764a', '#d3a67e'],
    // A bar over the timeline. The point under it says the same, so it can be paler than that.
    '--color-bar': ['#cdd3dd', '#3f4756'],

    '--font-family-body': SANS,
    '--font-family-heading': SANS,
    '--font-size-xs': '0.6875rem',
    '--text-heading-1-size': 'var(--font-size-4xl)',
    '--text-heading-1-weight': 'var(--font-weight-bold)',
    '--text-heading-1-leading': '1.1',
    '--text-heading-2-size': 'var(--font-size-lg)',
    '--text-heading-2-weight': 'var(--font-weight-semibold)',
    '--text-heading-2-leading': '1.4',
    '--text-body-leading': '1.5',

    '--radius-inner': '4px',
    '--radius-element': '8px',
    '--radius-container': '12px',
    '--radius-page': '0px',

    // A thin outline tells a layer from the page, in place of a shadow.
    '--shadow-low': '0 0 0 1px var(--color-border)',
    '--shadow-med': '0 0 0 1px var(--color-border-emphasized)',
    '--shadow-high': '0 0 0 1px var(--color-border-emphasized)',
    '--shadow-inset-hover': 'inset 0 0 0 1px var(--color-accent)',
    '--shadow-inset-selected': 'inset 0 0 0 2px var(--color-accent)',

    // Missing from the neutral theme: the rule beside a quote, and the size of a name in a drawing,
    // between small and base.
    '--border-width-rule': '2px',
    '--font-size-label': '0.8125rem',
  },
  components: {
    heading: {
      'level:1': {letterSpacing: '-0.025em'},
    },
    token: {base: {borderRadius: 'var(--radius-inner)'}},
  },
});
