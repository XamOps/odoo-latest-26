#!/usr/bin/env node
/*
 * Side-by-side screenshots of the live React site and the Odoo build.
 *
 * Usage: node compare.mjs --odoo http://localhost:8070 [--paths /,/about/] [--width 1440] [--theme dark]
 * Writes screens/<width>-<theme>/<key>.{live,odoo}.png (full page, half scale).
 * Scroll animations are forced to their final state on both sides so the
 * screenshots are comparable.
 */
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a, i, arr) => (a.startsWith('--') ? [...acc, [a.slice(2), arr[i + 1]]] : acc), []),
);
const LIVE = args.live || 'https://xammer.com';
const ODOO = args.odoo || 'http://localhost:8070';
const WIDTH = parseInt(args.width || '1440', 10);
const THEME = args.theme || 'dark';
const PATHS = args.paths ? args.paths.split(',') : readFileSync(join(HERE, 'routes.txt'), 'utf8').split('\n').filter(Boolean).map((p) => (p === '/' ? '/' : p + '/'));
const OUT = join(HERE, 'screens', `${WIDTH}-${THEME}`);
const CHROME = process.env.CHROME_BIN || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const PORT = 9334;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const PRELUDE = `
  try { localStorage.setItem('xammer-theme', ${JSON.stringify(THEME)}); } catch (e) {}
  window.IntersectionObserver = class {
    constructor(cb) { this.cb = cb; }
    observe(el) { setTimeout(() => this.cb([{ isIntersecting: true, target: el, intersectionRatio: 1 }], this), 0); }
    unobserve() {} disconnect() {} takeRecords() { return []; }
  };
  window.setInterval = () => 0;
`;

async function cdpSession(wsUrl) {
  const ws = new WebSocket(wsUrl);
  await new Promise((res, rej) => { ws.addEventListener('open', res); ws.addEventListener('error', rej); });
  let id = 0; const pending = new Map(); const events = [];
  ws.addEventListener('message', (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) { const p = pending.get(msg.id); pending.delete(msg.id); msg.error ? p.reject(new Error(msg.error.message)) : p.resolve(msg.result); }
    else if (msg.method) events.push(msg);
  });
  return {
    send: (method, params = {}) => new Promise((resolve, reject) => { const i = ++id; pending.set(i, { resolve, reject }); ws.send(JSON.stringify({ id: i, method, params })); }),
    async wait(name, timeout = 30000) {
      const t0 = Date.now();
      while (Date.now() - t0 < timeout) { const i = events.findIndex((e) => e.method === name); if (i >= 0) return events.splice(i, 1)[0]; await sleep(50); }
      throw new Error('timeout ' + name);
    },
    close: () => ws.close(),
  };
}

async function shot(url, file) {
  const target = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: 'PUT' })).json();
  const s = await cdpSession(target.webSocketDebuggerUrl);
  try {
    await s.send('Page.enable');
    await s.send('Network.enable');
    await s.send('Network.setBlockedURLs', { urls: ['*googletagmanager.com*', '*google-analytics.com*', '*xrpp.xammer.com*'] });
    await s.send('Emulation.setDeviceMetricsOverride', { width: WIDTH, height: 900, deviceScaleFactor: 1, mobile: WIDTH < 768 });
    await s.send('Page.addScriptToEvaluateOnNewDocument', { source: PRELUDE });
    await s.send('Page.navigate', { url });
    await s.wait('Page.loadEventFired');
    await sleep(4000);
    const { result } = await s.send('Runtime.evaluate', { expression: 'document.documentElement.scrollHeight', returnByValue: true });
    const height = Math.min(result.value, 16000);
    const { data } = await s.send('Page.captureScreenshot', {
      format: 'png', captureBeyondViewport: true, clip: { x: 0, y: 0, width: WIDTH, height, scale: 0.5 },
    });
    writeFileSync(file, Buffer.from(data, 'base64'));
    return height;
  } finally {
    s.close();
    await fetch(`http://127.0.0.1:${PORT}/json/close/${target.id}`);
  }
}

async function main() {
  mkdirSync(OUT, { recursive: true });
  const profile = '/tmp/xm-compare-chrome';
  rmSync(profile, { recursive: true, force: true });
  const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`, '--no-first-run', '--hide-scrollbars', 'about:blank'], { stdio: 'ignore' });
  try {
    for (let i = 0; i < 50; i++) { try { await fetch(`http://127.0.0.1:${PORT}/json/version`); break; } catch { await sleep(200); } }
    for (const path of PATHS) {
      const key = path === '/' ? 'home' : path.replace(/^\/|\/$/g, '').replace(/\//g, '__');
      const h1 = await shot(LIVE + path, join(OUT, `${key}.live.png`));
      const h2 = await shot(ODOO + path, join(OUT, `${key}.odoo.png`));
      console.log(`${path}  height live=${h1} odoo=${h2}${Math.abs(h1 - h2) > 4 ? '  <-- differs' : ''}`);
    }
  } finally {
    chrome.kill();
  }
}

main().catch((e) => { console.error(e); process.exit(1); });
