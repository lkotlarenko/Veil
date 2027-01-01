/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The pages of an addon and what is on them: a list of parts that people put in order, with the form of the one that is chosen.

import { dragToMove } from '../../kit/order.js';
import { t } from '../../kit/i18n.js';
import { formOf } from './form.js';
import { FRESH, GROUPS, nameFor, PARTS } from './names.js';

/** @typedef {import('./desk.js').Item} Item */
/** @typedef {{ list: Item[], index: number, deep: number, inside: Item | null, place: string }} Row where a part is */

const DEEPEST = 4;

/** @param {import('./desk.js').Desk} desk @returns {import('./desk.js').View & { page: () => string }} */
export function createDesigner(desk) {
  const { host } = desk;
  const { h, fill, button, icon } = host;
  let page = '';
  /** @type {Item | null} */
  let chosen = null;
  const status = h('p', { class: 'hidden-label', role: 'status' });
  const pages = h('div', { class: 'choice mk-pages', role: 'group', 'aria-label': t('Pages of the addon') });
  const head = h('div', {});
  const outline = h('ol', { class: 'mk-outline', 'aria-label': t('Parts of this page') });
  const element = h('div', { class: 'stack fill' }, pages, head, outline, h('div', { class: 'row' }, button({ label: t('Add a part'), icon: 'plus', kind: 'primary', onClick: () => { void add(null); } })), status);

  const now = () => desk.design().pages.find(one => one.id === page) || desk.design().pages[0];

  /** All parts of the page, below each other as people see them. @returns {Row[]} */
  function rows() {
    /** @type {Row[]} */
    const found = [];
    const walk = (/** @type {Item[]} */ list, /** @type {number} */ deep, /** @type {Item | null} */ inside, /** @type {string} */ before) => list.forEach((part, index) => {
      found.push({ list, index, deep, inside, place: `${before}${index}` });
      if (part.parts) walk(part.parts, deep + 1, part, `${before}${index}.`);
    });
    walk(now().parts, 1, null, '');
    return found;
  }
  /** @param {Item} part @returns {number} how many levels are in it */
  const depth = part => 1 + Math.max(0, ...(part.parts || []).map(depth));
  /** @param {Item} part @param {Item} other */
  const within = (part, other) => part === other || (part.parts || []).some((/** @type {Item} */ one) => within(one, other));

  /** What stands in the list for a part. @param {Item} part */
  const titleOf = part => {
    const table = desk.design().tables.find(one => one.id === part.table)?.label;
    return part.text?.split('\n')[0] || part.label || (part.parts && part.title) || table || part.file || part.run || '';
  };
  const save = () => { desk.commit(); drawPages(); };

  /** Put a part somewhere else. @param {Row} row @param {Item[]} list @param {number} to @param {number} deep */
  function place(row, list, to, deep) {
    const part = row.list[row.index];
    if (deep + depth(part) - 1 > DEEPEST) { host.toast(t('There are too many cards in each other.'), { problem: true }); return; }
    row.list.splice(row.index, 1);
    list.splice(row.list === list && to > row.index ? to - 1 : to, 0, part);
    save();
    draw();
    focus(part);
    const at = rows().findIndex(one => one.list[one.index] === part);
    fill(status, t`${PARTS[part.kind].name}: place ${at + 1} of ${rows().length}.`);
  }
  /** One step up or down. At the edge of a card, the part leaves it. @param {Row} row @param {1 | -1} step */
  function move(row, step) {
    const all = rows(), to = row.index + step;
    const beside = row.list[to];
    const box = row.inside && all.find(one => one.list[one.index] === row.inside);
    if (!beside && box) { place(row, box.list, box.index + (step > 0 ? 1 : 0), box.deep); return; }
    if (!beside) return;
    if (beside.parts && beside !== row.inside && row.deep + depth(row.list[row.index]) <= DEEPEST) { place(row, beside.parts, step > 0 ? 0 : beside.parts.length, row.deep + 1); return; }
    place(row, row.list, step > 0 ? to + 1 : to, row.deep);
  }
  /** @param {Item} part */
  const focus = part => { const at = rows().findIndex(one => one.list[one.index] === part); /** @type {HTMLElement | null} */ (outline.children[at]?.querySelector('.mk-part'))?.focus(); };

  /** @param {Item | null} box where the new part goes, or null for the end of the page */
  async function add(box) {
    const kinds = Object.keys(PARTS).filter(kind => !box || !['card', 'row', 'fold'].includes(kind) || kind === 'row');
    const kind = await host.choose(t('What would you like to add?'), GROUPS.flatMap(({ parts }) => parts).filter(one => kinds.includes(one)).map(value => ({ value, label: PARTS[value].name, note: PARTS[value].text, icon: PARTS[value].icon })));
    if (!kind) return;
    const made = /** @type {Item} */ ({ kind, ...FRESH[kind](desk.design().tables[0]) });
    if (kind === 'input') made.name = nameFor(made.name, desk.inputs());
    if (['form', 'list', 'table', 'chart'].includes(kind) && !made.table) host.toast(t('This shows a table. Make one under “Data” first.'));
    (box ? box.parts : now().parts).push(made);
    chosen = made;
    save();
    draw();
    focus(made);
  }

  /** The form below a part. @param {Row} row */
  function details(row) {
    const part = row.list[row.index];
    const inside = h('div', { class: 'stack fill mk-form' });
    const show = () => fill(inside, h('p', { class: 'soft small' }, PARTS[part.kind].text), formOf(desk, part.kind, part, desk.state.shapes[part.kind], again => { desk.commit(); rename(part); if (again) show(); }),
      h('div', { class: 'row' }, part.parts && button({ label: t('Add a part inside'), icon: 'plus', onClick: () => { void add(part); } }),
        button({ label: t('Copy'), about: PARTS[part.kind].name, icon: 'copy', kind: 'quiet', onClick: () => { const copy = structuredClone(part); if (copy.kind === 'input') copy.name = nameFor(copy.name, desk.inputs()); row.list.splice(row.index + 1, 0, copy); chosen = copy; save(); draw(); focus(copy); } }),
        button({ label: t('Remove'), about: PARTS[part.kind].name, icon: 'trash', kind: 'quiet', onClick: () => { row.list.splice(row.index, 1); chosen = null; save(); draw(); host.toast(t`“${PARTS[part.kind].name}” is gone.`, { action: { label: t('Undo'), run: desk.undo } }); } })));
    show();
    return inside;
  }
  /** Only the title in the list, so that nobody loses the place while writing. @param {Item} part */
  const rename = part => { const at = rows().findIndex(one => one.list[one.index] === part); const title = outline.children[at]?.querySelector('.mk-title'); if (title) title.textContent = titleOf(part); };

  function draw() {
    const all = rows(), flaws = desk.project().flaws.filter(flaw => flaw.page === now().id);
    fill(outline, all.map((row, index) => {
      const part = row.list[row.index], about = PARTS[part.kind], open = part === chosen, flaw = flaws.find(one => one.part === row.place);
      return h('li', { data: { index, place: row.place }, draggable: !open, class: `mk-deep-${row.deep}` },
        h('div', { class: 'mk-line' }, h('button', { type: 'button', class: 'mk-part', 'aria-expanded': open, on: { click: () => { chosen = open ? null : part; draw(); focus(part); } } }, icon(about.icon),
          h('span', { class: 'grow' }, h('span', { class: 'mk-kind' }, about.name), h('span', { class: 'mk-title cut' }, titleOf(part)), flaw && h('span', { class: 'mk-flaw' }, icon('triangle-exclamation-point'), flaw.text))),
        button({ label: t('Up'), about: about.name, icon: 'chevron-up', iconOnly: true, kind: 'quiet', disabled: index === 0, onClick: () => move(row, -1) }),
        button({ label: t('Down'), about: about.name, icon: 'chevron-down', iconOnly: true, kind: 'quiet', disabled: !row.inside && row.index === row.list.length - 1, onClick: () => move(row, 1) })),
        open && details(row));
    }));
    if (!all.length) fill(outline, h('li', { class: 'soft' }, t('This page is empty. Add the first part.')));
  }
  dragToMove(outline, (from, to) => {
    const all = rows(), one = all[from], other = all[to];
    if (!one || !other || within(one.list[one.index], other.list[other.index])) return;
    place(one, other.list, other.index + (to > from ? 1 : 0), other.deep);
  });

  function drawPages() {
    const design = desk.design();
    fill(pages, design.pages.map(one => h('button', { type: 'button', 'aria-pressed': one === now(), on: { click: () => { page = one.id; chosen = null; drawAll(); desk.showPage(page); } } }, one.title || one.id)),
      button({ label: t('New page'), icon: 'plus', iconOnly: true, kind: 'quiet', onClick: () => { void addPage(); } }));
  }
  const addPage = () => host.askText({ title: t('New page'), label: t('Title'), confirm: t('Add'), maxLength: 60 }, async title => {
    const { pages: all } = desk.design(), id = nameFor(title, all.map(one => one.id), 'page');
    all.push({ id, title, parts: [] });
    page = id;
    desk.commit();
    drawAll();
  });
  function drawHead() {
    const one = now(), all = desk.design().pages, index = all.indexOf(one);
    const title = host.textField({ label: t('Title of the page'), value: one.title, maxLength: 60 });
    title.input.addEventListener('input', () => { one.title = title.input.value; save(); });
    /** @param {number} to */
    const put = to => { all.splice(to, 0, ...all.splice(index, 1)); save(); drawHead(); };
    fill(head, h('details', { class: 'mk-page' }, h('summary', {}, icon('settings'), ' ', t('About this page')), h('div', { class: 'stack fill' }, title.element,
      all.length > 1 && host.switchField({ label: t('Show it in the menu of the addon'), checked: one.tab !== false, onChange: on => { if (on) delete one.tab; else one.tab = false; save(); } }).element,
      all.length > 1 && h('div', { class: 'row' }, button({ label: t('Move to the front'), icon: 'arrow-left', kind: 'quiet', disabled: index === 0, onClick: () => put(index - 1) }), button({ label: t('Move to the back'), icon: 'arrow-right', kind: 'quiet', disabled: index === all.length - 1, onClick: () => put(index + 1) }),
        button({ label: t('Delete this page'), icon: 'trash', kind: 'quiet', onClick: () => { all.splice(index, 1); page = all[0].id; chosen = null; desk.commit(); drawAll(); host.toast(t('The page is gone.'), { action: { label: t('Undo'), run: desk.undo } }); } })))));
  }
  const drawAll = () => { drawPages(); drawHead(); draw(); };

  return {
    element, page: () => now()?.id || '',
    show: path => {
      const [wanted, part] = path.split('/');
      if (wanted && desk.design().pages.some(one => one.id === wanted)) page = wanted;
      if (!desk.design().pages.some(one => one.id === page)) page = desk.design().pages[0]?.id || '';
      const row = part && rows().find(one => one.place === part);
      if (row) chosen = row.list[row.index];
      drawAll();
      if (row) focus(/** @type {Item} */ (chosen));
    },
    // Somebody may be writing in a form, so only what stands beside it is new.
    changed: () => { for (const [index, row] of rows().entries()) { const flaw = desk.project().flaws.find(one => one.page === now().id && one.part === row.place); const place = outline.children[index]?.querySelector('.mk-part > .grow'); place?.querySelector('.mk-flaw')?.remove(); if (flaw) place?.append(h('span', { class: 'mk-flaw' }, icon('triangle-exclamation-point'), flaw.text)); } },
  };
}
