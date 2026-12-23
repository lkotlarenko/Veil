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

/** @typedef {(path: string, query: URLSearchParams, data: any) => any} Tool */

/** @type {Record<string, Tool>} */
const TOOLS = { cards, kana, math, notes, scan };
/** @type {Promise<any> | null} */
let list = null;
const themes = keep('themes', () => /** @type {{ id: string, theme: any }[]} */ ([]));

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
  addons: () => (list ??= fetch('demo/addons.json').then(reply => reply.json())),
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
