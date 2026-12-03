// The preview page in a real browser, end to end: the user picks a look, colours, a vibe and music, types a
// comment and presses a button; the agent's `storyboard.py --serve` must save all of it, print the
// decision and exit, so the agent carries on without the user going back to the chat.
// Run: node tests/test_preview_page.mjs   (needs Chrome, like the smoke test)
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchChrome, loadPlaywright } from '../scripts/pw.mjs';

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..');

function serve(demo) {
  const child = spawn('python3', ['-I', join(REPO, 'scripts', 'storyboard.py'), '--serve', join(demo, 'demo.json')]);
  let out = '';
  child.stdout.on('data', (chunk) => { out += chunk; });
  child.stderr.on('data', (chunk) => { out += chunk; });
  const url = new Promise((ok, fail) => {
    // A cold CI runner can take well over 15 s to start Python the first time; 60 s still catches a hang.
    const timer = setTimeout(() => fail(new Error(`no OUTPUT url from --serve in 60 s:\n${out}`)), 60000);
    child.stdout.on('data', () => {
      const found = out.match(/OUTPUT (http:\/\/127\.0\.0\.1:\d+\/)/);
      if (found) { clearTimeout(timer); ok(found[1]); }
    });
    child.on('exit', (code) => { clearTimeout(timer); fail(new Error(`--serve exited (${code}) before printing its url:\n${out}`)); });
  });
  const exited = new Promise((ok) => child.on('exit', (code) => ok(code)));
  return { child, url, exited, output: () => out };
}

async function within(promise, ms, what) {
  let timer;
  const late = new Promise((_, fail) => { timer = setTimeout(() => fail(new Error(what)), ms); });
  try { return await Promise.race([promise, late]); } finally { clearTimeout(timer); }
}

async function round(browser, act) {
  const demo = mkdtempSync(join(tmpdir(), 'preview-page-'));
  execFileSync('python3', ['-I', join(REPO, 'tests', 'preview_fixture.py'), demo]);
  const server = serve(demo);
  try {
    const page = await browser.newPage();
    const failures = [];
    page.on('pageerror', (error) => failures.push(String(error)));
    page.on('response', (response) => { if (response.status() >= 400) failures.push(`${response.status()} ${response.url()}`); });
    await page.goto(await server.url);
    await page.waitForFunction(() => document.getElementById('comment-status').textContent.includes('save for the agent'));
    await act(page);
    const code = await within(server.exited, 10000, `--serve did not exit after the decision:\n${server.output()}`);
    assert.equal(code, 0, server.output());
    assert.deepEqual(failures, [], 'page errors or failed requests');
    await page.close();
    return { saved: JSON.parse(readFileSync(join(demo, 'storyboard', 'comments.json'), 'utf8')), output: server.output() };
  } finally {
    server.child.kill();
    rmSync(demo, { recursive: true, force: true });
  }
}

const { chromium } = await loadPlaywright();
const browser = await launchChrome(chromium);
let passed = 0;
try {
  // Nothing touched: approving hands every pick to the agent.
  const plain = await round(browser, async (page) => {
    assert.equal(await page.locator('input[type=radio]:checked').count(), 4);
    assert.equal(await page.locator('.option .pics img').count(), 2, 'each look shows a picture of this demo');
    await page.click('#approve');
    await page.waitForSelector('body.done');
    assert.match(await page.locator('.sent').textContent(), /Approved/);
  });
  assert.equal(plain.saved.decision, 'approved');
  assert.deepEqual([plain.saved['choice-look'], plain.saved['choice-colours'], plain.saved['choice-vibe'], plain.saved['choice-music']],
    ['auto', 'auto', 'auto', 'auto']);
  assert.match(plain.output, /DECISION approved/);
  console.log('  ok  approve with "You decide" everywhere hands the style to the agent');
  passed += 1;

  // Picks and comments, then Send changes.
  const changes = await round(browser, async (page) => {
    for (const [group, value] of [['look', 'paper'], ['colours', 'warm'], ['vibe', 'punchy']]) {
      await page.locator(`label.option:has(input[name="choice-${group}"][value="${value}"])`).click();
    }
    await page.fill('textarea[data-comment="01"]', 'Too tight: show the whole page');
    await page.fill('textarea[data-comment="overall"]', 'Shorter intro');
    await page.click('#send-changes');
    await page.waitForSelector('body.done');
  });
  assert.equal(changes.saved.decision, 'changes');
  assert.equal(changes.saved['choice-look'], 'paper');
  assert.equal(changes.saved['choice-colours'], 'warm');
  assert.equal(changes.saved['choice-vibe'], 'punchy');
  assert.equal(changes.saved['01'], 'Too tight: show the whole page');
  for (const line of ['DECISION changes', 'PICK look: paper', 'PICK colours: warm', 'PICK vibe: punchy',
    'COMMENT 01: Too tight: show the whole page', 'COMMENT overall: Shorter intro']) {
    assert.ok(changes.output.includes(line), `--serve output lacks "${line}":\n${changes.output}`);
  }
  console.log('  ok  picks and comments reach the agent when the user sends changes');
  passed += 1;

  // Music: every free bed can be played, and the user's own file is added, played back and picked.
  const music = await round(browser, async (page) => {
    const beds = await page.locator('.options.music audio[src^="music/bed-"]').evaluateAll((list) => list.map((a) => a.src));
    assert.ok(beds.length >= 4, 'the free beds are offered');
    for (const src of beds) {
      const playable = await within(page.evaluate(async (url) => {
        const response = await fetch(url);
        return response.ok && response.headers.get('content-type') === 'audio/mpeg' && (await response.arrayBuffer()).byteLength > 100000;
      }, src), 15000, `fetching ${src} hung`);
      assert.ok(playable, `${src} does not play`);
    }
    await page.setInputFiles('#own-music', { name: 'theme.mp3', mimeType: 'audio/mpeg', buffer: Buffer.concat([Buffer.from('ID3'), Buffer.alloc(512)]) });
    await page.waitForSelector('#own-player:not([hidden])');
    assert.ok(await page.locator('input[name="choice-music"][value="own"]').isChecked(), 'adding a file picks it');
    assert.equal(await within(page.evaluate(async () => (await fetch('/music/own')).status), 15000, 'fetching /music/own hung'), 200);
    await page.click('#approve');
    await page.waitForSelector('body.done');
  });
  assert.equal(music.saved['choice-music'], 'own');
  assert.ok(music.output.includes('PICK music: own'), music.output);
  console.log('  ok  the user can listen to each free bed or add their own music');
  passed += 1;
} finally {
  await browser.close().catch(() => {});
}
console.log(`${passed} passed`);
