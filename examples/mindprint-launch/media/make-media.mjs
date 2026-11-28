#!/usr/bin/env node
// Renders the stills for the mindprint ad from real output: it runs the mindprint CLI on the
// Franklin example and screenshots the results (and one case card from its SKILL.md) as plain pages.
// Usage: node examples/mindprint-launch/media/make-media.mjs <path to a mindprint checkout>
import { spawnSync } from 'node:child_process';
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = process.argv[2] && resolve(process.argv[2]);
if (!repo) { console.error('usage: make-media.mjs <mindprint checkout>'); process.exit(2); }
const fonts = pathToFileURL(join(here, '../../../assets/fonts')).href;
const example = 'examples/benjamin-franklin-mind';

function cli(...args) {
  const r = spawnSync('python3', ['skills/mindprint/scripts/mindprint.py', ...args], { cwd: repo, encoding: 'utf8' });
  if (r.status !== 0) throw new Error(`mindprint ${args.join(' ')} exited ${r.status}: ${r.stderr}`);
  return r.stdout.trim().split('\n');
}
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

const page = (body) => `<!doctype html><meta charset="utf-8"><style>
@font-face{font-family:GM;src:url(${fonts}/GeistMonoVariable.woff2)}
@font-face{font-family:G;src:url(${fonts}/GeistVariable.woff2)}
html,body{margin:0;width:1600px;height:900px;background:#fff;color:#1c1c19;overflow:hidden}
.term{font:34px/1.7 GM;padding:64px 76px}.term div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cmd{color:#1c1c19;margin-bottom:18px}.cmd b{color:#3346b8}
.pass{color:#1e8a55;font-weight:600}.dim{color:#8a8a86}
.doc{font:42px/1.5 G;padding:80px 100px;max-width:1420px}
.doc .path{font:22px GM;color:#8a8a86;margin-bottom:36px}
.doc h3{font:600 64px/1.15 G;margin:0 0 30px}
.doc p{margin:0 0 18px}.doc .k{font-weight:600}
.doc mark{background:#f6d468;padding:0 4px}.doc code{font:34px GM;color:#3346b8}
</style><body>${body}</body>`;

function terminal(command, lines) {
  const rows = lines.map((l) => {
    const m = /^PASS (\S+:)?(.*)$/.exec(l);
    return m ? `<div><span class="pass">PASS</span> ${esc(m[1] || '')}<span class="dim">${esc(m[2])}</span></div>` : `<div>${esc(l)}</div>`;
  });
  return page(`<div class="term"><div class="cmd">$ <b>mindprint</b> ${esc(command)}</div>${rows.join('')}</div>`);
}

const status = cli('status', example);
const quotes = cli('quotes', example, '--strict').filter((l) => l.startsWith('PASS quote: SKILL.md')).slice(0, 8)
  .map((l) => l.replace(/^PASS quote: SKILL\.md:\d+: /, 'PASS ').replace(' found in sources/', ' found in '));
const check = cli('check', example, '--strict').filter((l) => !l.startsWith('PASS quote'));

// The first case card in the Franklin skill, as written.
const skill = readFileSync(join(repo, example, 'SKILL.md'), 'utf8').split('\n');
const at = skill.findIndex((l) => l.startsWith('### Hand over a procedure'));
if (at < 0) throw new Error('the Franklin case card "Hand over a procedure" is not in SKILL.md');
const [heading, ...card] = skill.slice(at, at + 4);
const cardHtml = card.map((l) => {
  const m = /^(When|I do|Example):(.*)$/.exec(l);
  let rest = esc(m ? m[2] : l).replace(/(&quot;|")([^"]+)"/, '<mark>"$2"</mark>').replace(/\[(S\d+)\]/g, '<code>[$1]</code>');
  return `<p>${m ? `<span class="k">${m[1]}:</span>` : ''}${rest}</p>`;
}).join('');

const tmp = mkdtempSync(join(tmpdir(), 'mindprint-media-'));
const shots = {
  'status.png': terminal(`status ${example.split('/').pop()}`, status),
  'quotes.png': terminal(`quotes ${example.split('/').pop()} --strict`, quotes),
  'check.png': terminal(`check ${example.split('/').pop()} --strict`, check),
  'case-card.png': page(`<div class="doc"><div class="path">benjamin-franklin-mind/SKILL.md</div><h3>${esc(heading.replace(/^### /, ''))}</h3>${cardHtml}</div>`),
};
const { chromium } = createRequire(join(here, '../../../package.json'))('playwright-core');
const browser = await chromium.launch({ channel: 'chrome' });
try {
  const tab = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 2 });
  // The homepage, first screen, from the checkout's site/ folder.
  await tab.goto(pathToFileURL(join(repo, 'site/index.html')).href);
  await tab.evaluate(() => document.fonts.ready);
  await tab.waitForTimeout(1500);
  await tab.screenshot({ path: join(here, 'homepage.png') });
  console.log(join(here, 'homepage.png'));
  for (const [name, html] of Object.entries(shots)) {
    const file = join(tmp, name.replace('.png', '.html'));
    writeFileSync(file, html);
    await tab.goto(pathToFileURL(file).href);
    await tab.evaluate(() => document.fonts.ready);
    await tab.screenshot({ path: join(here, name) });
    console.log(join(here, name));
  }
} finally {
  await browser.close();
}
