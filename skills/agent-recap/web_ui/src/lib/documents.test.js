import assert from 'node:assert/strict';
import test from 'node:test';

import {documentRows, needsJira} from './documents.js';

test('always gives the four rows in order, and none for older data', () => {
  assert.equal(documentRows({}), null);
  const rows = documentRows({documents: [{kind: 'jira', items: [{name: 'SHOP-1', url: 'https://x.atlassian.net/browse/SHOP-1'}]}]});
  assert.deepEqual(rows.map((row) => [row.label, row.items.length]), [['PRD', 0], ['ADR', 0], ['Technical Spec', 0], ['Jira Ticket', 1]]);
  assert.equal(needsJira(rows), false);
});

test('says why something has no link, and never links to anything but a web page', () => {
  const [{items}, , , jira] = documentRows({documents: [
    {kind: 'prd', items: [{name: 'a.md', path: 'docs/a.md', url: null, why: 'not_pushed'}, {name: 'b.md', url: 'javascript:alert(1)'}]},
    {kind: 'jira', items: [{name: 'SHOP-1', url: null, why: 'no_jira'}]},
  ]});
  assert.deepEqual(items.map(({url, reason, title}) => [url, reason, title]), [[null, 'Not pushed yet', 'docs/a.md'], [null, 'No link found', 'b.md']]);
  assert.equal(needsJira([jira]), true);
});
