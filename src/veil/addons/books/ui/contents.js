/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The panel of the reader with the chapters, the marks of this book, and the search in it.

import { many, t } from '../../kit/i18n.js';
import { exportMarks } from './parts.js';

/**
 * @param {import('./parts.js').Host} host
 * @param {{ open: import('./reader.js').Open, here: () => number, go: (section: number, letter: number, finish: number, link?: string) => void, edit: (mark: import('./parts.js').Mark) => void, changed: () => void }} options
 */
export function createContents(host, { open, here, go, edit }) {
  const { h, fill, icon, button } = host;
  const place = h('div', { class: 'stack fill' });
  /** @type {[string, string, () => void][]} */
  const tabs = [['chapters', t('Chapters'), () => chapters()], ['marks', t('Marks'), () => marks()], ['search', t('Search'), () => search()]];
  const choice = h('div', { class: 'choice', role: 'group', 'aria-label': t('What to show') }, tabs.map(([, label], index) => h('button', { type: 'button', on: { click: () => show(index) } }, label)));
  /** @param {number} index */
  const show = index => { [...choice.children].forEach((item, at) => item.setAttribute('aria-pressed', String(at === index))); tabs[index][2](); };
  /** @param {number} section */
  const chapterOf = section => open.contents.findLast(entry => entry[2] <= section && entry[2] >= 0)?.[1] || (open.text ? '' : t`Page ${section + 1}`);

  const chapters = () => {
    const now = open.contents.findLastIndex(entry => entry[2] <= here() && entry[2] >= 0);
    if (!open.contents.length) {
      if (open.text) { fill(place, h('p', { class: 'soft' }, t('This book has no list of chapters.'))); return; }
      const field = host.textField({ label: t('Page'), type: 'number', min: 1, max: open.sizes.length, value: String(here() + 1), steps: true });
      fill(place, h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); go(Math.max(0, Math.min(open.sizes.length, Number(field.input.value) || 1) - 1), 0, 0); } } }, field.element, button({ label: t('Go there'), icon: 'arrow-right', type: 'submit' })));
      return;
    }
    const list = h('ul', { class: 'bk-lines' }, open.contents.map(([depth, name, section, link], index) => h('li', { data: { depth: Math.min(4, depth) } }, h('button', { type: 'button', class: 'bk-line', disabled: section < 0, 'aria-current': index === now ? 'true' : null, data: index === Math.max(0, now) ? { first: '' } : {}, on: { click: () => go(section, 0, 0, link) } }, h('span', { class: 'grow any-name' }, name), index === now && icon('book-open-text')))));
    fill(place, list);
    list.querySelector('[aria-current]')?.scrollIntoView({ block: 'center' });
  };

  const marks = () => {
    if (!open.marks.length) { fill(place, h('p', { class: 'soft' }, t('Select some words in the book to mark them, or press the button with the marker. Bookmarks appear here, too.'))); return; }
    const sorted = open.marks.toSorted((a, b) => a.section - b.section || a.start - b.start);
    const passages = sorted.filter(mark => mark.kind === 'highlight').length;
    fill(place, passages > 0 && button({ label: t('Save as a note or a file'), icon: 'share-2', onClick: () => { void exportMarks(host, open.book.id); } }),
      h('ul', { class: 'bk-lines' }, sorted.map(mark => h('li', { class: 'bk-mark-line' }, h('button', { type: 'button', class: 'bk-line', on: { click: () => go(mark.section, mark.start, 0) } }, mark.kind === 'bookmark' ? icon('bookmark') : h('span', { class: 'bk-dot', data: { colour: mark.colour } }),
        h('span', { class: 'grow stack stack-none' }, h('span', { class: 'bk-clip' }, mark.quote || t('Bookmark')), mark.note && h('span', { class: 'small bk-clip' }, mark.note), h('span', { class: 'soft small' }, chapterOf(mark.section)))),
      mark.kind === 'highlight' ? button({ label: t('Change'), about: mark.quote.slice(0, 60), icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => edit(mark) })
        : button({ label: t('Remove'), about: mark.quote.slice(0, 60) || t('Bookmark'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { void host.attempt(async () => { await host.api('mark/delete', { id: mark.id }); open.marks = open.marks.filter(one => one.id !== mark.id); marks(); }); } })))));
  };

  let words = '';
  const search = () => {
    const status = h('p', { class: 'soft small', role: 'status' });
    const list = h('ul', { class: 'bk-lines' });
    const field = h('input', { class: 'input', type: 'search', value: words, placeholder: t('Words in this book'), 'aria-label': t('Search this book'), autocomplete: 'off', maxLength: 100, data: { search: '' } });
    let run = 0;
    const begin = async () => {
      words = field.value;
      const mine = run += 1;
      list.replaceChildren();
      if (words.trim().length < 2) { fill(status, t('Write at least two letters.')); return; }
      fill(status, t('Searching …'));
      try {
        const { found, more } = await host.api(`find/${open.book.id}?${new URLSearchParams({ words })}`);
        if (mine !== run) return;
        fill(status, more ? t`The first ${found.length} places` : many(found.length, '{n} place', '{n} places'));
        fill(list, found.map((/** @type {{ section: number, start: number, finish: number, before: string, text: string, after: string }} */ hit) => h('li', {}, h('button', { type: 'button', class: 'bk-line', on: { click: () => go(hit.section, hit.start, hit.finish) } },
          h('span', { class: 'grow stack stack-none' }, h('span', { class: 'bk-clip' }, hit.before, h('strong', {}, hit.text), hit.after), h('span', { class: 'soft small' }, chapterOf(hit.section)))))));
      } catch (error) { if (mine === run) fill(status, host.explain(error)); }
    };
    fill(place, h('form', { class: 'row row-tight bk-find', role: 'search', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void begin(); } } }, h('label', { class: 'search grow' }, icon('search'), field), button({ label: t('Search'), icon: 'arrow-right', iconOnly: true, type: 'submit' })), status, list);
    host.focusElement(field);
    if (words) void begin();
  };
  show(0);
  return h('div', { class: 'stack fill' }, choice, place);
}
