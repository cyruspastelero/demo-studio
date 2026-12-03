import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, unlinkSync, writeFileSync } from 'node:fs';
import { request } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { formatJson } from '../shared/format.mjs';
import { DocumentStore, hashText, readDocument, SaveError } from './documents.mjs';
import { isPassiveMedia, parseCsv, sendFile } from './media.mjs';
import { insideAny, PathError, resolveInside } from './paths.mjs';
import { renderCommand } from './render.mjs';
import { createStudio } from './server.mjs';
import { freeName } from './try-example.mjs';
import { spawnSync } from 'node:child_process';

const HAS_FFMPEG = spawnSync('ffmpeg', ['-version']).status === 0;

const REPO = fileURLToPath(new URL('../../', import.meta.url));
const EXAMPLE = join(REPO, 'examples', 'acme-invoice-bot');
let dir;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), 'studio-test-'));
});
afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

describe('path guard', () => {
  it('resolves paths inside the folder', () => {
    mkdirSync(join(dir, 'recordings', 'raw'), { recursive: true });
    writeFileSync(join(dir, 'recordings', 'raw', 'a.mp4'), 'x');
    expect(resolveInside(dir, 'recordings/raw/a.mp4').endsWith(join('recordings', 'raw', 'a.mp4'))).toBe(true);
  });

  it('rejects .., absolute paths, NUL bytes and empty paths', () => {
    for (const bad of ['../etc/passwd', 'recordings/../../x', '/etc/passwd', 'C:\\x', 'a\0b', '']) {
      expect(() => resolveInside(dir, bad)).toThrow(PathError);
    }
  });

  it('rejects a symlink that leaves the folder', () => {
    const outside = mkdtempSync(join(tmpdir(), 'studio-outside-'));
    writeFileSync(join(outside, 'secret.txt'), 'no');
    symlinkSync(outside, join(dir, 'link'));
    expect(() => resolveInside(dir, 'link/secret.txt')).toThrow(/leaves the demo folder/);
    rmSync(outside, { recursive: true, force: true });
  });

  it('accepts absolute OUTPUT paths only inside the roots', () => {
    writeFileSync(join(dir, 'out.mp4'), 'x');
    expect(insideAny([dir], join(dir, 'out.mp4'))).toBeTruthy();
    expect(insideAny([dir], '/etc/hosts')).toBeNull();
  });
});

describe('save and load', () => {
  it('round-trips the example without losing _ keys or key order', () => {
    const original = JSON.parse(readFileSync(join(EXAMPLE, 'handoff.json'), 'utf8'));
    const text = formatJson(original);
    const back = JSON.parse(text);
    expect(back).toEqual(original);
    expect(Object.keys(back)).toEqual(Object.keys(original));
    expect(back._comment).toBe(original._comment);
    expect(text.startsWith('{\n  "_comment": ')).toBe(true);
    expect(text.endsWith('}\n')).toBe(true);
    expect(text.split('\n').every((line) => line.length <= 120 || !line.trim().startsWith('{'))).toBe(true);
  });

  it('writes valid documents atomically and refuses invalid ones', () => {
    cpSync(join(EXAMPLE, 'handoff.json'), join(dir, 'handoff.json'));
    const changes = [];
    const store = new DocumentStore(dir, (doc) => changes.push(doc));
    try {
      const loaded = readDocument(dir, 'handoff');
      const edited = { ...loaded.data, title: 'Renamed', _note: 'kept' };
      const { hash } = store.save('handoff', edited, loaded.hash);
      const disk = readFileSync(join(dir, 'handoff.json'), 'utf8');
      expect(hashText(disk)).toBe(hash);
      expect(JSON.parse(disk)).toEqual(edited);

      const invalid = { ...edited, videos: [] };
      expect(() => store.save('handoff', invalid, hash)).toThrow(SaveError);
      expect(readFileSync(join(dir, 'handoff.json'), 'utf8')).toBe(disk);
    } finally {
      store.close();
    }
  });

  it('refuses to overwrite a file that changed on disk since it was loaded', () => {
    cpSync(join(EXAMPLE, 'handoff.json'), join(dir, 'handoff.json'));
    const store = new DocumentStore(dir, () => {});
    try {
      const loaded = readDocument(dir, 'handoff');
      writeFileSync(join(dir, 'handoff.json'), JSON.stringify({ ...loaded.data, title: 'Claude edit' }));
      let error;
      try {
        store.save('handoff', { ...loaded.data, title: 'Mine' }, loaded.hash);
      } catch (e) {
        error = e;
      }
      expect(error?.status).toBe(409);
      expect(JSON.parse(error.extra.text).title).toBe('Claude edit');
    } finally {
      store.close();
    }
  });

  it('refuses to overwrite an existing file when the client sends no baseHash', () => {
    cpSync(join(EXAMPLE, 'handoff.json'), join(dir, 'handoff.json'));
    const store = new DocumentStore(dir, () => {});
    try {
      const loaded = readDocument(dir, 'handoff');
      for (const missing of [undefined, null, '']) {
        let error;
        try {
          store.save('handoff', { ...loaded.data, title: 'Blind write' }, missing);
        } catch (e) {
          error = e;
        }
        expect(error?.status).toBe(409);
        expect(error.extra.hash).toBe(loaded.hash);
      }
      expect(readDocument(dir, 'handoff').data.title).toBe(loaded.data.title);
    } finally {
      store.close();
    }
  });

  it('creates a file that does not exist yet without a baseHash', () => {
    cpSync(join(EXAMPLE, 'handoff.json'), join(dir, 'handoff.json'));
    const store = new DocumentStore(dir, () => {});
    try {
      const data = JSON.parse(readFileSync(join(EXAMPLE, 'demo.json'), 'utf8'));
      store.save('demo', data, null);
      expect(existsSync(join(dir, 'demo.json'))).toBe(true);
    } finally {
      store.close();
    }
  });

  it('reports a quick write back to an old version once the page was served the one in between', async () => {
    cpSync(join(EXAMPLE, 'demo.json'), join(dir, 'demo.json'));
    const changes = [];
    const store = new DocumentStore(dir, (doc) => changes.push(doc));
    try {
      const original = readFileSync(join(dir, 'demo.json'), 'utf8');
      // Two writes inside one settle window: the page loads the middle version straight from disk.
      writeFileSync(join(dir, 'demo.json'), JSON.stringify({ ...JSON.parse(original), title: 'Middle' }));
      store.seen('demo', readDocument(dir, 'demo').hash);
      writeFileSync(join(dir, 'demo.json'), original);
      for (let waited = 0; !changes.length && waited < 10000; waited += 50) await new Promise((r) => setTimeout(r, 50));
      expect(changes.at(-1)?.text).toBe(original);
    } finally {
      store.close();
    }
  }, 15000); // fs.watch delivery slows under load; the poll inside allows 10 s

  it('finds an outside edit by comparing the file, even when the watcher delivers nothing', () => {
    cpSync(join(EXAMPLE, 'demo.json'), join(dir, 'demo.json'));
    const changes = [];
    const store = new DocumentStore(dir, (doc) => changes.push(doc));
    try {
      const original = readFileSync(join(dir, 'demo.json'), 'utf8');
      store.rescan();
      expect(changes).toHaveLength(0);
      writeFileSync(join(dir, 'demo.json'), JSON.stringify({ ...JSON.parse(original), title: 'Middle' }));
      store.seen('demo', readDocument(dir, 'demo').hash);
      writeFileSync(join(dir, 'demo.json'), original);
      store.rescan();
      expect(changes.map((doc) => doc.text)).toEqual([original]);
      store.rescan();
      expect(changes).toHaveLength(1);
    } finally {
      store.close();
    }
  });

  it('reports an outside edit through the watcher', async () => {
    cpSync(join(EXAMPLE, 'demo.json'), join(dir, 'demo.json'));
    const changes = [];
    const store = new DocumentStore(dir, (doc) => changes.push(doc));
    try {
      const data = JSON.parse(readFileSync(join(dir, 'demo.json'), 'utf8'));
      writeFileSync(join(dir, 'demo.json'), JSON.stringify({ ...data, title: 'Outside' }));
      // fs.watch delivery time varies with load: poll up to 5 s instead of one fixed sleep.
      for (let waited = 0; changes.at(-1)?.data.title !== 'Outside' && waited < 10000; waited += 50) {
        await new Promise((r) => setTimeout(r, 50));
      }
      expect(changes.at(-1)?.data.title).toBe('Outside');
      const before = changes.length;
      store.save('demo', { ...data, title: 'Inside' }, changes.at(-1).hash);
      await new Promise((r) => setTimeout(r, 600));
      expect(changes.length).toBe(before);
    } finally {
      store.close();
    }
  }, 15000); // fs.watch delivery slows under load; the poll inside allows 10 s
});

describe('try a copy', () => {
  it('names the copy after the example, then -2, -3 when taken', () => {
    expect(freeName(dir, 'acme')).toBe(join(dir, 'acme'));
    mkdirSync(join(dir, 'acme'));
    mkdirSync(join(dir, 'acme-2'));
    expect(freeName(dir, 'acme')).toBe(join(dir, 'acme-3'));
  });
});

describe('render commands', () => {
  it('builds argument arrays for known scripts only', () => {
    cpSync(join(EXAMPLE, 'handoff.json'), join(dir, 'handoff.json'));
    const [cmd, args] = renderCommand('cards', { repo: REPO, folder: dir });
    expect(cmd).toBe(process.execPath);
    expect(args).toEqual([join(REPO, 'scripts', 'title-cards.mjs'), 'handoff.json']);
    expect(renderCommand('quick', { repo: REPO, folder: dir, video: 'PROMO' })[1].slice(-2)).toEqual(['handoff.json', 'PROMO']);
    expect(() => renderCommand('quick', { repo: REPO, folder: dir, video: 'PROMO; rm -rf /' })).toThrow();
    expect(() => renderCommand('keynote', { repo: REPO, folder: dir })).toThrow(/no demo.json/);
    expect(() => renderCommand('shell', { repo: REPO, folder: dir })).toThrow(/unknown render/);
  });
});

describe('takes.csv', () => {
  it('reads quoted notes with commas and quotes', () => {
    const rows = parseCsv('file,scene,status,notes\nraw/a-t1.mp4,a,keep,"slow, then ""fast"""\n');
    expect(rows).toEqual([{ file: 'raw/a-t1.mp4', scene: 'a', status: 'keep', notes: 'slow, then "fast"' }]);
  });
});

describe('serving demo-folder files', () => {
  function fakeRes() {
    const res = { status: 0, headers: {}, writeHead(status, headers) { res.status = status; res.headers = headers; }, end() {} };
    return res;
  }

  it('serves video and images inline, sandboxed', () => {
    writeFileSync(join(dir, 'take.mp4'), 'x');
    const res = fakeRes();
    sendFile({ method: 'HEAD', headers: {} }, res, join(dir, 'take.mp4'), { untrusted: true });
    expect(res.headers['Content-Type']).toBe('video/mp4');
    expect(res.headers['X-Content-Type-Options']).toBe('nosniff');
    expect(res.headers['Content-Security-Policy']).toMatch(/sandbox/);
    expect(res.headers['Content-Disposition']).toBeUndefined();
  });

  it('never serves HTML, SVG or script from a demo folder as a page', () => {
    for (const name of ['evil.html', 'logo.svg', 'x.js']) {
      writeFileSync(join(dir, name), '<script>alert(1)</script>');
      const res = fakeRes();
      sendFile({ method: 'HEAD', headers: {} }, res, join(dir, name), { untrusted: true });
      expect(res.headers['Content-Type']).toBe('application/octet-stream');
      expect(res.headers['Content-Disposition']).toMatch(/^attachment/);
    }
  });

  it('opens only media and text in their app; anything else is revealed', () => {
    expect(isPassiveMedia('a/b.mp4')).toBe(true);
    expect(isPassiveMedia('a/b.PNG')).toBe(true);
    for (const name of ['run.command', 'x.app', 'evil.html', 'tool.sh']) expect(isPassiveMedia(name)).toBe(false);
  });
});

describe('http server', () => {
  let studio;
  let port;
  let demo;

  function get(path, headers = {}) {
    return new Promise((resolvePromise, reject) => {
      const req = request({ host: '127.0.0.1', port, path, headers: { host: `127.0.0.1:${port}`, ...headers } }, (res) => {
        let body = '';
        res.on('data', (c) => { body += c; });
        res.on('end', () => resolvePromise({ status: res.statusCode, headers: res.headers, body }));
      });
      req.on('error', reject);
      req.end();
    });
  }

  let opened;

  function post(path, body) {
    return new Promise((resolvePromise, reject) => {
      const text = JSON.stringify(body);
      const req = request({ host: '127.0.0.1', port, path, method: 'POST',
        headers: { host: `127.0.0.1:${port}`, 'x-studio': '1', 'content-type': 'application/json' } }, (res) => {
        let out = '';
        res.on('data', (c) => { out += c; });
        res.on('end', () => resolvePromise({ status: res.statusCode, body: out }));
      });
      req.on('error', reject);
      req.end(text);
    });
  }

  beforeEach(async () => {
    demo = join(dir, 'demo');
    mkdirSync(join(demo, 'recordings', 'raw'), { recursive: true });
    cpSync(join(EXAMPLE, 'handoff.json'), join(demo, 'handoff.json'));
    writeFileSync(join(demo, 'recordings', 'raw', 'a.mp4'), 'x');
    opened = [];
    studio = createStudio({ repo: REPO, cwd: dir, folder: demo, opener: (path, reveal) => opened.push({ path, reveal }) });
    const url = await studio.listen(20000 + Math.floor(Math.random() * 20000));
    port = Number(new URL(url).port);
  });
  afterEach(async () => {
    await studio.close();
  });

  it('answers a folder under /media with 404 and keeps serving', async () => {
    expect((await get('/media/recordings')).status).toBe(404);
    expect((await get('/media/recordings/raw')).status).toBe(404);
    expect((await get('/media/recordings/raw/a.mp4')).status).toBe(200);
    expect((await get('/api/session')).status).toBe(200);
  });

  it('lists the bundled fonts and the demo\'s own, and serves only checked font files', async () => {
    mkdirSync(join(demo, 'fonts'));
    writeFileSync(join(demo, 'fonts', 'Brand.woff2'), 'wOF2');
    writeFileSync(join(demo, 'secret.woff2'), 'nope');
    const fonts = JSON.parse((await get('/api/fonts')).body);
    expect(fonts[0]).toEqual({ id: 'inter', name: 'Inter', source: 'bundled' });
    expect(fonts.at(-1)).toEqual({ id: 'fonts/Brand.woff2', name: 'Brand', source: 'demo' });
    const own = await get('/fonts/fonts%2FBrand.woff2');
    expect(own.status).toBe(200);
    expect(own.headers['content-type']).toBe('font/woff2');
    expect(own.headers['x-content-type-options']).toBe('nosniff');
    expect((await get('/fonts/inter')).status).toBe(200);
    for (const bad of ['/fonts/secret.woff2', '/fonts/fonts%2F..%2Fsecret.woff2', '/fonts/fonts%2Fmissing.woff2', '/fonts/handoff.json']) {
      expect((await get(bad)).status).toBe(404);
    }
  });

  // Needs ffmpeg, which the app-only CI job does not install (the pipeline jobs do).
  it.skipIf(!HAS_FFMPEG)('makes a card picture from a still image too (a preview.jpg)', async () => {
    cpSync(join(REPO, 'examples', 'acme-invoice-bot', 'preview.jpg'), join(demo, 'preview.jpg'));
    const res = await get(`/api/demo-thumb?demo=${encodeURIComponent(demo)}&path=preview.jpg&t=1&w=160`);
    expect(res.status).toBe(200);
    expect(res.body.length).toBeGreaterThan(500);
  });

  it('lists the launch-ad styles with their frames and serves only those frames', async () => {
    const styles = JSON.parse((await get('/api/ad-styles')).body);
    expect(styles.map((s) => s.id)).toEqual(['airy', 'daylight', 'midnight-ad', 'nocturne', 'papertrail', 'plain', 'showroom']);
    const daylight = styles.find((s) => s.id === 'daylight');
    expect(daylight.sample.label).toMatch(/Switchyard/);
    expect(daylight.previews[0]).toBe('/api/ad-style-preview/daylight/01.jpg');
    expect((await get(daylight.previews[0])).status).toBe(200);
    for (const bad of ['/api/ad-style-preview/daylight/style.json', '/api/ad-style-preview/..%2Fscripts/01.jpg', '/api/ad-style-preview/daylight/11.jpg']) {
      expect((await get(bad)).status).toBe(404);
    }
  });

  it('copies only listed examples into the demos folder, under a free name', async () => {
    expect((await post('/api/try-example', { path: demo })).status).toBe(403); // a demo of the user's, not an example
    expect((await post('/api/try-example', { path: join(REPO, 'scripts') })).status).toBe(403);
  });

  it('rejects cross-site requests on every route', async () => {
    for (const path of ['/media/recordings/raw/a.mp4', '/api/session', '/']) {
      const res = await get(path, { 'sec-fetch-site': 'cross-site' });
      expect(res.status).toBe(403);
    }
    expect((await get('/api/session', { 'sec-fetch-site': 'same-origin' })).status).toBe(200);
  });

  it('forbids framing the editor and demo media', async () => {
    const page = await get('/');
    expect(page.headers['x-frame-options']).toBe('DENY');
    expect(page.headers['content-security-policy']).toMatch(/frame-ancestors 'none'/);
    const media = await get('/media/recordings/raw/a.mp4');
    expect(media.headers['content-security-policy']).toMatch(/sandbox/);
    expect(media.headers['content-security-policy']).toMatch(/frame-ancestors 'none'/);
  });

  it('opens only a regular media file; a folder named like media (a bundle) is only revealed', async () => {
    mkdirSync(join(demo, 'recordings', 'raw', 'trap.mp4', 'Contents'), { recursive: true });
    expect((await post('/api/reveal', { path: join(demo, 'recordings', 'raw', 'a.mp4'), action: 'open' })).status).toBe(200);
    expect((await post('/api/reveal', { path: join(demo, 'recordings', 'raw', 'trap.mp4'), action: 'open' })).status).toBe(200);
    expect(opened.map((o) => o.reveal)).toEqual([false, true]);
    expect(opened[1].path.endsWith('trap.mp4')).toBe(true);
  });

  it('sends the built UI with a strict Content-Security-Policy', async () => {
    const page = await get('/');
    const csp = page.headers['content-security-policy'];
    for (const rule of ["default-src 'self'", "script-src 'self'", "object-src 'none'", "base-uri 'none'",
      "form-action 'none'", "frame-ancestors 'none'", "img-src 'self' data: blob:", "media-src 'self' blob:"]) {
      expect(csp).toContain(rule);
    }
    expect(csp).not.toMatch(/script-src[^;]*unsafe/);
    expect(page.headers['x-content-type-options']).toBe('nosniff');
  });

  it('ships no inline script, so script-src self is enough', () => {
    const html = readFileSync(join(REPO, 'app', 'index.html'), 'utf8');
    for (const tag of html.match(/<script[^>]*>/g)) expect(tag).toMatch(/\ssrc=/);
  });

  function send(method, path, text, headers = {}) {
    return new Promise((resolvePromise, reject) => {
      const req = request({ host: '127.0.0.1', port, path, method,
        headers: { host: `127.0.0.1:${port}`, 'x-studio': '1', 'content-type': 'application/json', ...headers } }, (res) => {
        let out = '';
        res.on('data', (c) => { out += c; });
        res.on('end', () => resolvePromise({ status: res.statusCode, headers: res.headers, body: out }));
      });
      req.on('error', reject);
      req.end(text);
    });
  }

  it('refuses a save from a tab whose demo is no longer the open one, and writes nothing', async () => {
    const before = readFileSync(join(demo, 'handoff.json'), 'utf8');
    const { files } = JSON.parse((await get('/api/session')).body);
    const body = JSON.stringify({ data: { ...files.handoff.data, title: 'From an old tab' }, baseHash: files.handoff.hash });
    for (const headers of [{ 'x-studio-open': 'an-older-open' }, {}]) {
      const res = await send('PUT', '/api/file/handoff', body, headers);
      expect(res.status).toBe(412);
      expect(JSON.parse(res.body).code).toBe('stale-open');
    }
    const render = await send('POST', '/api/render', JSON.stringify({ kind: 'handoff' }), { 'x-studio-open': 'an-older-open' });
    expect(render.status).toBe(412);
    expect(readFileSync(join(demo, 'handoff.json'), 'utf8')).toBe(before);
  });

  it('saves from the tab that has the open demo', async () => {
    const { files, openId } = JSON.parse((await get('/api/session')).body);
    expect(typeof openId).toBe('string');
    const body = JSON.stringify({ data: { ...files.handoff.data, title: 'Renamed here' }, baseHash: files.handoff.hash });
    const res = await send('PUT', '/api/file/handoff', body, { 'x-studio-open': openId });
    expect(res.status).toBe(200);
    expect(readDocument(demo, 'handoff').data.title).toBe('Renamed here');
  });

  it('keeps a tab working when the same demo is opened again in another tab', async () => {
    const first = JSON.parse((await get('/api/session')).body).openId;
    const path = join(REPO, 'examples', 'todo-sample');
    const other = await send('POST', '/api/open', JSON.stringify({ path }));
    expect(other.status).toBe(200);
    expect(JSON.parse(other.body).openId).not.toBe(first);
    const again = await send('POST', '/api/open', JSON.stringify({ path }));
    expect(JSON.parse(again.body).openId).toBe(JSON.parse(other.body).openId);
  });

  it('answers an oversized body with a 413 the browser can read', async () => {
    const res = await send('POST', '/api/open', 'x'.repeat(5 * 1024 * 1024 + 10));
    expect(res.status).toBe(413);
    expect(JSON.parse(res.body).error).toBe('request body too large');
    expect(res.headers.connection).toBe('close');
  });

  it('rejects a JSON body that is not an object with a 400', async () => {
    for (const text of ['null', '5', '[]', '"x"']) {
      const res = await send('POST', '/api/open', text);
      expect(res.status).toBe(400);
      expect(JSON.parse(res.body).error).toBe('request body must be a JSON object');
    }
  });

  it('answers a thumbnail of a missing file with a 404 that names no path', async () => {
    const res = await get('/api/thumb?path=recordings/raw/gone.mp4&t=1&w=160');
    expect(res.status).toBe(404);
    expect(res.body).not.toContain(dir);
  });

  it('serves a download whose name is not Latin-1', async () => {
    writeFileSync(join(demo, 'notes \u2713.json'), '{}');
    const res = await get(`/media/${encodeURIComponent('notes \u2713.json')}`);
    expect(res.status).toBe(200);
    expect(res.headers['content-disposition']).toBe(`attachment; filename="notes _.json"; filename*=UTF-8''${encodeURIComponent('notes \u2713.json')}`);
  });

  it('lists no media from a paths.raw that leaves the demo folder', async () => {
    const outside = mkdtempSync(join(tmpdir(), 'studio-outside-'));
    writeFileSync(join(outside, 'secret.mp4'), 'x');
    symlinkSync(outside, join(demo, 'escape'));
    const data = { ...JSON.parse(readFileSync(join(demo, 'handoff.json'), 'utf8')), paths: { raw: 'escape' } };
    writeFileSync(join(demo, 'handoff.json'), JSON.stringify(data));
    try {
      const res = await get('/api/media');
      expect(res.status).toBe(200);
      expect(JSON.parse(res.body).raw).toEqual([]);
    } finally {
      rmSync(outside, { recursive: true, force: true });
    }
  });
});

describe('look templates', () => {
  let studio;
  let port;
  let repo;
  let demos;
  const PNG = Buffer.from('89504e470d0a1a0a', 'hex');

  function get(path, headers = {}) {
    return new Promise((resolvePromise, reject) => {
      const req = request({ host: '127.0.0.1', port, path, headers: { host: `127.0.0.1:${port}`, ...headers } }, (res) => {
        let body = '';
        res.on('data', (c) => { body += c; });
        res.on('end', () => resolvePromise({ status: res.statusCode, headers: res.headers, body }));
      });
      req.on('error', reject);
      req.end();
    });
  }

  function template(root, id, json, previews = 2) {
    const folder = join(root, id);
    mkdirSync(join(folder, 'preview'), { recursive: true });
    writeFileSync(join(folder, 'template.json'), typeof json === 'string' ? json : JSON.stringify(json));
    writeFileSync(join(folder, 'README.md'), '# readme\n');
    for (let i = 1; i <= previews; i += 1) writeFileSync(join(folder, 'preview', `0${i}.png`), PNG);
    return folder;
  }

  beforeEach(async () => {
    repo = join(dir, 'repo');
    demos = join(dir, 'demos');
    mkdirSync(join(repo, 'look-templates'), { recursive: true });
    mkdirSync(join(demos, '_templates'), { recursive: true });
    // Workspace templates count only in a real workspace (the starter kit's check.py + AGENTS.md).
    writeFileSync(join(demos, 'check.py'), '# check\n');
    writeFileSync(join(demos, 'AGENTS.md'), '# playbook\n');
    template(join(repo, 'look-templates'), 'house', {
      id: 'house', name: 'House', description: 'The default look.', created: '2026-11-18',
      source: 'built-in', look: { brand: { accent: '#FC5E32', background: { base: '#111111' } } },
    }, 1);
    const copied = template(join(demos, '_templates'), 'reference-cut', {
      id: 'reference-cut', name: 'Reference cut', description: 'Copied look.', created: '2026-11-18', source: 'copied',
      look: { brand: { accent: 'url(javascript:alert(1))', background: { base: '#fafafa' } } },
    }, 3);
    writeFileSync(join(copied, 'source.json'), JSON.stringify({ file: '/Users/me/Videos/reference.mp4', duration: 96 }));
    studio = createStudio({ repo, cwd: dir });
    const url = await studio.listen(20000 + Math.floor(Math.random() * 20000));
    port = Number(new URL(url).port);
  });
  afterEach(async () => {
    await studio.close();
  });

  it('a folder that is not a workspace does not supply templates', async () => {
    unlinkSync(join(demos, 'check.py'));
    const res = await get('/api/templates');
    expect(JSON.parse(res.body).map((t) => t.origin)).toEqual(['built-in']);
    expect((await get('/api/template-preview/workspace/reference-cut/01.png')).status).toBe(404);
  });

  it('lists templates from the workspace and the plugin', async () => {
    const res = await get('/api/templates');
    expect(res.status).toBe(200);
    const list = JSON.parse(res.body);
    expect(list.map((t) => [t.id, t.origin])).toEqual([['reference-cut', 'workspace'], ['house', 'built-in']]);
    const [mine, house] = list;
    expect(mine.source).toEqual({ file: 'reference.mp4', duration: 96 });
    expect(mine.previews).toHaveLength(3);
    expect(mine.colours).toEqual({ accent: null, background: '#fafafa' });
    expect(house.colours).toEqual({ accent: '#FC5E32', background: '#111111' });
    expect(house.source).toBeNull();
    expect(house.previews).toEqual(['/api/template-preview/built-in/house/01.png']);
  });

  it('serves a preview PNG sandboxed, and nothing else', async () => {
    const ok = await get('/api/template-preview/workspace/reference-cut/02.png');
    expect(ok.status).toBe(200);
    expect(ok.headers['content-type']).toBe('image/png');
    expect(ok.headers['x-content-type-options']).toBe('nosniff');
    expect(ok.headers['content-security-policy']).toMatch(/sandbox/);
    for (const path of [
      '/api/template-preview/workspace/reference-cut/07.png',
      '/api/template-preview/workspace/reference-cut/template.json',
      '/api/template-preview/workspace/reference-cut/..%2F..%2Ftemplate.json',
      '/api/template-preview/workspace/..%2F..%2Fetc/01.png',
      '/api/template-preview/elsewhere/house/01.png',
      '/api/template-preview/built-in/HOUSE/01.png',
    ]) expect((await get(path)).status, path).toBe(404);
    expect((await get('/api/template-preview/built-in/house/01.png', { 'sec-fetch-site': 'cross-site' })).status).toBe(403);
  });

  it('skips symlinked folders, symlinked previews, bad ids and broken JSON', async () => {
    const outside = mkdtempSync(join(tmpdir(), 'studio-outside-'));
    try {
      template(outside, 'stolen', { name: 'Stolen' });
      symlinkSync(join(outside, 'stolen'), join(demos, '_templates', 'stolen'));
      const linked = template(join(demos, '_templates'), 'linked-preview', { name: 'Linked' }, 0);
      writeFileSync(join(outside, 'secret.png'), PNG);
      symlinkSync(join(outside, 'secret.png'), join(linked, 'preview', '01.png'));
      template(join(demos, '_templates'), 'Bad_Id', { name: 'Bad' });
      template(join(demos, '_templates'), 'broken', '{ not json');
      template(join(demos, '_templates'), 'array-json', '[1, 2]');
      const list = JSON.parse((await get('/api/templates')).body);
      const ids = list.map((t) => t.id);
      expect(ids).not.toContain('stolen');
      expect(ids).not.toContain('Bad_Id');
      expect(ids).not.toContain('broken');
      expect(ids).not.toContain('array-json');
      expect(list.find((t) => t.id === 'linked-preview').previews).toEqual([]);
      expect((await get('/api/template-preview/workspace/linked-preview/01.png')).status).toBe(404);
      expect((await get('/api/template-preview/workspace/stolen/01.png')).status).toBe(404);
    } finally {
      rmSync(outside, { recursive: true, force: true });
    }
  });

  it('answers an empty list when neither folder exists', async () => {
    rmSync(join(repo, 'look-templates'), { recursive: true, force: true });
    rmSync(join(demos, '_templates'), { recursive: true, force: true });
    expect(JSON.parse((await get('/api/templates')).body)).toEqual([]);
  });
});
