/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The tables of an addon: what it remembers about each thing. SQL is written out of it.

import { t } from '../../kit/i18n.js';
import { CHOICES, nameFor } from './names.js';
import { pick } from './form.js';

/** @typedef {import('./desk.js').Item} Item */
const KINDS = ['text', 'long', 'number', 'date', 'switch', 'choice', 'formula'];

/** @param {import('./desk.js').Desk} desk @returns {import('./desk.js').View} */
export function createData(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  const place = h('div', { class: 'stack fill' });
  const element = h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, t('A table keeps many things of the same kind, such as books or expenses. Each thing has the same fields. Everybody who uses your addon has own entries.')), place,
    h('div', {}, button({ label: t('New table'), icon: 'plus', kind: 'primary', onClick: () => { void addTable(); } })));
  const open = new Set();

  /** A text that is saved while somebody writes. @param {Item} item @param {string} name @param {string} label @param {Item} [options] @param {(text: string) => unknown} [read] */
  const text = (item, name, label, options = {}, read = value => value) => {
    const made = host.textField({ label, value: String(options.shown ?? item[name] ?? ''), maxLength: 200, ...options });
    made.input.addEventListener('input', () => { const value = read(made.input.value); if (value === '' || value === undefined || (Array.isArray(value) && !value.length)) { if (name === 'label') item[name] = ''; else delete item[name]; } else item[name] = value; desk.commit(); });
    return made.element;
  };
  const number = (/** @type {string} */ value) => (value === '' || Number.isNaN(Number(value)) ? undefined : Number(value));

  /** @param {Item} table @param {Item} field */
  const fieldRow = (table, field) => {
    const more = h('div', { class: 'stack fill' });
    const showMore = () => (field.kind === 'formula' ? fill(more, text(field, 'formula', t('Formula'), { maxLength: 500, spellcheck: false, help: t`You can use the fields ${table.fields.filter((/** @type {Item} */ one) => ['number', 'date', 'text'].includes(one.kind)).map((/** @type {Item} */ one) => one.id).join(', ') || '–'}, today, + - * / ( ) and round, min, max, abs, days and letters. It is worked out each time, and never saved.` }), text(field, 'unit', t('Unit'), { maxLength: 20 })) : showUsual());
    const showUsual = () => fill(more, host.switchField({ label: t('Must be filled in'), checked: !!field.needed, onChange: on => { if (on) field.needed = true; else delete field.needed; desk.commit(); } }).element,
      field.kind === 'choice' && text(field, 'choices', t('Choices'), { multiline: true, help: t('One in each line.'), shown: (field.choices || []).join('\n'), maxLength: 5000 }, value => [...new Set(value.split('\n').map(line => line.trim()).filter(Boolean))]),
      field.kind === 'number' && [text(field, 'unit', t('Unit'), { maxLength: 20 }), text(field, 'min', t('Smallest number'), { type: 'number', step: 'any' }, number), text(field, 'max', t('Largest number'), { type: 'number', step: 'any' }, number)],
      field.kind === 'date' ? host.switchField({ label: t('Begin with today'), checked: field.value === 'today', onChange: on => { if (on) field.value = 'today'; else delete field.value; desk.commit(); } }).element
        : field.kind !== 'switch' && text(field, 'value', t('What is in it at first'), {}, value => (field.kind === 'number' ? number(value) : value)),
      text(field, 'help', t('Short help')));
    const details = h('details', { class: 'mk-action' }, h('summary', {}, t('More')), more);
    details.addEventListener('toggle', () => { if (details.open) showMore(); });
    return h('div', { class: 'grow stack fill' }, h('div', { class: 'mk-field' }, text(field, 'label', t('Field')),
      pick(desk, { label: t('Kind'), options: KINDS.map(kind => [kind, CHOICES[kind]]), value: field.kind, changed: kind => { field.kind = kind; for (const name of ['choices', 'unit', 'min', 'max', 'value', 'formula', 'needed']) delete field[name]; if (kind === 'choice') field.choices = [t('One'), t('Two')]; desk.commit(); showMore(); if (kind === 'formula') details.open = true; } })), details);
  };

  /** @param {Item} table */
  function tableCard(table) {
    const order = host.createOrder({ label: t`Fields of ${table.label}`, name: (/** @type {Item} */ field) => field.label, row: (/** @type {Item} */ field) => [fieldRow(table, field), table.fields.length > 1 && button({ label: t('Remove'), about: field.label, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => {
      table.fields = table.fields.filter((/** @type {Item} */ one) => one !== field);
      desk.commit();
      order.set(table.fields);
      host.toast(t`“${field.label}” is gone. Entries that exist already keep it.`, { action: { label: t('Undo'), run: desk.undo } });
    } })], changed: (/** @type {Item[]} */ fields) => { table.fields = fields; desk.commit(); } });
    order.set(table.fields);
    const card = h('details', { class: 'card mk-table', open: open.has(table.id) }, h('summary', {}, h('strong', { class: 'any-name' }, table.label || table.id), ' ', h('span', { class: 'soft small' }, table.fields.map((/** @type {Item} */ field) => field.label).join(', '))),
      h('div', { class: 'stack fill' }, text(table, 'label', t('Name of the table')), order.element,
        h('div', { class: 'row' }, button({ label: t('Add a field'), icon: 'plus', onClick: () => { void addField(table, order); } }),
          button({ label: t('Delete this table'), about: table.label, icon: 'trash', kind: 'quiet', onClick: async () => {
            if (!await host.ask({ title: t`Delete the table “${table.label}”?`, text: t('Parts of your pages that show it stay, and say that they need another table.'), confirm: t('Delete') })) return;
            const { tables } = desk.design();
            tables.splice(tables.indexOf(table), 1);
            desk.commit();
            draw();
          } }))));
    card.addEventListener('toggle', () => { if (card.open) open.add(table.id); else open.delete(table.id); });
    return card;
  }
  /** @param {Item} table @param {{ set: (items: Item[]) => void }} order */
  const addField = (table, order) => host.askText({ title: t('Add a field'), label: t('Name of the field'), confirm: t('Add'), maxLength: 60 }, async label => {
    table.fields.push({ id: nameFor(label, table.fields.map((/** @type {Item} */ field) => field.id), 'field'), label, kind: 'text' });
    desk.commit();
    order.set(table.fields);
  });
  const addTable = () => host.askText({ title: t('New table'), label: t('Name of the table'), help: t('Such as “Books”.'), confirm: t('Add'), maxLength: 60 }, async label => {
    const { tables } = desk.design(), id = nameFor(label, tables.map(table => table.id), 'table');
    tables.push({ id, label, fields: [{ id: 'title', label: t('Title'), kind: 'text', needed: true }] });
    open.add(id);
    desk.commit();
    draw();
  });
  const draw = () => {
    const { tables } = desk.design();
    if (tables.length === 1) open.add(tables[0].id);
    fill(place, tables.length ? tables.map(tableCard) : h('p', { class: 'empty' }, t('There is no table yet.')));
  };
  return { element, show: draw };
}
