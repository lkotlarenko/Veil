/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The filters of a search. Each extension says itself which ones it has.

import { t } from '../../kit/i18n.js';

/**
 * @typedef {import('./parts.js').Host} Host
 * @typedef {{ id: string, name: string }} Option
 * @typedef {{ id: string } & Record<string, any>} Chosen what somebody changed. Everything else stays as the extension wants it
 * @typedef {{ id: string, title: string } & (
 *   { type: 'text', placeholder: string } | { type: 'sort', options: string[], turns: boolean, index: number, ascending: boolean }
 *   | { type: 'check', name: string, excludes: boolean, value: number } | { type: 'select', options: Option[], value: string }
 *   | { type: 'multi-select', options: Option[], excludes: boolean, included: string[], excluded: string[] }
 *   | { type: 'range', min: number | null, max: number | null, decimal: boolean } | { type: 'note', text: string })} Filter
 */

/** More options than this get a dialog of their own. */
const FEW = 6;

/**
 * One of several options, side by side or in a dialog.
 * @param {Host} host @param {{ label: string, options: [string, string][], value: string, onChange: (value: string) => unknown }} options
 */
export function pickField(host, { label, options, value, onChange }) {
  if (options.length <= FEW && options.every(([, name]) => name.length < 25)) return host.choiceField({ label, options, value, onChange });
  const { h, fill, icon, button } = host;
  const nameOf = (/** @type {string} */ key) => options.find(([id]) => id === key)?.[1] || t('Choose…');
  const open = button({ label: nameOf(value), icon: 'chevron-down', onClick: async () => {
    const chosen = await host.choose(label, options.map(([id, name]) => ({ value: id, label: name })), value);
    if (chosen === undefined) return;
    value = chosen;
    draw();
    onChange(chosen);
    open.focus();
  } });
  const draw = () => { fill(open, icon('chevron-down'), nameOf(value)); open.setAttribute('aria-label', `${label}: ${nameOf(value)}`); };
  draw();
  return h('div', { class: 'field' }, h('span', { class: 'label' }, label), h('div', {}, open));
}

/**
 * Any number of options. With ``excludes``, a second press leaves an option out.
 * @param {Host} host @param {{ label: string, options: Option[], excludes: boolean, included: string[], excluded: string[], onChange: (included: string[], excluded: string[]) => unknown }} options
 */
export function severalField({ h, fill, icon }, { label, options, excludes, included, excluded, onChange }) {
  const states = new Map([...included.map(id => /** @type {[string, number]} */ ([id, 1])), ...excluded.map(id => /** @type {[string, number]} */ ([id, -1]))]);
  const pick = (/** @type {number} */ wanted) => options.filter(({ id }) => states.get(id) === wanted).map(({ id }) => id);
  const chips = options.map(({ id, name }) => {
    const chip = h('button', { type: 'button', class: 'chip', on: { click: () => {
      const now = states.get(id) || 0;
      states.set(id, now === 0 ? 1 : now === 1 && excludes ? -1 : 0);
      draw();
      onChange(pick(1), pick(-1));
    } } });
    const draw = () => {
      const now = states.get(id) || 0;
      chip.classList.toggle('chosen', now === 1);
      chip.classList.toggle('avoid', now === -1);
      if (excludes) chip.setAttribute('aria-label', `${name}: ${now === 1 ? t('with') : now === -1 ? t('without') : t('any')}`); else chip.setAttribute('aria-pressed', String(now === 1));
      fill(chip, now === 1 && icon('check'), now === -1 && icon('ban'), name);
    };
    draw();
    return chip;
  });
  return h('div', { class: 'field', role: 'group', 'aria-label': label }, h('span', { class: 'label' }, label), excludes && h('span', { class: 'soft small' }, t('Press once for “with”, twice for “without”.')), h('div', { class: 'chips' }, chips));
}

/** @param {Host} host @param {Filter} filter @param {Record<string, any>} mine @param {(values: Record<string, any>) => void} change */
function fieldFor(host, filter, mine, change) {
  const { h, textField } = host;
  const { title } = filter;
  switch (filter.type) {
    case 'text': {
      const { input, element } = textField({ label: title || t('Text'), value: mine.value || '', placeholder: filter.placeholder, maxLength: 300, on: { input: () => change({ value: input.value.trim() }) } });
      return element;
    }
    case 'select': return pickField(host, { label: title || t('Choose'), options: filter.options.map(({ id, name }) => [id, name]), value: mine.value ?? filter.value, onChange: value => change({ value }) });
    case 'sort': {
      let index = mine.index ?? filter.index;
      let ascending = mine.ascending ?? filter.ascending;
      return h('div', { class: 'stack stack-tight fill' }, pickField(host, { label: title || t('Sort by'), options: filter.options.map((name, at) => [String(at), name]), value: String(index), onChange: value => { index = Number(value); change({ index, ascending }); } }),
        filter.turns && host.switchField({ label: t('The other way round'), checked: ascending, onChange: value => { ascending = value; change({ index, ascending }); } }).element);
    }
    case 'check': {
      const value = mine.value ?? filter.value;
      if (!filter.excludes) return host.switchField({ label: filter.name || title, checked: value === 1, onChange: on => change({ value: on ? 1 : 0 }) }).element;
      return host.choiceField({ label: filter.name || title, options: [['0', t('Any')], ['1', t('With')], ['-1', t('Without')]], value: String(value), onChange: next => change({ value: Number(next) }) });
    }
    case 'multi-select': return severalField(host, { label: title || t('Choose'), options: filter.options, excludes: filter.excludes, included: mine.included ?? filter.included, excluded: mine.excluded ?? filter.excluded, onChange: (included, excluded) => change({ included, excluded }) });
    case 'range': {
      const values = { from: mine.from ?? null, to: mine.to ?? null };
      const side = (/** @type {'from' | 'to'} */ name) => {
        const { input, element } = textField({ label: `${title || t('Range')} ${name}`, type: 'number', inputMode: filter.decimal ? 'decimal' : 'numeric', step: filter.decimal ? 'any' : 1, ...(filter.min === null ? {} : { min: filter.min }), ...(filter.max === null ? {} : { max: filter.max }), value: values[name] ?? '',
          on: { input: () => { const number = Number(input.value); values[name] = input.value === '' || !Number.isFinite(number) ? null : number; change({ ...values }); } } });
        return element;
      };
      return h('div', { class: 'row fo-range' }, side('from'), side('to'));
    }
    default: return h('p', { class: 'soft small' }, title && h('strong', {}, title, ' '), filter.text);
  }
}

/** Whether a filter says nothing any more. @param {Record<string, any>} values */
const isEmpty = values => ('from' in values ? values.from === null && values.to === null : values.value === '');

/** Let somebody change the filters. @param {Host} host @param {Filter[]} filters @param {Chosen[]} chosen @returns {Promise<Chosen[] | undefined>} */
export async function chooseFilters(host, filters, chosen) {
  const { h, fill, button } = host;
  let mine = new Map(chosen.map(item => [item.id, item]));
  /** @type {Chosen[] | undefined} */
  let result;
  const fields = h('div', { class: 'stack fill' });
  const draw = () => fill(fields, filters.map(filter => fieldFor(host, filter, mine.get(filter.id) || {}, values => { if (isEmpty(values)) mine.delete(filter.id); else mine.set(filter.id, { ...values, id: filter.id }); })));
  draw();
  const go = button({ label: t('Search'), icon: 'search', kind: 'primary', onClick: () => { result = [...mine.values()]; dialog.close(); } });
  const dialog = host.openDialog({ title: t('Filters'), content: [fields, h('div', { class: 'dialog-actions' }, button({ label: t('Reset'), icon: 'rotate-ccw', kind: 'quiet', onClick: () => { mine = new Map(); draw(); } }), go)] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return result;
}
