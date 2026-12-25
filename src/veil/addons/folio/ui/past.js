/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The history and the bookmarks: two lists of places in works.

import { t } from '../../kit/i18n.js';
import { chapterName, coverPicture, dateText, progressText } from './parts.js';

const PART = 200;

/**
 * @typedef {{ chapter: import('./parts.js').Chapter, work: number, title: string, opened: number, cover: string, mark?: number, note?: string, created?: number }} Entry
 * @param {import('./parts.js').Host} host @param {boolean} marks whether these are the bookmarks @returns {import('./parts.js').View}
 */
export function createPast(host, marks) {
  const { h, fill, button } = host;
  /** @type {Entry[]} */
  let entries = [];
  const list = h('ul', { class: 'fo-chapters' });
  const clear = button({ label: t('Clear the history'), icon: 'trash', onClick: async () => {
    if (!await host.ask({ title: t('Clear the history?'), text: t('Veil forgets when you read something. How far you are in each chapter stays.'), confirm: t('Clear') })) return;
    await host.attempt(() => host.api('forget', { all: true }));
    await load();
  } });
  const more = button({ label: t('Show more'), icon: 'chevron-down', onClick: () => { void load(entries.length); } });
  const nothing = host.emptyState(marks ? { icon: 'bookmark', title: t('No bookmarks yet'), text: t('While you read, press the bookmark at the top to find a page again.') } : { icon: 'rotate-ccw-clock', title: t('Nothing read yet'), text: t('What you read last will be here.') });
  const element = h('div', { class: 'stack fill' }, !marks && h('div', {}, clear), nothing, list, h('div', {}, more));

  /** @param {Entry} entry */
  const remove = async entry => {
    const index = entries.indexOf(entry);
    if (!await host.attempt(() => (marks ? host.api('mark', { id: entry.chapter.id, page: entry.mark, note: null }) : host.api('forget', { ids: [entry.chapter.id] })))) return;
    await load();
    /** @type {HTMLElement | undefined} */ ([...list.querySelectorAll('.fo-open')][Math.min(index, entries.length - 1)])?.focus();
  };
  /** @param {Entry} entry @param {number} index */
  const row = (entry, index) => {
    const { chapter, title, mark, note } = entry;
    const place = mark === undefined ? progressText(chapter) : t`Page ${mark + 1}`;
    return h('li', { class: 'fo-chapter' },
      h('button', { type: 'button', class: 'fo-open', data: index ? {} : { first: '' }, on: { click: () => host.go(mark === undefined ? `read/${chapter.id}` : `read/${chapter.id}/${mark + 1}`) } }, coverPicture(host, entry.cover),
        h('span', { class: 'fo-text' }, h('strong', { class: 'any-name' }, title), h('span', { class: 'small any-name' }, chapterName(chapter)), h('span', { class: 'soft small' }, `${place} · ${dateText(entry.created || entry.opened)}`), note && h('span', { class: 'any-name' }, note))),
      marks && button({ label: t`Change the note for ${title}, ${place}`, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void host.askText({ title: t('Note'), label: t('What is on this page?'), value: note, confirm: t('Save') }, text => host.api('mark', { id: chapter.id, page: mark, note: text })).then(saved => { if (saved) void load(); }); } }),
      button({ label: t`Remove ${title}, ${chapterName(chapter)}`, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void remove(entry); } }));
  };
  let run = 0;
  const load = async (start = 0) => {
    const mine = run += 1;
    const { items } = await host.api(`${marks ? 'marks' : 'history'}?start=${start}`);
    if (mine !== run) return; // A newer question is on its way, or was answered already.
    entries = start ? [...entries, ...items] : items;
    if (start) list.append(...items.map((/** @type {Entry} */ entry) => row(entry, 1))); else fill(list, entries.map(row));
    more.hidden = items.length < PART;
    nothing.hidden = entries.length > 0;
    clear.hidden = !entries.length;
  };
  return { element, show: () => load(), changed: () => { if (!element.contains(document.activeElement)) load().catch(() => {}); } };
}
