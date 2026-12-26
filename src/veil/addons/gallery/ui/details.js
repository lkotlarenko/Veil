/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Everything about one file, beside the picture.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { chooseAlbum } from './parts.js';

/** @typedef {import('./parts.js').GalleryItem} GalleryItem */

/** @param {number} seconds */
const clock = seconds => {
  const whole = Math.round(seconds);
  const parts = [Math.floor(whole / 60) % 60, whole % 60].map(part => String(part).padStart(2, '0'));
  return whole < 3600 ? `${Math.floor(whole / 60)}:${parts[1]}` : `${Math.floor(whole / 3600)}:${parts.join(':')}`;
};

/** @param {Record<string, any>} facts @returns {[string, string][]} */
function describeFacts(facts) {
  /** @type {[string, string][]} */
  const rows = [];
  if (facts.width) rows.push([t('Size in pixels'), `${facts.width.toLocaleString(LOCALE)} × ${facts.height.toLocaleString(LOCALE)}`]);
  if (facts.format) rows.push([t('Format'), `${String(facts.format).toUpperCase()}${facts.moving ? `, ${t('moving')}` : ''}`]);
  if (facts.seconds) rows.push([t('Duration'), clock(facts.seconds)]);
  if (facts.frames) rows.push([t('Movement'), t`${facts.frames.toLocaleString(LOCALE)} frames in ${(facts.milliseconds / 1000).toLocaleString(LOCALE, { maximumFractionDigits: 1 })} seconds`]);
  if (facts.rate) rows.push([t('Pictures per second'), String(Math.round(facts.rate * 100) / 100)]);
  if (facts.sound === false) rows.push([t('Sound'), t('None')]);
  if (facts.taken) rows.push([t('Taken on'), String(facts.taken).replace(/^(\d+):(\d+):/, '$1-$2-')]);
  const camera = [facts.camera?.startsWith(facts.maker) ? '' : facts.maker, facts.camera].filter(Boolean).join(' ');
  if (camera) rows.push([t('Camera'), camera]);
  if (facts.lens) rows.push([t('Lens'), facts.lens]);
  const light = [facts.exposure && (facts.exposure < 1 ? `1/${Math.round(1 / facts.exposure)} s` : `${facts.exposure} s`), facts.aperture && `f/${facts.aperture}`, facts.focal && t`${facts.focal} mm`, facts.speed && `ISO ${facts.speed}`].filter(Boolean).join(' · ');
  if (light) rows.push([t('Settings'), light]);
  return rows;
}

/**
 * @param {import('./parts.js').Host} host
 * @param {GalleryItem} item
 * @param {{ changes: import('./changes.js').Changes, library: () => import('./parts.js').Library, changed: () => void, redraw: () => void, close: () => void, showFolder: () => void, signal: AbortSignal }} options
 *   ``changed`` draws the tile again, ``close`` leaves the picture because it is no longer in its place, and ``signal`` ends when something else is shown
 */
export function describeItem(host, item, { changes, library, changed, redraw, close, showFolder, signal }) {
  const { h, button, fill } = host;
  const part = (/** @type {string} */ title, /** @type {any[]} */ ...content) => h('div', { class: 'stack stack-tight fill' }, h('h3', {}, title), ...content);

  // --- Stars ---

  const stars = h('div', { class: 'gallery-stars', role: 'group', 'aria-label': t('Stars') });
  const drawStars = () => {
    [...stars.children].forEach((element, index) => {
      element.setAttribute('aria-pressed', String(item.stars === index + 1));
      fill(element, host.icon('star', index < item.stars ? 'icon-filled' : ''));
    });
  };
  for (const value of [1, 2, 3, 4, 5]) {
    stars.append(button({ label: many(value, '{n} star', '{n} stars'), icon: 'star', iconOnly: true, kind: 'quiet', pressed: false, onClick: () => {
      const next = item.stars === value ? 0 : value; // The same star again takes all of them away.
      void host.attempt(async () => { await changes.mark([item], { stars: next }); item.stars = next; drawStars(); changed(); });
    } }));
  }
  drawStars();

  // --- Tags and albums ---

  /** @type {string[]} */
  let tags = [];
  const field = host.tagInput({ label: t('Add a tag'), placeholder: t('Add a tag'), spaces: true, onChange: next => {
    const before = tags;
    const add = next.filter(tag => !before.includes(tag));
    const remove = before.filter(tag => !next.includes(tag));
    tags = next;
    void host.attempt(() => changes.mark([item], { add, remove })).then(good => { if (!good) { tags = before; field.set(before, true); } });
  } });
  field.input.maxLength = 500;
  const tagForm = h('form', { class: 'gallery-tag-form', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); field.take(); } } }, field.element, button({ label: t('Add'), type: 'submit' }));
  const albums = h('div', { class: 'chips' });
  /** @param {number[]} inside */
  const drawAlbums = inside => {
    fill(albums, library().albums.filter(album => inside.includes(album.id)).map(album => h('button', { type: 'button', class: 'chip', 'aria-label': t`Remove from ${album.name}`, on: { click: () => {
      void host.attempt(async () => { await changes.mark([item], { album: album.id, inside: false }); drawAlbums(inside.filter(id => id !== album.id)); addAlbum.focus(); });
    } } }, album.name, host.icon('x'))));
    albums.hidden = !albums.childElementCount;
  };
  let inside = /** @type {number[]} */ ([]);
  const addAlbum = button({ label: t('Add to an album'), icon: 'images', onClick: async () => {
    const album = await chooseAlbum(host, library());
    if (album && await host.attempt(() => changes.mark([item], { album: album.id }))) { inside = [...new Set([...inside, album.id])]; drawAlbums(inside); }
  } });

  // --- What is in the file ---

  const facts = h('dl', { class: 'gallery-facts' });
  /** @param {[string, string][]} more */
  const drawFacts = more => {
    /** @type {[string, string][]} */
    const rows = [...(item.size ? /** @type {[string, string][]} */ ([[t('Space'), host.sizeText(item.size)]]) : []), [item.web ? t('Added') : t('Changed'), new Date(item.modified * 1000).toLocaleString(LOCALE)], ...more];
    fill(facts, rows.map(([name, value]) => [h('dt', { class: 'soft small' }, name), h('dd', { class: 'any-name' }, value)]).flat());
  };
  drawFacts([]);
  const note = h('p', { class: 'soft small', hidden: true });

  void host.api(`about/${item.id}`).then(reply => {
    tags = reply.tags;
    field.set(tags, true);
    inside = reply.albums;
    drawAlbums(inside);
    drawFacts(describeFacts(reply.facts));
    note.hidden = !(reply.facts.place || reply.address);
    note.textContent = reply.address ? t`Address: ${reply.address}` : t('The place where it was taken is written in this file. Whoever gets the file can read it.');
  }, error => { note.hidden = false; note.textContent = host.explain(error); });

  // --- What it shows, in words ---

  const words = h('div', { class: 'fill' }, h('p', { class: 'soft small' }, t('Loading …')));
  if (!item.web) void host.captions().then(captions => {
    if (signal.aborted) return;
    const always = host.switchField({ label: t('Describe every picture that I open'), checked: !!host.addon.values.describe, onChange: checked => { void host.attempt(() => host.saveSettings({ describe: checked })); } });
    fill(words, captions.panel({ id: item.id, signal }), always.element);
  }, error => { words.textContent = host.explain(error); });

  /** @param {Promise<boolean>} work */
  const leave = async work => { if (await work) close(); };
  return [
    part(t('Stars'), stars),
    part(t('Tags'), tagForm),
    part(t('Albums'), albums, addAlbum),
    !item.web && ['image', 'video'].includes(item.kind) && part(t('Description'), words),
    part(t('File'), facts, note),
    part(t('Folder'), h('p', { class: 'any-name' }, item.place), !item.web && button({ label: t('Show this folder'), icon: 'folder', onClick: () => { close(); showFolder(); } })),
    part(t('Change'), h('div', { class: 'row' },
      item.web ? changes.hasPlace() && button({ label: t('Save to a folder'), icon: 'folder-down', onClick: () => { void changes.download([item]); } }) : [
        item.change && button({ label: t('Rename'), icon: 'pencil', onClick: async () => { if (await changes.rename(item)) { changed(); redraw(); } } }),
        item.change && changes.hasPlace() && button({ label: t('Move'), icon: 'folder', onClick: () => { void leave(changes.move([item], false)); } }),
        changes.hasPlace() && button({ label: t('Copy'), icon: 'copy', onClick: () => { void changes.move([item], true); } })],
      !item.change && h('p', { class: 'soft small' }, t('In this folder, you can only look. The owner of this Veil decides about that.')),
      item.change && button({ label: item.web ? t('Forget this link') : t('Delete'), icon: 'trash', onClick: () => { void leave(changes.remove([item])); } }))),
  ];
}
