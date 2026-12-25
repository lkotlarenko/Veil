/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The section for speech: write down what is said, correct it, and use it as text or as subtitles.
// The text belongs to the original files. Veil moves it to the right places of the result.

import { t } from '../../kit/i18n.js';
import { fold } from './bench.js';
import { choices } from './sections.js';
import { timeText } from './cuts.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {[start: number, end: number, text: string]} Line times are thousandths of a second
 * @typedef {{ lines: Line[] | null, beside?: boolean, cues: import('../../../web/static/components/subtitles.js').Cue[] }} Said
 */

const PAGE = 20;
const ENDED = ['succeeded', 'failed', 'cancelled'];

/**
 * ``shown`` is the file whose lines are listed, ``files`` are all of them. ``parts`` make the result.
 * ``changed`` is called when there is new text for a file, ``film`` tells whether subtitles are of use.
 * @param {Host} host
 * @param {{ film: boolean, shown: () => string, files: () => string[], here: () => number, seek: (at: number) => void, parts: () => { ref: string, from: number, to: number, speed: number }[], changed: (made: boolean) => void }} options
 */
export function createSpeech(host, { film, shown, files, here, seek, parts, changed }) {
  const { h, button } = host;
  /** @type {Map<string, Said>} */
  const known = new Map();
  /** @type {Set<string>} */
  const asked = new Set();
  /** @type {Job | null} */
  let job = null;
  let leave = () => {};
  let page = 0;
  let listed = '';
  let form = 'srt';

  // --- Writing it down ---

  /** @param {string} ref */
  const load = async ref => {
    const said = /** @type {Said} */ (await host.api('speech/lines', { file: ref }));
    known.set(ref, said);
    return said;
  };
  /** @param {Job} next */
  const follow = next => {
    if (job?.id === next.id) return;
    leave();
    job = next;
    leave = host.watchJob(next, news => {
      job = news;
      if (!ENDED.includes(news.state)) { working(); return; }
      leave();
      job = null;
      if (news.state === 'failed') host.toast(news.error || t('The speech could not be written down.'), { problem: true });
      if (news.state !== 'succeeded') { draw(); return; }
      if (news.result?.problem) host.toast(news.result.problem, { problem: true });
      known.clear();
      listed = '';
      for (const ref of files()) asked.add(ref);
      void Promise.all(files().map(ref => load(ref))).then(() => { draw(); changed(true); }, error => { draw(); host.toast(host.explain(error), { problem: true }); });
    });
    draw();
  };
  const begin = () => host.attempt(async () => {
    await host.askSpeech({
      title: t('Write down what is said'), confirm: t('Start'), load: () => host.api('speech/options'),
      start: async choice => { follow((await host.api('speech/start', { files: files(), ...choice })).job); },
    });
    if (document.activeElement === document.body) keepFocus();
  });
  /** What had the focus may be gone, so go on with the first thing to do here. */
  const keepFocus = () => [...element.querySelectorAll('button')].find(item => item.checkVisibility() && !item.disabled)?.focus({ preventScroll: true });

  // --- Using it ---

  const missing = () => files().filter(ref => !known.get(ref)?.lines).length;
  /** @param {string} kind @returns {Promise<{ text: string, name: string }>} */
  const result = kind => host.api('speech/file', { form: kind, parts: parts().map(({ ref, from, to, speed }) => ({ ref, from, to, speed })) });
  const copy = () => host.attempt(async () => { await host.copyText((await result('txt')).text, t('The text was copied.')); });
  /** @param {string} kind @param {string} type */
  const pass = (kind, type) => host.attempt(async () => {
    const { text, name } = await result(kind);
    await host.shareFile({ name, kind: type, content: new Blob([text], { type: 'text/plain' }) });
  });
  /** The subtitles of the whole original, next to it. The original stays as it is. */
  const saveBeside = () => host.attempt(async () => {
    beside.disabled = true;
    try { host.toast(t`Saved as “${(await host.api('speech/beside', { file: shown(), form })).name}”, next to the video.`); } finally { beside.disabled = false; }
  });
  const beside = button({ label: t('Save next to the video'), icon: 'folder-down', onClick: () => { void saveBeside(); } });
  /** @param {number} number */
  const correct = async number => {
    const ref = shown();
    const old = known.get(ref)?.lines?.[number];
    if (!old) return;
    const field = host.textField({ label: t`Said at ${timeText(old[0] / 1000)}`, multiline: true, rows: 4, maxLength: 1000, value: old[2], autocapitalize: 'sentences', help: t('Empty the field to leave this out.') });
    const problem = h('p', { class: 'problem', role: 'alert' });
    const save = button({ label: t('Save'), icon: 'check', kind: 'primary', onClick: async () => {
      save.disabled = true;
      try {
        await host.api('speech/correct', { file: ref, line: number, was: old[2], text: field.input.value });
        await load(ref);
        dialog.close();
        draw();
        changed(false);
        (/** @type {HTMLElement | null} */ (list.querySelector(`[data-correct="${number}"]`)) || list.querySelector('button'))?.focus();
      } catch (error) { host.fill(problem, host.explain(error)); save.disabled = false; }
    } });
    const dialog = host.openDialog({ title: t('Correct the text'), content: [field.element, problem, h('div', { class: 'dialog-actions' }, save)] });
    dialog.body.classList.add('fill');
    field.input.focus();
  };

  // --- Showing it ---

  const start = button({ label: t('Write down what is said'), icon: 'captions', kind: 'primary', onClick: () => { void begin(); } });
  const intro = h('div', { class: 'stack fill' }, h('p', {}, film ? t('Veil listens to the video and writes the text and the subtitles for you.') : t('Veil listens to the sound and writes the text for you.')),
    h('div', {}, start), h('p', { class: 'soft small' }, t('This happens on this computer. Nothing is sent anywhere.')));
  const status = h('p', { class: 'soft small grow', role: 'status' });
  const bar = h('progress', { class: 'progress', max: 1, 'aria-label': t('Writing down what is said') });
  const halt = button({ label: t('Stop'), icon: 'x', onClick: () => host.attempt(async () => { if (job) await host.stopJob(job); }) });
  const busy = h('div', { class: 'stack stack-tight fill', hidden: true }, h('div', { class: 'row row-apart' }, status, halt), bar);
  const working = () => {
    if (!job) return;
    const share = Math.min(1, (job.done + job.part) / Math.max(1, job.total));
    status.textContent = `${job.state === 'queued' ? t('Waiting') : job.current || t('Starting')} … ${Math.round(share * 100)} %`;
    bar.value = share;
  };

  const list = h('ol', { class: 'ed-said', 'aria-label': t('What is said') });
  const place = h('span', { class: 'soft small grow ed-said-place', role: 'status' });
  /** @param {number} by */
  const turn = by => { page += by; drawList(); if (document.activeElement?.matches(':disabled')) (by > 0 ? back : on).focus(); };
  const back = button({ label: t('Earlier lines'), icon: 'chevron-left', iconOnly: true, onClick: () => turn(-1) });
  const on = button({ label: t('Later lines'), icon: 'chevron-right', iconOnly: true, onClick: () => turn(1) });
  const pages = h('div', { class: 'row' }, back, place, on);
  const drawList = () => {
    const lines = known.get(shown())?.lines || [];
    const last = Math.max(0, Math.ceil(lines.length / PAGE) - 1);
    page = Math.max(0, Math.min(last, page));
    pages.hidden = !last;
    back.disabled = !page;
    on.disabled = page === last;
    place.textContent = t`Page ${page + 1} of ${last + 1}`;
    host.fill(list, lines.slice(page * PAGE, (page + 1) * PAGE).map(([from, , text], index) => {
      const number = page * PAGE + index;
      const change = button({ label: t('Correct'), about: timeText(from / 1000), icon: 'pencil', iconOnly: true, kind: 'quiet', onClick: () => { void correct(number); } });
      change.dataset.correct = String(number);
      return h('li', {}, h('button', { type: 'button', class: 'ed-line', on: { click: () => seek(from / 1000) } }, h('span', { class: 'soft small' }, timeText(from / 1000, 0)), h('span', { dir: 'auto' }, text)), change);
    }));
  };
  const kinds = choices(host, { label: t('Kind of subtitles'), options: [['srt', 'SRT'], ['vtt', 'VTT']], choose: key => { form = key; kinds.set(key); } });
  kinds.set(form);
  const nothing = h('p', { class: 'soft small' }, t('Nothing was written down for this file.'));
  const rest = h('div', { class: 'stack stack-tight', hidden: true }, h('p', { class: 'small' }, t('Some files were not written down yet.')), h('div', {}, button({ label: t('Write down all files'), icon: 'captions', onClick: () => { void begin(); } })));
  const use = h('div', { class: 'stack fill', hidden: true }, rest, nothing, list, pages,
    h('div', { class: 'ed-pairs' }, button({ label: t('Copy text'), icon: 'copy', onClick: () => { void copy(); } }), button({ label: t('Use text'), icon: 'send', onClick: () => { void pass('txt', 'text'); } })),
    film && h('div', { class: 'stack fill' }, kinds.element, h('div', { class: 'row' }, button({ label: t('Save subtitles'), icon: 'captions', onClick: () => { void pass(form, 'subtitle'); } }), beside)),
    h('p', { class: 'soft small' }, film ? t('Both follow your cuts and speeds. “Save next to the video” is for the original without cuts, and “Export” can put them next to the finished video.') : t('The text follows your cuts. It stays here until Veil is closed.')),
    fold(host, t('Try again'), h('p', { class: 'small' }, t('Another model or language can give a better text. Your corrections are lost.')), h('div', {}, button({ label: t('Write it down again'), icon: 'rotate-ccw', onClick: () => { void begin(); } }))));

  const draw = () => {
    const inside = element.contains(document.activeElement);
    show();
    const active = document.activeElement;
    if (inside && !(element.contains(active) && active?.checkVisibility())) keepFocus();
  };
  const show = () => {
    const some = [...known.values()].some(said => said.lines);
    busy.hidden = !job;
    intro.hidden = !!job || some;
    use.hidden = !!job || !some;
    working();
    if (use.hidden) { host.fill(list); listed = ''; return; }
    rest.hidden = !missing();
    const ref = shown();
    const lines = known.get(ref)?.lines;
    nothing.hidden = !!lines;
    beside.hidden = !lines?.length || !known.get(ref)?.beside;
    if (listed !== ref) {
      // Begin where the video is now.
      const next = (lines || []).findIndex(([, end]) => end > here() * 1000);
      page = next < 0 ? 0 : Math.floor(next / PAGE);
      listed = ref;
    }
    drawList();
  };
  const element = h('div', { class: 'stack fill' }, intro, busy, use);
  return {
    element, begin,
    /** Whether there is text that subtitles can be made from. */
    any: () => files().some(ref => known.get(ref)?.lines),
    /** Learn what is known already, such as after the page was loaded again. */
    update: () => {
      const now = files();
      for (const ref of known.keys()) if (!now.includes(ref)) { known.delete(ref); asked.delete(ref); }
      const running = job ? null : host.runningJob('speech');
      if (running) { follow(running); return; }
      const news = now.filter(ref => !asked.has(ref));
      if (!news.length) { if (!element.hidden && !job && listed !== shown()) draw(); return; }
      for (const ref of news) asked.add(ref);
      void Promise.all(news.map(ref => load(ref))).then(() => { draw(); if (news.some(ref => known.get(ref)?.lines)) changed(false); }, () => { for (const ref of news) asked.delete(ref); });
    },
    /** The subtitles of one file, for the preview. @param {string} ref */
    track: async ref => {
      const { lines, cues } = known.get(ref) || await load(ref);
      return lines?.length ? { id: 'speech', name: t('From speech'), cues, load: async () => cues } : null;
    },
    /** The next opening asks again, because a task can end while nobody looks. */
    close: () => { leave(); job = null; listed = ''; known.clear(); asked.clear(); },
  };
}
