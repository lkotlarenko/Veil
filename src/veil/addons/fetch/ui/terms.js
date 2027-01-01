/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The row of settings that all files of a batch share: where they go, connections, speed, what to do with files that are there, and archives.

import { number, t } from '../../kit/i18n.js';
import { say } from './parts.js';
import { speeds } from './speeds.js';

/** @typedef {{ kind: 'folder' | 'keeper' | 'here', id: string, name: string, main?: boolean, kinds?: string[] }} Place */

const LAST = 'veil.fetch-place';
const SAME = 'veil.fetch-same';
const SIGNS = { folder: 'folder', keeper: 'inbox', here: 'folder-down' };
const MOST = 8; // Connections, as in collecting.py.

/** @param {import('./parts.js').Host} host @param {() => import('./parts.js').Link[]} files What will be loaded */
export function createTerms(host, files) {
  const { h, fill, icon, choose, attempt } = host;
  const { speedText, askSpeed } = speeds(host);
  /** @type {Place} */
  const HERE = { kind: 'here', id: '', name: t('In Fetch') };
  /** @type {Place[]} */
  let places = [HERE];
  let place = HERE;
  let loaded = false;
  /** Where the files of a site went the last time. @type {{ site: string, kind: string, id: string }[]} */
  let sites = [];
  let chosen = false; // Somebody chose the place, so nothing is suggested any more.
  // What was chosen for the last batch is suggested for the next one.
  const usual = { connections: 0, speed: 0, duplicates: 'number', unpack: false };
  try {
    const saved = JSON.parse(host.memory.getItem(SAME) || '{}');
    const count = Number(saved.connections);
    if (Number.isInteger(count) && count >= 0 && count <= MOST) usual.connections = count;
    if (saved.speed >= 0 && saved.speed <= 1_000_000) usual.speed = Math.round(saved.speed);
    if (saved.duplicates === 'skip') usual.duplicates = 'skip';
    usual.unpack = saved.unpack === true;
  } catch { /* Then everything is as usual. */ }

  const takes = (/** @type {Place} */ one) => !one.kinds || files().every(file => one.kinds?.includes(file.kind));
  const load = async () => {
    const reply = await host.api('places');
    places = [...reply.folders.map((/** @type {Omit<Place, 'kind'>} */ one) => ({ ...one, kind: 'folder' })), ...reply.keepers.map((/** @type {Omit<Place, 'kind'>} */ one) => ({ ...one, kind: 'keeper' })), HERE];
    sites = reply.sites;
  };
  /** The place that was chosen for the sites of these files, if that is one and the same. @returns {{ place: Place, of: string[] } | null} */
  const remembered = () => {
    const wanted = new Set(files().map(file => file.host));
    const of = sites.filter(({ site }) => wanted.has(site));
    if (!of.length || of.some(({ kind, id }) => kind !== of[0].kind || id !== of[0].id)) return null;
    const found = places.find(one => one.kind === of[0].kind && one.id === of[0].id);
    return found && takes(found) ? { place: found, of: of.map(({ site }) => site) } : null;
  };
  const usualPlace = () => { const last = host.memory.getItem(LAST); return places.find(one => one.main && takes(one)) || places.find(one => `${one.kind}:${one.name}` === last && takes(one)) || places.find(takes) || HERE; };
  const begin = async () => {
    if (loaded) return;
    loaded = true;
    await attempt(load);
    draw();
  };

  /** @param {string} label @param {string} sign @param {() => Promise<unknown>} change */
  const pill = (label, sign, change) => {
    const value = h('strong', { class: 'any-name' }), picture = h('span', { class: 'fetch-sign' }, icon(sign));
    const element = h('button', { type: 'button', class: 'pill fetch-pill', on: { click: async () => { await change(); draw(); host.focusElement(element); } } }, picture, h('span', { class: 'soft small' }, label), ' ', value);
    return { element, value, picture };
  };
  const where = pill(t('Save in'), 'folder', async () => {
    const some = places.filter(takes);
    const more = host.isOwner ? [{ value: 'add', label: t('Add a folder…'), icon: 'plus' }] : [];
    const next = await choose(t('Where should the files go?'), [...some.map((one, index) => ({ value: String(index), label: one.name, icon: SIGNS[one.kind], note: { folder: one.main ? t('Your usual folder. Veil never replaces a file there.') : t('Veil never replaces a file there.'), keeper: t('As soon as a file is complete.'), here: t('You can save it on any device from there.') }[one.kind] })), ...more], String(some.indexOf(place)));
    if (next === undefined) return;
    if (next === 'add') {
      const known = new Set(places.map(one => one.id));
      if (!await host.addFolder('folders')) return;
      await attempt(load);
      place = places.find(one => one.kind === 'folder' && !known.has(one.id)) || place;
    } else place = some[Number(next)];
    chosen = true;
    host.memory.setItem(LAST, `${place.kind}:${place.name}`);
  });
  const why = h('p', { class: 'soft small fetch-why', role: 'status' });
  const own = () => Number(host.addon.values.connections) || 4;
  const connections = pill(t('Connections'), 'layers', async () => {
    const next = await choose(t('Connections per file'), [{ value: 0, label: t('As in the settings'), note: `${number(own())}×` }, ...Array.from({ length: MOST }, (_, index) => ({ value: index + 1, label: `${number(index + 1)}×` }))], usual.connections);
    if (next !== undefined) usual.connections = next;
  });
  const speed = pill(t('Speed per file'), 'gauge', async () => { const next = await askSpeed(t('Speed limit per file'), usual.speed); if (next !== undefined) usual.speed = next; });
  const same = pill(t('If a file exists'), 'copy', async () => {
    const next = await choose(t('If the file already exists'), [{ value: 'number', label: t('Keep both'), note: t('The new one gets a number.') }, { value: 'skip', label: t('Skip it'), note: t('It is not loaded again.') }], usual.duplicates);
    if (next) usual.duplicates = next;
  });
  const unpack = h('button', { type: 'button', class: 'pill fetch-pill', 'aria-pressed': usual.unpack, title: t('ZIP and TAR files are also unpacked into a folder next to them.'), on: { click: () => { usual.unpack = !usual.unpack; draw(); } } }, icon('package'), h('strong', {}, t('Unpack archives')));
  const element = h('div', { class: 'row fetch-pills' }, where.element, connections.element, speed.element, same.element, unpack, why);

  let sign = '';
  function draw() {
    const known = chosen ? null : remembered();
    if (!chosen || !takes(place)) place = known?.place || usualPlace();
    say(why, !known ? '' : known.of.length === 1 ? t`Remembered for ${known.of[0]}` : t('Remembered for these sites'));
    why.hidden = !known;
    if (sign !== place.kind) { sign = place.kind; fill(where.picture, icon(SIGNS[place.kind])); }
    say(where.value, place.name);
    say(connections.value, `${number(usual.connections || own())}×`);
    say(speed.value, speedText(usual.speed));
    say(same.value, usual.duplicates === 'skip' ? t('Skip it') : t('Keep both'));
    unpack.hidden = place.kind !== 'folder' || !files().some(file => file.archive);
    unpack.classList.toggle('on', usual.unpack);
    unpack.setAttribute('aria-pressed', String(usual.unpack));
  }
  return {
    element,
    draw: () => { draw(); if (files().length) void begin(); },
    values: () => ({ remember: chosen, folder: place.kind === 'folder' ? place.id : '', keeper: place.kind === 'keeper' ? place.id : '', connections: usual.connections, speed: usual.speed, duplicates: usual.duplicates, unpack: usual.unpack && !unpack.hidden }),
    /** The batch was started. The next one may come from somewhere else. */
    started: () => { host.memory.setItem(SAME, JSON.stringify(usual)); loaded = chosen = false; },
  };
}
