/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The rule of three, with four boxes or with as many quantities as somebody needs.

import { compoundOf, threeOf } from './proportion.js';

/** @typedef {import('./parts.js').Desk} Desk */

const MAX_QUANTITIES = 10;
const MAX_CASES = 4;
/** @type {[string, string][]} */
const WAYS = [['direct', 'Direct'], ['inverse', 'Inverse']];

/** @param {Desk} desk @returns {import('./parts.js').Tool} */
export function createThree(desk) {
  const { host } = desk;
  const { h, button } = host;
  let direct = true;
  const card = desk.answerCard();
  const hint = h('p', { class: 'soft' });
  const work = () => {
    hint.textContent = direct ? 'Direct: more of one means more of the other. More bread costs more money.' : 'Inverse: more of one means less of the other. More people finish the work in less time.';
    desk.present(card, () => {
      const values = fields.map(field => field.read());
      if (values.filter(value => value === null).length > 1) return null;
      const { value, place, steps } = threeOf(values, direct, desk.tell);
      return { lines: [[`x, the ${['first', 'second', 'third', 'fourth'][place]} box`, desk.tell.n(value)]], steps };
    }, 'Fill in three boxes. The empty one is worked out.');
  };
  const fields = ['If this', 'belongs to this,', 'then this', 'belongs to this.'].map((label, index) => desk.numberField({ label, value: ['3', '12', '5', ''][index], placeholder: 'x', changed: work, first: index === 0 && matchMedia('(pointer: fine)').matches }));
  const arrow = () => h('span', { class: 'mt-arrow', 'aria-hidden': 'true' }, host.icon('arrow-right'));
  const clear = button({ label: 'Clear', icon: 'eraser', onClick: () => { fields.forEach(field => { field.input.value = ''; }); work(); fields[0].input.focus(); } });
  const element = h('div', { class: 'mt-work' }, h('div', { class: 'stack fill mt-fields' },
    host.choiceField({ label: 'How they belong together', options: WAYS, value: 'direct', onChange: next => { direct = next === 'direct'; work(); } }), hint,
    h('div', { class: 'mt-boxes' }, fields[0].element, arrow(), fields[1].element, fields[2].element, arrow(), fields[3].element), h('div', { class: 'row' }, clear)), card.element);
  work();
  return { element, changed: work };
}

/**
 * @typedef {{ element: HTMLElement, name: HTMLInputElement | HTMLTextAreaElement, direct: () => boolean, values: ReturnType<Desk['numberField']>[] }} Entry
 */

/** @param {Desk} desk @returns {import('./parts.js').Tool} */
export function createCompound(desk) {
  const { host } = desk;
  const { h, button, fill } = host;
  let cases = 1;
  /** @type {Entry[]} */
  const entries = [];
  /** @type {ReturnType<Desk['answerCard']>[]} */
  let cards = [];
  const list = h('ol', { class: 'mt-quantities' });
  const results = h('div', { class: 'stack fill' });
  const result = host.textField({ label: 'What do you want to know?', value: 'Days', maxLength: 60, on: { input: () => { work(); } } });
  const known = desk.numberField({ label: 'Its value in the known case', value: '10', changed: () => { work(); } });

  /** @param {number} index */
  const caseName = index => (cases === 1 ? 'Asked case' : `Asked case ${index + 1}`);
  const work = () => {
    cards.forEach((card, index) => {
      desk.present(card, () => {
        const start = known.read();
        const quantities = entries.map((entry, place) => ({ name: entry.name.value.trim() || `Quantity ${place + 1}`, known: entry.values[0].read(), asked: entry.values[index + 1].read(), direct: entry.direct() }));
        if (start === null || quantities.some(entry => entry.known === null || entry.asked === null)) return null;
        const name = result.input.value.trim() || 'x';
        const { value, steps } = compoundOf(name, start, /** @type {import('./proportion.js').Quantity[]} */ (quantities), desk.tell);
        return { lines: [[cases === 1 ? name : `${name}, case ${index + 1}`, desk.tell.n(value)]], steps };
      }, 'Fill in all numbers to see the result.');
    });
  };
  /** @param {string} name @param {boolean} direct @param {string[]} texts @returns {Entry} */
  const makeEntry = (name, direct, texts) => {
    let way = direct;
    const title = host.textField({ label: 'Quantity', value: name, maxLength: 60, placeholder: 'Such as workers', on: { input: () => { work(); } } });
    const values = Array.from({ length: cases + 1 }, (_, index) => desk.numberField({ label: index ? caseName(index - 1) : 'Known case', value: texts[index] ?? '', changed: work }));
    const remove = button({ label: 'Remove this quantity', icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => {
      const place = entries.indexOf(entry);
      entries.splice(place, 1);
      draw();
      (entries[Math.min(place, entries.length - 1)]?.name ?? add).focus();
    } });
    /** @type {Entry} */
    const entry = { name: title.input, direct: () => way, values, element: h('li', { class: 'card stack fill' }, h('div', { class: 'mt-title' }, title.element, remove), h('div', { class: 'mt-values' }, values.map(value => value.element)),
      host.choiceField({ label: 'Compared with the result', options: WAYS, value: way ? 'direct' : 'inverse', onChange: next => { way = next === 'direct'; work(); } })) };
    return entry;
  };
  const add = button({ label: 'Add a quantity', icon: 'plus', onClick: () => { entries.push(makeEntry('', true, [])); draw(); entries[entries.length - 1].name.focus(); } });
  /** The same entries with more or fewer cases. @param {number} next */
  const setCases = next => {
    const old = entries.map(entry => ({ name: entry.name.value, way: entry.direct(), texts: entry.values.map(value => value.input.value) }));
    cases = next;
    entries.splice(0, entries.length, ...old.map(({ name, way, texts }) => makeEntry(name, way, texts)));
    draw();
  };
  const more = button({ label: 'Add a case', icon: 'copy', onClick: () => { setCases(cases + 1); entries[0]?.values[cases].input.focus(); } });
  const fewer = button({ label: 'Remove the last case', icon: 'x', onClick: () => { setCases(cases - 1); (cases > 1 ? fewer : more).focus(); } });
  const draw = () => {
    add.disabled = entries.length >= MAX_QUANTITIES;
    more.disabled = cases >= MAX_CASES;
    fewer.hidden = cases === 1;
    fill(list, entries.map(entry => entry.element));
    cards = Array.from({ length: cases }, (_, index) => cards[index] || desk.answerCard());
    fill(results, cards.map(card => card.element));
    work();
  };
  entries.push(makeEntry('Workers', false, ['8', '6']), makeEntry('Hours a day', false, ['6', '8']), makeEntry('Metres of wall', true, ['120', '180']));
  const element = h('div', { class: 'mt-work' }, h('div', { class: 'stack fill mt-fields' },
    h('p', { class: 'soft' }, 'Name what you want to know, then everything that it depends on. Direct: more of it means more of the result. Inverse: more of it means less.'),
    h('div', { class: 'mt-values' }, result.element, known.element), list, h('div', { class: 'row' }, add, more, fewer)), results);
  draw();
  return { element, changed: work };
}
