/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The on-screen keyboard. It works for every text field, with any input.

import { currentScope } from '../kit/dialog.js';
import { fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { prefs } from '../kit/prefs.js';
import { canSpeak, listen, putWords } from '../kit/speak.js';
import { fieldOf, onAction, setKeyboard } from './actions.js';
import { focusables, focusElement } from './focus.js';

/** @typedef {HTMLInputElement | HTMLTextAreaElement} Field */

const LAYERS = {
  letters: ['1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'],
  accents: ['áàâãäçñ', 'éèêëíìî', 'óòôõöúü', 'ùïæøåßÿ'],
  symbols: ['!?@#$%&*()', '-_=+[]{}<>', '/\\|:;"\'`~^', '.,€£ªº°'],
  numbers: ['123', '456', '789', '-0.'],
};
/** @typedef {keyof typeof LAYERS} Layer */

/** @type {{ field: Field, element: HTMLElement } | null} */
let open = null;
let closing = false;
/** What was typed into a field for numbers. The browser empties such a field if it holds a half finished number, such as "1." or "-". */
let half = { text: '', value: '' };

/** @param {Field} field */
const textOf = field => (field.type === 'number' && half.value === field.value ? half.text : field.value);

/**
 * @param {Field} field
 * @param {string} text
 */
function insert(field, text) {
  if (field.readOnly) return;
  const [start, end] = selection(field);
  replace(field, start, end, text);
}

/**
 * Number fields have no cursor, so there everything happens at the end.
 * @param {Field} field
 * @returns {[number, number]}
 */
function selection(field) {
  const start = field.selectionStart;
  return start === null ? [textOf(field).length, textOf(field).length] : [start, field.selectionEnd ?? start];
}

/**
 * @param {Field} field
 * @param {number} start
 * @param {number} end
 * @param {string} text
 */
function replace(field, start, end, text) {
  if (field.maxLength >= 0 && field.value.length - (end - start) + text.length > field.maxLength) return;
  if (field.type === 'number') {
    const typed = textOf(field).slice(0, start) + text;
    if (!/^-?\d*\.?\d*$/.test(typed)) return;
    field.value = typed.replace(/\.$/, '').replace(/^-$/, '');
    half = { text: typed, value: field.value };
  } else if (field.selectionStart === null) field.value = field.value.slice(0, start) + text + field.value.slice(end);
  else field.setRangeText(text, start, end, 'end');
  field.dispatchEvent(new InputEvent('input', { bubbles: true, data: text }));
}

/** @param {Field} field */
function deleteBefore(field) {
  const [start, end] = selection(field);
  const before = [...textOf(field).slice(0, start)].at(-1) || '';
  replace(field, start === end ? start - before.length : start, end, '');
}

/**
 * @param {Field} field
 * @param {number} step
 */
function moveCursor(field, step) {
  if (field.selectionStart === null) return;
  const position = Math.max(0, Math.min(field.value.length, (step < 0 ? field.selectionStart : field.selectionEnd || 0) + step));
  field.setSelectionRange(position, position);
}

/** Somebody talks into the field. The keyboard makes room for that and comes back. @param {Field} field */
async function speak(field) {
  closeKeyboard(true);
  const words = await listen().catch(() => '');
  if (!field.isConnected) return;
  putWords(field, words);
  closing = true; // The focus alone must not open it a second time.
  field.focus({ preventScroll: true });
  closing = false;
  openKeyboard(field);
}

/** @param {Field} field */
export function openKeyboard(field) {
  if (prefs.keyboard === 'never' || field.disabled) return;
  closeKeyboard(false);
  /** @type {Layer} */
  let layer = field.type === 'number' ? 'numbers' : 'letters';
  const numbers = layer === 'numbers';
  const { min = '', step = '' } = /** @type {HTMLInputElement} */ (field);
  half = { text: field.value, value: field.value };
  let upper = false;
  const preview = h('div', { class: 'keys-preview' });
  const rows = h('div', { class: 'keys-rows' });
  const label = field.getAttribute('aria-label') || field.labels?.[0]?.textContent || field.placeholder || t('Text');
  const element = h('div', { class: 'keys', role: 'group', 'aria-label': t('On-screen keyboard'), data: { prompts: 'keyboard', region: 'keyboard' } },
    h('div', { class: 'keys-head' }, h('span', { class: 'small soft' }, label), preview), rows);

  const showText = () => {
    const [cursor] = selection(field);
    const text = field.type === 'password' ? '•'.repeat(field.value.length) : textOf(field);
    fill(preview, text.slice(0, cursor), h('span', { class: 'cursor' }), text.slice(cursor));
    preview.querySelector('.cursor')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };
  /** @param {() => void} change */
  const change = change => { change(); showText(); };
  const submit = () => {
    const { form } = field;
    closeKeyboard(true);
    if (form) form.requestSubmit();
  };
  /**
   * @param {string} name
   * @param {import('../kit/dom.js').Child} content
   * @param {() => void} run
   * @param {string} [extra]
   */
  const key = (name, content, run, extra = '') => h('button', {
    type: 'button', class: `key ${extra}`, 'aria-label': name, data: { key: name },
    // The text field keeps its cursor when a key is touched.
    on: { pointerdown: (/** @type {Event} */ event) => event.preventDefault(), click: () => change(run) },
  }, content);

  /** @param {string} [focus] */
  const draw = focus => {
    const letters = LAYERS[layer].map(row => h('div', { class: 'keys-row' }, [...row].map(char => {
      // A field that takes no fraction or nothing below zero does not offer them.
      if (numbers && (char === '.' ? /^\d*$/.test(step) : char === '-' && Number(min || -1) >= 0)) return h('span', { class: 'key none' });
      const shown = upper && char !== 'ß' ? char.toUpperCase() : char;
      return key(shown, shown, () => { insert(field, shown); if (upper) { upper = false; draw(shown.toLowerCase()); } });
    })));
    /** @param {Layer} next @param {string} name @param {string} text */
    const toLayer = (next, name, text) => key(name, text, () => { layer = layer === next ? 'letters' : next; draw(name); }, `wide ${layer === next ? 'on' : ''}`);
    fill(rows, letters, h('div', { class: 'keys-row' },
      !numbers && key(t('Capital letters'), icon('arrow-big-up'), () => { upper = !upper; draw(t('Capital letters')); }, `wide ${upper ? 'on' : ''}`),
      !numbers && toLayer('accents', t('Accents'), 'áçõ'), !numbers && toLayer('symbols', t('Signs'), '?#+'),
      !numbers && key(t('Space'), t('Space'), () => insert(field, ' '), 'space'),
      field instanceof HTMLTextAreaElement && key(t('New line'), icon('corner-down-left'), () => insert(field, '\n'), 'wide'),
      !numbers && field.type !== 'password' && canSpeak() && key(t('Speak instead of typing'), icon('mic'), () => { void speak(field); }, 'wide'),
      key(t('Delete'), icon('delete'), () => deleteBefore(field), 'wide'),
      key(t('Clear'), t('Clear'), () => replace(field, 0, textOf(field).length, ''), 'wide'),
      key(t('Done'), t('Done'), submit, 'wide done'),
      key(t('Close keyboard'), icon('chevron-down'), () => closeKeyboard(true), 'wide')));
    const target = focus && [...rows.querySelectorAll('button')].find(item => item.dataset.key === focus);
    if (target) target.focus();
  };

  onAction(element, ({ action, repeated }) => {
    if (action === 'extra') change(() => deleteBefore(field));
    else if (action === 'search') change(() => insert(field, ' '));
    else if (action === 'prevTab') change(() => moveCursor(field, -1));
    else if (action === 'nextTab') change(() => moveCursor(field, 1));
    else if (action === 'menu') { if (!repeated) submit(); }
    else if (action === 'back' || action === 'keyboard') closeKeyboard(true);
    else if (['up', 'down', 'left', 'right'].includes(action)) return moveInside(element, action);
    else return action === 'pan' || action === 'zoomIn' || action === 'zoomOut';
    return true;
  });
  open = { field, element };
  draw();
  showText();
  currentScope().append(element);
  document.documentElement.dataset.keys = 'open';
  if (document.documentElement.dataset.input === 'gamepad') {
    [...rows.querySelectorAll('button')].find(item => item.dataset.key === (numbers ? '5' : 'g'))?.focus();
  } else field.scrollIntoView({ block: 'center' });
}

/**
 * Rows and columns, and around the edges. The focus never leaves the keyboard.
 * @param {HTMLElement} element
 * @param {string} direction
 */
function moveInside(element, direction) {
  const rows = [...element.querySelectorAll('.keys-row')].map(row => focusables(row));
  const active = /** @type {HTMLElement} */ (document.activeElement);
  const y = rows.findIndex(row => row.includes(active));
  if (y < 0) return false;
  const x = rows[y].indexOf(active);
  if (direction === 'left' || direction === 'right') {
    const next = x + (direction === 'left' ? -1 : 1);
    focusElement(rows[y][(next + rows[y].length) % rows[y].length]);
    return true;
  }
  const row = rows[(y + (direction === 'up' ? -1 : 1) + rows.length) % rows.length];
  const box = active.getBoundingClientRect();
  const centre = box.left + box.width / 2;
  const nearest = row.map(item => ({ item, box: item.getBoundingClientRect() }))
    .sort((a, b) => Math.abs(a.box.left + a.box.width / 2 - centre) - Math.abs(b.box.left + b.box.width / 2 - centre))[0];
  focusElement(nearest.item);
  return true;
}

/** @param {boolean} returnFocus */
function closeKeyboard(returnFocus) {
  if (!open) return;
  const { field, element } = open;
  open = null;
  element.remove();
  delete document.documentElement.dataset.keys;
  if (!returnFocus || !field.isConnected) return;
  closing = true; // Coming back to the field must not open the keyboard again.
  field.focus({ preventScroll: true });
  closing = false;
}

let started = false;

/** Follow the fields. It does so once, however often somebody asks. */
export function startScreenKeyboard() {
  if (started) return;
  started = true;
  setKeyboard(openKeyboard);
  document.addEventListener('focusin', event => {
    const { target } = event;
    const field = fieldOf(target);
    if (open && target instanceof Node && !open.element.contains(target) && field !== open.field) closeKeyboard(false);
    if (prefs.keyboard === 'always' && !closing && field && open?.field !== field) {
      /** @type {HTMLElement} */ (target).inputMode = 'none'; // Keep the keyboard of the device away.
      openKeyboard(field);
    }
  });
}

