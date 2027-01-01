/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Builds a pattern by putting blocks below each other. A group opens like a folder.

import { t } from '../../kit/i18n.js';
import { QUICK } from './quick.js';
import { canRepeat, GROUPS, meaning, often, SETS } from './regex.js';

/** @typedef {import('./regex.js').Piece} Piece */

const MOST = 60;
const MAX_TIMES = 1000;
/** @type {{ value: Piece, label: string, note: string }[]} */
const NEW = [
  { value: { is: 'text', value: '' }, label: t('A text'), note: t('Exactly these letters or signs') },
  { value: { is: 'one', value: '' }, label: t('One of some characters'), note: t('Such as a-z or ,;:') },
  ...SETS.map(([value, , label]) => ({ value: { is: 'set', value }, label, note: t('Kind of character') })),
  { value: { is: 'start' }, label: t('The beginning of a line'), note: t('Place') },
  { value: { is: 'end' }, label: t('The end of a line'), note: t('Place') },
  { value: { is: 'edge' }, label: t('The edge of a word'), note: t('Place') },
  { value: { is: 'group', kind: 'catch', inside: [] }, label: t('A group'), note: t('Keeps several blocks together, and can remember what they find') },
  { value: { is: 'or' }, label: t('Or'), note: t('What comes before it, or what comes behind it') },
  { value: { is: 'again', value: '1' }, label: t('The same as a group once more'), note: t('Finds repeated words, for example') },
  ...QUICK.map(({ id, name }) => ({ value: { is: 'ready', value: id }, label: name, note: t('Ready-made') })),
];
/** @type {[string, string, number, number | null][]} */
const TIMES = [['once', t('Once'), 1, 1], ['maybe', t('Once or not at all'), 0, 1], ['more', t('Once or more often'), 1, null], ['any', t('Any number of times'), 0, null], ['own', t('Something else'), -1, -1]];

/**
 * @param {import('./desk.js').Host} host
 * @param {(pieces: Piece[]) => void} changed
 */
export function createBlocks(host, changed) {
  const { h, fill, button } = host;
  /** @type {Piece[]} */
  let all = [];
  /** The groups that are open, one inside the other. @type {number[]} */
  let way = [];

  /** @param {number[]} path @returns {Piece[]} */
  const at = path => path.reduce((list, index) => list[index]?.inside || [], all);
  /** @param {Piece[]} list @param {number[]} path @param {Piece[]} next @returns {Piece[]} */
  const put = (list, path, next) => (path.length ? list.map((piece, index) => (index === path[0] ? { ...piece, inside: put(piece.inside || [], path.slice(1), next) } : piece)) : next);
  /** @param {Piece[]} next */
  const set = next => { all = put(all, way, next); draw(); changed(all); };

  /** Ask for everything about one block. @param {Piece} piece @returns {Promise<Piece | null>} */
  const ask = async piece => {
    /** @type {Piece | null} */
    let done = null;
    let { kind, not = false } = piece;
    const problem = h('p', { class: 'problem', role: 'alert' });
    const labels = { text: t('Text'), one: t('Characters'), again: t('Group'), sign: t('Sign') };
    const value = Object.hasOwn(labels, piece.is) ? host.textField({ label: /** @type {Record<string, string>} */ (labels)[piece.is], value: piece.value, maxLength: 500, first: true, multiline: false,
      help: piece.is === 'one' ? t('One after the other, such as abc. A range such as a-z means all letters in between.') : piece.is === 'again' ? t('The number or the name of the group.') : undefined }) : null;
    const except = piece.is === 'one' ? host.switchField({ label: t('Any character except these'), checked: not, onChange: on => { not = on; } }) : null;
    const name = host.textField({ label: t('Name'), help: t('Only if you want one. Letters, digits and _.'), value: piece.name || '', maxLength: 40 });
    const kinds = piece.is === 'group' ? h('div', { class: 'tx-tools', role: 'group', 'aria-label': t('What the group does') }, GROUPS.map(([id, , label]) => h('button', { type: 'button', class: 'folder', data: { kind: id }, on: { click: () => { kind = id; show(); } } }, label))) : null;
    const from = host.textField({ label: t('At least'), type: 'number', min: 0, max: MAX_TIMES, steps: true, inputMode: 'numeric', value: piece.min ?? 1 });
    const to = host.textField({ label: t('At most'), help: t('Empty means without a limit.'), type: 'number', min: 0, max: MAX_TIMES, steps: true, inputMode: 'numeric', value: piece.max === null ? '' : piece.max ?? 1 });
    const few = host.switchField({ label: t('As few as possible'), checked: !!piece.lazy });
    let times = TIMES.find(([, , min, max]) => min === (piece.min ?? 1) && max === (piece.max === undefined ? 1 : piece.max))?.[0] || 'own';
    const own = h('div', { class: 'tx-pairs' }, from.element, to.element);
    const count = h('div', { class: 'stack fill' }, host.choiceField({ label: t('How often'), options: TIMES.map(([id, label]) => /** @type {[string, string]} */ ([id, label])), value: times, onChange: next => { times = next; show(); } }), own, few.element);
    const show = () => {
      for (const item of kinds?.children || []) item.setAttribute('aria-pressed', String(/** @type {HTMLElement} */ (item).dataset.kind === kind));
      name.element.hidden = piece.is !== 'group' || kind !== 'catch';
      count.hidden = !canRepeat({ ...piece, kind });
      own.hidden = times !== 'own';
      few.element.hidden = times === 'once';
    };
    show();
    const save = () => {
      const [, , min, max] = /** @type {[string, string, number, number | null]} */ (TIMES.find(([id]) => id === times));
      const [least, most] = times === 'own' ? [Number(from.input.value || 0), to.input.value === '' ? null : Number(to.input.value)] : [min, max];
      const text = value?.input.value || '';
      if (value && !text) { fill(problem, t('This must not be empty.')); value.input.focus(); return; }
      if (![least, most ?? least].every(number => Number.isInteger(number) && number >= 0 && number <= MAX_TIMES) || (most !== null && most < least)) { fill(problem, t`Use whole numbers up to ${MAX_TIMES}, the smaller one first.`); from.input.focus(); return; }
      const called = kind === 'catch' ? name.input.value.trim() : '';
      if (called && !/^[\p{L}_$][\p{L}\p{N}_$]*$/u.test(called)) { fill(problem, t('A name begins with a letter, and has no spaces.')); name.input.focus(); return; }
      const next = { ...piece, ...(value ? { value: text } : {}), ...(except ? { not } : {}), ...(kinds ? { kind, name: called } : {}) };
      const once = !canRepeat(next) || (least === 1 && most === 1);
      const { min: _min, max: _max, lazy: _lazy, ...plain } = next;
      done = once ? plain : { ...plain, min: least, max: most, ...(few.input.checked ? { lazy: true } : {}) };
      dialog.close();
    };
    const dialog = host.openDialog({ title: piece.is === 'set' || piece.is === 'ready' ? meaning(piece) : t('Block'), content: [h('form', { class: 'stack fill', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); save(); } } }, value?.element, except?.element, kinds, name.element, count, problem, h('div', { class: 'dialog-actions' }, button({ label: t('Done'), type: 'submit', kind: 'primary' })))] });
    dialog.body.classList.add('fill');
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('input, button'))?.focus();
    await dialog.closed;
    return done;
  };

  const order = host.createOrder(/** @type {Parameters<typeof host.createOrder<Piece>>[0]} */ ({
    label: t('Blocks'), name: piece => meaning(piece), changed: set,
    row: (piece, index) => {
      const about = meaning(piece);
      const more = [often(piece), piece.inside && (piece.inside.length ? piece.inside.map(inner => meaning(inner)).join(' \u2192 ') : t('Nothing is in it yet.'))].filter(Boolean).join(' · ');
      const open = () => { way = [...way, index]; draw(); host.focusElement(add); };
      return [h('span', { class: 'grow stack stack-none tx-block' }, h('span', {}, about), h('span', { class: 'soft small' }, more)),
        piece.inside && button({ label: t('Open'), about, icon: 'folder-open', iconOnly: true, kind: 'quiet', onClick: open }),
        (canRepeat(piece) || piece.is === 'group') && button({ label: t('Change'), about, icon: 'sliders-horizontal', iconOnly: true, kind: 'quiet', onClick: async () => { const next = await ask(piece); if (next) set(order.items().map((item, place) => (place === index ? next : item))); } }),
        button({ label: t('Remove'), about, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { set(order.items().filter((_, place) => place !== index)); host.focusElement(add); } })];
    },
  }));
  const add = button({ label: t('Add a block'), icon: 'plus', onClick: async () => {
    if (order.items().length >= MOST) { host.toast(t`Up to ${MOST} blocks fit here.`, { problem: true }); return; }
    const chosen = await host.choose(t('Add a block'), NEW);
    const piece = chosen && (['text', 'one', 'group', 'again'].includes(chosen.is) ? await ask(chosen) : chosen);
    if (piece) set([...order.items(), piece]);
    host.focusElement(add);
  } });
  const trail = h('nav', { class: 'row', 'aria-label': t('Open groups') });
  const note = h('p', { class: 'soft small' });
  const draw = () => {
    while (way.length && !at(way.slice(0, -1))[way[way.length - 1]]?.inside) way = way.slice(0, -1);
    const list = at(way);
    order.set(list);
    trail.hidden = !way.length;
    fill(trail, button({ label: t('Back'), icon: 'arrow-left', onClick: () => { way = way.slice(0, -1); draw(); host.focusElement(add); } }), h('span', { class: 'small' }, way.map((_, deep) => meaning(at(way.slice(0, deep))[way[deep]])).join(' \u203a ')));
    fill(note, list.length ? '' : way.length ? t('This group is still empty.') : t('Put blocks below each other. The text must have all of them in this order.'));
    note.hidden = !!list.length;
  };
  draw();
  return {
    element: h('div', { class: 'stack fill' }, trail, note, order.element, h('div', {}, add)),
    /** Show another pattern. @param {Piece[]} pieces */
    set: pieces => { all = pieces; draw(); },
  };
}
