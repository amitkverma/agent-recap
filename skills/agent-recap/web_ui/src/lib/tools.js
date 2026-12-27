// A skill or command typed at the start of a prompt. A path such as /Users/me is not one.
const TYPED = /^\/([\w:.-]+)(?=\s|$)/;

const ranked = (counts) => [...counts].filter(([, uses]) => uses > 0)
  .sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
  .map(([name, uses]) => ({name, uses}));

/** The skills and tools used over some prompts, most used first. */
export function toolsAndSkills(turns) {
  const tools = new Map();
  const skills = new Map();
  const add = (counts, name, uses) => counts.set(name, (counts.get(name) || 0) + uses);
  for (const turn of turns) {
    for (const [name, uses] of Object.entries(turn.tools || {})) add(tools, name, uses);
    for (const [name, uses] of Object.entries(turn.skills || {})) {
      add(skills, `/${name}`, uses);
      // The skill's own name says more. Older recordings only have the tool's.
      add(tools, 'Skill', -uses);
    }
    const typed = TYPED.exec(turn.prompt || '');
    if (typed) add(skills, `/${typed[1]}`, 1);
  }
  return {skills: ranked(skills), tools: ranked(tools)};
}
