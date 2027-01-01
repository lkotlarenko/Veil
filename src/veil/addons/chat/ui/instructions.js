/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The instructions of one chat, two clicks away from it.

import { t } from '../../kit/i18n.js';
import { openLibrary, writeInstructions } from './library.js';

/** @typedef {import('./types.js').Host} Host @typedef {import('./types.js').Overview} Overview @typedef {import('./types.js').Beginning} Beginning */

/**
 * @param {Host} host
 * @param {{ about: () => Overview, refresh: () => Promise<unknown>, current: Beginning, character?: string, save: (next: Beginning) => Promise<unknown> }} place ``character`` is the name of whom this chat is with
 */
export async function openInstructions(host, { about, refresh, current, character = '', save }) {
  const { h, button, fill, icon } = host;
  let { preset } = current;
  const from = h('p', { class: 'soft small row', role: 'status' });
  const text = host.textField({ label: t('What the model is told before everything else'), help: character ? t`They are added to what ${character} brings along.` : t('For example how it should answer, or what it should know about you. It counts for the whole chat.'), multiline: true, rows: 9, maxLength: 50000, value: current.prompt, spellcheck: true, autocapitalize: 'sentences' });
  const named = () => fill(from, preset && [icon('library'), h('span', { class: 'any-name' }, t`From the library: ${preset}`)]);
  text.input.addEventListener('input', () => { if (preset) { preset = ''; named(); } });
  const begins = about().beginning;
  const all = host.switchField({ label: t('Use them for all new chats'), help: t('Chats that exist already keep their own.'), checked: !character && !!current.prompt && begins.prompt === current.prompt });
  const problem = h('p', { class: 'problem', role: 'alert' });
  const keep = async () => {
    const next = { prompt: text.input.value.trim(), preset };
    const was = about().beginning;
    try {
      await save(next);
      // Switching it off only takes back what this chat had given to the others.
      if (!character && all.input.checked && (was.prompt !== next.prompt || was.preset !== next.preset)) { await host.api('beginning', next); await refresh(); }
      else if (!character && !all.input.checked && was.prompt && was.prompt === current.prompt) { await host.api('beginning', { prompt: '', preset: '' }); await refresh(); }
      dialog.close();
    } catch (error) { fill(problem, host.explain(error)); }
  };
  const dialog = host.openDialog({ title: t('Instructions for this chat'), content: [
    h('form', { class: 'stack fill', on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void keep(); } } },
      h('div', { class: 'row' },
        button({ label: t('Library of instructions'), icon: 'library', onClick: async () => {
          const chosen = await openLibrary(host, { about, refresh, current: text.input.value.trim() });
          if (!chosen) return;
          text.input.value = chosen.text;
          preset = chosen.name;
          named();
        } }),
        button({ label: t('Save these instructions'), icon: 'save', kind: 'quiet', onClick: async () => {
          if (!text.input.value.trim()) { fill(problem, t('Write some instructions first.')); text.input.focus(); return; }
          if (await writeInstructions(host, refresh, { name: '', text: text.input.value })) host.toast(t('Saved. You find them in the library under “Yours”.'));
        } })),
      text.element, from, !character && all.element, problem,
      h('div', { class: 'dialog-actions' }, button({ label: t('Cancel'), onClick: () => dialog.close() }), button({ label: t('Save'), kind: 'primary', type: 'submit' })))] });
  dialog.body.classList.add('fill');
  named();
  text.input.focus();
  await dialog.closed;
}
