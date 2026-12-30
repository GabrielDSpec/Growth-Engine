// Headless Chrome driven over the DevTools protocol with Node's built-in WebSocket,
// pointed at the repo's own static server. Nothing to install.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { delimiter, join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { serve } from './serve.mjs';

export const SIZES = { wide: [1920, 1080], reel: [1080, 1920], square: [1080, 1080], post: [1080, 1350] };
export const OUT = fileURLToPath(new URL('../out/', import.meta.url));

/** Where Chrome or Chromium lives on this machine; `CHROME` overrides it. */
export function findChrome({ platform = process.platform, env = process.env, exists = existsSync } = {}) {
  if (env.CHROME) return env.CHROME;
  const candidates = {
    darwin: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Chromium.app/Contents/MacOS/Chromium'],
    win32: [env.PROGRAMFILES, env['PROGRAMFILES(X86)'], env.LOCALAPPDATA]
      .filter(Boolean)
      .map((dir) => join(dir, 'Google', 'Chrome', 'Application', 'chrome.exe')),
    linux: (env.PATH ?? '').split(delimiter).filter(Boolean)
      .flatMap((dir) => ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'].map((b) => join(dir, b))),
  }[platform] ?? [];
  const found = candidates.find((p) => exists(p));
  if (!found) throw new Error('Chrome or Chromium not found: set CHROME=/path/to/chrome');
  return found;
}

/**
 * Open `query` on the viewer at w×h; resolves once the page sets data-ready. A library the CDN loses
 * is asked for again: the page itself would wait for it in silence. quiet: ms without a byte before that.
 */
export async function openPage(query, [w, h], path = '/view.html', { quiet = 10_000, mobile = false } = {}) {
  mkdirSync(OUT, { recursive: true });
  // Free ports, picked by the system: runs side by side (the tests) must not meet on one.
  const server = await serve(0);
  const origin = `http://127.0.0.1:${server.address().port}`;
  // A profile per run: a Chrome left behind by a killed run must not lock out the next one.
  const profile = mkdtempSync(`${OUT}.chrome-`);
  const chrome = spawn(findChrome(), [
    '--headless=new',
    '--hide-scrollbars',
    '--ignore-gpu-blocklist',
    '--enable-unsafe-swiftshader',
    `--user-data-dir=${profile}`,
    '--remote-debugging-port=0',
    `--window-size=${w},${h}`,
    'about:blank',
  ], { stdio: 'ignore' });
  chrome.on('exit', () => {
    try {
      rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
    } catch (err) { // a Chrome helper still writing there: a leftover folder in out/ must not fail the run
      console.error(`left behind: ${profile} (${err.code})`);
    }
  });
  const kill = () => chrome.kill();
  process.once('exit', kill); // also when the script dies on an error before close()
  for (const sig of ['SIGINT', 'SIGTERM']) process.once(sig, () => process.exit(130));
  const close = () => {
    kill();
    server.close();
  };
  try {
    const ws = await connect(profile);
    let id = 0;
    let pageError = null;
    const pending = new Map();
    const loading = new Map(); // request id → URL, for files from other hosts
    let lost = null;
    let heard = Date.now();
    ws.onmessage = ({ data }) => {
      const msg = JSON.parse(data);
      if (msg.id && pending.has(msg.id)) {
        const { resolve, reject } = pending.get(msg.id);
        pending.delete(msg.id);
        msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
      } else if (msg.method === 'Runtime.exceptionThrown') {
        const d = msg.params.exceptionDetails;
        pageError = d.exception?.description ?? d.text;
        console.error('page error:', pageError);
      } else if (msg.method?.startsWith('Network.')) {
        const { requestId, request, response } = msg.params;
        heard = Date.now();
        if (msg.method === 'Network.requestWillBeSent' && /^https?:/.test(request.url) && !request.url.startsWith(origin)) loading.set(requestId, request.url);
        if (msg.method === 'Network.loadingFailed' || response?.status >= 400) lost ??= loading.get(requestId);
        if (msg.method === 'Network.loadingFailed' || msg.method === 'Network.loadingFinished') loading.delete(requestId);
      }
    };
    const send = (method, params = {}) =>
      new Promise((resolve, reject) => {
        pending.set(++id, { resolve, reject });
        ws.send(JSON.stringify({ id, method, params }));
      });
    /** Evaluate JS in the page; throws if it throws. */
    const evaluate = async (expression) => {
      const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
      return r.result.value;
    };
    const screenshot = async () => Buffer.from((await send('Page.captureScreenshot', { format: 'png' })).data, 'base64');

    await send('Runtime.enable');
    await send('Network.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile });
    if (mobile) await send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 2 });
    await send('Page.navigate', { url: `${origin}${path}?${query}` });
    const deadline = Date.now() + 90_000;
    let tries = 3;
    while (!(await evaluate('document.body?.dataset.ready === "1"').catch(() => false))) { // it throws while the page reloads
      if (pageError) throw new Error(`scene failed: ${pageError}`);
      if (loading.size && Date.now() - heard > quiet) lost ??= loading.values().next().value;
      if (lost) {
        if (!--tries) throw new Error(`the page did not load ${lost}: is the connection up?`);
        [lost, heard] = [null, Date.now()];
        loading.clear();
        await send('Page.reload');
      }
      if (Date.now() > deadline) throw new Error('scene did not render within 90 s');
      await sleep(250);
    }
    return { evaluate, screenshot, close: () => (ws.close(), close()) };
  } catch (err) {
    close();
    throw err;
  }
}

async function connect(profile) {
  for (let i = 0; i < 60; i++) {
    try {
      const [port] = readFileSync(join(profile, 'DevToolsActivePort'), 'utf8').split('\n'); // Chrome writes the port it got
      const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = pages.find((p) => p.type === 'page');
      if (page) {
        const ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((resolve, reject) => {
          ws.onopen = resolve;
          ws.onerror = reject;
        });
        return ws;
      }
    } catch {}
    await sleep(250);
  }
  throw new Error('Chrome debugger did not come up');
}

/** File-name friendly tag from a query string. */
export const tag = (q) => q.replace(/[^a-z0-9.]+/gi, '-').replace(/^-|-$/g, '');
