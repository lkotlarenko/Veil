/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Arrows, boxes and texts on a picture: what lies on top of it, and the tools next to it.

import { t } from '../../kit/i18n.js';
import { createBox } from './box.js';
import { lineOf, lineOrigin, originOf, placeOf } from './edits.js';
import { createLine } from './line.js';

/**
 * @typedef {import('./edits.js').Note} Note
 * @typedef {import('./edits.js').Ink} Ink
 * @typedef {import('./edits.js').Recipe} Recipe
 * @typedef {import('./edits.js').Frame} Frame
 */

const MOST = 30;
const MAX_TEXT = 80;
const SMALLEST = 0.01;
/** The same as in notes.py. These are colours of the picture, not of the design. @type {[Ink, string, string][]} */
const INKS = [['red', t('Red'), '#e11d2a'], ['orange', t('Orange'), '#f5820f'], ['yellow', t('Yellow'), '#ffd60a'], ['green', t('Green'), '#16a34a'], ['blue', t('Blue'), '#1d64f0'], ['black', t('Black'), '#101010'], ['white', t('White'), '#ffffff']];
const NAMES = { arrow: t('Arrow'), box: t('Box'), text: t('Text') };

/**
 * ``visible`` tells which part of the turned picture is seen, so that something new appears there.
 * @param {import('./sections.js').Editor} editor ``set`` changes only the picture that is shown
 * @param {{ visible: () => Frame }} options
 */
export function createNotes({ host, recipe: now, set }, { visible }) {
  const { h, button } = host;
  let chosen = 0;
  /** What was used last. @type {{ colour: Ink, thick: number, plate: boolean }} */
  const last = { colour: 'red', thick: 4, plate: true };
  const layer = h('div', { class: 'ed-crop ed-hidden ed-notes', role: 'group', 'aria-label': t('Notes'), hidden: true });
  /** @type {{ kind: string, part: ReturnType<typeof createBox> | ReturnType<typeof createLine> }[]} */
  const shapes = [];

  /** @param {number} index @param {Partial<Note>} values @param {string} [name] */
  const change = (index, values, name) => set({ notes: now().notes.map((item, at) => (at === index ? { ...item, ...values } : item)) }, name);
  /** @param {number} index */
  const choose = index => { if (index !== chosen) { chosen = index; update(now()); } };
  const remove = () => { if (now().notes[chosen]) set({ notes: now().notes.filter((_item, at) => at !== chosen) }); };
  /** @param {Note['kind']} kind */
  const add = kind => {
    const recipe = now();
    const [left, top, width, height] = visible();
    const shift = (recipe.notes.length % 5) * 0.05;
    /** @param {number} x @param {number} y */
    const at = (x, y) => /** @type {[number, number]} */ ([left + width * (x + shift), top + height * (y + shift)]);
    const place = () => originOf(recipe, /** @type {Frame} */ ([...at(0.28, 0.36), width * 0.4, height * (kind === 'text' ? 0.12 : 0.25)]));
    /** @type {Note} */
    const note = kind === 'arrow' ? { kind, colour: last.colour, thick: last.thick, line: lineOrigin(recipe, [...at(0.25, 0.65), ...at(0.5, 0.4)]) }
      : kind === 'box' ? { kind, colour: last.colour, thick: last.thick, box: place() } : { kind, colour: last.colour, plate: last.plate, text: t('Text'), box: place() };
    chosen = recipe.notes.length;
    set({ notes: [...recipe.notes, note] });
    if (kind === 'text') { host.focusElement(words.input); words.input.select(); } else host.focusElement(shapes[chosen]?.part.surface || adders[0]);
  };
  const adders = [button({ label: t('Arrow'), icon: 'move-up-right', onClick: () => add('arrow') }), button({ label: t('Box'), icon: 'square', onClick: () => add('box') }), button({ label: t('Text'), icon: 'type', onClick: () => add('text') })];
  const drop = button({ label: t('Delete'), icon: 'trash', onClick: () => { remove(); if (!now().notes.length) host.focusElement(adders[0]); } });

  const words = host.textField({ label: t('Text'), maxLength: MAX_TEXT, autocapitalize: 'sentences', on: { input: () => change(chosen, { text: words.input.value }, `note-text-${chosen}`) } });
  const plate = host.switchField({ label: t('Colour behind the text'), checked: last.plate, onChange: on => { last.plate = on; change(chosen, { plate: on }); } });
  const inks = INKS.map(([key, name, value]) => {
    const dot = h('span', { class: 'ed-hue' });
    dot.style.background = value;
    return h('button', { type: 'button', 'aria-pressed': 'false', 'aria-label': name, data: { key }, on: { click: () => { last.colour = key; if (now().notes[chosen]) change(chosen, { colour: key }); else update(now()); } } }, dot);
  });
  const thick = host.sliderField({ label: t('Thickness'), min: 1, max: 10, value: last.thick, usual: last.thick, changed: (value, reset) => { last.thick = value; change(chosen, { thick: value }, reset ? '' : `note-thick-${chosen}`); } });
  const count = h('p', { class: 'small', role: 'status' });

  layer.addEventListener('keydown', event => {
    if (event.key !== 'Delete' && event.key !== 'Backspace') return;
    event.preventDefault();
    remove();
  });

  /** @param {number} index @param {Note} note */
  const shapeFor = (index, note) => {
    const common = { layer, taken: () => choose(index) };
    return note.line ? createLine(host, { ...common, moved: line => change(index, { line: lineOrigin(now(), line) }, `note-${index}`) })
      : createBox(host, { ...common, label: '', smallest: SMALLEST, moved: frame => change(index, { box: originOf(now(), frame) }, `note-${index}`) });
  };
  /** @param {Recipe} recipe */
  const update = recipe => {
    const { notes } = recipe;
    chosen = Math.max(0, Math.min(chosen, notes.length - 1));
    const inside = layer.contains(document.activeElement);
    // After something is deleted, another kind may be at its place.
    const same = notes.findIndex((note, index) => shapes[index]?.kind !== (note.line ? 'line' : 'box'));
    for (const gone of shapes.splice(same < 0 ? notes.length : same)) gone.part.element.remove();
    for (const note of notes.slice(shapes.length)) {
      const part = shapeFor(shapes.length, note);
      shapes.push({ kind: note.line ? 'line' : 'box', part });
      layer.append(part.element);
    }
    if (inside && !layer.contains(document.activeElement)) host.focusElement(shapes[chosen]?.part.surface || adders[0]);
    shapes.forEach(({ part }, index) => {
      const note = notes[index];
      if (note.line) /** @type {ReturnType<typeof createLine>} */ (part).show(lineOf(recipe, note.line)); else if (note.box) /** @type {ReturnType<typeof createBox>} */ (part).show(placeOf(recipe, note.box));
      part.element.classList.toggle('chosen', index === chosen);
      part.surface.setAttribute('aria-label', note.text ? t`Note ${index + 1}: ${note.text}` : t`Note ${index + 1}, ${NAMES[note.kind]}`);
    });
    const note = notes[chosen];
    if (note) last.colour = note.colour;
    for (const item of inks) item.setAttribute('aria-pressed', String(item.dataset.key === last.colour));
    words.element.hidden = plate.element.hidden = note?.kind !== 'text';
    thick.element.hidden = note?.kind === 'text' || !note;
    if (note?.kind === 'text') {
      if (words.input.value !== note.text) words.input.value = note.text || '';
      plate.input.checked = !!note.plate;
    } else if (note?.thick && Number(thick.input.value) !== note.thick) thick.set(note.thick);
    for (const item of adders) item.disabled = notes.length >= MOST;
    drop.hidden = !note;
    host.fill(count, notes.length > 1 ? t`${notes.length} notes. Number ${chosen + 1} is chosen.` : '');
  };

  return {
    layer, update,
    element: h('div', { class: 'stack fill' },
      h('div', { class: 'row', role: 'group', 'aria-label': t('Add') }, adders, drop), words.element, plate.element,
      h('div', { class: 'ed-inks', role: 'group', 'aria-label': t('Colour') }, inks), thick.element, count,
      h('p', { class: 'soft small' }, t('Drag a note to its place, and pull its ends or corners. With keys or a gamepad: choose one, press it, move it with the arrows, and press again. Notes always count for this picture only.'))),
    /** @param {number} width @param {number} height @param {number} scale how far the picture is zoomed */
    place: (width, height, scale) => { layer.style.width = `${width}px`; layer.style.height = `${height}px`; layer.style.setProperty('--shrink', String(1 / scale)); },
    release: () => { for (const { part } of shapes) part.release(); },
  };
}
