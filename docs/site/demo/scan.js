/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The documents of the demo, like addons/scan/store.py. Photos only stay in the memory of this page.

import { VeilError } from '../kit/api.js';
import { t } from '../kit/i18n.js';

/**
 * @typedef {import('../../../src/veil/addons/scan/ui/document.js').Page} Page
 * @typedef {{ id: number, name: string, created: number, changed: number, pages: (Page & { files: { photo: Blob, page: Blob | null } })[] }} Item
 */

const MOST = 30; // Pages of one document.
/** @type {Item[]} */
let items = [];
let last = 0;
const now = () => Date.now() / 1000;
const title = (/** @type {unknown} */ name) => String(name || '').trim().slice(0, 120) || t`Scan ${new Date().toISOString().slice(0, 10)}`;

/** @param {number} id */
function item(id) {
  const found = items.find(one => one.id === id);
  if (!found) throw new VeilError(t('This document no longer exists.'), 'gone');
  return found;
}
/** @param {number} id */
function page(id) {
  const found = items.flatMap(one => one.pages).find(one => one.id === id);
  if (!found) throw new VeilError(t('This page no longer exists.'), 'gone');
  return found;
}
/** @param {Item['pages'][number]} given @returns {Page} */
const shown = ({ files, ...rest }) => rest;
const opened = (/** @type {number} */ id) => { const { pages, ...document } = item(id); return { document, pages: pages.map(shown) }; };
/** @param {Item['pages'][number]} old */
const forget = old => Object.values(old.addresses).forEach(address => URL.revokeObjectURL(address));

/** @type {Record<string, (query: URLSearchParams, data: any) => any>} */
const ACTIONS = {
  documents: () => ({ documents: items.map(({ pages, ...rest }) => ({ ...rest, pages: pages.length, size: 0, cover: pages[0]?.addresses.small || '' })) }),
  document: query => opened(Number(query.get('id'))),
  page: query => ({ page: shown(page(Number(query.get('id')))) }),
  create: (_, { name }) => {
    const fresh = { id: last += 1, name: title(name), created: now(), changed: now(), pages: [] };
    items = [fresh, ...items];
    return opened(fresh.id);
  },
  rename: (_, { id, name }) => { item(id).name = title(name); return opened(id); },
  remove: (_, { ids }) => { items.filter(one => ids.includes(one.id)).forEach(one => one.pages.forEach(forget)); items = items.filter(one => !ids.includes(one.id)); return {}; },
  order: (_, { id, pages }) => { const one = item(id); one.pages = pages.map(page); return opened(id); },
  'remove-page': (_, { id }) => { const old = page(id); const one = item(old.document); one.pages = one.pages.filter(other => other !== old); forget(old); return {}; },
  photo: (query, { file }) => {
    const one = item(Number(query.get('document')));
    if (one.pages.length >= MOST) throw new VeilError(t`The demo holds up to ${MOST} pages.`, '');
    const address = URL.createObjectURL(file);
    const fresh = { id: last += 1, document: one.id, place: one.pages.length, version: 0, size: file.size, recipe: null, addresses: { photo: address, page: address, small: address }, files: { photo: file, page: null } };
    one.pages.push(fresh);
    return { page: shown(fresh) };
  },
  result: (query, { file }) => {
    const old = page(Number(query.get('page')));
    if (old.version !== Number(query.get('version'))) throw new VeilError(t('This page was changed in another window.'), 'changed');
    if (old.version) URL.revokeObjectURL(old.addresses.page);
    const address = URL.createObjectURL(file);
    Object.assign(old, { version: old.version + 1, recipe: JSON.parse(query.get('recipe') || 'null'), addresses: { photo: old.addresses.photo, page: address, small: address }, files: { ...old.files, page: file } });
    return { page: shown(old) };
  },
};
const CHANGES = ['create', 'rename', 'remove', 'order', 'remove-page', 'photo', 'result'];

/** @type {import('./api.js').Tool} */
export function scan(path, query, data) {
  const [, picture] = /^picture\/(\d+)$/.exec(path) || [];
  if (picture) { const { files } = page(Number(picture)); return (files.page || files.photo).arrayBuffer(); }
  return CHANGES.includes(path) === !!data ? ACTIONS[path]?.(query, data) : undefined;
}
