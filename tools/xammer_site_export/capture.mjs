#!/usr/bin/env node
/*
 * Capture the rendered DOM of every xammer.com route with headless Chrome.
 *
 * The React app has no server-side rendering, so the only faithful source of
 * the final markup (Lucide SVGs, data-driven pages, Helmet SEO tags) is the
 * browser. Before the app starts, IntersectionObserver is replaced by one that
 * reports every element as visible (so animated counters settle on their final
 * values) and setInterval is disabled (so carousels stay on their first slide).
 * build.py then removes the "visible" state classes; the Odoo theme re-creates
 * the scroll animations in its own interactions.
 *
 * Usage: node capture.mjs [--origin https://xammer.com] [--out ./capture]
 * Requires Node >= 22 (global fetch + WebSocket) and Google Chrome.
 */
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a, i, arr) => (a.startsWith('--') ? [...acc, [a.slice(2), arr[i + 1]]] : acc), []),
);
const ORIGIN = args.origin || 'https://xammer.com';
const OUT = args.out || join(HERE, 'capture');
const CHROME = process.env.CHROME_BIN || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const PORT = 9333;
const ROUTES = readFileSync(join(HERE, 'routes.txt'), 'utf8').split('\n').map((l) => l.trim()).filter(Boolean);

const BLOCKED = [
  '*googletagmanager.com*', '*google-analytics.com*', '*xrpp.xammer.com*', '*chat.xammer.com*', '*fonts.googleapis.com*',
];

/* Runs in the page before any app script. */
const PRELUDE = (theme) => `
  try { localStorage.setItem('xammer-theme', ${JSON.stringify(theme)}); } catch (e) {}
  window.IntersectionObserver = class {
    constructor(cb) { this.cb = cb; }
    observe(el) { setTimeout(() => this.cb([{ isIntersecting: true, target: el, intersectionRatio: 1 }], this), 0); }
    unobserve() {} disconnect() {} takeRecords() { return []; }
  };
  window.setInterval = () => 0;
`;

/* Runs in the page after render: serialises the DOM as well-formed XHTML. */
const EXTRACT = `(() => {
  const VOID = new Set(['area','base','br','col','embed','hr','img','input','link','meta','source','track','wbr']);
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const escAttr = (s) => esc(s).replace(/"/g, '&quot;');
  const ser = (n) => {
    if (n.nodeType === 3) return esc(n.nodeValue);
    if (n.nodeType !== 1) return '';
    const tag = n.namespaceURI === 'http://www.w3.org/1999/xhtml' ? n.localName : n.localName;
    if (tag === 'script' || tag === 'noscript') return '';
    let attrs = '';
    for (const a of n.attributes) attrs += ' ' + a.name + '="' + escAttr(a.value) + '"';
    if (VOID.has(tag)) return '<' + tag + attrs + '/>';
    let inner = '';
    for (const c of n.childNodes) inner += ser(c);
    return '<' + tag + attrs + '>' + inner + '</' + tag + '>';
  };
  const root = document.getElementById('root');
  const parts = { header: '', main: '', footer: '', after: '' };
  let zone = 'before';
  for (const el of root.children) {
    if (zone === 'before' && el.localName === 'header') { parts.header = ser(el); zone = 'main'; continue; }
    if (el.localName === 'footer') { parts.footer = ser(el); zone = 'after'; continue; }
    if (zone === 'after') parts.after += ser(el); else parts.main += ser(el);
  }
  const meta = [...document.head.querySelectorAll('meta')].map((m) => ({
    name: m.getAttribute('name'), property: m.getAttribute('property'), content: m.getAttribute('content'),
  })).filter((m) => m.name || m.property);
  const jsonld = [...document.querySelectorAll('script[type="application/ld+json"]')].map((s) => s.textContent);
  const canonical = document.querySelector('link[rel="canonical"]');
  return JSON.stringify({
    url: location.pathname, title: document.title, meta, jsonld,
    canonical: canonical ? canonical.getAttribute('href') : null,
    htmlLang: document.documentElement.getAttribute('lang'),
    ...parts,
  });
})()`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class CDP {
  constructor(ws) { this.ws = ws; this.id = 0; this.pending = new Map(); this.events = [];
    ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id); this.pending.delete(msg.id);
        msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
      } else if (msg.method) { this.events.push(msg); }
    });
  }
  static async connect(url) {
    const ws = new WebSocket(url);
    await new Promise((res, rej) => { ws.addEventListener('open', res); ws.addEventListener('error', rej); });
    return new CDP(ws);
  }
  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }
  async waitEvent(name, timeout = 30000) {
    const t0 = Date.now();
    while (Date.now() - t0 < timeout) {
      const i = this.events.findIndex((e) => e.method === name);
      if (i >= 0) return this.events.splice(i, 1)[0];
      await sleep(50);
    }
    throw new Error('timeout waiting for ' + name);
  }
  close() { this.ws.close(); }
}

async function capture(path, theme = 'dark') {
  const target = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: 'PUT' })).json();
  const cdp = await CDP.connect(target.webSocketDebuggerUrl);
  try {
    await cdp.send('Page.enable');
    await cdp.send('Network.enable');
    await cdp.send('Network.setBlockedURLs', { urls: BLOCKED });
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', { source: PRELUDE(theme) });
    await cdp.send('Page.navigate', { url: ORIGIN + path });
    await cdp.waitEvent('Page.loadEventFired');
    await sleep(4000); // longest counter animation is ~2.5 s
    const { result } = await cdp.send('Runtime.evaluate', { expression: EXTRACT, returnByValue: true });
    return JSON.parse(result.value);
  } finally {
    cdp.close();
    await fetch(`http://127.0.0.1:${PORT}/json/close/${target.id}`);
  }
}

async function main() {
  mkdirSync(OUT, { recursive: true });
  const profile = '/tmp/xm-capture-chrome';
  rmSync(profile, { recursive: true, force: true });
  const chrome = spawn(CHROME, [
    '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
    '--no-first-run', '--no-default-browser-check', '--disable-gpu', 'about:blank',
  ], { stdio: 'ignore' });
  try {
    for (let i = 0; i < 50; i++) {
      try { await fetch(`http://127.0.0.1:${PORT}/json/version`); break; } catch { await sleep(200); }
    }
    const pages = {};
    for (const route of ROUTES) {
      const path = route === '/' ? '/' : route.replace(/\/?$/, '/');
      process.stdout.write(`capture ${path} ... `);
      pages[path] = await capture(path);
      console.log(pages[path].main.length, 'chars');
    }
    /* Light-theme navbar (theme toggle icon variant) and the React 404 view. */
    const light = await capture('/', 'light');
    const notFound = await capture('/xammer-capture-404-probe/');
    writeFileSync(join(OUT, 'pages.json'), JSON.stringify(pages, null, 1));
    writeFileSync(join(OUT, 'extras.json'), JSON.stringify({ header_light: light.header, not_found: notFound.main }, null, 1));
    console.log('wrote', OUT);
  } finally {
    chrome.kill();
  }
}

main().catch((e) => { console.error(e); process.exit(1); });
