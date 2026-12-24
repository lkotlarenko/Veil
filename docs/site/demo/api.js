/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Answers what the pages of Veil ask for. In the desktop app, the program does this.

import { VeilError } from '../kit/api.js';
import { isTheme } from '../kit/theme.js';
import { cards } from './cards.js';
import { kana } from './kana.js';
import { math } from './math.js';
import { keepNotes, notes } from './notes.js';
import { scan } from './scan.js';
import { keep, notHere } from './store.js';
import { text } from './text.js';

/** @typedef {(path: string, query: URLSearchParams, data: any) => any} Tool */

/** @type {Record<string, Tool>} */
const TOOLS = { cards, kana, math, notes, scan, text };
/** @type {Promise<any> | null} */
let list = null;
const themes = keep('themes', () => /** @type {{ id: string, theme: any }[]} */ ([]));

const bar = keep('bar', () => ({ mode: 'fixed', order: /** @type {string[]} */ ([]), hidden: /** @type {string[]} */ ([]), pinned: /** @type {string[]} */ ([]), used: /** @type {Record<string, number>} */ ({}) }));

const described = () => (list ??= fetch('demo/addons.json').then(reply => reply.json()));

/** The navigation bar. The program also lets old use fade. */
async function barNow() {
  const usual = (await described()).bar.order;
  const { mode, order, hidden, pinned, used } = bar.read();
  const all = [...order.filter(id => usual.includes(id)), ...usual.filter((/** @type {string} */ id) => !order.includes(id))];
  const rest = all.filter(id => !pinned.includes(id));
  return { bar: { mode, hidden, pinned, order: mode === 'smart' ? [...pinned, ...rest.sort((a, b) => (used[b] || 0) - (used[a] || 0))] : all } };
}

const ownThemes = () => ({ themes: themes.read(), format: 'veil-theme', format_version: 1 });

/** @param {any} theme @param {string} [id] */
function saveTheme(theme, id) {
  if (!isTheme(theme)) throw new VeilError('This is not a theme of Veil, or it is damaged.', '');
  const known = themes.read();
  if (id) themes.write(known.map(item => (item.id === id ? { id, theme } : item)));
  else {
    id = crypto.randomUUID();
    themes.write([...known, { id, theme }]);
  }
  return { id, ...ownThemes() };
}

/** @type {Record<string, (data: any) => any>} */
const SHELL = {
  session: () => ({ authenticated: true, csrf: '' }),
  handover: () => ({ items: {} }),
  addons: async () => ({ ...await described(), ...await barNow() }),
  navigation: data => { bar.write({ ...bar.read(), ...data, ...(data.mode === 'fixed' && { used: {} }) }); return barNow(); },
  'navigation/opened': ({ addon }) => { const now = bar.read(); bar.write({ ...now, used: { ...now.used, [addon]: (now.used[addon] || 0) + 1 } }); return barNow(); },
  'navigation/forget': () => { bar.write({ ...bar.read(), used: {} }); return barNow(); },
  network: () => ({ enabled: false }),
  update: () => ({ notice: {} }),
  files: () => ({ sources: [], keepers: [] }),
  jobs: () => ({ jobs: [] }),
  themes: data => (data ? saveTheme(data.theme, data.id) : ownThemes()),
  'themes/import': ({ file }) => saveTheme(file?.format === 'veil-theme' && file.theme),
  settings: data => { if (data?.addon !== 'notes') return undefined; keepNotes(data.values.keep); return { values: data.values }; },
  'themes/remove': ({ id }) => { themes.write(themes.read().filter(item => item.id !== id)); return ownThemes(); },
};

/** @param {string} address @param {Record<string, unknown>} [data] */
export async function answer(address, data) {
  const { pathname, searchParams } = new URL(address, location.origin);
  const path = pathname.replace('/api/', '');
  const [, tool, inside] = /^addons\/([a-z]+)\/(.+)$/.exec(path) || [];
  const found = tool ? TOOLS[tool]?.(inside, searchParams, data) : SHELL[path]?.(data);
  if (found === undefined) throw notHere();
  return structuredClone(await found); // Like an answer over the network, it belongs to the page.
}
