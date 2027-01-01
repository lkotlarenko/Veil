/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Descriptions of pictures, for every addon with a ``CaptionDesk``: a panel for one picture, and a question for many.

import { copyText } from '../kit/clipboard.js';
import { openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished } from '../kit/events.js';
import { choiceField, switchField } from '../kit/form.js';
import { many, t } from '../kit/i18n.js';
import { stopJob } from './job-card.js';
import { manyField } from './many-field.js';
import { setupCard } from './programs.js';

/** @typedef {{ id: string, name: string, help: string, here?: boolean }} Choice */
/** @typedef {{ models: Choice[], styles: Choice[], details: { id: string, name: string }[], languages: { id: string, name: string }[], chosen: { style: string, language: string, model: string, detail: string, own: string, also: boolean } }} CaptionOptions what ``Captions.options`` in core/captions/center.py returns */
/** @typedef {{ style: string, language: string, text: string, model: string, locked: boolean, changed: number }} Caption */
/** @typedef {Pick<import('../shell/host.js').Host, 'api' | 'watchJob'>} Host */

const REASON = t('Describing pictures needs a free program and a model. Everything is done on this computer, and nothing is sent anywhere.');
const NOTE = 'note';

/** The part that sets everything up, with the way to a service instead. @param {() => void} ready @param {() => void} left */
async function setup(ready, left) {
  const card = await setupCard({ programs: ['llama'], reason: REASON, ready });
  return card && [card, h('p', { class: 'soft small' }, t('You can also use a program on another computer or a cloud that describes pictures.'), ' ', h('a', { href: '#/settings/services', on: { click: left } }, t('Connect a service')))];
}

/** @param {CaptionOptions} options @param {(detail: string) => void} onChange */
const detailField = ({ details, chosen }, onChange) => choiceField({ label: t('How much detail'), value: chosen.detail, options: details.map(({ id, name }) => /** @type {[string, string]} */ ([id, name])), onChange });

/** Ask for search words in the same look at a picture. @param {CaptionOptions} options @param {(also: boolean) => void} onChange */
const alsoField = ({ chosen }, onChange) => switchField({ label: t('Find search words at the same time'), help: t('One look at the picture is enough for both.'), checked: chosen.also, onChange });

/** Choose the language, the model and how much it writes. @param {Host} host @param {CaptionOptions} options @returns {Promise<CaptionOptions>} what is chosen afterwards */
async function openOptions(host, options) {
  let now = options;
  const problem = h('p', { class: 'problem', role: 'alert' });
  const help = h('p', { class: 'soft small', role: 'status' });
  /** @param {Record<string, string | boolean>} change */
  const save = async change => { fill(problem); try { now = await host.api('captions/options', change); say(); } catch (error) { fill(problem, explain(error)); } };
  const own = /** @type {HTMLTextAreaElement} */ (h('textarea', { class: 'input', rows: 3, maxLength: 1000, 'aria-label': t('Custom prompt'), placeholder: t('For example: Describe the clothes and the hair of every person.') }));
  own.value = now.chosen.own;
  const say = () => fill(help, now.models.find(({ id }) => id === now.chosen.model)?.help || '');
  say();
  const dialog = openDialog({ title: t('Language, model and detail'), content: [
    manyField({ label: t('Language of the text'), one: true, first: true, chosen: [now.chosen.language], onChange: ([language]) => { void save({ language }); }, options: now.languages.map(({ id, name }) => ({ value: id, label: name })) }),
    now.models.length > 0 && manyField({ label: t('Model'), one: true, chosen: [now.chosen.model], onChange: ([model]) => { void save({ model }); }, options: now.models.map(({ id, name }) => ({ value: id, label: name })) }),
    help,
    detailField(now, detail => { void save({ detail }); }),
    alsoField(now, also => { void save({ also }); }).element,
    h('details', { class: 'captions-own' }, h('summary', {}, t('Custom prompt')), h('div', { class: 'stack stack-tight fill' }, own,
      h('p', { class: 'soft small' }, t('The model gets this prompt instead of the one from Veil. Search words keep their own prompt. Leave it empty to use the default.')),
      h('div', {}, button({ label: t('Use this prompt'), onClick: async () => { await save({ own: own.value }); own.value = now.chosen.own; if (!problem.childElementCount && !problem.textContent) toast(now.chosen.own ? t('Your prompt is used from now on.') : t('Veil uses its default prompt again.')); } })))),
    h('p', { class: 'small' }, h('a', { href: '#/settings/advanced', on: { click: () => dialog.close() } }, t('Set up more models'))), problem,
    h('div', { class: 'dialog-actions' }, button({ label: t('Done'), kind: 'primary', onClick: () => dialog.close() }))] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return now;
}

/** Set everything up in a dialog. @param {Host} host @returns {Promise<CaptionOptions | null>} the options, or nothing if somebody changed their mind */
async function getReady(host) {
  const options = /** @type {CaptionOptions} */ (await host.api('captions/options'));
  if (options.models.length) return options;
  let good = false;
  const dialog = openDialog({ title: t('Describe pictures'), content: [h('p', { class: 'soft' }, t('Loading …'))] });
  dialog.body.classList.add('fill');
  const parts = await setup(() => { good = true; dialog.close(); }, () => dialog.close());
  if (parts) fill(dialog.body, parts); else { good = true; dialog.close(); }
  await dialog.closed;
  return good ? host.api('captions/options') : null;
}

/** What a finished job did. @param {{ written: number, skipped: number, failed: number }} result */
const summary = ({ written, skipped, failed }) => [
  many(written, '{n} text written.', '{n} texts written.'),
  skipped > 0 && many(skipped, '{n} picture had one already.', '{n} pictures had one already.'),
  failed > 0 && many(failed, '{n} picture could not be described.', '{n} pictures could not be described.')].filter(Boolean).join(' ');

/**
 * Ask how to describe many pictures, and begin. ``send`` starts the job of the addon. A ``count`` of 0 means everything that is shown.
 * @param {Host} host
 * @param {{ count: number, send: (choice: { style: string, language: string, model: string, detail: string, also: boolean, again: boolean }) => Promise<{ job: import('../kit/events.js').Job }> }} work
 * @returns {Promise<boolean>} whether it began
 */
export async function describeMany(host, { count, send }) {
  let options = await getReady(host);
  if (!options) return false;
  let { style } = options.chosen;
  let again = false;
  let begun = false;
  const problem = h('p', { class: 'problem', role: 'alert' });
  const facts = h('p', { class: 'soft small' });
  const say = () => {
    const { chosen, models, languages } = /** @type {CaptionOptions} */ (options);
    const model = models.find(({ id }) => id === chosen.model);
    fill(facts, t`Language: ${languages.find(({ id }) => id === chosen.language)?.name || ''}. Model: ${model?.name || ''}.`, ' ', chosen.own && [t('Your custom prompt is used.'), ' '], !model?.here && t('Every picture is sent to this service.'));
  };
  say();
  const go = button({ label: t('Describe'), icon: 'captions', kind: 'primary', onClick: async () => {
    go.disabled = true;
    fill(problem);
    try {
      const { language, model, detail, also } = /** @type {CaptionOptions} */ (options).chosen;
      const { job } = await send({ style, language, model, detail, also: also && style !== 'tags', again });
      begun = true;
      const stop = host.watchJob(job, now => { if (isFinished(now)) { stop(); if (now.state === 'succeeded') toast(summary(/** @type {any} */ (now.result))); } });
      dialog.close();
      toast(t('Veil describes the pictures while the computer has time. You can go on in the meantime.'));
    } catch (error) { fill(problem, explain(error)); go.disabled = false; go.focus(); }
  } });
  const change = button({ label: t('Language, model and detail'), icon: 'languages', onClick: async () => { options = await openOptions(host, /** @type {CaptionOptions} */ (options)); say(); change.focus(); } });
  /** @param {Record<string, string | boolean>} now */
  const choose = now => { void host.api('captions/options', now).then(next => { options = next; say(); }, error => fill(problem, explain(error))); };
  const both = alsoField(options, also => choose({ also })).element;
  both.hidden = style === 'tags';
  const dialog = openDialog({ title: count ? many(count, 'Describe {n} picture', 'Describe {n} pictures') : t('Describe all pictures that are shown'), content: [
    manyField({ label: t('Kind of text'), one: true, first: true, chosen: [style], onChange: ([next]) => { style = next; both.hidden = next === 'tags'; }, options: options.styles.map(({ id, name, help }) => ({ value: id, label: name, note: help })) }),
    both, detailField(options, detail => choose({ detail })),
    choiceField({ label: t('Pictures that have such a text already'), value: '', options: [['', t('Skip them')], ['again', t('Write it again')]], onChange: value => { again = !!value; } }),
    h('p', { class: 'soft small' }, t('What you wrote or locked yourself always stays.')), facts, h('div', {}, change), problem, h('div', { class: 'dialog-actions' }, go)] });
  dialog.body.classList.add('fill');
  await dialog.closed;
  return begun;
}

/** Tells open panels that there are new words for a picture. */
const written = new EventTarget();

/** Let a model find tags for one picture, because somebody asked for it. @param {Host} host @param {{ id: string | number }} picture @returns {Promise<boolean>} whether it did */
export async function findTags(host, { id }) {
  const options = await getReady(host);
  if (!options) return false;
  const { language, model } = options.chosen;
  const { job } = await host.api('captions/write', { ids: [String(id)], style: 'tags', language, model, again: true });
  /** @type {import('../kit/events.js').Job} */
  const done = await new Promise(resolve => { const stop = host.watchJob(job, now => { if (isFinished(now)) { stop(); resolve(now); } }); });
  if (done.state === 'failed') throw new Error(done.error);
  written.dispatchEvent(new Event(String(id)));
  return done.state === 'succeeded';
}

/**
 * The text of a picture that somebody looks at. If there is none yet, a model writes it while the computer has time, but only
 * if everything is set up. With ``tags``, it also finds search words in the same look, and without ``words`` only these. When ``signal`` ends before the work began, nobody needs it any more.
 * @param {Host} host @param {{ id: string | number, signal: AbortSignal, words?: boolean, tags?: boolean }} picture @returns {Promise<string>}
 */
export async function captionOf(host, { id, signal, words = true, tags = false }) {
  const item = String(id);
  const [{ chosen: { style, language, model } }, known] = await Promise.all([host.api('captions/options'), host.api('captions/about', { id: item })]);
  /** @param {{ captions: Caption[] }} about */
  const find = about => (words ? about.captions.find(one => one.style === style && one.language === language)?.text || '' : '');
  const tagged = !tags || known.captions.some((/** @type {Caption} */ one) => one.style === 'tags' && one.language === language);
  if (((find(known) || !words) && tagged) || !model || signal.aborted) return find(known);
  const { job } = await host.api('captions/write', { ids: [item], style: words ? style : 'tags', also: words && !tagged, language, model, quiet: true });
  const good = await new Promise(resolve => {
    let now = job;
    const stop = host.watchJob(job, news => { now = news; if (isFinished(news)) { stop(); resolve(news.state === 'succeeded'); } });
    signal.addEventListener('abort', () => { stop(); if (now.state === 'queued') void stopJob(now); resolve(false); });
  });
  if (!good) return find(known);
  written.dispatchEvent(new Event(item));
  return find(await host.api('captions/about', { id: item }));
}

/** Everything that is written about one picture. @param {Host} host @param {{ id: string | number, signal?: AbortSignal }} picture */
export function captionPanel(host, { id, signal }) {
  const item = String(id);
  /** @type {CaptionOptions | null} */
  let options = null;
  /** @type {Caption[]} */
  let captions = [];
  let style = '';
  /** @type {import('../kit/events.js').Job | null} */
  let job = null;
  let unfollow = () => {};
  const body = h('div', { class: 'stack stack-tight fill' });
  const kinds = h('div', { class: 'fill' });
  const element = h('div', { class: 'stack stack-tight fill captions' }, kinds, body);
  const language = () => (style === NOTE ? '' : options?.chosen.language || '');
  const present = () => captions.find(one => one.style === style && one.language === language());
  const said = h('p', { class: 'small soft', role: 'status' });

  /** A button that can be found again after everything was drawn anew. @param {string} name @param {Parameters<typeof button>[0]} options */
  const act = (name, options) => { const element = button(options); element.dataset.do = name; return element; };
  /** @param {() => Promise<unknown>} work */
  const attempt = async work => { try { await work(); } catch (error) { toast(explain(error), { problem: true }); } };
  /** @param {string} text @param {boolean} locked */
  const save = async (text, locked) => { ({ captions } = await host.api('captions/save', { id: item, style, language: language(), text, locked })); };
  /** The buttons are drawn again, so the focus goes to the first one. @param {string} [name] */
  const drawAgain = name => {
    const inside = body.contains(document.activeElement);
    draw();
    if (inside || name) /** @type {HTMLElement | null} */ (body.querySelector(name ? `[data-do="${name}"]` : 'button, textarea'))?.focus();
  };

  const edit = () => {
    const field = /** @type {HTMLTextAreaElement} */ (h('textarea', { class: 'input', rows: 4, maxLength: 4000, 'aria-label': style === NOTE ? t('My note') : t('Description') }));
    field.value = present()?.text || '';
    fill(body, field, style === 'tags' && h('p', { class: 'soft small' }, t('Up to 30 words, with commas between them.')), h('div', { class: 'row' },
      button({ label: t('Save'), kind: 'primary', onClick: () => attempt(async () => { await save(field.value, true); drawAgain('edit'); }) }),
      button({ label: t('Cancel'), onClick: () => drawAgain('edit') })));
    field.focus();
  };

  const describe = async () => {
    if (!options) return;
    if (!options.models.length) {
      const parts = await setup(() => { void attempt(async () => { options = await host.api('captions/options'); draw(); await describe(); }); }, () => {});
      if (parts) { fill(body, parts); body.querySelector('button')?.focus(); return; }
      options = /** @type {CaptionOptions} */ (await host.api('captions/options'));
    }
    const reply = await host.api('captions/write', { ids: [item], style, language: language(), model: options.chosen.model, also: options.chosen.also && style !== 'tags', again: !!present() });
    job = reply.job;
    drawAgain();
    unfollow = host.watchJob(reply.job, now => {
      job = now;
      if (!isFinished(now)) { sayHow(); return; }
      unfollow();
      job = null;
      if (now.state === 'failed') toast(now.error, { problem: true });
      void load().then(() => drawAgain(), () => drawAgain());
    });
  };
  const sayHow = () => fill(said, icon('loader-circle', 'spinner'), ' ', job?.patient ? t('Veil describes it when the computer has time.') : t('Veil looks at the picture …'));

  const draw = () => {
    if (!options) return;
    const one = present();
    if (job) {
      sayHow();
      fill(body, one && h('p', { class: 'any-name' }, one.text), said, h('div', {}, button({ label: t('Stop'), icon: 'x', onClick: () => { if (job) void stopJob(job); } })));
      return;
    }
    const byModel = style !== NOTE;
    fill(body,
      one ? h('p', { class: 'any-name captions-text' }, one.text) : h('p', { class: 'soft' }, byModel ? t('There is no text yet.') : t('You have written nothing yet.')),
      one && byModel && h('p', { class: 'soft small' }, one.locked ? t('Locked. Only you can change it.') : t`Written by the model “${one.model}”. It can be wrong.`),
      h('div', { class: 'row' },
        byModel && !one?.locked && act('describe', { label: one ? t('Write it again') : t('Describe'), icon: 'captions', kind: one ? undefined : 'primary', onClick: () => attempt(() => describe()) }),
        one && act('copy', { label: t('Copy'), icon: 'copy', onClick: () => { void copyText(one.text); } }),
        act('edit', { label: one ? t('Edit') : t('Write it myself'), icon: 'pencil', onClick: edit }),
        one && byModel && act('lock', { label: one.locked ? t('Unlock') : t('Lock'), icon: 'lock', onClick: () => attempt(async () => { await save(one.text, !one.locked); drawAgain('lock'); }) }),
        byModel && options.models.length > 0 && act('options', { label: t('Language, model and detail'), icon: 'languages', onClick: async () => { options = await openOptions(host, /** @type {CaptionOptions} */ (options)); drawAgain('options'); } })));
  };

  const load = async () => { ({ captions } = await host.api('captions/about', { id: item })); };
  const start = async () => {
    try {
      [options] = await Promise.all([host.api('captions/options'), load()]);
      if (!options || signal?.aborted) return;
      ({ style } = options.chosen);
      fill(kinds, choiceField({ label: t('Kind of text'), value: style, options: [...options.styles.map(({ id: key, name }) => /** @type {[string, string]} */ ([key, name])), [NOTE, t('My note')]], onChange: next => {
        style = next;
        if (next !== NOTE) void host.api('captions/options', { style: next }).catch(() => {});
        draw();
      } }));
      draw();
    } catch (error) { fill(body, h('p', { class: 'soft small' }, explain(error))); }
  };
  signal?.addEventListener('abort', () => unfollow());
  written.addEventListener(item, () => { if (!job && !body.querySelector('textarea')) void load().then(() => drawAgain(), () => {}); }, { signal });
  fill(body, h('p', { class: 'soft small' }, t('Loading …')));
  void start();
  return element;
}

