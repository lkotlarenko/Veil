/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Asks how to write down speech: in which language, and how exactly. Sets up the program for it first if it is missing.

import { choose } from '../kit/choose.js';
import { openDialog } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { t } from '../kit/i18n.js';
import { manyField } from './many-field.js';
import { setupCard } from './programs.js';
import { memory } from '../kit/memory.js';

/** @typedef {{ models: { id: string, name: string, help: string }[], languages: { id: string, name: string, usual: boolean }[] }} SpeechOptions what ``Transcriber.options`` in core/transcription.py returns */

const REASON = t('Turning speech into text needs a free program and a model. Everything is done on this computer, and nothing is sent anywhere.');
const LAST = 'veil.speech';
const AUTOMATIC = 'auto';

/** What was chosen the last time in this browser. @returns {{ model?: unknown, language?: unknown }} */
function last() {
  try { return Object(JSON.parse(memory.getItem(LAST) || '{}')); } catch { return {}; }
}

/**
 * ``load`` gets the options from the addon. ``start`` begins the task. If it throws, the dialog stays open and says why.
 * The promise ends when the dialog is closed and the focus is back.
 * @param {{ title: string, confirm: string, load: () => Promise<SpeechOptions>, start: (choice: { model: string, language: string }) => Promise<unknown> }} options
 */
export async function askSpeech(options) {
  const { title, confirm, load, start } = options;
  const setup = await setupCard({ programs: ['ffmpeg', 'whisper'], reason: REASON, ready: () => { dialog.close(); void askSpeech(options); } });
  const dialog = openDialog({ title, content: [setup || h('p', { class: 'soft' }, t('Loading …'))] });
  dialog.body.classList.add('fill');
  if (setup) return;
  /** @type {SpeechOptions} */
  let known;
  try { known = await load(); } catch (error) { fill(dialog.body, h('p', { class: 'problem', role: 'alert' }, explain(error))); return; }
  const before = last();
  let model = (known.models.find(({ id }) => id === before.model) || known.models[0])?.id || '';
  let language = known.languages.some(({ id }) => id === before.language) ? String(before.language) : AUTOMATIC;
  const wishes = navigator.languages.map(name => name.toLowerCase().split('-')[0]);
  const problem = h('p', { class: 'problem', role: 'alert' });
  const hint = h('p', { class: 'soft small', role: 'status' });
  const languages = h('div', { class: 'stack stack-tight fill' });
  const more = button({ label: t('Another language'), icon: 'languages', onClick: async () => {
    const chosen = await choose(t('Which language is spoken?'), known.languages.map(({ id, name }) => ({ value: id, label: name })), language);
    if (chosen) { language = chosen; draw(); }
    more.focus();
  } });
  const say = () => fill(hint, `${known.models.find(({ id }) => id === model)?.help || ''} ${language === AUTOMATIC ? t('Veil detects the language from the beginning. For short recordings, choosing it is more reliable.') : ''}`.trim());
  const draw = () => {
    const shown = known.languages.filter(({ id, usual }) => usual || id === language || wishes.includes(id));
    fill(languages, manyField({ label: t('Spoken language'), one: true, first: true, chosen: [language], onChange: ([id]) => { language = id; say(); },
      options: [{ value: AUTOMATIC, label: t('Detect automatically') }, ...shown.map(({ id, name }) => ({ value: id, label: name }))] }), h('div', {}, more));
    say();
  };
  const go = button({ label: confirm, icon: 'captions', kind: 'primary', onClick: async () => {
    go.disabled = true;
    fill(problem);
    try {
      await start({ model, language });
      try { memory.setItem(LAST, JSON.stringify({ model, language })); } catch { /* This browser remembers nothing. */ }
      dialog.close();
    } catch (error) { fill(problem, icon('triangle-exclamation-point'), ' ', explain(error)); go.disabled = false; go.focus(); }
  } });
  draw();
  fill(dialog.body, languages,
    known.models.length > 1 && manyField({ label: t('Model'), one: true, chosen: [model], onChange: ([id]) => { model = id; say(); }, options: known.models.map(({ id, name }) => ({ value: id, label: name })) }),
    hint, h('p', { class: 'small' }, h('a', { href: '#/settings/advanced', on: { click: () => dialog.close() } }, t('Set up more models'))), problem, h('div', { class: 'dialog-actions' }, go));
  /** @type {HTMLElement | null} */ (dialog.body.querySelector('[data-first]'))?.focus();
  await dialog.closed;
}
