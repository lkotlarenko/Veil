/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Asks how to make subtitles: what is spoken, with which model, and into which language they are translated.

import { choose } from '../kit/choose.js';
import { openDialog } from '../kit/dialog.js';
import { button, explain, fill, h } from '../kit/dom.js';
import { choiceField } from '../kit/form.js';
import { t } from '../kit/i18n.js';
import { manyField } from './many-field.js';
import { setupCard } from './programs.js';

/** @typedef {{ id: string, name: string, help: string, here: boolean, only: string }} Translator ``only`` is the one language that it can write */
/** @typedef {{ id: string, label: string, name: string }} FileBeside */
/**
 * @typedef {{ models: { id: string, name: string, help: string }[], languages: { id: string, name: string, usual: boolean }[], targets: { id: string, name: string }[],
 *   translators: Translator[], chosen: { model: string, language: string, translator: string, to: string }, auto: boolean }} SubtitleOptions what ``Captions.subtitle_options`` in core/captions/center.py returns
 * @typedef {{ model?: string, language?: string, to: string, translator: string, source: string, again: boolean }} SubtitleChoice
 */

const HEAR = t('Writing subtitles needs a free program and a model that listens. Everything is done on this computer, and nothing is sent anywhere.');
const TRANSLATE = t('Translating needs a free program and a model. Everything is done on this computer, and nothing is sent anywhere.');
const AUTOMATIC = 'auto';

/** What fits this browser, besides the most common ones. @param {string} id */
const speaks = id => navigator.languages.some(name => name.toLowerCase() === id.toLowerCase() || name.toLowerCase().split('-')[0] === id.toLowerCase());

/**
 * ``send`` begins the work. If it throws, the dialog stays open and says why. The promise says whether it began.
 * ``translate`` begins with a translation, and ``many`` asks what happens to videos that have subtitles already.
 * @param {Pick<import('../shell/host.js').Host, 'api'>} host
 * @param {{ title: string, confirm: string, translate?: boolean, heard?: boolean, beside?: FileBeside[], many?: boolean, optional?: boolean, send: (choice: SubtitleChoice) => Promise<unknown> }} work
 *   ``heard`` says that Veil knows already what is said, so only the translation is asked for
 */
export async function askSubtitles(host, { title, confirm, translate = false, heard = false, beside = [], many = false, send }) {
  const dialog = openDialog({ title, content: [h('p', { class: 'soft' }, t('Loading …'))] });
  dialog.body.classList.add('fill');
  let begun = false;
  /** @type {SubtitleOptions} */
  let options;
  let source = '';
  let to = '';
  let translator = '';
  let model = '';
  let language = AUTOMATIC;
  let again = false;

  const problem = h('p', { class: 'problem', role: 'alert' });
  const listening = h('div', { class: 'stack fill' });
  const translating = h('div', { class: 'stack fill' });
  const go = button({ label: confirm, icon: 'captions', kind: 'primary', onClick: async () => {
    go.disabled = true;
    fill(problem);
    try {
      await send({ ...(source ? {} : { model, language }), to, translator: to ? translator : '', source, again });
      begun = true;
      dialog.close();
    } catch (error) { fill(problem, explain(error)); go.disabled = false; go.focus(); }
  } });
  const ready = () => { go.disabled = (!source && !model && !(heard && to)) || (!!to && !translator) || ((!!source || heard) && !to); };
  /** Draw a part again, and keep the focus in it. @param {HTMLElement} area @param {import('../kit/dom.js').Child[]} content */
  const put = (area, content) => {
    const inside = area.contains(document.activeElement);
    fill(area, content);
    if (inside) /** @type {HTMLElement | null} */ (area.querySelector('[aria-pressed="true"], button'))?.focus();
    ready();
  };
  const reload = async () => {
    try { options = await host.api('subtitles/options'); await draw(); } catch (error) { fill(problem, explain(error)); }
  };

  const drawListening = async () => {
    if (source || heard) { put(listening, []); return; }
    const setup = await setupCard({ programs: ['ffmpeg', 'whisper'], reason: HEAR, ready: () => { void reload(); } });
    if (setup) { model = ''; put(listening, [setup]); return; }
    if (!options.models.some(one => one.id === model)) model = (options.models.find(one => one.id === options.chosen.model) || options.models[0])?.id || '';
    const shown = options.languages.filter(({ id, usual }) => usual || id === language || speaks(id));
    put(listening, [
      manyField({ label: t('Spoken language'), one: true, first: true, chosen: [language], onChange: ([id]) => { language = id || AUTOMATIC; }, options: [{ value: AUTOMATIC, label: t('Detect automatically') }, ...shown.map(({ id, name }) => ({ value: id, label: name }))] }),
      h('div', {}, button({ label: t('Another language'), icon: 'languages', onClick: async () => {
        const chosen = await choose(t('Which language is spoken?'), options.languages.map(({ id, name }) => ({ value: id, label: name })), language);
        if (chosen) { language = chosen; void drawListening(); }
      } })),
      options.models.length > 1 && manyField({ label: t('Model that listens'), one: true, chosen: [model], onChange: ([id]) => { model = id; }, options: options.models.map(({ id, name, help }) => ({ value: id, label: name, note: help })) })]);
  };

  const drawTranslating = async () => {
    const usual = options.targets.filter(({ id }) => id === to || id === options.chosen.to || speaks(id) || ['en', 'es', 'pt-BR'].includes(id));
    const none = source || heard ? [] : [{ value: '', label: t('No, keep the spoken language') }];
    const languages = manyField({ label: t('Translate into'), one: true, chosen: [to], onChange: ([id]) => { to = id || ''; void drawTranslating(); }, options: [...none, ...usual.map(({ id, name }) => ({ value: id, label: name }))] });
    const others = h('div', {}, button({ label: t('Another language to translate into'), icon: 'languages', onClick: async () => {
      const chosen = await choose(t('Into which language?'), options.targets.map(({ id, name }) => ({ value: id, label: name })), to);
      if (chosen) { to = chosen; void drawTranslating(); }
    } }));
    if (!to) { put(translating, [languages, others]); return; }
    const fitting = options.translators.filter(one => (!one.only || one.only === to) && !(source && one.only));
    if (!fitting.some(one => one.id === translator)) translator = (fitting.find(one => one.id === options.chosen.translator) || fitting[0])?.id || '';
    const own = fitting.some(one => one.here && !one.only);
    const setup = !own && await setupCard({ programs: ['llama'], task: 'translate', reason: TRANSLATE, ready: () => { void reload(); } });
    const help = h('p', { class: 'soft small', role: 'status' }, fitting.find(one => one.id === translator)?.help || '');
    put(translating, [languages, others,
      fitting.length > 0 && manyField({ label: t('Who translates'), one: true, chosen: [translator], onChange: ([id]) => { translator = id || translator; fill(help, fitting.find(one => one.id === translator)?.help || ''); ready(); }, options: fitting.map(({ id, name }) => ({ value: id, label: name })) }),
      fitting.length > 0 && help, setup,
      h('p', { class: 'soft small' }, t('A computer translates each line by itself. It can be wrong, above all with names, jokes and languages that are very different. The times always stay the same.')),
      !own && h('p', { class: 'soft small' }, t('You can also use a program on another computer or a cloud that translates.'), ' ', h('a', { href: '#/settings/services', on: { click: () => dialog.close() } }, t('Connect a service')))]);
  };
  const draw = async () => { await Promise.all([drawListening(), drawTranslating()]); };

  try { options = await host.api('subtitles/options'); } catch (error) { fill(dialog.body, h('p', { class: 'problem', role: 'alert' }, explain(error))); await dialog.closed; return false; }
  language = options.languages.some(({ id }) => id === options.chosen.language) ? options.chosen.language : AUTOMATIC;
  if (translate) to = options.chosen.to;
  if (heard && beside.length === 0) source = '';
  await draw();
  fill(dialog.body,
    beside.length > 0 && choiceField({ label: t('From'), value: '', options: [['', heard ? t('The subtitles of Veil') : t('What is said in the video')], .../** @type {[string, string][]} */ (beside.map(({ id, name }) => [id, name]))], onChange: value => { source = value; if (source && !to) to = options.chosen.to; void draw(); } }),
    listening, translating,
    many && choiceField({ label: t('Videos that have such subtitles already'), value: '', options: [['', t('Skip them')], ['again', t('Write them again')]], onChange: value => { again = !!value; } }),
    problem, h('div', { class: 'dialog-actions' }, go));
  ready();
  /** @type {HTMLElement | null} */ (dialog.body.querySelector('[data-first], button'))?.focus();
  await dialog.closed;
  return begun;
}
