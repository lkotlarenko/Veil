/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Starts the page of an addon by others inside its frame. ``shell/guest.js`` is the other side.

import { perform, setInputKind, setPageActions, startKeyboardAndPointer } from '../input/actions.js';
import { focusElement, focusFirst } from '../input/focus.js';
import { gesture } from '../input/pointer.js';
import { keyboardLater } from '../input/later.js';
import { startPrompts } from '../input/prompts.js';
import { askThrough, VeilError } from '../kit/api.js';
import { closeAll } from '../kit/dialog.js';
import { h } from '../kit/dom.js';
import { noteJob, tell } from '../kit/events.js';
import { learn } from '../kit/i18n.js';
import { prefs, reloadPrefs, setPrefs } from '../kit/prefs.js';
import { speakThrough } from '../kit/speak.js';
import { createGuestHost } from './host.js';

/** @typedef {import('./host.js').GuestPage} GuestPage */

/** @type {MessagePort} */
let port;
/** @type {GuestPage | null} */
let page = null;
let asked = 0;
/** @type {Map<number, { resolve: (value: any) => void, reject: (error: Error) => void }>} */
const waiting = new Map();

/** Ask the page around the frame. @param {string} name @param {Record<string, unknown>} [given] @returns {Promise<any>} */
function ask(name, given = {}) {
  asked += 1;
  const id = asked;
  return new Promise((resolve, reject) => {
    waiting.set(id, { resolve, reject });
    try { port.postMessage({ ask: name, id, given }); } catch { waiting.delete(id); reject(new VeilError('Only plain values can leave an addon.', '')); }
  });
}

/** @param {{ kind: import('../input/actions.js').InputKind, pad: string, pointer: boolean }} now */
function showInput({ kind, pad, pointer }) {
  Object.assign(document.documentElement.dataset, { pad, pointer: pointer ? 'on' : 'off' });
  setInputKind(kind);
}

/** What the page around the frame can say. @type {Record<string, (given: any) => unknown>} */
const HEARD = {
  show: async ({ path }) => { closeAll(); await page?.show(path); },
  receive: ({ files }) => page?.receive?.(files),
  link: ({ url }) => page?.receiveLink?.(url),
  jobs: ({ jobs }) => jobs.forEach(noteJob),
  changed: ({ data }) => { if (typeof data?.$model === 'string') tell(`model:${data.$model}`, data); else tell('changed', data); },
  prefs: given => setPrefs(given),
  input: given => { showInput(given); document.dispatchEvent(new CustomEvent('veil:input')); },
  pointer: given => gesture(given),
  action: ({ action, x, y, repeated }) => perform(action, { x, y, repeated }),
  enter: () => { if (document.activeElement === document.body || !document.hasFocus()) focusFirst(); },
};

/** @param {MessageEvent} event */
async function hear({ data }) {
  if (typeof data.answer === 'number') {
    const known = waiting.get(data.answer);
    waiting.delete(data.answer);
    if (data.problem === undefined) known?.resolve(data.value); else known?.reject(new VeilError(data.problem, data.code || ''));
    return;
  }
  let problem;
  try { if (Object.hasOwn(HEARD, data.say)) await HEARD[data.say](data.given); } catch (error) { problem = error instanceof Error ? error.message : String(error); }
  if (data.id) port.postMessage({ done: data.id, problem });
}

/** @param {{ addon: import('./host.js').GuestInfo, entry: string, has_style: boolean, path: string, prefs: Partial<typeof prefs>, kind: import('../input/actions.js').InputKind, pad: string, pointer: boolean, jobs: import('../kit/events.js').Job[] }} given */
async function start({ addon, entry, has_style: hasStyle, path, prefs: chosen, kind, pad, pointer, jobs }) {
  lockCalls();
  reloadPrefs();
  setPrefs(chosen);
  showInput({ kind, pad, pointer });
  askThrough((address, data) => (address === '/api/jobs/cancel' ? ask('jobs.stop', data) : Promise.reject(new VeilError('Addons cannot ask Veil for this.', ''))));
  speakThrough(addon.listens ? () => ask('speech.listen') : null);
  startKeyboardAndPointer();
  keyboardLater();
  startPrompts();
  setPageActions({
    switchTab: step => { void ask('tab', { step }); }, menu: () => { void ask('menu'); }, back: () => { void ask('back'); },
    // The field of the page first. Without one, or once more, it is the search over all of Veil.
    search: () => {
      const field = [...document.querySelectorAll('[data-search]')].find(item => item.checkVisibility());
      if (field instanceof HTMLElement && document.activeElement !== field) focusElement(field); else void ask('search');
    },
    edge: direction => { void ask('leave', { direction }); },
  });
  document.addEventListener('veil:input', () => { void ask('input', { kind: document.documentElement.dataset.input }); });
  jobs.forEach(noteJob);
  if (hasStyle) await new Promise(resolve => { document.head.append(h('link', { rel: 'stylesheet', href: 'addon/style.css', on: { load: resolve, error: resolve } })); });
  const root = h('div', { class: 'addon' });
  document.querySelector('main')?.append(root);
  await learn('addon');
  const { default: make } = await import(new URL(`../../addon/${entry}`, import.meta.url).href);
  page = /** @type {GuestPage} */ (make(createGuestHost(addon, root, ask)));
  await page.show(path);
}

/**
 * Direct connections between browsers are the one thing that the rules of the frame do not cover in every browser,
 * so the page does not get them. An addon that goes to great lengths may still find a way, see SECURITY.md.
 */
function lockCalls() {
  for (const name of ['RTCPeerConnection', 'webkitRTCPeerConnection', 'RTCDataChannel', 'WebTransport']) {
    Object.defineProperty(globalThis, name, { value: undefined, writable: false, configurable: false });
  }
}

/** The first message brings the only way out of here. @param {MessageEvent} event */
function connect(event) {
  if (event.source !== parent || !event.ports[0]) return;
  removeEventListener('message', connect);
  [port] = event.ports;
  port.onmessage = message => { void hear(message); };
  start(event.data).then(() => ask('ready'), error => ask('failed', { text: error instanceof Error ? error.message : String(error) }));
}

addEventListener('message', connect);
