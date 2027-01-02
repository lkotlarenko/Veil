/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Writing cards.

import { many, t } from '../../kit/i18n.js';
import { createContent, createPlayer } from './content.js';
import { attempt, chooseDeck } from './parts.js';

/**
 * @typedef {{ id: number, name: string, gaps: boolean, fields: string[], own: boolean }} Kind
 * @typedef {{ front: import('./content.js').Node[], back: import('./content.js').Node[] }} Sides
 */

const HELP = [t('A question and its answer.'), t('Two cards: one for each direction.'), t('Hide words in a text. Each number makes its own card.'), t('You type the answer, and Veil shows what was wrong.')];
const PAUSE = 400;

/** @param {import('./parts.js').Host} host @param {boolean} isNew @param {() => void} leave @returns {import('./parts.js').View} */
export function createEditor(host, isNew, leave) {
  const { h, fill, icon, button } = host;
  const content = createContent(host, createPlayer());
  /** @type {Kind[]} */
  let kinds = [];
  /** @type {Kind | null} */
  let kind = null;
  let deck = { id: 0, name: '' };
  let note = 0;
  /** What was last saved, to know whether something would be lost. */
  let saved = '';
  /** @type {HTMLTextAreaElement[]} */
  let areas = [];
  /** @type {HTMLTextAreaElement | null} */
  let last = null;

  const choice = h('div');
  const deckName = h('span', { class: 'cd-name' }, t('Deck'));
  const deckButton = h('button', { type: 'button', class: 'button', on: { click: async () => {
    const chosen = await chooseDeck(host, t('Which deck?'), { current: deck.id }).catch(() => undefined);
    if (chosen) { deck = chosen; drawDeck(); }
  } } }, icon('layers'), deckName);
  const fields = h('div', { class: 'stack fill' });
  const tags = host.tagInput({ label: t('Tags'), placeholder: t('Add a tag, such as grammar') });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const submit = button({ label: isNew ? t('Add') : t('Save'), kind: 'primary', onClick: () => { void save(); } });
  const views = h('div', { class: 'stack fill' });
  const drawDeck = () => { fill(deckName, deck.id ? deck.name.replaceAll('::', ' › ') : t('Choose a deck')); };

  /** @param {(text: string) => string} change what happens to the marked part @param {string} [sample] marked afterwards if nothing was marked before */
  const change = (change, sample = '') => {
    const area = last?.isConnected ? last : areas[0];
    if (!area) return;
    const { selectionStart: from, selectionEnd: to, value } = area;
    const part = value.slice(from, to) || sample;
    const text = change(part);
    area.focus();
    area.setRangeText(text, from, to, 'end');
    const at = part ? text.indexOf(part) : -1;
    if (at >= 0) area.setSelectionRange(from + at, from + at + part.length);
    area.dispatchEvent(new Event('input', { bubbles: true }));
  };
  const nextGap = () => Math.min(100, Math.max(0, ...areas.flatMap(area => [...area.value.matchAll(/\{\{c(\d{1,3})::/g)].map(found => Number(found[1])))) + 1);
  const addFiles = async () => {
    /** @type {import('../../../web/static/components/send-to.js').InputFile[]} */
    let chosen = [];
    let done = false;
    const add = button({ label: t('Add'), kind: 'primary', disabled: true, onClick: () => { done = true; dialog.close(); } });
    const field = host.fileField({ kinds: ['image', 'audio'], most: 20, changed: files => { chosen = files; add.disabled = !files.length; } });
    const dialog = host.openDialog({ title: t('Picture or sound'), content: [h('p', { class: 'soft' }, t('Veil keeps a copy for the card.')), field.element, h('div', { class: 'dialog-actions' }, add)] });
    dialog.body.classList.add('fill');
    void field.load();
    await dialog.closed;
    if (!done) return;
    await attach(chosen);
  };
  /** Put pictures and sounds where the cursor is, or on the front. @param {import('../../../web/static/components/send-to.js').InputFile[]} chosen */
  const attach = async chosen => {
    await attempt(host, async () => {
      const { files } = await host.api('media', { files: chosen.map(file => file.ref) });
      const text = files.map((/** @type {{ name: string, kind: string }} */ file) => (file.kind === 'audio' ? `[sound:${file.name}]` : `![](${file.name})`)).join('\n');
      change(part => part + text);
    });
  };
  /** @param {string} label @param {import('../../../web/static/kit/dom.js').Child} sign @param {() => void} run */
  const tool = (label, sign, run) => h('button', { type: 'button', class: 'button icon-only', 'aria-label': label, title: label, on: { click: run } }, sign);
  const gap = button({ label: t('Gap'), icon: 'text-cursor-input', onClick: () => change(part => `{{c${nextGap()}::${part}}}`, 'word') });
  const tools = h('div', { class: 'row', role: 'group', 'aria-label': t('Format') }, gap,
    tool(t('Bold'), h('strong', {}, 'B'), () => change(part => `**${part}**`, 'text')), tool(t('Italic'), icon('italic'), () => change(part => `*${part}*`, 'text')),
    tool(t('List'), icon('list'), () => change(part => part.split('\n').map(line => `- ${line}`).join('\n'), 'item')), button({ label: t('Picture or sound'), icon: 'image', onClick: () => { void addFiles(); } }));

  const values = () => areas.map(area => area.value);
  const now = () => JSON.stringify([kind?.id, values(), tags.tags()]);
  /** @param {string[]} [texts] */
  const drawFields = (texts = []) => {
    if (!kind) return;
    const labels = kind.id === 3 && kind.own ? [t('Text with gaps'), t('Extra on the back')] : kind.fields;
    areas = labels.map((label, index) => {
      const { input, element } = host.textField({ label, multiline: true, value: texts[index] || '', maxLength: 65536, autocapitalize: 'sentences', spellcheck: true, first: index === 0 });
      input.addEventListener('focus', () => { last = /** @type {HTMLTextAreaElement} */ (input); });
      input.addEventListener('input', () => { fill(problem); later(); });
      element.classList.add('wide');
      fields.append(element);
      return /** @type {HTMLTextAreaElement} */ (input);
    });
    fill(fields, areas.map(area => area.parentElement));
    last = null;
    gap.hidden = !kind.gaps;
    void preview();
  };
  const drawKinds = () => fill(choice, kind && isNew && host.presetCards({ label: t('Kind of card'), presets: kinds.map((item, index) => ({ id: String(item.id), name: item.name, help: HELP[index] })), value: String(kind.id), onChange: id => {
    const texts = values();
    kind = kinds.find(item => String(item.id) === id) || kinds[0];
    drawFields(texts);
  } }));

  // --- Preview ---

  let timer = 0;
  const later = () => { clearTimeout(timer); timer = window.setTimeout(() => { void preview(); }, PAUSE); };
  const preview = async () => {
    clearTimeout(timer);
    const texts = values();
    if (!kind || !texts.some(text => text.trim())) { fill(views, h('p', { class: 'soft' }, t('Your card appears here while you write.'))); return; }
    try {
      /** @type {{ cards: Sides[] }} */
      const { cards } = await host.api('preview', { kind: kind.id, fields: texts });
      if (JSON.stringify(texts) !== JSON.stringify(values())) return;
      const typed = () => h('p', { class: 'soft small' }, t('Here you type the answer.'));
      fill(views, cards.length ? cards.map((card, index) => h('section', { class: 'card cd-card stack fill', 'aria-label': t`Card ${index + 1}` },
        cards.length > 1 && h('p', { class: 'small soft' }, t`Card ${index + 1}`), content.draw(card.front, typed()).element, h('hr', { class: 'cd-between' }), content.draw(card.back).element))
        : h('p', { class: 'soft' }, kind.gaps ? t('Mark a word and choose “Gap”.') : t`Write something in “${kind.fields[0]}”.`));
    } catch (error) { fill(views, h('p', { class: 'soft' }, host.explain(error))); }
  };

  // --- Saving ---

  /** @param {boolean} [remove] */
  const save = async remove => {
    if (!kind) return;
    tags.take();
    fill(problem);
    submit.disabled = true;
    try {
      if (isNew) {
        if (!deck.id) { const chosen = await chooseDeck(host, t('Which deck?')); if (!chosen) return; deck = chosen; drawDeck(); }
        const done = await host.api('add', { kind: kind.id, deck: deck.id, fields: values(), tags: tags.tags() });
        host.toast(t`${many(done.cards, '{n} card', '{n} cards')} added.`);
        areas.forEach(area => { area.value = ''; });
        saved = now();
        void preview();
        host.focusElement(areas[0]);
      } else {
        await host.api('change', { id: note, fields: values(), tags: tags.tags(), remove: !!remove });
        saved = now();
        host.toast(t('Saved.'));
        leave();
      }
    } catch (error) {
      if (/** @type {any} */ (error).code === 'removes') {
        if (await host.ask({ title: t('Delete cards?'), text: t`${host.explain(error)} What you learned about them is lost.`, confirm: t('Save and delete') })) await save(true);
      } else fill(problem, host.explain(error));
    } finally { submit.disabled = false; }
  };
  // No form: “Done” on the screen keyboard only finishes one field and not the whole card.
  const form = h('div', { class: 'stack fill' },
    choice, isNew && h('div', { class: 'field' }, h('span', { class: 'label' }, t('Deck')), h('div', {}, deckButton)), tools, fields, h('div', { class: 'field wide' }, h('span', { class: 'label' }, t('Tags')), tags.element), problem,
    h('div', { class: 'row' }, submit, button({ label: isNew ? t('Done') : t('Cancel'), onClick: () => { note = 0; leave(); } })));
  // The icon of a search field would promise something else here.
  tags.element.querySelector('.icon')?.replaceWith(icon('tag'));
  form.addEventListener('keydown', event => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); void save(); } });
  tags.input.addEventListener('keydown', event => { if (event.key === 'Enter' && tags.input.value.trim()) { event.preventDefault(); tags.take(); } });
  const element = h('div', { class: 'cd-edit' }, form, h('section', { class: 'stack fill', 'aria-label': t('Preview') }, h('h2', {}, t('Preview')), views));
  addEventListener('beforeunload', event => { if (areas.some(area => area.value) && saved !== now()) event.preventDefault(); }, { signal: host.signal });

  return {
    element, attach,
    /** Whether something is written that is not saved. */
    writing: () => areas.some(area => area.value) && saved !== now(),
    show: async id => {
      if (isNew) {
        if (!kinds.length) { ({ kinds } = await host.api('kinds')); kind = kinds[0]; drawKinds(); drawFields(); saved = now(); }
        const { decks } = await host.api('overview');
        const found = decks.find((/** @type {any} */ item) => item.id === (id || deck.id)) || (decks.length === 1 ? decks[0] : null);
        deck = found ? { id: found.id, name: found.name } : { id: 0, name: '' };
        drawDeck();
        return;
      }
      if (note === id && saved !== now()) return; // Unsaved changes of the same card.
      const found = await host.api(`note/${id}`);
      note = id;
      kind = found.model;
      tags.set(found.tags, true);
      drawFields(found.fields);
      saved = now();
    },
    hide: () => { clearTimeout(timer); },
  };
}
