import assert from 'node:assert/strict';
import test from 'node:test';
import {branchUrl, createLoader, loadJson, repoUrl} from './load.js';

const reply = (status, body) => async () => new Response(body, {status});
const tick = () => new Promise((resolve) => setImmediate(resolve));

/** Requests that answer when the test says so. */
function manual() {
  const asked = [];
  const load = (url, signal) => new Promise((resolve, reject) => asked.push({url, signal, resolve, reject}));
  return {asked, load};
}

test('asks for one branch by its whole ID', () => {
  assert.equal(branchUrl('feature/a&b'), './branch.json?id=feature%2Fa%26b');
  assert.equal(repoUrl(90), './repo.json?days=90');
});

test("passes on the server's own sentence, and has one for anything else", async () => {
  await assert.rejects(loadJson('x', {fetcher: reply(404, '{"error": "No branch is called x."}')}), {message: 'No branch is called x.', status: 404});
  await assert.rejects(loadJson('x', {fetcher: reply(500, 'oops')}), /answered with an error \(500\)/);
  await assert.rejects(loadJson('x', {fetcher: reply(200, '<html>')}), /can't read/);
  await assert.rejects(loadJson('x', {fetcher: async () => { throw new TypeError('Failed to fetch'); }}), /not answering/);
  assert.deepEqual(await loadJson('x', {fetcher: reply(200, '{"a": 1}')}), {a: 1});
});

test('never shows an answer under another address, however late it comes', async () => {
  const {asked, load} = manual();
  const loader = createLoader(load);
  const giveUp = loader.open('a', () => assert.fail('a was left before it answered'));
  giveUp();
  loader.open('b', () => {});
  asked[1].resolve('B');
  await tick();
  asked[0].resolve('A');
  await tick();
  assert.equal(loader.get('a'), undefined);
  assert.deepEqual(loader.get('b'), {data: 'B'});
  assert.equal(asked[0].signal.aborted, true);
});

test('asks once for what it already has', async () => {
  const {asked, load} = manual();
  const loader = createLoader(load);
  const leave = loader.open('a', () => {});
  asked[0].resolve('A');
  await tick();
  leave();
  loader.open('a', () => {});
  assert.equal(asked.length, 1);
  assert.deepEqual(loader.get('a'), {data: 'A'});
});

test('forgets an error on leaving, so coming back asks again', async () => {
  const {asked, load} = manual();
  const loader = createLoader(load);
  const leave = loader.open('a', () => {});
  asked[0].reject(new Error('no'));
  await tick();
  assert.equal(loader.get('a').error.message, 'no');
  leave();
  assert.equal(loader.get('a'), undefined);
  loader.open('a', () => {});
  assert.equal(asked.length, 2);
});

test('keeps only the latest few answers', async () => {
  const loader = createLoader(async (url) => url, 2);
  for (const url of ['a', 'b', 'c']) {
    loader.open(url, () => {});
    await tick();
  }
  assert.deepEqual(['a', 'b', 'c'].map((url) => Boolean(loader.get(url))), [false, true, true]);
});

test('never lets the browser answer from its own cache', async () => {
  let asked;
  const {signal} = new AbortController();
  await loadJson('x', {signal, fetcher: async (url, options) => { asked = options; return new Response('{}'); }});
  assert.deepEqual(asked, {cache: 'no-store', signal});
});

test('keeps the repo however many branches are opened, and the last several branches', async () => {
  const loader = createLoader(async (url) => url);
  loader.open(repoUrl(30), () => {});
  for (let index = 0; index < 40; index += 1) {
    loader.open(branchUrl(`b${index}`), () => {});
    await tick();
  }
  assert.ok(loader.get(repoUrl(30)));
  assert.ok(loader.get(branchUrl('b39')) && loader.get(branchUrl('b32')));
  assert.equal(loader.get(branchUrl('b0')), undefined);
});
