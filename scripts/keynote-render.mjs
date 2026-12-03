// Renders the keynote cut's graphics with headless Chrome: background keyframes, the window card and
// mask, and every unique overlay frame, as PNGs. build-keynote.py writes the job file and calls this.
// Usage: node keynote-render.mjs <job.json>
// Safety: every output path must sit inside the job's work folder; fonts load only from the
// plugin's assets/fonts or, for a pill font picked in the editor, a file inside the demo's fonts/
// folder (fonts.mjs checks it); images must be data: URIs; every network request is blocked.
import { existsSync, lstatSync, readFileSync, realpathSync } from 'node:fs';
import { dirname, isAbsolute, join, resolve, sep } from 'node:path';
import { FontError, fontFaceCss } from './fonts.mjs';
import { PLUGIN_ROOT, launchChrome, loadPlaywright } from './pw.mjs';
import { blockRequests } from './card-safety.mjs';
import { html, render } from './keynote-page.mjs';

const FONT_FILE = /^[A-Za-z][A-Za-z0-9-]*\.woff2$/;
const IMAGE = /^data:image\/(png|jpeg|webp|svg\+xml);base64,[A-Za-z0-9+/=]+$/;
const HEX = /^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$/;
// window.shadow from a look template: the same allow-list as schemas/template.schema.json.
const SHADOW = /^(none|(?:inset|-?[0-9]{1,4}(?:\.[0-9]{1,4})?(?:px)?|#[0-9A-Fa-f]{3,8}|rgba?\([0-9]{1,3}, ?[0-9]{1,3}, ?[0-9]{1,3}(?:, ?(?:0|1|0?\.[0-9]{1,4}))?\))(?:,? (?:inset|-?[0-9]{1,4}(?:\.[0-9]{1,4})?(?:px)?|#[0-9A-Fa-f]{3,8}|rgba?\([0-9]{1,3}, ?[0-9]{1,3}, ?[0-9]{1,3}(?:, ?(?:0|1|0?\.[0-9]{1,4}))?\))){0,39})$/;

function fail(message) {
  console.error(`keynote-render: ${message}`);
  process.exit(1);
}

const jobPath = process.argv[2];
if (!jobPath || !existsSync(jobPath)) fail('usage: node keynote-render.mjs <job.json>');
const job = JSON.parse(readFileSync(jobPath, 'utf8'));
const outDir = realpathSync(job.out_dir);

function outPath(relative) {
  if (typeof relative !== 'string' || !relative || isAbsolute(relative) || relative.split(/[\\/]/).includes('..')) {
    fail(`output path ${JSON.stringify(relative)} must be relative to the work folder`);
  }
  const full = resolve(outDir, relative);
  if (!full.startsWith(outDir + sep)) fail(`output path ${relative} leaves the work folder`);
  // A symlinked folder on the way (e.g. png/ -> elsewhere) must not redirect the write. The folder may
  // not exist yet (the screenshot creates it), so check the nearest one that does.
  // lstat, not existsSync: a dangling link counts as there, and realpath then refuses it.
  const present = (path) => { try { lstatSync(path); return true; } catch { return false; } };
  let parent = dirname(full);
  while (!present(parent)) parent = dirname(parent);
  let realParent = null;
  try { realParent = realpathSync(parent); } catch (error) { fail(`cannot resolve ${parent}: ${error.message}`); }
  if (realParent !== outDir && !realParent.startsWith(outDir + sep)) {
    fail(`${dirname(full)} resolves outside the work folder; remove the symlink`);
  }
  let leaf = null;
  try { leaf = lstatSync(full); } catch { /* new file */ }
  if (leaf?.isSymbolicLink()) fail(`${full} is a symlink; refusing to write through it`);
  return full;
}

function fontFace(family, file, weight) {
  if (!FONT_FILE.test(file)) fail(`font file name ${file} is not allowed`);
  const data = readFileSync(join(PLUGIN_ROOT, 'assets', 'fonts', file)).toString('base64');
  return `@font-face { font-family: '${family}'; src: url(data:font/woff2;base64,${data}) format('woff2');`
    + ` font-weight: ${weight}; font-style: normal; font-display: block; }\n`;
}

// A font file from the demo's fonts/ folder (checked by fonts.mjs), under the given CSS family.
function demoFace(id, family) {
  try {
    return fontFaceCss(job.demo_dir, id, family);
  } catch (error) {
    if (error instanceof FontError) fail(error.message);
    throw error;
  }
}

const font = job.font;
// The brand font: a bundled file, or the product's own file in the demo's fonts/ folder.
let faces = font.text_demo ? demoFace(font.text_demo, 'DS Text') : fontFace('DS Text', font.text, '100 900');
// Fonts picked for single pills in the editor: bundled or the demo's fonts/ folder, checked by fonts.mjs.
for (const id of job.text_fonts || []) faces += demoFace(id);
const display = Object.entries(font.display || {});
if (font.display_demo) faces += demoFace(font.display_demo, 'DS Display');
else {
  faces += display.length ? display.map(([w, file]) => fontFace('DS Display', file, w)).join('')
    : fontFace('DS Display', font.display_text || font.text, '100 900');
}

const colors = job.colors;
for (const [key, value] of Object.entries(colors)) {
  for (const v of [value].flat()) if (typeof v === 'string' && !HEX.test(v)) fail(`colour ${key} is not #hex`);
}
// Look geometry (pill, highlight box, title weight) goes into CSS: numbers only, finite and in range.
const LOOK_DEFAULT = { pill: { centerY: 984, height: 68, radius: 16, fontSize: 30, ink: 1 },
  box: { stroke: 3, radius: 12, fill: 0.07, halo: 0.1, haloWidth: 6 }, title: { weight: 500, left: 1 } };
const look = {};
for (const [group, values] of Object.entries(LOOK_DEFAULT)) {
  look[group] = {};
  for (const [key, fallback] of Object.entries(values)) {
    const v = job.look?.[group]?.[key] ?? fallback;
    if (typeof v !== 'number' || !Number.isFinite(v) || v < 0 || v > 2000) fail(`look ${group}.${key} is not a number in range`);
    look[group][key] = v;
  }
}
for (const [id, uri] of Object.entries(job.images || {})) if (!IMAGE.test(uri)) fail(`image ${id} is not a data: image`);
for (const entry of [...(job.static || []), ...(job.frames || [])]) {
  const shadow = entry?.state?.window?.shadow;
  if (shadow !== undefined && (typeof shadow !== 'string' || !SHADOW.test(shadow))) fail('window shadow is not an allowed box-shadow');
}

const { chromium } = await loadPlaywright();
const browser = await launchChrome(chromium);
let painted = [];
let custom = []; // painted families that came from a loaded font file (bundled or the demo's), not the system
let titleCap = null; // the title font's cap height as a share of its size (check-cut.py T2)
try {
  // One fixed viewport, tall enough for the window card; every shot is a clip of it. Resizing the
  // viewport between shots sometimes captured a stale layout (a mask with square bottom corners).
  const context = await browser.newContext({ viewport: { width: 1920, height: 1140 }, deviceScaleFactor: 1 });
  await blockRequests(context);
  const page = await context.newPage();
  await page.setContent(html(colors, faces, look));
  await page.evaluate(async () => {
    await document.fonts.load("500 132px 'DS Display'");
    await document.fonts.load("400 42px 'DS Display'");
    await document.fonts.load("500 30px 'DS Text'");
    await document.fonts.ready;
  });
  await page.addScriptTag({ content: `window.__render = ${render.toString()};` });
  const draw = (state) => page.evaluate(([s, images, styles]) => window.__render(s, images, styles),
    [state, job.images || {}, job.styles]);

  const groups = [
    ['backgrounds', job.backgrounds || [], false, null],
    ['static', job.static || [], true, null],
    ['overlay', job.frames || [], true, null],
  ];
  for (const [stage, list, transparent] of groups) {
    for (const [i, entry] of list.entries()) {
      const [width, height] = entry.size || [1920, 1080];
      if (!(width > 0 && width <= 1920 && height > 0 && height <= 1140)) fail(`frame size ${width}x${height} is too big`);
      await draw(entry.state);
      await page.screenshot({ path: outPath(entry.path), omitBackground: transparent, type: 'png',
        clip: { x: 0, y: 0, width, height } });
      if ((i + 1) % 25 === 0 || i + 1 === list.length) console.log(`PROGRESS render-${stage} ${i + 1}/${list.length}`);
    }
  }

  // Which font Chrome actually painted (quality-bar typography check).
  if (job.font_probe) {
    await draw(job.font_probe);
    // Wait until the bundled faces are loaded and the probe text has painted: on a busy machine
    // the platform-font query can otherwise answer before layout uses them (and return nothing).
    await page.evaluate(() => document.fonts.ready);
    const cdp = await context.newCDPSession(page);
    await cdp.send('DOM.enable');
    await cdp.send('CSS.enable');
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const found = [];
      const loaded = [];
      const { root } = await cdp.send('DOM.getDocument');
      for (const selector of ['#title .w', '#pilltext .w']) {
        const { nodeId } = await cdp.send('DOM.querySelector', { nodeId: root.nodeId, selector });
        if (!nodeId) continue;
        const { fonts } = await cdp.send('CSS.getPlatformFontsForNode', { nodeId });
        found.push(...fonts.map((f) => f.familyName));
        loaded.push(...fonts.filter((f) => f.isCustomFont).map((f) => f.familyName));
      }
      if (found.length) { painted = found; custom = loaded; break; }
      await page.waitForTimeout(150);
    }
    // The ink height of a capital H in the title's own font, size and weight, so the checker
    // knows what a title word's cap height should be in any font, not only Inter's 0.727.
    titleCap = await page.evaluate(() => {
      const word = document.querySelector('#title .w');
      if (!word) return null;
      const style = getComputedStyle(word);
      const size = parseFloat(style.fontSize);
      const context = document.createElement('canvas').getContext('2d');
      context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const cap = context.measureText('H').actualBoundingBoxAscent / size;
      return Number.isFinite(cap) && cap > 0.3 && cap < 1 ? Math.round(cap * 10000) / 10000 : null;
    });
  }
} finally {
  await browser.close().catch(() => {});
}
console.log(`FONTS ${JSON.stringify([...new Set(painted)])}`);
console.log(`CUSTOM ${JSON.stringify([...new Set(custom)])}`);
console.log(`CAP ${JSON.stringify(titleCap)}`);
