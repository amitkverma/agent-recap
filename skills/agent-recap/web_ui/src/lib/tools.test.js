import assert from 'node:assert/strict';
import test from 'node:test';

import {toolsAndSkills} from './tools.js';

test('adds up tools over prompts, most used first', () => {
  const {tools, skills} = toolsAndSkills([{tools: {Read: 2, Bash: 1}}, {tools: {Bash: 4, Edit: 2}}, {}]);
  assert.deepEqual(tools, [{name: 'Bash', uses: 5}, {name: 'Edit', uses: 2}, {name: 'Read', uses: 2}]);
  assert.deepEqual(skills, []);
});

test('names the skills the agent ran and the ones typed as a prompt', () => {
  const {tools, skills} = toolsAndSkills([
    {prompt: '/agent-recap start over', tools: {Bash: 1}},
    {prompt: 'Tidy up', tools: {Skill: 2}, skills: {simplify: 2}},
    {prompt: '/Users/me/notes.md is wrong', tools: {}},
  ]);
  assert.deepEqual(skills, [{name: '/simplify', uses: 2}, {name: '/agent-recap', uses: 1}]);
  assert.deepEqual(tools, [{name: 'Bash', uses: 1}]);
});

test('still counts skills whose names were not recorded', () => {
  assert.deepEqual(toolsAndSkills([{tools: {Skill: 3}, skills: {simplify: 1}}]).tools, [{name: 'Skill', uses: 2}]);
});
