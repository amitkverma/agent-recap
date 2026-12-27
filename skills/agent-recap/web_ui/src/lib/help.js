import {isBranchPage} from './steps.js';

/** What the help says. The commands are what /agent-recap understands; SKILL.md has the full list. */
export const STEPS = [
  {page: 'repo', title: 'Pick a branch', text: 'See which are active, merged or stuck, and who works on them.'},
  {page: 'branch', title: 'Read its story', text: 'What was required, how it was designed, what changed, then the highlights.'},
  {page: 'detail', title: 'Check the evidence', text: 'Open a highlight or prompt for the conversation and the code it changed.'},
];

export const COMMANDS = [
  {text: '/agent-recap', does: 'Write up your current branch and open it. The first time, it asks before recording anything.'},
  {text: '/agent-recap show the whole repo', does: 'Open the timeline of every recent branch.'},
  {text: '/agent-recap rename highlight 2', does: 'Change a title, a reason or the summary. Your wording is kept.'},
  {text: '/agent-recap pin highlight 2', does: 'Keep a highlight as it is, whatever happens later.'},
  {text: '/agent-recap share this branch', does: 'Preview a file for teammates. Nothing is written until you agree.'},
  {text: '/agent-recap turn recording off', does: 'Stop recording this repo. What was recorded stays.'},
];

export const KEYS = [
  {keys: ['left', 'right'], does: 'Step through a branch: its requirements, design and change, each highlight, then the files changed. On a prompt, each prompt'},
  {keys: ['enter'], does: 'Open the one you are on'},
  {keys: ['escape'], does: 'Go up one level'},
  {keys: ['?'], does: 'Open this help'},
];

/** Which step a page belongs to. */
export const stepOf = (page) => (page === 'repo' ? page : isBranchPage(page) ? 'branch' : 'detail');
