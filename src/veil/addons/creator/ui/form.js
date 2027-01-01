/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The form for one part or one action. The server says which values there are, so this only knows how each kind is edited.

import { t } from '../../kit/i18n.js';
import { ACTIONS, CHOICES, FRESH_ACTIONS, KINDS, LABELS } from './names.js';

/** @typedef {import('./desk.js').Desk} Desk */
/** @typedef {Record<string, any>} Item */

/** @param {string} owner @param {string} name @returns {[string, string | undefined]} */
const labelOf = (owner, name) => { const found = LABELS[`${owner}.${name}`] || LABELS[name] || name; return Array.isArray(found) ? [found[0], found[1] || undefined] : [found, undefined]; };

/** A list to choose one thing from. @param {Desk} desk @param {{ label: string, help?: string, options: [string, string][], value: string, none?: string, changed: (value: string) => void }} options */
export function pick({ host: { h } }, { label, help, options, value, none, changed }) {
  const known = options.some(([key]) => key === value);
  const select = h('select', { class: 'input', on: { change: () => changed(select.value) } }, (none !== undefined || !known) && h('option', { value: '' }, none ?? '–'), options.map(([key, name]) => h('option', { value: key }, name)));
  select.value = known ? value : '';
  return h('label', { class: 'field' }, h('span', { class: 'label' }, label), select, help && h('span', { class: 'help' }, help));
}

/** Several things of a list. @param {Desk} desk @param {{ label: string, help?: string, options: [string, string][], values: string[], changed: (values: string[]) => void }} options */
function several({ host: { h } }, { label, help, options, values, changed }) {
  const boxes = options.map(([key, name]) => { const box = h('input', { type: 'checkbox', checked: values.includes(key), value: key, on: { change: () => changed([...values.filter(one => one !== key && options.some(([known]) => known === one)), ...(box.checked ? [key] : [])].filter((one, index, all) => { if (index === all.length - 1) values = all; return true; })) } }); return h('label', { class: 'mk-check' }, box, h('span', {}, name)); });
  return h('fieldset', { class: 'field mk-several' }, h('legend', { class: 'label' }, label), boxes.length ? boxes : h('p', { class: 'soft small' }, t('Nothing to choose from yet.')), help && h('p', { class: 'help' }, help));
}

const SIGN = 'icon'; // The kind of a field in which people choose an icon.

/** The icon that people choose out of all that Veil knows. @param {Desk} desk @param {{ label: string, value: string, clear?: boolean, changed: (name: string) => void }} options */
export function iconField({ host, kit }, { label, value, clear, changed }) {
  const { h, icon, fill, button, openDialog } = host;
  const shown = h('span', { class: 'row' });
  const draw = () => fill(shown, value ? icon(value) : null, h('span', {}, value ? t('Choose another icon') : t('No icon')));
  const open = () => {
    const dialog = openDialog({ title: label, className: 'large', content: [kit.iconList({ chosen: value, pick: (/** @type {string} */ name) => { value = name; draw(); changed(name); dialog.close(); } })] });
    dialog.body.classList.add('fill');
  };
  draw();
  return h('div', { class: 'field' }, h('span', { class: 'label' }, label), h('div', { class: 'row' }, h('button', { type: 'button', class: 'button', 'aria-label': `${label}: ${value || t('No icon')}`, on: { click: open } }, shown),
    clear && button({ label: t('Remove the icon'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { value = ''; draw(); changed(''); } })));
}

/**
 * All values of a part or an action. ``changed`` is called after each change of ``item``; with true, something else may look different now, too.
 * @param {Desk} desk @param {string} owner @param {Item} item @param {Record<string, any>} shape @param {(again?: boolean) => void} changed
 * @returns {(HTMLElement | null)[]}
 */
export function formOf(desk, owner, item, shape, changed) {
  const { host } = desk;
  const { h } = host;
  const design = desk.design();
  const table = design.tables.find((/** @type {Item} */ one) => one.id === item.table);
  /** @type {[string, string][]} */
  const fields = (table?.fields || []).map((/** @type {Item} */ field) => [field.id, field.label]);
  /** @param {string} name @param {unknown} value @param {boolean} [again] */
  const set = (name, value, again) => { if (value === '' || value === undefined || value === null || (Array.isArray(value) && !value.length)) delete item[name]; else item[name] = value; changed(again); };
  /** Only fields that can be used for something. @param {string} name @returns {[string, string][]} */
  const fieldsFor = name => {
    const wanted = { trend: ['date'], day: ['date'], due: ['date'], tick: ['switch'], level: ['number'], filters: ['choice', 'switch'], key: ['text', 'long'] }[name]
      || (name === 'field' && ['number', 'chart'].includes(owner) ? (item.of === 'streak' ? ['date'] : owner === 'chart' ? ['number', 'formula'] : ['number', 'formula', 'date']) : null);
    return wanted ? (table?.fields || []).filter((/** @type {Item} */ one) => wanted.includes(one.kind)).map((/** @type {Item} */ one) => [one.id, one.label]) : fields;
  };
  /** Names of fields on the pages, for answers and placeholders. */
  const inputs = () => desk.inputs();

  /** @param {string} name @param {any} kind */
  const make = (name, kind) => {
    const [label, help] = labelOf(owner, name), value = item[name];
    if (Array.isArray(kind)) return pick(desk, { label, help, options: kind.map(one => [one, CHOICES[one] || one]), value: value ?? kind[0], changed: next => set(name, next, true) });
    if (kind === 'flag') {
      const usual = ['change', 'remove'].includes(name);
      if (name === 'speech' && !(owner === 'input' ? ['text', 'long'].includes(item.input || 'text') : item.search)) return null;
      return host.switchField({ label, help, checked: value ?? usual, onChange: next => { if (next === usual) set(name, undefined); else set(name, next); } }).element;
    }
    if (kind === 'table') return pick(desk, { label, options: design.tables.map((/** @type {Item} */ one) => [one.id, one.label]), value: value || '', none: owner === 'share' ? t('No table') : undefined, changed: next => set(name, next, true) });
    if (kind === 'page') return pick(desk, { label, options: design.pages.map((/** @type {Item} */ one) => [one.id, one.title]), value: value || '', changed: next => set(name, next) });
    if (kind === 'when') return whenField(desk, label, value, next => set(name, next, true), next => set(name, next));
    if (kind === 'field') return table ? pick(desk, { label, help, options: fieldsFor(name), value: value || '', none: '–', changed: next => set(name, next) }) : null;
    if (kind === 'fields') return table ? several(desk, { label, help, options: name === 'filters' ? fieldsFor(name) : fields, values: value || [], changed: next => set(name, next) }) : null;
    if (kind === 'kinds') return several(desk, { label, options: Object.entries(KINDS), values: value || ['image', 'text'], changed: next => set(name, next) });
    if (kind === SIGN) return iconField(desk, { label, value: value || '', clear: true, changed: next => set(name, next) });
    if (kind === 'file') return pictureField(desk, label, value || '', next => set(name, next));
    if (kind === 'filter') return table ? filterField(desk, label, value, fields, next => set(name, next, true), next => set(name, next)) : null;
    if (kind === 'entry') return table ? h('fieldset', { class: 'field mk-entry' }, h('legend', { class: 'label' }, label), h('p', { class: 'help' }, owner === 'load' ? t('The name of each value in an entry. A feed has title, link, text and date.') : t('Empty fields stay as they are.')), table.fields.filter((/** @type {Item} */ field) => field.kind !== 'formula').map((/** @type {Item} */ field) => text(field.label, item.entry?.[field.id] || '', { maxLength: 2000, placeholder: inputs().includes(field.id) ? `{${field.id}}` : '' }, next => {
      const entry = { ...item.entry };
      if (next) entry[field.id] = next; else delete entry[field.id];
      item.entry = entry;
      changed();
    }))) : null;
    if (kind === 'buttons') return buttonsField(desk, label, value || [], next => set(name, next));
    if (kind === 'actions') return actionsField(desk, label, item, changed);
    if (kind === 'lines') return text(label, (value || []).join('\n'), { multiline: true, help }, next => set(name, [...new Set(next.split('\n').map(line => line.trim()).filter(Boolean))]));
    if (kind === 'number') return text(label, value ?? '', { type: 'number', step: 'any', help }, next => set(name, next === '' || Number.isNaN(Number(next)) ? undefined : Number(next)));
    if (kind === 'name' && ['into', 'from'].includes(name)) return pick(desk, { label, options: inputs().map(one => [one, one]), value: value || '', none: '–', changed: next => set(name, next) });
    if (kind === 'name' || kind === 'function') {
      const field = text(label, value || '', { help, maxLength: 40, spellcheck: false }, next => { if (!next || (kind === 'name' ? /^[a-z][a-z0-9_]*$/ : /^[A-Za-z]\w*$/).test(next)) set(name, next); });
      return field;
    }
    return text(label, value ?? '', { help, multiline: kind === 'text', maxLength: kind === 'text' ? 20000 : kind === 'formula' ? 500 : 1000, ...(kind === 'formula' && { spellcheck: false }) }, next => set(name, kind === 'value' && ['number', 'slider'].includes(item.input) && next !== '' && !Number.isNaN(Number(next)) ? Number(next) : next));
  };
  /** @param {string} label @param {string | number} value @param {Record<string, any>} options @param {(value: string) => void} next */
  const text = (label, value, options, next) => { const made = host.textField({ label, value: String(value), ...options }); made.input.addEventListener('input', () => next(made.input.value)); return made.element; };

  const hidden = new Set(owner === 'input' ? [...(item.input === 'choice' ? [] : ['choices']), ...(['number', 'slider'].includes(item.input) ? [] : ['min', 'max']), ...(item.input === 'slider' ? [] : ['step'])]
    : owner === 'number' && (item.of || 'count') === 'count' ? ['field'] : owner === 'number' && item.of === 'streak' ? ['trend', 'unit'] : owner === 'chart' && (item.of || 'count') === 'count' ? ['field'] : owner === 'share' && item.table ? ['text'] : []);
  return Object.entries(shape).filter(([name, kind]) => kind !== 'parts' && !hidden.has(name)).map(([name, kind]) => make(name, kind));
}

/** @param {Desk} desk @param {string} label @param {any} value @param {[string, string][]} fields @param {(next: any) => void} again @param {(next: any) => void} changed */
function filterField(desk, label, value, fields, again, changed) {
  const { h, textField } = desk.host;
  const now = { ...value };
  const words = textField({ label: t('This'), value: now.value || '', maxLength: 200, help: t('1 stands for a switch that is on, 0 for one that is off.') });
  words.input.addEventListener('input', () => { now.value = words.input.value; changed({ ...now }); });
  return h('fieldset', { class: 'field mk-entry' }, h('legend', { class: 'label' }, label),
    pick(desk, { label: t('Field'), options: fields, value: now.field || '', none: t('Show all'), changed: next => again(next ? { how: 'is', value: '', ...now, field: next } : undefined) }),
    now.field && pick(desk, { label: t('Comparison'), options: ['is', 'not', 'more', 'less'].map(one => [one, CHOICES[one]]), value: now.how || 'is', changed: next => { now.how = next; changed({ ...now }); } }), now.field && words.element);
}

/** When a part is shown: what is in a field of the page, or how many entries a table has. @param {Desk} desk @param {string} label @param {any} value @param {(next: any) => void} again @param {(next: any) => void} changed */
function whenField(desk, label, value, again, changed) {
  const { h, textField } = desk.host;
  const now = { ...value }, design = desk.design();
  const chosen = now.table ? `table ${now.table}` : now.name ? `name ${now.name}` : '';
  /** @type {[string, string][]} */
  const options = [...desk.inputs().map(name => /** @type {[string, string]} */ ([`name ${name}`, t`What is in the field “${name}”`])), ...design.tables.map(table => /** @type {[string, string]} */ ([`table ${table.id}`, t`How many entries “${table.label}” has`]))];
  const words = textField({ label: t('This'), value: now.value || '', maxLength: 200, help: t('1 stands for a switch that is on, 0 for one that is off.') });
  words.input.addEventListener('input', () => { now.value = words.input.value; changed({ ...now }); });
  return h('fieldset', { class: 'field mk-entry' }, h('legend', { class: 'label' }, label),
    pick(desk, { label: t('Depends on'), options, value: chosen, none: t('Always show it'), changed: next => { const [kind, id] = next.split(' '); again(id ? { how: 'filled', [kind]: id } : undefined); } }),
    chosen && pick(desk, { label: t('Comparison'), options: ['filled', 'empty', 'is', 'not', 'more', 'less'].map(one => [one, CHOICES[one]]), value: now.how || 'is', changed: next => again({ ...now, how: next }) }), chosen && !['filled', 'empty'].includes(now.how) && words.element);
}

/** @param {Desk} desk @param {string} label @param {string} value @param {(next: string) => void} changed */
function pictureField(desk, label, value, changed) {
  const { h, button, attempt } = desk.host;
  const there = Object.keys(desk.project().files).filter(path => path.startsWith('ui/') && /\.(png|jpe?g|webp|gif|avif|svg)$/i.test(path)).map(path => path.slice(3));
  return h('div', { class: 'stack fill' }, pick(desk, { label, options: there.map(path => [path, path]), value, changed }),
    h('div', {}, button({ label: t('Add a picture'), icon: 'plus', onClick: () => attempt(async () => { const name = await desk.bringPicture(); if (name) { changed(name); desk.redraw(); } }) })));
}

/** Buttons next to each entry of a list. @param {Desk} desk @param {string} label @param {Item[]} list @param {(next: Item[]) => void} changed */
function buttonsField(desk, label, list, changed) {
  const { h, fill, button } = desk.host;
  const box = h('div', { class: 'stack fill' });
  const draw = () => fill(box, list.map((item, index) => h('details', { class: 'mk-action' }, h('summary', {}, item.label || t('Button')),
    h('div', { class: 'stack fill' }, formOf(desk, 'button', item, { label: 'line', icon: SIGN, actions: 'actions' }, () => changed(list)),
      h('div', {}, button({ label: t('Remove this button'), about: item.label, icon: 'trash', kind: 'quiet', onClick: () => { list = list.filter((_, at) => at !== index); changed(list); draw(); } }))))),
  list.length < 6 && h('div', {}, button({ label: t('Add a button'), icon: 'plus', onClick: () => { list = [...list, { label: t('Button'), icon: 'check', actions: [] }]; changed(list); draw(); } })));
  draw();
  return h('fieldset', { class: 'field mk-entry' }, h('legend', { class: 'label' }, label), box);
}

/** What a button does, one after another. @param {Desk} desk @param {string} label @param {Item} owner @param {(again?: boolean) => void} changed */
function actionsField(desk, label, owner, changed) {
  const { h, fill, button, icon, choose, moveItem } = desk.host;
  const box = h('ol', { class: 'mk-actions' });
  const list = () => /** @type {Item[]} */ (owner.actions || []);
  /** @param {Item[]} next */
  const put = next => { owner.actions = next; changed(); draw(); };
  let open = -1;
  const draw = () => fill(box, list().map((action, index) => {
    const about = ACTIONS[action.do];
    const inside = h('div', { class: 'stack fill' });
    const details = h('details', { class: 'mk-action', open: index === open }, h('summary', {}, icon(about.icon), ' ', about.name), inside);
    const show = () => fill(inside, h('p', { class: 'soft small' }, about.text), formOf(desk, action.do, action, desk.state.actions[action.do], again => { changed(); if (again) show(); }),
      h('div', { class: 'row' }, button({ label: t('Up'), about: about.name, icon: 'chevron-up', iconOnly: true, kind: 'quiet', disabled: index === 0, onClick: () => { open = index - 1; put(moveItem(list(), index, index - 1)); } }),
        button({ label: t('Down'), about: about.name, icon: 'chevron-down', iconOnly: true, kind: 'quiet', disabled: index === list().length - 1, onClick: () => { open = index + 1; put(moveItem(list(), index, index + 1)); } }),
        button({ label: t('Remove'), about: about.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => { open = -1; put(list().filter((_, at) => at !== index)); } })));
    details.addEventListener('toggle', () => { if (details.open && !inside.childElementCount) show(); });
    if (index === open) show();
    return h('li', {}, details);
  }));
  const add = button({ label: t('Add a step'), icon: 'plus', onClick: async () => {
    const chosen = await choose(t('What should happen?'), Object.entries(ACTIONS).map(([value, { name, text, icon: sign }]) => ({ value, label: name, note: text, icon: sign })));
    if (!chosen) return;
    open = list().length;
    put([...list(), { do: chosen, ...(FRESH_ACTIONS[chosen]?.(desk.design().tables[0]) || {}) }]);
  } });
  draw();
  return h('fieldset', { class: 'field mk-entry' }, h('legend', { class: 'label' }, label), h('p', { class: 'help' }, t('From top to bottom. Write {name} to use what is in a field.')), box, h('div', {}, add));
}
