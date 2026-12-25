/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Sorting pages: a grid with every page of every file, and how the result is saved.

import { many, t } from '../../kit/i18n.js';
import { createPages, readParts } from './pages.js';

/**
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {InputFile & { pages: number, version: string }} OpenFile
 * @typedef {import('./pages.js').Page} Page
 */

const WAYS = /** @type {[string, string][]} */ ([['one', t('One PDF')], ['chosen', t('Only the selected pages')], ['parts', t('Several parts')], ['each', t('One PDF for each page')]]);
const MOST_RESULTS = 300;

/**
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ start: (path: string, data: Record<string, unknown>) => Promise<void> }} options
 */
export function createArrange(host, { start }) {
  const { h, button, fill, textField, choiceField } = host;
  /** @type {OpenFile[]} */
  let files = [];
  let way = 'one';
  let paper = 'a4';
  let margin = 'none';
  const known = () => new Map(files.map(file => [file.ref, file]));
  const model = createPages(() => update());

  /** @param {Page} page @param {string} size */
  const picture = (page, size) => {
    const file = /** @type {OpenFile} */ (known().get(page.file));
    return file.kind === 'image' ? file.thumb : host.url('page', { file: file.ref, at: String(page.at), size, v: file.version });
  };
  /** @param {Page} page */
  const nameOf = page => {
    const file = /** @type {OpenFile} */ (known().get(page.file));
    return file.kind === 'image' ? file.name : t`page ${page.at + 1} of ${file.name}`;
  };
  const grid = host.createGrid({
    label: t('Pages'), prompts: 'pdf-pages',
    tile: index => {
      const page = model.pages()[index];
      return { name: `${index + 1}: ${nameOf(page)}`, thumb: picture(page, 'small'), kind: page.at || known().get(page.file)?.kind !== 'image' ? 'book' : 'image', selected: model.chosen().has(page), note: String(index + 1), turn: page.turn };
    },
    open: index => model.toggle(index),
    extra: index => { void look(index); },
    moved: (from, to) => model.drag(from, to),
  });
  grid.element.classList.add('pdf-pages');

  /** @param {number} index */
  const look = async index => {
    const pages = model.pages();
    await host.openViewer({ count: () => pages.length, item: at => ({ name: t`Page ${at + 1}: ${nameOf(pages[at])}`, sources: [{ url: picture(pages[at], 'large') || '', kind: 'image' }] }) }, index);
    grid.focus(index);
  };

  // --- What can be done with pages ---

  const all = button({ label: t('Select all'), onClick: () => model.choose(model.chosen().size < model.pages().length) });
  const left = button({ label: t('Turn left'), icon: 'rotate-ccw', iconOnly: true, onClick: () => model.turn(-90) });
  const right = button({ label: t('Turn right'), icon: 'rotate-cw', iconOnly: true, onClick: () => model.turn(90) });
  const earlier = button({ label: t('Move forward'), icon: 'arrow-left', iconOnly: true, onClick: () => model.step(-1) });
  const later = button({ label: t('Move back'), icon: 'arrow-right', iconOnly: true, onClick: () => model.step(1) });
  const place = button({ label: t('Move to…'), onClick: () => {
    const { length } = model.pages();
    void host.askText({ title: t('Move the selected pages'), label: t('New place of the first one'), help: t`From 1 to ${length}.`, confirm: t('Move'), maxLength: 5 }, async text => {
      const number = Number(text.trim());
      if (!Number.isInteger(number) || number < 1 || number > length) throw new Error(t`Write a number from 1 to ${length}.`);
      model.moveTo(number - 1);
    });
  } });
  const large = button({ label: t('Look closer'), icon: 'zoom-in', iconOnly: true, onClick: () => { void look(model.pages().findIndex(page => model.chosen().has(page))); } });
  const remove = button({ label: t('Leave these out'), icon: 'trash', onClick: () => { model.remove(); host.focusElement(all); } });
  const undo = button({ label: t('Undo'), icon: 'undo-2', iconOnly: true, onClick: () => { model.undo(); if (undo.disabled) host.focusElement(all); } });
  const status = h('p', { class: 'soft small', role: 'status' });
  const bar = h('div', { class: 'pdf-bar', role: 'group', 'aria-label': t('Pages') }, all, left, right, earlier, later, place, large, remove, undo);
  host.showPrompts(grid.element, [[['south'], t('Select')], [['west'], t('Look closer')], [['east'], t('Back')]]);

  // --- Saving ---

  const name = textField({ label: t('Name of the new file'), maxLength: 120, autocomplete: 'off', on: { input: () => update() } });
  const parts = textField({ label: t('Which pages belong together'), help: t('Such as 1-3, 4-6, 7. Every part becomes a PDF of its own.'), placeholder: '1-3, 4-6', maxLength: 2000, autocomplete: 'off', inputMode: 'text', on: { input: () => update() } });
  const layout = h('div', { class: 'stack fill' },
    choiceField({ label: t('Size of pages made from pictures'), value: paper, options: [['a4', 'A4'], ['letter', t('Letter')], ['picture', t('Like the picture')]], onChange: value => { paper = value; } }),
    choiceField({ label: t('Margin around pictures'), value: margin, options: [['none', t('None')], ['small', t('Small')], ['large', t('Large')]], onChange: value => { margin = value; } }));
  const ways = choiceField({ label: t('What to make'), value: way, options: WAYS, onChange: value => { way = value; update(); } });
  const problem = h('p', { class: 'soft', role: 'status' });
  const save = button({ label: t('Make PDF'), kind: 'primary', onClick: async () => {
    const results = read();
    if (typeof results === 'string') return;
    save.disabled = true;
    await start('make', { files: files.map(file => file.ref), results, paper, margin });
    update();
  } });

  /** @returns {{ name: string, pages: [number, number, number][] }[] | string} what the server gets, or what is missing */
  const read = () => {
    const pages = model.pages();
    const order = new Map(files.map((file, index) => [file.ref, index]));
    /** @param {Page[]} list @returns {[number, number, number][]} */
    const pack = list => list.map(page => [/** @type {number} */ (order.get(page.file)), page.at, page.turn]);
    const title = name.input.value.trim() || t('Document');
    if (!pages.length) return files.length ? t('All pages are left out. Undo brings them back.') : t('Choose files first.');
    if (way === 'one') return [{ name: title, pages: pack(pages) }];
    if (way === 'chosen') {
      const chosen = pages.filter(page => model.chosen().has(page));
      return chosen.length ? [{ name: title, pages: pack(chosen) }] : t('Select the pages first.');
    }
    const groups = way === 'each' ? pages.map((_, index) => [index]) : readParts(parts.input.value, pages.length);
    if (typeof groups === 'string') return groups;
    if (groups.length > MOST_RESULTS) return t`Veil makes up to ${MOST_RESULTS} files at once.`;
    const digits = String(groups.length).length;
    return groups.map((group, index) => ({ name: `${title} ${String(index + 1).padStart(digits, '0')}`, pages: pack(group.map(at => pages[at])) }));
  };

  let shown = 0;
  const update = () => {
    const pages = model.pages();
    const { size } = model.chosen();
    if (pages.length !== shown) { grid.setCount(pages.length, true, true); shown = pages.length; } else grid.refreshAll();
    all.textContent = size && size === pages.length ? t('Select none') : t('Select all');
    all.disabled = left.disabled = right.disabled = !pages.length;
    const first = pages.findIndex(page => model.chosen().has(page));
    const together = size > 0 && [...pages.slice(first, first + size)].every(page => model.chosen().has(page));
    earlier.disabled = !size || (first === 0 && together);
    later.disabled = !size || (first + size === pages.length && together);
    place.disabled = !size || pages.length < 2;
    large.disabled = remove.disabled = !size;
    undo.disabled = !model.canUndo();
    fill(status, pages.length ? `${many(pages.length, '{n} page', '{n} pages')}${size ? t`, ${size} selected` : t('. Select some to move, turn or leave them out.')}` : '');
    layout.hidden = !files.some(file => file.kind === 'image');
    parts.element.hidden = way !== 'parts';
    const results = read();
    save.disabled = typeof results === 'string';
    fill(problem, typeof results === 'string' ? results : results.length > 1 ? t`${results.length} files, in one ZIP file.` : '');
    save.textContent = typeof results !== 'string' && results.length > 1 ? t`Make ${results.length} PDFs` : t('Make PDF');
  };

  const element = h('div', { class: 'stack fill' },
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Pages')), status, bar, grid.element),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Save')), ways, parts.element, layout, name.element, problem, h('div', {}, save), h('p', { class: 'soft small' }, t('The new file has no names, dates or places of the old ones. Links stay, but bookmarks do not, and filled-in forms become a normal part of the page.'))));
  let title = '';
  return {
    element,
    /** @param {OpenFile[]} next */
    use: next => {
      files = next;
      const usual = next.length ? `${next[0].name.replace(/\.[^.]+$/, '')}${next.length > 1 ? ` ${t('and more')}` : ''}` : '';
      if (name.input.value === title) name.input.value = usual;
      title = usual;
      model.use(next);
    },
  };
}
