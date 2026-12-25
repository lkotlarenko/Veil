/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Several steps with one press. Recipes are kept by Veil, so they are there on every device.

import { many, t } from '../../kit/i18n.js';
import { optionFields } from './desk.js';
import { isKnown, MAX_STEPS, OPS, optionsOf } from './ops.js';

/** @typedef {import('./ops.js').Step} Step */
/** @typedef {import('./desk.js').Recipe} Recipe */

const MOST = 50;
/** @type {Recipe[]} */
const READY = [
  { id: 'pasted', name: t('Tidy up a pasted text'), steps: [{ do: 'hidden' }, { do: 'straight' }, { do: 'spaces' }, { do: 'trim' }] },
  { id: 'list', name: t('Make a clean list'), steps: [{ do: 'hidden' }, { do: 'unnumber' }, { do: 'trim' }, { do: 'empty' }, { do: 'twice' }, { do: 'a-z' }] },
  { id: 'letter', name: t('Repair a text with broken lines'), steps: [{ do: 'hidden' }, { do: 'trim' }, { do: 'unwrap' }, { do: 'spaces' }, { do: 'curly' }] },
];

/** @param {Step} step */
const detail = step => { const values = optionsOf(step); return (OPS[step.do].fields || []).filter(({ name, value }) => values[name] !== value).map(({ name, label, options }) => `${label}${values[name] === true ? '' : values[name] === false ? ': no' : `: ${options?.find(([key]) => key === values[name])?.[1] || `“${values[name]}”`}`}`).join(', '); };

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function recipesTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  const list = h('div', { class: 'stack fill' });

  /** @param {Recipe} recipe */
  const run = recipe => { void desk.change(part => desk.tasks.run('apply', part, recipe.steps), t`Done: ${recipe.name}.`); };

  /** Choose what a step should do exactly. @param {Step} step @returns {Promise<Step | null>} */
  const options = async step => {
    if (!OPS[step.do].fields) return step;
    let done = null;
    const { elements, values } = optionFields(host, step.do, optionsOf(step));
    const dialog = host.openDialog({ title: OPS[step.do].name, content: [h('form', { class: 'stack fill', on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); done = { do: step.do, with: values() }; dialog.close(); } } }, elements, h('div', { class: 'dialog-actions' }, button({ label: t('Done'), type: 'submit', kind: 'primary' })))] });
    dialog.body.classList.add('fill');
    /** @type {HTMLElement | null} */ (dialog.body.querySelector('input, button'))?.focus();
    await dialog.closed;
    return done;
  };

  /** @param {Recipe} recipe @param {boolean} fresh */
  const edit = (recipe, fresh) => {
    const name = host.textField({ label: t('Name'), value: fresh ? '' : recipe.name, placeholder: recipe.name, maxLength: 60, autocapitalize: 'sentences', first: true });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const order = host.createOrder(/** @type {Parameters<typeof host.createOrder<Step>>[0]} */ ({
      label: t('Steps'), name: step => OPS[step.do].name, changed: () => {},
      row: (step, index) => [h('span', { class: 'grow stack stack-none' }, h('span', {}, OPS[step.do].name), h('span', { class: 'soft small' }, detail(step))),
        OPS[step.do].fields && button({ label: t('Change'), about: OPS[step.do].name, icon: 'sliders-horizontal', iconOnly: true, kind: 'quiet', onClick: async () => { const next = await options(step); if (next) order.set(order.items().map((item, at) => (at === index ? next : item))); } }),
        button({ label: t('Remove'), about: OPS[step.do].name, icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { order.set(order.items().filter((_, at) => at !== index)); host.focusElement(add); } })],
    }));
    const add = button({ label: t('Add a step'), icon: 'plus', onClick: async () => {
      if (order.items().length >= MAX_STEPS) { fill(problem, t`A recipe can have up to ${MAX_STEPS} steps.`); return; }
      const chosen = await host.choose(t('Add a step'), Object.entries(OPS).map(([id, { name: label, group }]) => ({ value: id, label, note: group })));
      const step = chosen && await options({ do: chosen });
      if (step) { order.set([...order.items(), step]); fill(problem); }
      host.focusElement(add);
    } });
    order.set(recipe.steps);
    const dialog = host.openDialog({ title: fresh ? t('New recipe') : t('Change the recipe'), content: [h('form', { class: 'stack fill', on: { submit: async (/** @type {SubmitEvent} */ event) => {
      event.preventDefault();
      const steps = order.items();
      const title = name.input.value.trim() || recipe.name;
      if (!title) { fill(problem, t('Give the recipe a name.')); name.input.focus(); return; }
      if (!steps.length) { fill(problem, t('Add at least one step.')); return; }
      const next = { id: fresh ? crypto.getRandomValues(new Uint32Array(2)).join('') : recipe.id, name: title, steps };
      const all = desk.prefs().recipes;
      try { await desk.prefer({ recipes: fresh ? [...all, next] : all.map(item => (item.id === next.id ? next : item)) }); dialog.close(); draw(); } catch (error) { fill(problem, host.explain(error)); }
    } } }, name.element, h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Steps')), order.element, h('div', {}, add)), problem, h('div', { class: 'dialog-actions' }, button({ label: t('Save'), type: 'submit', kind: 'primary' })))] });
    dialog.body.classList.add('fill');
  };

  /** @param {Recipe} recipe @param {boolean} own */
  const row = (recipe, own) => {
    const known = isKnown(recipe.steps);
    return h('li', {}, h('button', { type: 'button', class: 'folder grow', disabled: !known, on: { click: () => run(recipe) } }, host.icon('play'), h('span', { class: 'grow stack stack-none' }, h('strong', {}, recipe.name), h('span', { class: 'soft small' }, known ? recipe.steps.map(step => OPS[step.do].name).join(' → ') : t('This recipe needs a newer Veil.')))),
      own ? [known && button({ label: t('Change'), about: recipe.name, icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => edit(recipe, false) }),
        button({ label: t('Delete'), about: recipe.name, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => { if (await host.ask({ title: t`Delete “${recipe.name}”?`, text: t('Your texts stay as they are.'), confirm: t('Delete') }) && await host.attempt(() => desk.prefer({ recipes: desk.prefs().recipes.filter(item => item.id !== recipe.id) }))) { draw(); host.focusElement(make); } } })]
        : button({ label: t('Make an own one from'), about: recipe.name, icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => edit(recipe, true) }));
  };
  const make = button({ label: t('New recipe'), icon: 'plus', onClick: () => {
    if (desk.prefs().recipes.length >= MOST) { host.toast(t`Veil keeps up to ${MOST} recipes. Delete one first.`, { problem: true }); return; }
    edit({ id: '', name: '', steps: [] }, true);
  } });
  const draw = () => {
    const own = desk.prefs().recipes;
    fill(list, own.length > 0 && h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t`Your ${many(own.length, '{n} recipe', '{n} recipes').replace(/^[\d.,\s]+/, '')}`), h('ul', { class: 'tx-tools' }, own.map(recipe => row(recipe, true)))),
      h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Ready to use')), h('ul', { class: 'tx-tools' }, READY.map(recipe => row(recipe, false)))));
  };
  draw();
  return { element: h('div', { class: 'stack fill' }, h('p', { class: 'soft small' }, t('A recipe does several things one after the other, with everything or only with the marked part.')), h('div', {}, make), list), update: () => {} };
}
