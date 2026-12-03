// Local sink for Chrome screencast frames posted from the Playwright session.
// POST /start?take=<name>  -> creates <rec>/frames/<name>/ (clearing an earlier take's frames,
//                              ts.txt, end.txt and blur.jsonl there), resets the index
// POST /frame  {ts, b64}    -> writes fNNNNN.jpg and records its timestamp; replies "skip" for a
//                              repeat inside 1/30 s, "full" once the take hit MAX_FRAMES
// POST /blur   {x,y,w,h,t[,until]} -> appends a post-encode blur box (CSS px, epoch s)
// POST /click  {t}            -> appends a click time (epoch s) for the cut's click sound
// POST /stop                -> writes ts.txt (timestamps) + end.txt (stop time)
// Run from the recordings dir: node frame-receiver.mjs [recordings-dir]
// Env: DEMO_RX_PORT (default 8765), DEMO_MIN_FREE_GB (default 4)
//
// Any website open in the browser can send requests to 127.0.0.1, so every request must carry
// the x-rx-token header with this run's random token. The token is written to
// <recordings>/.rx-token (mode 0600, a JSON map of port -> token); mk-scene.sh, mk-lib.sh and
// rec.mjs read it and put it into the scene code. A web page cannot add a custom header to a
// cross-origin request without a CORS preflight, which this server never approves. Requests
// with an Origin header, or a Host other than 127.0.0.1/localhost on this port, are refused too.
import { createServer } from "node:http";
import { randomBytes, timingSafeEqual } from "node:crypto";
import {
  closeSync, constants, existsSync, lstatSync, mkdirSync, openSync, readdirSync, readFileSync, renameSync, statfsSync,
  unlinkSync, writeFileSync, writeSync,
} from "node:fs";
import { join, resolve } from "node:path";

const recordings = resolve(process.argv[2] || process.cwd());
const root = join(recordings, "frames");
const port = Number(process.env.DEMO_RX_PORT || 8765);
const minFreeBytes = Number(process.env.DEMO_MIN_FREE_GB || 4) * 1024 ** 3;
const MIN_GAP = 1 / 30; // cap at 30fps; terminals and consoles repaint constantly
const MAX_FRAMES = 5400; // 3 min at 30fps, hard stop per take
const MAX_FRAME_BODY = 16 * 1024 * 1024; // one 2880x1620 JPEG as base64 JSON is ~1-3 MB
const MAX_SMALL_BODY = 4 * 1024;
// Letters, digits, _ . -; may start with _ (scenes name working takes _tmpNN). No slashes, no "..".
const TAKE = /^[A-Za-z0-9_][\w.-]*$/;
const MAX_COORD = 100_000;
const TOKEN_FILE = join(recordings, ".rx-token");
// What a take writes; cleared on /start so a re-recorded take never keeps old frames or blur boxes.
const TAKE_FILE = /^(f\d+\.jpg|ts\.txt|end\.txt|blur\.jsonl|clicks\.jsonl)$/;

if (!Number.isInteger(port) || port < 1 || port > 65535) {
  console.error(`[frame-receiver] DEMO_RX_PORT must be a port number, got ${process.env.DEMO_RX_PORT}`);
  process.exit(1);
}

// Recordings folders may come from other people. Every folder written into must be a real folder
// and every file is opened with O_NOFOLLOW, so a symlink planted in frames/ cannot send a frame,
// blur box or timestamp file anywhere else.
function realDir(path) {
  mkdirSync(path, { recursive: true });
  const stat = lstatSync(path);
  if (stat.isSymbolicLink() || !stat.isDirectory()) throw new HttpError(409, `${path} is a symlink or not a folder; refusing to write into it`);
  return path;
}

function writeNoFollow(path, data, { append = false } = {}) {
  let leaf = null;
  try { leaf = lstatSync(path); } catch { /* new file */ }
  if (leaf && (leaf.isSymbolicLink() || !leaf.isFile())) throw new HttpError(409, `${path} is a symlink or not a file; refusing to write it`);
  const flags = constants.O_WRONLY | constants.O_CREAT | constants.O_NOFOLLOW | (append ? constants.O_APPEND : constants.O_TRUNC);
  const fd = openSync(path, flags, 0o644);
  try {
    writeSync(fd, data);
  } finally {
    closeSync(fd);
  }
}

const token = randomBytes(24).toString("hex");
const tokenBuffer = Buffer.from(token);
const allowedHosts = new Set([`127.0.0.1:${port}`, `localhost:${port}`]);

// Keeps other ports' tokens so two windows can record at once into the same folder.
function writeTokenFile() {
  let tokens = {};
  try {
    const old = existsSync(TOKEN_FILE) ? JSON.parse(readFileSync(TOKEN_FILE, "utf8")) : {};
    if (old && typeof old === "object" && !Array.isArray(old)) tokens = old;
  } catch {
    tokens = {};
  }
  const next = { ...tokens, [String(port)]: token };
  // Random name and 'wx' (O_CREAT|O_EXCL): a symlink planted at a guessable temp name cannot
  // redirect the token; the rename replaces .rx-token itself without following a link there.
  const tmp = `${TOKEN_FILE}.${randomBytes(12).toString("hex")}.tmp`;
  writeFileSync(tmp, JSON.stringify(next) + "\n", { mode: 0o600, flag: "wx" });
  renameSync(tmp, TOKEN_FILE);
}

class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

try {
  realDir(recordings);
  realDir(root);
} catch (error) {
  console.error(`[frame-receiver] ${error.message}`);
  process.exit(1);
}

function readBody(req, limit) {
  return new Promise((resolveBody, reject) => {
    const declared = Number(req.headers["content-length"] || 0);
    if (declared > limit) {
      reject(new HttpError(413, `body too large (limit ${limit} bytes)`));
      return;
    }
    const chunks = [];
    let size = 0;
    req.on("data", (c) => {
      size += c.length;
      if (size > limit) {
        reject(new HttpError(413, `body too large (limit ${limit} bytes)`));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on("end", () => resolveBody(Buffer.concat(chunks).toString("utf8")));
    req.on("error", reject);
  });
}

function parseJson(text) {
  try {
    return JSON.parse(text);
  } catch {
    throw new HttpError(400, "body is not valid JSON");
  }
}

function checkRequest(req) {
  if (req.method !== "POST") throw new HttpError(405, "only POST is allowed");
  if (!allowedHosts.has(String(req.headers.host || "").toLowerCase())) throw new HttpError(403, "bad Host header");
  if (req.headers.origin !== undefined) throw new HttpError(403, "requests from web pages are not allowed");
  const given = Buffer.from(String(req.headers["x-rx-token"] || ""));
  if (given.length !== tokenBuffer.length || !timingSafeEqual(given, tokenBuffer)) {
    throw new HttpError(403, "missing or wrong x-rx-token (re-run mk-scene.sh / mk-lib.sh after starting the receiver)");
  }
}

const finite = (v) => typeof v === "number" && Number.isFinite(v);

function blurBox(body) {
  const box = parseJson(body);
  if (!box || typeof box !== "object") throw new HttpError(400, "blur box must be an object");
  const { x, y, w, h, t, until } = box;
  for (const [name, value] of Object.entries({ x, y, w, h, t })) {
    if (!finite(value)) throw new HttpError(400, `blur.${name} must be a number`);
  }
  if (x < 0 || y < 0 || x > MAX_COORD || y > MAX_COORD) throw new HttpError(400, "blur x/y out of range");
  if (w <= 0 || h <= 0 || w > MAX_COORD || h > MAX_COORD) throw new HttpError(400, "blur w/h out of range");
  if (t <= 0) throw new HttpError(400, "blur.t must be an epoch time in seconds");
  if (until !== undefined && until !== null && (!finite(until) || until < t)) {
    throw new HttpError(400, "blur.until must be a number after t");
  }
  return { x, y, w, h, t, ...(finite(until) ? { until } : {}) };
}

// Pixel size of a JPEG, read from its start-of-frame header; null when there is none.
function jpegSize(jpeg) {
  let at = 2;
  while (at + 9 <= jpeg.length && jpeg[at] === 0xff) {
    const marker = jpeg[at + 1];
    const isFrameHeader = marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc;
    if (isFrameHeader) return [jpeg.readUInt16BE(at + 7), jpeg.readUInt16BE(at + 5)];
    at += 2 + jpeg.readUInt16BE(at + 2);
  }
  return null;
}

let dir = null;
let stamps = [];
let lastTs = 0;
let frameSize = null; // [width, height] of the take's first frame

async function handle(req, res, url) {
  if (url.pathname === "/start") {
    await readBody(req, MAX_SMALL_BODY);
    const take = url.searchParams.get("take");
    if (!take || !TAKE.test(take) || take.includes("..")) throw new HttpError(400, "bad take name");
    const free = statfsSync(root);
    if (free.bavail * free.bsize < minFreeBytes) throw new HttpError(507, "not enough free disk space to record");
    realDir(root);
    const takeDir = realDir(join(root, take));
    // Only regular files directly inside the (non-symlink) take folder; links and folders stay.
    for (const name of readdirSync(takeDir)) {
      const path = join(takeDir, name);
      if (TAKE_FILE.test(name) && lstatSync(path).isFile()) unlinkSync(path);
    }
    dir = takeDir;
    stamps = [];
    lastTs = 0;
    frameSize = null;
  } else if (url.pathname === "/frame") {
    const body = await readBody(req, MAX_FRAME_BODY);
    if (!dir) throw new HttpError(409, "no active take");
    const { ts, b64 } = parseJson(body) ?? {};
    if (!finite(ts) || typeof b64 !== "string") throw new HttpError(400, "frame needs a numeric ts and a b64 string");
    if (stamps.length >= MAX_FRAMES) { res.end("full"); return; }
    if (ts - lastTs < MIN_GAP) { res.end("skip"); return; }
    const jpeg = Buffer.from(b64, "base64");
    if (jpeg.length < 3 || jpeg[0] !== 0xff || jpeg[1] !== 0xd8) throw new HttpError(400, "frame is not a JPEG");
    lastTs = ts;
    if (!stamps.length) frameSize = jpegSize(jpeg);
    writeNoFollow(join(realDir(dir), `f${String(stamps.length).padStart(5, "0")}.jpg`), jpeg);
    stamps.push(ts);
  } else if (url.pathname === "/blur") {
    const box = blurBox(await readBody(req, MAX_SMALL_BODY));
    if (!dir) throw new HttpError(409, "no active take");
    writeNoFollow(join(realDir(dir), "blur.jsonl"), JSON.stringify(box) + "\n", { append: true });
  } else if (url.pathname === "/click") {
    const { t } = parseJson(await readBody(req, MAX_SMALL_BODY)) ?? {};
    if (!finite(t)) throw new HttpError(400, "click needs a numeric t (epoch seconds)");
    if (!dir) throw new HttpError(409, "no active take");
    writeNoFollow(join(realDir(dir), "clicks.jsonl"), JSON.stringify({ t }) + "\n", { append: true });
  } else if (url.pathname === "/stop") {
    await readBody(req, MAX_SMALL_BODY);
    if (!dir) throw new HttpError(409, "no active take");
    writeNoFollow(join(realDir(dir), "ts.txt"), stamps.join("\n") + "\n");
    // screencast only emits on change; the encoder holds the last frame until this time
    writeNoFollow(join(dir, "end.txt"), String(Date.now() / 1000));
    res.end(JSON.stringify({ frames: stamps.length, dir, ...(frameSize ? { size: frameSize } : {}) }));
    dir = null;
    return;
  } else {
    throw new HttpError(404, "not found");
  }
  res.end("ok");
}

const server = createServer(async (req, res) => {
  let url;
  try {
    url = new URL(req.url, "http://127.0.0.1");
    checkRequest(req);
    await handle(req, res, url);
  } catch (error) {
    const status = error instanceof HttpError ? error.status : 400;
    console.error(`[frame-receiver] ${req.method} ${url?.pathname ?? "?"}: ${error.message}`);
    if (!res.headersSent) {
      res.statusCode = status;
      if (status === 413) res.setHeader("connection", "close");
    }
    res.end(error.message);
  }
});
server.listen(port, "127.0.0.1", () => {
  writeTokenFile();
  console.log(`frame-receiver on 127.0.0.1:${port}, frames in ${root}, token in ${TOKEN_FILE}`);
});
