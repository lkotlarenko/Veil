/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The values of the Aidoku interface, in the order of its fields. See THIRD_PARTY_NOTICES.md for aidoku-rs.

import { bool, count, decode, double, either, float, list, maybe, record, table, text, whole } from './postcard.js';

/** @template T @typedef {import('./postcard.js').Shape<T>} Shape */

const names = maybe(list(text));

export const chapter = record({
  key: text, title: maybe(text), number: maybe(float), volume: maybe(float), published: maybe(whole), teams: names,
  url: maybe(text), language: maybe(text), thumbnail: maybe(text), locked: bool,
});
export const manga = record({
  key: text, title: text, cover: maybe(text), artists: names, authors: names, about: maybe(text), url: maybe(text), tags: names,
  status: count, rating: count, viewer: count, strategy: count, next: maybe(whole), chapters: maybe(list(chapter)),
});
export const mangaPage = record({ entries: list(manga), more: bool });
export const listing = record({ id: text, name: text, kind: count });
export const page = record({
  content: either([['url', { url: text, context: maybe(table) }], ['text', { text }], ['image', { image: whole }], ['zip', { url: text, path: text }]]),
  thumbnail: maybe(text), described: bool, description: maybe(text),
});
export const filterValue = either([
  ['text', { id: text, value: text }], ['sort', { id: text, index: whole, ascending: bool }], ['check', { id: text, value: whole }],
  ['select', { id: text, value: text }], ['multi-select', { id: text, included: list(text), excluded: list(text) }],
  ['range', { id: text, from: maybe(float), to: maybe(float) }],
]);
export const imageAnswer = record({ code: count, headers: table, request: record({ url: maybe(text), headers: table }), image: whole });

// --- The start page of a source ---

const link = record({ title: text, subtitle: maybe(text), image: maybe(text), value: maybe(either([['url', { url: text }], ['listing', { listing }], ['manga', { manga }]])) });
const component = record({
  title: maybe(text), subtitle: maybe(text),
  value: either([
    ['images', { links: list(link), interval: maybe(float), width: maybe(whole), height: maybe(whole) }],
    ['big', { entries: list(manga), interval: maybe(float) }],
    ['scroller', { links: list(link), listing: maybe(listing) }],
    ['list', { ranking: bool, size: maybe(whole), links: list(link), listing: maybe(listing) }],
    ['chapters', { size: maybe(whole), entries: list(record({ manga, chapter })), listing: maybe(listing) }],
    ['filters', { filters: list(record({ title: text, values: maybe(list(filterValue)) })) }],
    ['links', { links: list(link) }],
  ]),
});
export const home = record({ components: list(component) });
export const homePart = either([['layout', { home }], ['component', { component }]]);

// --- Filters and settings that an extension makes while it runs. They end up like those in its files. ---

const sortDefault = maybe(record({ index: whole, ascending: bool }));
/** @type {Record<string, Record<string, Shape<any>>>} */
const FILTERS = {
  text: { placeholder: maybe(text) },
  sort: { canAscend: maybe(bool), options: list(text), default: sortDefault },
  check: { name: maybe(text), canExclude: maybe(bool), default: maybe(bool) },
  select: { isGenre: maybe(bool), usesTagStyle: maybe(bool), options: list(text), ids: names, default: maybe(text) },
  'multi-select': { isGenre: maybe(bool), canExclude: maybe(bool), usesTagStyle: maybe(bool), options: list(text), ids: names, defaultIncluded: names, defaultExcluded: names },
  note: { text },
  range: { min: maybe(float), max: maybe(float), decimal: maybe(bool) },
};
const filterHead = record({ id: maybe(text), title: maybe(text), hideFromHeader: maybe(bool), type: text });
/** @type {Shape<any>} */
export const filter = {
  read: from => { const head = filterHead.read(from); const rest = FILTERS[head.type]; if (!rest) throw new Error('This filter is not known.'); return { ...head, ...record(rest).read(from) }; },
  write: () => { throw new Error('Filters are only read.'); },
};

/** The icon of a page of settings. @type {Shape<any>} */
const icon = {
  read: from => (text.read(from) === 'system' ? { name: text.read(from), color: text.read(from), inset: maybe(whole).read(from) } : { url: text.read(from) }),
  write: () => { throw new Error('Icons are only read.'); },
};
const settingHead = { type: text, key: text, title: text, notification: maybe(text), requires: maybe(text), requiresFalse: maybe(text), refreshes: names };
/** @param {boolean} newer whether the extension was made for version 0.9 @returns {Shape<any>} */
function settingShape(newer) {
  /** @type {Shape<any>} */
  const setting = { read: from => { const head = record(settingHead).read(from); const { type: _type, ...rest } = values.read(from); return { ...head, ...rest }; }, write: () => { throw new Error('Settings are only read.'); } };
  /** @type {Shape<any>} */
  const items = { read: from => list(setting).read(from), write: () => {} };
  const values = either([
    ['group', { footer: maybe(text), items }],
    ['select', { values: list(text), titles: names, authToOpen: maybe(bool), default: maybe(text) }],
    ['multi-select', { values: list(text), titles: names, authToOpen: maybe(bool), default: names }],
    ['switch', { subtitle: maybe(text), authToDisable: maybe(bool), default: bool }],
    ['stepper', { minimumValue: double, maximumValue: double, stepValue: maybe(double), default: maybe(double) }],
    ['segment', { options: list(text), default: maybe(whole) }],
    ['text', { placeholder: maybe(text), autocapitalizationType: maybe(whole), autocorrectionDisabled: maybe(bool), keyboardType: maybe(whole), returnKeyType: maybe(whole), secure: maybe(bool), default: maybe(text) }],
    ['button', {}],
    ['link', { url: text, external: maybe(bool) }],
    ['login', { method: text, url: maybe(text), urlKey: maybe(text), logoutTitle: maybe(text), pkce: bool, tokenUrl: maybe(text), callbackScheme: maybe(text), useEmail: bool, localStorageKeys: names, ...(newer ? { clearCookiesOnLogOut: bool } : {}) }],
    ['page', { items, inlineTitle: maybe(bool), authToOpen: maybe(bool), icon: maybe(icon), info: maybe(text) }],
    ['editable-list', { lineLimit: maybe(whole), inline: bool, placeholder: maybe(text), default: names }],
    ['picker', { values: list(text), titles: names, default: maybe(text) }],
  ]);
  return setting;
}

/** @param {Uint8Array} data */
export function readSettings(data) {
  try { return decode(list(settingShape(true)), data, true); } catch { return decode(list(settingShape(false)), data, true); }
}

// --- Drawing ---

const point = record({ x: float, y: float });
export const path = record({ ops: list(either([['move', { to: point }], ['line', { to: point }], ['quad', { to: point, by: point }], ['cubic', { to: point, by: point, then: point }], ['arc', { centre: point, radius: float, start: float, sweep: float }], ['close', {}]])) });
export const stroke = record({ red: float, green: float, blue: float, alpha: float, width: float, cap: count, join: count, miter: float, dashes: list(float), offset: float });
