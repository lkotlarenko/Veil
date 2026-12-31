/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Small parts that several pages of Folio use.

import { LOCALE, many, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: number, work: number, title: string, number: number | null, volume: number | null, language: string, team: string, published: number,
 *   locked: boolean, pages: number, page: number, read: boolean, problem: string, opened: number, online: boolean, here: boolean }} Chapter
 * @typedef {{ id: number, title: string, people: string[], status: string, chapters: number, unread: number, origin: string, kept: boolean, cover: string }} Work ``origin`` says where a work comes from. Only ``folder`` and ``own`` are on this computer
 * @typedef {{ id: number, name: string, works: number }} Shelf
 * @typedef {{ element: HTMLElement, show: (id: number, path: string) => Promise<unknown> | void, changed?: () => void }} View
 */

/** @type {[string, string, string][]} */
export const STATUSES = [['reading', t('Reading'), 'book-open'], ['planned', t('Plan to read'), 'inbox'], ['completed', t('Completed'), 'circle-check'], ['paused', t('On hold'), 'pause'], ['dropped', t('Dropped'), 'x']];
/** @param {string} status */
export const statusName = status => STATUSES.find(([key]) => key === status)?.[1] || t('No status');

/** @param {number} count @param {string} one @param {string} [many] */
export const some = (count, one, many = `${one}s`) => `${count.toLocaleString(LOCALE)} ${count === 1 ? one : many}`;

/** What a chapter is called. @param {Pick<Chapter, 'title' | 'number' | 'volume'>} chapter */
export function chapterName({ title, number, volume }) {
  const place = [volume !== null && t`Volume ${volume}`, number !== null && t`Chapter ${number}`].filter(Boolean).join(', ');
  return [place, title].filter(Boolean).join(' – ') || t('All pages');
}

/** @param {Chapter} chapter */
export const progressText = chapter => (chapter.read ? t('Already read') : chapter.page > 0 ? chapter.pages ? t`Page ${chapter.page + 1} of ${chapter.pages}` : t`Page ${chapter.page + 1}` : chapter.pages ? many(chapter.pages, '{n} page', '{n} pages') : '');

/** Whether a work comes from the internet. @param {{ origin: string }} work */
export const isOnline = ({ origin }) => origin !== 'folder' && origin !== 'own';

/** @param {number} seconds */
export const dateText = seconds => new Date(seconds * 1000).toLocaleDateString(LOCALE, { dateStyle: 'medium' });

/** A small cover. @param {Host} host @param {string} source */
export function coverPicture({ h, icon }, source) {
  const picture = h('img', { class: 'private', src: source, alt: '', loading: 'lazy', on: { error: () => picture.remove() } });
  return h('span', { class: 'fo-cover' }, icon('book-open'), picture);
}

/** Works next to each other. @param {Host} host @param {Work[]} works @param {boolean} [numbered] */
export const workRow = (host, works, numbered = false) => host.h('ul', { class: 'fo-row' }, works.map((work, at) => host.h('li', {}, host.h('button', { type: 'button', class: 'fo-card', on: { click: () => host.go(`work/${work.id}`) } },
  coverPicture(host, work.cover), host.h('span', { class: 'fo-name small' }, numbered ? `${at + 1}. ${work.title}` : work.title)))));

/** @param {Host} host @param {{ id: number, status: string }} work */
export async function chooseStatus(host, work) {
  const chosen = await host.choose(t('Status'), [...STATUSES.map(([value, label, icon]) => ({ value, label, icon })), { value: '', label: t('No status'), icon: 'ban' }], work.status);
  if (chosen === undefined) return false;
  return host.attempt(() => host.api('work', { id: work.id, status: chosen }));
}

/** @param {Host} host @param {number} [id] @param {string} [name] */
const nameShelf = (host, id = 0, name = '') => host.askText({ title: id ? t('Rename shelf') : t('New shelf'), label: t('Name'), value: name, confirm: id ? t('Save') : t('Create'), maxLength: 80 }, text => host.api('shelf', { id, name: text }));

/** Put a work on shelves. @param {Host} host @param {number} work */
export async function chooseShelves(host, work) {
  const { h, fill, button } = host;
  const on = new Set((await host.api(`work/${work}`)).shelves);
  const list = h('div', { class: 'stack fill' });
  const draw = async () => {
    /** @type {Shelf[]} */
    const shelves = (await host.api('overview')).shelves;
    fill(list, shelves.length ? shelves.map(shelf => host.switchField({ label: shelf.name, checked: on.has(shelf.id), onChange: async checked => {
      if (checked) on.add(shelf.id); else on.delete(shelf.id);
      await host.attempt(() => host.api('work', { id: work, shelves: [...on] }));
    } }).element) : h('p', { class: 'soft' }, t('There are no shelves yet. A shelf can be anything, such as “Favourites” or “For the train”.')));
  };
  await draw();
  const add = button({ label: t('New shelf'), icon: 'plus', onClick: () => { void nameShelf(host).then(draw).then(() => add.focus()); } });
  const dialog = host.openDialog({ title: t('Shelves'), content: [list, h('div', { class: 'dialog-actions' }, add, button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() }))] });
  dialog.body.classList.add('fill');
  /** @type {HTMLElement | null} */ (dialog.body.querySelector('input, button'))?.focus();
  await dialog.closed;
}

/** Rename, sort and delete shelves. @param {Host} host */
export async function manageShelves(host) {
  const { h, fill, button } = host;
  const list = h('ul', { class: 'list' });
  /** @param {string} [focus] */
  const draw = async focus => {
    /** @type {Shelf[]} */
    const shelves = (await host.api('overview')).shelves;
    /** @param {number} at @param {number} to */
    const move = async (at, to) => {
      const order = shelves.map(shelf => shelf.id);
      order.splice(to, 0, ...order.splice(at, 1));
      await host.attempt(() => host.api('shelf-order', { shelves: order }));
      await draw(`${to < at ? 'up' : 'down'}-${shelves[at].id}`);
    };
    fill(list, shelves.map((shelf, at) => h('li', {}, h('span', { class: 'grow any-name' }, shelf.name, h('span', { class: 'soft small' }, ` ${many(shelf.works, '{n} work', '{n} works')}`)),
      [button({ label: t`Move ${shelf.name} up`, icon: 'arrow-up', iconOnly: true, kind: 'quiet', disabled: at === 0, onClick: () => { void move(at, at - 1); } }),
        button({ label: t`Move ${shelf.name} down`, icon: 'chevron-down', iconOnly: true, kind: 'quiet', disabled: at === shelves.length - 1, onClick: () => { void move(at, at + 1); } }),
        button({ label: t`Rename ${shelf.name}`, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void nameShelf(host, shelf.id, shelf.name).then(() => draw(`name-${shelf.id}`)); } }),
        button({ label: t`Delete ${shelf.name}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => {
          if (await host.ask({ title: t`Delete the shelf “${shelf.name}”?`, text: t('The works on it stay in your library.'), confirm: t('Delete') })) await host.attempt(() => host.api('shelf-remove', { id: shelf.id }));
          await draw();
        } })].map((item, index) => { item.dataset.key = `${['up', 'down', 'name', 'delete'][index]}-${shelf.id}`; return item; }))));
    const wanted = /** @type {HTMLButtonElement | null} */ (focus ? list.querySelector(`[data-key="${focus}"]`) : null);
    if (wanted && !wanted.disabled) wanted.focus();
    else if (document.activeElement === document.body || !document.activeElement?.isConnected || wanted) (/** @type {HTMLElement | null} */ (wanted?.parentElement?.querySelector('button:not(:disabled)')) || add).focus();
  };
  const add = button({ label: t('New shelf'), icon: 'plus', first: true, onClick: () => { void nameShelf(host).then(() => draw()); } });
  const dialog = host.openDialog({ title: t('Shelves'), content: [list, h('div', {}, add)] });
  dialog.body.classList.add('fill');
  await draw();
  await dialog.closed;
}
