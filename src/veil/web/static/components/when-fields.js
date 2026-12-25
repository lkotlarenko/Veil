/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Choosing a day, a time and a colour. The windows of the browser for this look different everywhere, and a gamepad cannot use them.

import { onAction } from '../input/actions.js';
import { focusElement } from '../input/focus.js';
import { COLOUR_NAMES } from '../kit/colour-names.js';
import { addDays, addMonths, dayText, isDay, monthDays, readTime, timeText } from '../kit/days.js';
import { openDialog } from '../kit/dialog.js';
import { button, fill, h, icon } from '../kit/dom.js';
import { LOCALE, t } from '../kit/i18n.js';
import { TAG_NAMES } from '../kit/theme.js';

const SHORT = /** @type {Intl.DateTimeFormatOptions} */ ({ weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });

/**
 * Ask for a day.
 * @param {{ title: string, value: string, today: string, clear?: string }} options ``clear`` is the button for no day at all
 * @returns {Promise<string | undefined>} nothing if it stays as it is
 */
export async function askDay({ title, value, today, clear }) {
  /** @type {string | undefined} */
  let chosen;
  let shown = isDay(value) ? value : today;
  const name = h('h3', { class: 'when-month', 'aria-live': 'polite' });
  const grid = h('div', { class: 'when-days', role: 'group' });
  /** @param {string} day */
  const take = day => { chosen = day; dialog.close(); };
  /** @param {string} [focus] */
  const draw = focus => {
    const days = monthDays(shown);
    fill(name, dayText(shown, { month: 'long', year: 'numeric' }));
    fill(grid, days.slice(0, 7).map(day => h('span', { class: 'small soft', 'aria-hidden': 'true' }, dayText(day, { weekday: 'narrow' }))), days.map(day => h('button', {
      type: 'button', class: `when-day ${day.slice(0, 7) === shown.slice(0, 7) ? '' : 'soft'}`, 'aria-label': dayText(day), 'aria-pressed': day === value, 'aria-current': day === today ? 'date' : null,
      data: { day }, on: { click: () => take(day) },
    }, String(Number(day.slice(8))))));
    if (focus) focusElement(/** @type {HTMLElement} */ (grid.querySelector(`[data-day="${focus}"]`)));
  };
  /** @param {number} count */
  const turn = count => { shown = addMonths(shown, count); draw(); };
  draw();
  onAction(grid, ({ action }) => {
    const step = { left: -1, right: 1, up: -7, down: 7 }[/** @type {string} */ (action)];
    const from = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.day : undefined;
    if (!step || !from) return false;
    const next = addDays(from, step);
    if (next.slice(0, 7) === shown.slice(0, 7)) { focusElement(/** @type {HTMLElement} */ (grid.querySelector(`[data-day="${next}"]`))); return true; }
    return false; // Beyond the month are the buttons.
  });
  const dialog = openDialog({ title, content: [
    h('div', { class: 'row row-apart when-turn' }, button({ label: t('Month before'), icon: 'chevron-left', iconOnly: true, kind: 'quiet', onClick: () => turn(-1) }), name, button({ label: t('Next month'), icon: 'chevron-right', iconOnly: true, kind: 'quiet', onClick: () => turn(1) })),
    grid,
    h('div', { class: 'dialog-actions' }, clear && button({ label: clear, onClick: () => take('') }), button({ label: t('Today'), onClick: () => take(today) })),
  ] });
  dialog.body.classList.add('fill');
  focusElement(/** @type {HTMLElement} */ (grid.querySelector(`[data-day="${shown}"]`)));
  await dialog.closed;
  return chosen;
}

/**
 * Ask for a time of the day. It can be typed, or put together from an hour and minutes.
 * @param {{ title: string, value: string }} options
 * @returns {Promise<string | undefined>}
 */
export async function askTime({ title, value }) {
  /** @type {string | undefined} */
  let chosen;
  let [hour, minute] = (readTime(value) || '08:00').split(':');
  const field = h('input', { class: 'input', 'aria-label': t('Time'), autocomplete: 'off', spellcheck: false, value: timeText(`${hour}:${minute}`), on: { input: () => {
    const time = readTime(field.value);
    if (time) { [hour, minute] = time.split(':'); mark(); }
    fill(problem);
  } } });
  const problem = h('p', { class: 'problem', role: 'alert' });
  /** @param {string} part @param {boolean} hours */
  const cell = (part, hours) => h('button', { type: 'button', class: 'when-day', data: { part }, 'aria-label': hours ? timeText(`${part}:00`) : t`${Number(part)} minutes`, on: { click: () => {
    if (hours) hour = part; else minute = part;
    field.value = timeText(`${hour}:${minute}`);
    fill(problem);
    mark();
  } } }, hours ? hourText(part) : `:${part}`);
  const hours = h('div', { class: 'when-hours', role: 'group', 'aria-label': t('Hour') }, Array.from({ length: 24 }, (_, index) => cell(String(index).padStart(2, '0'), true)));
  const minutes = h('div', { class: 'when-hours', role: 'group', 'aria-label': t('Minutes') }, Array.from({ length: 12 }, (_, index) => cell(String(index * 5).padStart(2, '0'), false)));
  const mark = () => {
    for (const item of /** @type {HTMLElement[]} */ ([...hours.children])) item.setAttribute('aria-pressed', String(item.dataset.part === hour));
    for (const item of /** @type {HTMLElement[]} */ ([...minutes.children])) item.setAttribute('aria-pressed', String(item.dataset.part === minute));
  };
  mark();
  const dialog = openDialog({ title, content: [h('form', { class: 'stack fill', on: { submit: (/** @type {SubmitEvent} */ event) => {
    event.preventDefault();
    const time = readTime(field.value);
    if (!time) { fill(problem, t('Enter a time such as 8:30.')); return; }
    chosen = time;
    dialog.close();
  } } }, field, problem, hours, minutes, h('div', { class: 'dialog-actions' }, button({ label: t('Use this time'), type: 'submit', kind: 'primary' })))] });
  dialog.body.classList.add('fill');
  focusElement(/** @type {HTMLElement} */ (hours.querySelector('[aria-pressed="true"]')));
  await dialog.closed;
  return chosen;
}

/** The hour alone, such as 8 or 8 AM. @param {string} hour */
const hourText = hour => new Date(`2000-01-01T${hour}:00:00Z`).toLocaleTimeString(LOCALE, { hour: 'numeric', timeZone: 'UTC' });

let fields = 0;

/**
 * A button that shows what is chosen, below its label.
 * @param {string} label @param {string} sign @param {string} value @param {(value: string) => string} describe @param {(value: string) => Promise<string | undefined>} choose
 * @param {((value: string) => void) | undefined} onChange @param {string} none
 */
function chosenField(label, sign, value, describe, choose, onChange, none) {
  fields += 1;
  const id = `when-${fields}`;
  const text = h('span', { id: `${id}-value` });
  const draw = () => fill(text, value ? describe(value) : none);
  const input = h('button', { type: 'button', class: 'button when-field', id, 'aria-labelledby': `${id}-label ${id}-value`, on: { click: async () => {
    const next = await choose(value);
    if (next === undefined || next === value) return;
    value = next;
    draw();
    onChange?.(value);
  } } }, icon(sign), text);
  draw();
  return { input, element: h('div', { class: 'field' }, h('span', { class: 'label', id: `${id}-label` }, label), input), read: () => value, set: (/** @type {string} */ next) => { value = next; draw(); } };
}

/** @param {{ label: string, value: string, today: string, clear?: string, none?: string, onChange?: (day: string) => void }} options */
export const dayField = ({ label, value, today, clear, none = t('Choose a day'), onChange }) => chosenField(label, 'calendar', value, day => dayText(day, SHORT), now => askDay({ title: label, value: now, today, clear }), onChange, none);

/** @param {{ label: string, value: string, none?: string, onChange?: (time: string) => void }} options */
export const timeField = ({ label, value, none = t('Choose a time'), onChange }) => chosenField(label, 'clock', value, timeText, now => askTime({ title: label, value: now }), onChange, none);

/** One of the colours for people's own things. @param {{ label: string, value: string, onChange?: (name: string) => void }} options */
export function colourField({ label, value, onChange }) {
  const buttons = TAG_NAMES.map(name => h('button', { type: 'button', class: `colour-tag tag-${name}`, 'aria-label': COLOUR_NAMES[name], title: COLOUR_NAMES[name], 'aria-pressed': name === value, on: { click: () => {
    value = name;
    for (const [index, item] of buttons.entries()) item.setAttribute('aria-pressed', String(TAG_NAMES[index] === name));
    onChange?.(name);
  } } }, icon('check')));
  return { element: h('div', { class: 'field' }, h('span', { class: 'label' }, label), h('div', { class: 'colour-tags', role: 'group', 'aria-label': label }, buttons)), read: () => value };
}
