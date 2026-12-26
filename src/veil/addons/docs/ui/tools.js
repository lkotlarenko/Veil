/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The buttons above a document. They show how the marked text looks, and change it.

import { LOCALE, t } from '../../kit/i18n.js';
import * as model from './model.js';
import { changeTable, newTable, tableAt } from './tables.js';

/** @typedef {ReturnType<typeof import('./surface.js').createSurface>} Surface */

const STYLES = [
  { value: 'p', label: t('Text') }, { value: 'h1', label: t('Heading 1') }, { value: 'h2', label: t('Heading 2') }, { value: 'h3', label: t('Heading 3') }, { value: 'h4', label: t('Heading 4') },
  { value: 'pre', label: t('Code') }, { value: 'quote', label: t('Quote'), note: t('With a line on its side') },
];
const ALIGNS = /** @type {[string, string, string][]} */ ([['left', t('Left'), 'text-align-start'], ['center', t('Centred'), 'text-align-center'], ['right', t('Right'), 'text-align-end'], ['justify', t('Both sides even'), 'text-align-justify']]);
/** @type {[string, string][]} */
const COLOURS = [['red', t('Red')], ['orange', t('Orange')], ['yellow', t('Yellow')], ['green', t('Green')], ['teal', t('Teal')], ['blue', t('Blue')], ['purple', t('Purple')], ['pink', t('Pink')], ['gray', t('Gray')]];
const PAINTS = ['yellow', 'green', 'blue', 'pink', 'purple'];

/**
 * @param {import('../../../web/static/shell/host.js').Host} host @param {Surface} surface
 * @param {{ pictures: () => void, more: HTMLElement[] }} options ``pictures`` lets somebody choose some
 */
export function createTools(host, surface, { pictures, more }) {
  const { h, button, fill } = host;
  /** After a button, somebody goes on writing. A gamepad and the Tab key stay on the buttons. @param {MouseEvent} event @param {() => void} run */
  const press = (event, run) => { run(); if (event.detail) surface.focus(); };
  /** @param {string} label @param {string} icon @param {() => void} run @param {boolean} [pressed] */
  const tool = (label, icon, run, pressed) => {
    const made = button({ label, icon, iconOnly: true, kind: 'quiet', ...(pressed !== undefined && { pressed }), onClick: event => press(event, run) });
    made.title = label;
    return made;
  };
  /** @param {string} name @param {string} label @param {string} icon */
  const look = (name, label, icon) => ({ name, element: tool(label, icon, () => surface.look(name), false) });
  const looks = [look('b', t('Bold'), 'bold'), look('i', t('Italic'), 'italic'), look('u', t('Underlined'), 'underline'), look('s', t('Struck through'), 'strikethrough')];
  const rare = [look('sup', t('Raised'), 'superscript'), look('sub', t('Lowered'), 'subscript'), look('code', t('Code'), 'code')];

  const here = () => model.leavesOf(surface.blocks())[surface.marked().a.leaf];
  const styleNow = () => { const { block, way } = here(); return way.some(step => step.block.t === 'quote') ? 'quote' : block.t === 'h' ? `h${Math.min(4, block.n || 1)}` : block.t === 'pre' ? 'pre' : 'p'; };
  const style = button({ label: t('Text'), icon: 'type', kind: 'quiet', onClick: async () => {
    const now = styleNow();
    const chosen = await host.choose(t('Style'), STYLES, now);
    if (!chosen) return;
    surface.run((blocks, marked) => {
      const bare = now === 'quote' && chosen !== 'quote' ? model.quote(blocks, marked, false) : { blocks, marked };
      return chosen === 'quote' ? (now === 'quote' ? null : model.quote(blocks, marked, true)) : model.kind(bare.blocks, bare.marked, chosen);
    });
    surface.focus();
  } });

  /** A dialog with one button for each colour. @param {string} title @param {'c' | 'm'} name @param {string[]} names */
  const colours = async (title, name, names) => {
    const now = surface.looks()[name] || '';
    /** @type {string | undefined} */
    let chosen;
    const choice = (/** @type {string} */ value, /** @type {string} */ label) => {
      const sample = h('span', { class: `docs-sample ${value ? `rt-${name === 'c' ? 'colour' : 'paint'}-${value}` : ''}`, 'aria-hidden': 'true' }, 'Aa');
      return h('button', { type: 'button', class: 'docs-colour', 'aria-pressed': String(value === now), on: { click: () => { chosen = value; dialog.close(); } } }, sample, label);
    };
    const dialog = host.openDialog({ title, content: [h('div', { class: 'docs-colours rt' }, choice('', name === 'c' ? t('Usual') : t('None')), COLOURS.filter(([value]) => names.includes(value)).map(([value, label]) => choice(value, label)))] });
    dialog.body.classList.add('fill');
    await dialog.closed;
    if (chosen !== undefined) surface.look(name, chosen);
    surface.focus();
  };
  const link = async () => {
    const now = surface.looks().href || '';
    const marked = surface.marked();
    const words = model.isCaret(marked) ? '' : model.markedText(surface.blocks(), marked);
    const done = await host.askText({ title: now ? t('Change the link') : t('Link'), label: t('Address'), value: now || (/^https?:\/\/\S+$/.test(words) ? words : ''), help: t('Such as https://example.org. Leave it empty to remove the link.'), confirm: t('Save'), maxLength: 2000 }, async text => {
      const typed = text.trim();
      const address = !typed || /^(https?:\/\/|mailto:)/i.test(typed) ? typed : /^[^\s@]+@[^\s@]+$/.test(typed) ? `mailto:${typed}` : `https://${typed}`;
      if (address && !/^mailto:[^\s<>"']+$/i.test(address) && !host.webAddress(address)) throw new Error(t('This is no address of a web page.'));
      surface.mark(marked);
      if (words) surface.look('href', address);
      else if (address) surface.run((blocks, place) => model.write(blocks, place, typed, { ...model.lookAt(model.leavesOf(blocks)[place.a.leaf].block, place.a.at), href: address }));
    });
    if (!done) surface.mark(marked); else surface.focus();
  };
  const align = button({ label: t('Alignment'), icon: 'text-align-start', iconOnly: true, kind: 'quiet', onClick: async () => {
    const chosen = await host.choose(t('Alignment'), ALIGNS.map(([value, label, icon]) => ({ value, label, icon })), here().block.al || 'left');
    if (chosen) surface.run((blocks, marked) => model.align(blocks, marked, chosen));
    surface.focus();
  } });
  const add = async () => {
    const chosen = await host.choose(t('Insert'), [
      { value: 'picture', label: t('Pictures'), note: t('From this device or from other tools'), icon: 'image' }, { value: 'table', label: t('Table'), icon: 'table' }, { value: 'link', label: t('Link'), icon: 'link' },
      { value: 'hr', label: t('Line'), icon: 'minus' }, { value: 'page', label: t('New page'), note: t('What follows begins on the next page'), icon: 'file-plus' }, { value: 'day', label: t('Today’s date'), icon: 'calendar' }]);
    if (chosen === 'picture') { pictures(); return; }
    if (chosen === 'link') { await link(); return; }
    if (chosen === 'table') { await table(); return; }
    if (chosen === 'day') surface.pasteText(new Date().toLocaleDateString(LOCALE, { dateStyle: 'long' }));
    if (chosen === 'hr' || chosen === 'page') surface.run((blocks, marked) => model.insert(blocks, marked, [{ t: chosen }]));
    surface.focus();
  };
  const table = async () => {
    let rows = 3;
    let columns = 3;
    let go = false;
    const dialog = host.openDialog({ title: t('Table'), content: [
      host.sliderField({ label: t('Rows'), min: 1, max: 20, value: rows, usual: 3, changed: value => { rows = value; } }).element, host.sliderField({ label: t('Columns'), min: 1, max: 10, value: columns, usual: 3, changed: value => { columns = value; } }).element,
      h('div', { class: 'dialog-actions' }, button({ label: t('Insert'), kind: 'primary', onClick: () => { go = true; dialog.close(); } }))] });
    dialog.body.classList.add('fill');
    await dialog.closed;
    if (go) {
      surface.run((blocks, marked) => {
        const state = model.insert(blocks, marked, [newTable(rows, columns)]);
        const first = model.leavesOf(state.blocks).findIndex((leaf, at) => at >= marked.a.leaf && leaf.way.at(-1)?.block.t === 'table' && !model.size(leaf.block));
        return { blocks: state.blocks, marked: model.caret(Math.max(0, first), 0) };
      });
    }
    surface.focus();
  };
  /** Marking without a mouse. */
  const choose = async () => {
    const place = surface.marked();
    const chosen = await host.choose(t('Select'), [{ value: 'word', label: t('Word') }, { value: 'part', label: t('Paragraph') }, { value: 'all', label: t('Everything') }]);
    const leaves = model.leavesOf(surface.blocks());
    const { leaf, at } = place.a;
    const text = model.textOf(leaves[leaf].block);
    if (chosen === 'all') surface.mark({ a: { leaf: 0, at: 0 }, b: { leaf: leaves.length - 1, at: model.size(leaves[leaves.length - 1].block) } });
    else if (chosen === 'part') surface.mark({ a: { leaf, at: 0 }, b: { leaf, at: model.size(leaves[leaf].block) } });
    else if (chosen === 'word') surface.mark({ a: { leaf, at: at - (/\S*$/.exec(text.slice(0, at))?.[0].length || 0) }, b: { leaf, at: at + (/^\S*/.exec(text.slice(at))?.[0].length || 0) } });
    else surface.focus();
  };

  const undo = tool(t('Undo'), 'undo-2', () => surface.undo());
  const redo = tool(t('Redo'), 'redo-2', () => surface.redo());
  /** @param {'ul' | 'ol' | 'check'} kind @param {string} label @param {string} icon */
  const list = (kind, label, icon) => ({ kind, element: tool(label, icon, () => surface.run((blocks, marked) => model.toggleList(blocks, marked, kind)), false) });
  const lists = [list('ul', t('List'), 'list'), list('ol', t('Numbered list'), 'list-ordered'), list('check', t('List to tick off'), 'list-checks')];
  const less = tool(t('Further left'), 'list-indent-decrease', () => surface.run(model.outdent));
  const deeper = tool(t('Further right'), 'list-indent-increase', () => surface.run(model.indent));
  const clear = tool(t('Remove looks'), 'remove-formatting', () => surface.look('all'));

  /** What only counts for a table or a picture. */
  const special = h('div', { class: 'docs-special', role: 'group', hidden: true });
  /** @param {string} what @param {string} label @param {string} icon @param {string} [kind] */
  const cell = (what, label, icon, kind = 'quiet') => button({ label, icon, kind, onClick: event => press(event, () => surface.run((blocks, marked) => changeTable(blocks, marked, what))) });
  const tableTools = [cell('above', t('Row above'), 'arrow-up'), cell('below', t('Row below'), 'arrow-down'), cell('left', t('Column left'), 'arrow-left'), cell('right', t('Column right'), 'arrow-right'), cell('head', t('Heading row'), 'bold'),
    cell('row', t('Delete row'), 'trash'), cell('column', t('Delete column'), 'trash'), cell('table', t('Delete table'), 'trash')];
  const width = host.sliderField({ label: t('Width'), min: 5, max: 100, step: 5, value: 100, usual: 100, text: value => `${value} %`, changed: value => surface.run((blocks, marked) => model.adjust(blocks, marked, { p: value })) });
  const pictureTools = [width.element, button({ label: t('Description'), icon: 'text-cursor-input', kind: 'quiet', onClick: async () => {
    const marked = surface.marked();
    await host.askText({ title: t('Description of the picture'), label: t('What the picture shows'), help: t('For people who cannot see it.'), value: here().block.alt || '', confirm: t('Save'), maxLength: 500 }, async text => { surface.run(blocks => model.adjust(blocks, marked, { alt: text.trim() })); });
    surface.focus();
  } }), button({ label: t('Delete picture'), icon: 'trash', kind: 'quiet', onClick: event => press(event, () => surface.run(model.remove)) })];

  const main = h('div', { class: 'docs-tools', role: 'group', 'aria-label': t('Looks of the text') },
    undo, redo, style, looks.map(item => item.element), button({ label: t('Text colour'), icon: 'baseline', iconOnly: true, kind: 'quiet', onClick: () => { void colours(t('Text colour'), 'c', COLOURS.map(([name]) => name)); } }),
    button({ label: t('Highlight'), icon: 'highlighter', iconOnly: true, kind: 'quiet', onClick: () => { void colours(t('Highlight'), 'm', PAINTS); } }), lists.map(item => item.element), less, deeper, align,
    button({ label: t('Insert'), icon: 'plus', kind: 'quiet', onClick: () => { void add(); } }), button({ label: t('Select'), icon: 'text-select', iconOnly: true, kind: 'quiet', onClick: () => { void choose(); } }), rare.map(item => item.element), clear, more);
  for (const item of main.querySelectorAll('button')) if (item.getAttribute('aria-label')) item.title = item.getAttribute('aria-label') || '';
  const element = h('div', { class: 'docs-bar' }, main, special);
  // The marked text stays marked while somebody presses a button.
  element.addEventListener('mousedown', event => { if (!(event.target instanceof HTMLInputElement)) event.preventDefault(); });

  let shown = '';
  return {
    element,
    first: undo,
    /** Show what counts for the place of the cursor. */
    update: () => {
      const leaf = here();
      if (!leaf) return;
      const now = surface.looks();
      for (const { name, element: item } of [...looks, ...rare]) item.setAttribute('aria-pressed', String(!!now[name]));
      const inner = leaf.way.at(-1)?.block;
      for (const { kind, element: item } of lists) item.setAttribute('aria-pressed', String(inner?.t === 'list' && inner.k === kind));
      less.disabled = deeper.disabled = inner?.t !== 'list';
      undo.disabled = !surface.canUndo();
      redo.disabled = !surface.canRedo();
      fill(style, host.icon('type'), STYLES.find(({ value }) => value === styleNow())?.label || t('Text'));
      fill(align, host.icon(ALIGNS.find(([value]) => value === (leaf.block.al || 'left'))?.[2] || 'text-align-start'));
      const kind = leaf.block.t === 'img' ? 'picture' : tableAt(surface.blocks(), surface.marked()) ? 'table' : '';
      if (kind === 'picture') width.set(leaf.block.p || 100);
      if (kind === shown) return;
      shown = kind;
      special.hidden = !kind;
      special.setAttribute('aria-label', kind === 'table' ? t('Table') : t('Picture'));
      fill(special, kind === 'table' ? tableTools : kind === 'picture' ? pictureTools : []);
    },
  };
}
