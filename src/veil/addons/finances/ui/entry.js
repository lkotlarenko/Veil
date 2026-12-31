/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The form for one entry.

import { t } from '../../kit/i18n.js';
import { accountField, categoryField, learnDigits, money, moneyField, KINDS } from './parts.js';

/** @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile */

/** @param {import('./parts.js').Host} host @param {() => void} leave @returns {import('./parts.js').View & { takeReceipt: (file: InputFile) => void }} */
export function createEntry(host, leave) {
  const { h, fill, button } = host;
  const element = h('div', { class: 'stack fill' });
  /** A photo that was chosen, but is not saved yet. @type {InputFile | null} */
  let receipt = null;
  let drawReceipt = () => {};

  /** @param {import('./parts.js').Basics} basics @param {import('./parts.js').Entry | null} entry @param {{ payee: string, kind: string, category: number | null }[]} payees @param {'in' | 'out' | 'move'} begin @param {number} place */
  const draw = (basics, entry, payees, begin, place) => {
    const accounts = basics.accounts.filter(one => !one.archived);
    /** @type {string} */
    let kind = entry?.kind || begin;
    let photo = entry?.receipt || '';
    let gone = false;
    const currencyOf = (/** @type {number | null} */ id) => basics.accounts.find(one => one.id === id)?.currency || basics.used[0];
    const first = entry?.account || place || Number(host.memory.getItem('account')) || accounts[0].id;
    const account = accountField(host, basics, { value: basics.accounts.some(one => one.id === first) ? first : accounts[0].id, onChange: () => show() });
    const target = accountField(host, basics, { label: t('To account'), value: entry?.target || accounts.find(one => one.id !== account.read())?.id || 0, onChange: () => show() });
    const amount = moneyField(host, { label: t('Amount'), currency: currencyOf(account.read()), value: entry?.amount ?? null, first: true, large: true, onChange: () => tellRest() });
    const arrived = moneyField(host, { label: t('What arrived'), currency: currencyOf(target.read()), value: entry?.arrived || null });
    const payee = host.textField({ label: t('Who or what'), value: entry?.payee || '', maxLength: 100, autocapitalize: 'sentences', on: { input: () => suggest() } });
    const known = h('div', { class: 'chips' });
    const suggest = () => {
      const text = payee.input.value.trim().toLowerCase();
      const found = kind === 'move' || !text ? [] : payees.filter(one => one.kind === kind && one.payee.toLowerCase().includes(text) && one.payee.toLowerCase() !== text).slice(0, 4);
      known.hidden = !found.length;
      fill(known, found.map(one => h('button', { type: 'button', class: 'chip', on: { click: () => {
        payee.input.value = one.payee;
        if (!parts.length) category.set(basics.categories.some(item => item.id === one.category) ? one.category : null);
        suggest();
        payee.input.focus();
      } } }, one.payee)));
    };
    const category = categoryField(host, basics, { value: entry?.category ?? null, kind: () => kind });
    const day = host.dayField({ label: t('Day'), value: entry?.day || basics.today, today: basics.today });
    const tags = host.tagInput({ label: t('Tags'), placeholder: t('Add a tag'), spaces: true });
    tags.set(entry?.tags || [], true);
    const note = host.textField({ label: t('Note'), value: entry?.note || '', multiline: true, maxLength: 1000, autocapitalize: 'sentences' });

    // --- Several categories on one receipt ---
    /** @typedef {{ row: HTMLElement, category: ReturnType<typeof categoryField>, amount: ReturnType<typeof moneyField>, note: { input: HTMLElement & { value: string }, element: HTMLElement } }} Line @type {Line[]} */
    let parts = [];
    const lines = h('ul', { class: 'stack fill' });
    const rest = h('p', { class: 'soft small', role: 'status' });
    const left = () => (amount.read() || 0) - parts.reduce((all, part) => all + (part.amount.read() || 0), 0);
    const tellRest = () => {
      const now = left();
      fill(rest, parts.length > 0 && (now === 0 ? t('The parts match the total.') : now > 0 ? t`${money(now, currencyOf(account.read()))} are left to share out.` : t`The parts are ${money(-now, currencyOf(account.read()))} more than the whole.`));
    };
    /** @param {import('./parts.js').Part} [given] */
    const addPart = given => {
      /** @type {Line} */
      const part = {
        category: categoryField(host, basics, { value: given?.category ?? null, kind: () => kind }), amount: moneyField(host, { label: t('Amount'), currency: currencyOf(account.read()), value: given?.amount ?? null, onChange: () => tellRest() }),
        note: /** @type {any} */ (host.textField({ label: t('What it was'), value: given?.note || '', maxLength: 100 })), row: h('li', { class: 'fn-part' }),
      };
      fill(part.row, part.category.element, part.amount.element, part.note.element, button({ label: t('Remove this part'), icon: 'x', iconOnly: true, kind: 'quiet', onClick: () => { parts = parts.filter(one => one !== part); part.row.remove(); if (parts.length === 1) { category.set(parts[0].category.read()); parts = []; fill(lines); } show(); host.focusElement(split); } }));
      parts.push(part);
      lines.append(part.row);
      return part;
    };
    const split = button({ label: t('Split into categories'), icon: 'list', onClick: () => {
      if (!parts.length) addPart({ category: category.read(), amount: amount.read() || 0, note: '' });
      const more = left();
      const part = addPart();
      if (more > 0) part.amount.set(more);
      show();
      part.amount.input.focus();
    } });
    entry?.parts.forEach(part => addPart(part));

    // --- The receipt ---
    const receiptPlace = h('div', { class: 'stack stack-tight fill' });
    const askReceipt = async () => {
      /** @type {InputFile[]} */
      let files = [];
      const use = button({ label: t('Use this photo'), kind: 'primary', disabled: true, onClick: () => { receipt = files[0]; gone = false; dialog.close(); drawReceipt(); } });
      const field = host.fileField({ kinds: ['image'], most: 1, changed: next => { files = next; use.disabled = !files.length; } });
      const dialog = host.openDialog({ title: t('Photo of the receipt'), content: [h('p', { class: 'soft' }, t('Take a photo, or choose one from Gallery or Scan. Veil keeps a small copy.')), field.element, h('div', { class: 'dialog-actions' }, use)] });
      dialog.body.classList.add('fill');
      void host.attempt(field.load);
      await dialog.closed;
    };
    drawReceipt = () => {
      const saved = photo && !gone && !receipt;
      const source = receipt ? receipt.thumb : saved ? host.url(`receipt/${photo}`) : '';
      fill(receiptPlace, h('span', { class: 'label' }, t('Receipt')), source && (saved ? h('a', { class: 'fn-receipt', href: source, target: '_blank', rel: 'noopener', 'aria-label': t('Open the receipt') }, h('img', { class: 'private', src: source, alt: '' })) : h('img', { class: 'fn-receipt private', src: source, alt: t('The chosen photo') })), receipt && h('p', { class: 'soft small any-name' }, t`${receipt.name} is added when you save.`),
        h('div', { class: 'row' }, button({ label: receipt || saved ? t('Another photo') : t('Add a photo'), icon: 'receipt', onClick: askReceipt }), !!(receipt || saved) && button({ label: t('Remove'), icon: 'x', about: t('Receipt'), onClick: () => { if (receipt) receipt = null; else gone = true; drawReceipt(); host.focusElement(/** @type {HTMLElement} */ (receiptPlace.querySelector('button'))); } })));
    };
    drawReceipt();

    const show = () => {
      const move = kind === 'move';
      for (const field of [amount, ...parts.map(part => part.amount)]) field.use(currencyOf(account.read()));
      arrived.use(currencyOf(target.read()) || '');
      target.element.hidden = !move;
      arrived.element.hidden = !move || currencyOf(target.read()) === currencyOf(account.read());
      category.element.hidden = move || parts.length > 0;
      split.hidden = move || parts.length >= 50;
      lines.hidden = rest.hidden = move || !parts.length;
      tellRest();
      suggest();
    };
    const kinds = host.choiceField({ label: t('What it is'), value: kind, options: /** @type {[string, string][]} */ (Object.entries(KINDS)), onChange: next => {
      kind = next;
      const fits = (/** @type {number | null} */ id) => basics.categories.some(one => one.id === id && one.kind === kind);
      if (!fits(category.read())) category.set(null);
      for (const part of parts) if (!fits(part.category.read())) part.category.set(null);
      show();
    } });
    show();

    const problem = h('p', { class: 'problem', role: 'alert' });
    const read = () => ({
      ...(entry ? { id: entry.id, version: entry.version } : {}), kind, day: day.read(), account: account.read(), amount: amount.read(), payee: payee.input.value, note: note.input.value, tags: tags.tags(),
      ...(kind === 'move' ? { target: target.read(), arrived: arrived.read() } : { category: category.read(), parts: parts.map(part => ({ category: part.category.read(), amount: part.amount.read(), note: part.note.input.value })) }),
    });
    /** @param {boolean} again */
    const save = async again => {
      tags.take();
      fill(problem);
      if (!amount.read()) { fill(problem, t('Enter an amount.')); amount.input.focus(); return; }
      for (const item of buttons) item.disabled = true;
      try {
        const saved = (await host.api('save', read())).entry;
        // The entry is saved in any case. If the photo is refused, the message says why.
        if (receipt || gone) await host.attempt(() => host.api('receipt', { id: saved.id, file: receipt?.ref || '' }));
        host.memory.setItem('account', String(saved.account));
        receipt = null;
        host.toast(t('Saved.'));
        if (again) await open(`new/${kind}/${saved.account}`); else leave();
      } catch (error) { fill(problem, host.explain(error)); } finally { for (const item of buttons) item.disabled = false; }
    };
    const buttons = [button({ label: t('Save'), type: 'submit', kind: 'primary' }), ...(entry ? [] : [button({ label: t('Save and add another'), icon: 'plus', onClick: () => save(true) })])];
    fill(element, h('form', { class: 'stack fill', noValidate: true, on: { submit: (/** @type {SubmitEvent} */ event) => { event.preventDefault(); void save(false); } } }, kinds,
      h('section', { class: 'card stack fill' }, amount.element, h('div', { class: 'fn-pair' }, account.element, target.element, arrived.element, category.element, day.element), lines, rest, h('div', {}, split), payee.element, known),
      h('section', { class: 'card stack fill' }, tags.element, note.element, receiptPlace), problem,
      h('div', { class: 'row' }, buttons, button({ label: t('Cancel'), onClick: leave }), entry && button({ label: t('Delete'), icon: 'trash', kind: 'danger', onClick: async () => {
        if (!await host.ask({ title: t('Delete this entry?'), text: t('This cannot be undone.'), confirm: t('Delete') })) return;
        if (await host.attempt(() => host.api('remove', { id: entry.id }))) leave();
      } }))));
    /** @type {HTMLElement | null} */ (element.querySelector('[data-first]'))?.focus();
  };

  /** @param {string} rest */
  const open = async rest => {
    host.showLoading(element);
    try {
      const [what, kind, place] = rest.split('/');
      const [basics, names, found] = await Promise.all([host.api('basics'), host.api('names'), what === 'new' ? null : host.api(`entry/${Number(what) || 0}`)]);
      learnDigits(basics);
      if (!basics.accounts.some((/** @type {import('./parts.js').Account} */ one) => !one.archived)) { host.toast(t('Add an account first.')); host.go('overview'); return; }
      draw(basics, found?.entry || null, names.payees, kind === 'in' || kind === 'move' ? kind : 'out', Number(place) || 0);
    } catch (error) { host.toast(host.explain(error), { problem: true }); leave(); }
  };
  return { element, show: open, takeReceipt: file => { receipt = file; drawReceipt(); } };
}
