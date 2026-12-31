/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Subtitles that Veil makes, for every addon with a ``SpeechDesk``: a panel for one video, and a question for many.

import { api } from '../kit/api.js';
import { choose } from '../kit/choose.js';
import { copyText } from '../kit/clipboard.js';
import { ask, openDialog, toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { isFinished } from '../kit/events.js';
import { choiceField, switchField } from '../kit/form.js';
import { growingList } from '../kit/growing.js';
import { many, t } from '../kit/i18n.js';
import { stopJob } from './job-card.js';
import { askSubtitles } from './subtitle-dialog.js';
import { nameOf } from './subtitles.js';

/** @typedef {{ track: string, language: string, model: string, locked: boolean, changed: number, count: number }} Facts */
/** @typedef {Facts & { lines: [start: number, end: number, text: string][] }} Shown */
/** @typedef {{ tracks: Facts[], shown: Shown | null, beside: import('./subtitle-dialog.js').FileBeside[] }} About */
/** @typedef {Pick<import('../shell/host.js').Host, 'api' | 'watchJob' | 'shareFile'>} Host */
/**
 * What shows the video. ``offer`` gives it new subtitles, ``withdraw`` takes some away, and ``seek`` goes to a time in seconds.
 * @typedef {{ offer?: (track: import('./subtitles.js').Track, now: boolean) => void, withdraw?: (id: string) => void, seek?: (at: number) => void }} Player
 */

const PAGE = 50;
/** The id of a track for every player. @param {string} track */
const idOf = track => (track ? `veil:${track}` : 'veil');
/** @param {number} milliseconds */
const clock = milliseconds => {
  const whole = Math.floor(milliseconds / 1000);
  const [hours, minutes, seconds] = [Math.floor(whole / 3600), Math.floor(whole / 60) % 60, whole % 60].map(String);
  return hours === '0' ? `${minutes}:${seconds.padStart(2, '0')}` : `${hours}:${minutes.padStart(2, '0')}:${seconds.padStart(2, '0')}`;
};
/** @param {Facts} one */
const trackName = one => (one.track ? nameOf(one.language) : one.language ? t`${nameOf(one.language)}, as it is spoken` : t('As it is spoken'));
/** @param {string} ref @param {Facts} one @returns {import('./subtitles.js').Track} */
const trackOf = (ref, one) => ({ id: idOf(one.track), name: trackName(one), load: async () => (await api(`/api/subtitles/cues?${new URLSearchParams({ ref, track: idOf(one.track) })}`)).cues });

/** What a finished job did. @param {{ written: number, skipped: number, silent: number, failed: number }} result */
const summary = ({ written, skipped, silent, failed }) => [
  many(written, 'Subtitles for {n} video are ready.', 'Subtitles for {n} videos are ready.'),
  skipped > 0 && many(skipped, '{n} video had them already.', '{n} videos had them already.'),
  silent > 0 && many(silent, 'Nobody speaks in {n} video.', 'No one speaks in {n} videos.'),
  failed > 0 && many(failed, '{n} video did not work.', '{n} videos did not work.')].filter(Boolean).join(' ');

/**
 * Ask how to make subtitles for many videos, and begin. ``send`` starts the job of the addon. A ``count`` of 0 means everything that is shown.
 * @param {Host} host
 * @param {{ count: number, send: (choice: import('./subtitle-dialog.js').SubtitleChoice) => Promise<{ job: import('../kit/events.js').Job }> }} work
 */
export const subtitleMany = (host, { count, send }) => askSubtitles(host, {
  title: count ? many(count, 'Make subtitles for {n} video', 'Make subtitles for {n} videos') : t('Make subtitles for all videos that are shown'), confirm: t('Make subtitles'), many: true,
  send: async choice => {
    const { job } = await send(choice);
    const stop = host.watchJob(job, now => { if (isFinished(now)) { stop(); if (now.state === 'succeeded') toast(summary(/** @type {any} */ (now.result))); } });
    toast(t('Veil makes the subtitles while the computer has time. You can go on in the meantime.'));
  },
});

/**
 * Make subtitles for a video that somebody opened, if they want that for every video and it has none. When ``signal``
 * ends before the work began, nobody needs it any more.
 * @param {Host} host @param {{ id: string | number, ref: string, signal: AbortSignal, player: Player }} video
 */
export async function subtitleOpened(host, { id, ref, signal, player }) {
  const item = String(id);
  const options = await host.api('subtitles/options');
  if (!options.auto || !options.models.length || signal.aborted) return;
  /** @type {About} */
  const known = await host.api('subtitles/about', { id: item });
  if (known.tracks.length || known.beside.length || signal.aborted) return;
  const { job } = await host.api('subtitles/write', { ids: [item], quiet: true });
  let now = job;
  const stop = host.watchJob(job, news => {
    now = news;
    if (!isFinished(news)) return;
    stop();
    if (news.state !== 'succeeded' || signal.aborted) return;
    void host.api('subtitles/about', { id: item }).then((/** @type {About} */ about) => { if (!signal.aborted && about.tracks[0]?.count) player.offer?.(trackOf(ref, about.tracks[0]), false); }, () => {});
  });
  signal.addEventListener('abort', () => { stop(); if (now.state === 'queued') void stopJob(now); });
}

/** Everything about the subtitles of one video. ``ref`` is how players call it. @param {Host} host @param {{ id: string | number, ref: string, name: string, signal?: AbortSignal, player?: Player, automatic?: boolean }} video */
export function spokenPanel(host, { id, ref, name, signal, player = {}, automatic = false }) {
  const item = String(id);
  /** @type {About} */
  let about = { tracks: [], shown: null, beside: [] };
  /** @type {import('../kit/events.js').Job | null} */
  let job = null;
  let unfollow = () => {};
  let life = new AbortController();
  const body = h('div', { class: 'stack stack-tight fill' });
  const always = h('div', { class: 'fill' });
  const element = h('div', { class: 'stack stack-tight fill spoken' }, body, always);
  const said = h('p', { class: 'small soft', role: 'status' });
  /** @param {() => Promise<unknown>} work */
  const attempt = async work => { try { await work(); } catch (error) { toast(explain(error), { problem: true }); } };
  /** @param {string} key @param {Parameters<typeof button>[0]} options */
  const act = (key, options) => { const made = button(options); made.dataset.do = key; return made; };
  /** @param {string} [key] where the focus goes */
  const drawAgain = key => {
    const inside = body.contains(document.activeElement);
    draw();
    if (inside || key) /** @type {HTMLElement | null} */ ((key && body.querySelector(`[data-do="${key}"]`)) || body.querySelector('button'))?.focus();
  };
  /** @param {string} [track] */
  const load = async track => { about = await host.api('subtitles/about', { id: item, track: track ?? about.shown?.track ?? '' }); };
  /** @param {boolean} now */
  const show = now => { const { shown } = about; if (shown?.count) player.offer?.(trackOf(ref, shown), now); };

  // --- Making them ---

  /** @param {boolean} translate */
  const make = async translate => {
    const heard = translate && about.tracks.some(one => !one.track && one.count);
    let wanted = '';
    const opener = document.activeElement;
    const begun = await askSubtitles(host, {
      title: translate ? t('Translate the subtitles') : t('Make subtitles'), confirm: translate ? t('Translate') : t('Make subtitles'), translate, heard, beside: translate ? about.beside : [],
      send: async choice => {
        wanted = choice.to;
        const again = about.tracks.some(one => one.track === choice.to);
        ({ job } = await host.api('subtitles/write', { ...choice, again, ids: [item] }));
      },
    });
    if (!begun || !job) { if (opener instanceof HTMLElement) opener.focus(); return; }
    follow(job, wanted);
    drawAgain('stop');
  };
  /** @param {import('../kit/events.js').Job} next @param {string} wanted */
  const follow = (next, wanted) => {
    unfollow = host.watchJob(next, now => {
      job = now;
      if (!isFinished(now)) { sayHow(); return; }
      unfollow();
      job = null;
      if (now.state === 'failed') toast(now.error, { problem: true });
      if (now.state === 'succeeded' && /** @type {any} */ (now.result).silent) toast(t('No one speaks in this video.'));
      void load(wanted).then(() => { drawAgain(); if (now.state === 'succeeded') show(true); }, () => drawAgain());
    });
  };
  const sayHow = () => {
    const part = job?.part;
    fill(said, icon('loader-circle', 'spinner'), ' ', job?.patient ? t('Veil makes them when the computer has time.') : t('Veil makes the subtitles …'), part ? ` ${Math.floor(part * 100)} %` : '');
  };

  // --- Using them ---

  /** @param {number} number @param {[number, number, string]} line */
  const correct = async (number, line) => {
    const track = about.shown?.track || '';
    const field = /** @type {HTMLTextAreaElement} */ (h('textarea', { class: 'input', rows: 4, maxLength: 1000, autocapitalize: 'sentences', 'aria-label': t`Said at ${clock(line[0])}` }));
    field.value = line[2];
    const problem = h('p', { class: 'problem', role: 'alert' });
    const save = button({ label: t('Save'), icon: 'check', kind: 'primary', onClick: async () => {
      save.disabled = true;
      try {
        about = await host.api('subtitles/correct', { id: item, track, line: number, was: line[2], text: field.value });
        dialog.close();
        show(false);
        drawAgain('lines');
      } catch (error) { fill(problem, explain(error)); save.disabled = false; }
    } });
    const dialog = openDialog({ title: t`Said at ${clock(line[0])}`, content: [field, h('p', { class: 'soft small' }, t('Empty the field to leave this out.')), problem,
      h('div', { class: 'dialog-actions' }, player.seek && button({ label: t('Go there in the video'), icon: 'play', onClick: () => { player.seek?.(line[0] / 1000); dialog.close(); } }), save)] });
    dialog.body.classList.add('fill');
    field.focus();
  };
  /** @param {Shown} shown */
  const lines = shown => {
    life.abort();
    life = new AbortController();
    const list = h('div', { class: 'folder-list short' });
    const rows = growingList({
      signal: life.signal, list, empty: () => h('p', { class: 'soft' }, t('No one speaks in this video.')),
      load: async from => ({ items: shown.lines.slice(from, from + PAGE), total: shown.lines.length }),
      draw: line => h('button', { type: 'button', class: 'folder', on: { click: () => { void correct(shown.lines.indexOf(line), line); } } }, h('span', { class: 'grow stack stack-none' }, h('span', { class: 'soft small' }, clock(line[0])), h('span', { class: 'any-name', dir: 'auto', lang: shown.language || null }, line[2]))),
    });
    void rows.start();
    const box = h('details', { open: linesOpen, on: { toggle: () => { linesOpen = /** @type {HTMLDetailsElement} */ (box).open; } } }, h('summary', { data: { do: 'lines' } }, many(shown.lines.length, '{n} line', '{n} lines')), h('p', { class: 'soft small' }, t('Choose a line to correct it.')), rows.element);
    return box;
  };
  let linesOpen = false;

  /** @param {Shown} shown */
  const more = async shown => {
    const { track } = shown;
    /** @param {string} form */
    const text = async form => /** @type {{ text: string }} */ (await host.api('subtitles/file', { id: item, track, form })).text;
    const stem = `${name.replace(/\.[^.]*$/, '')}${shown.language ? `.${shown.language}` : ''}`;
    const chosen = await choose(trackName(shown), [
      { value: 'srt', label: t('Save as a file (SRT)'), icon: 'download' }, { value: 'vtt', label: t('Save as a file (VTT)'), icon: 'download' }, { value: 'txt', label: t('Copy the text'), icon: 'copy' },
      { value: 'lock', label: shown.locked ? t('Unlock') : t('Lock'), icon: 'lock', note: shown.locked ? undefined : t('Then only you can change them.') },
      ...(shown.locked ? [] : [{ value: 'again', label: t('Write them again'), icon: 'rotate-ccw' }]),
      { value: 'remove', label: t('Remove these subtitles'), icon: 'trash', danger: true }]);
    if (chosen === 'txt') void copyText(await text('txt'));
    else if (chosen === 'srt' || chosen === 'vtt') await host.shareFile({ name: `${stem}.${chosen}`, kind: 'subtitle', content: new Blob([await text(chosen)], { type: 'text/plain' }) });
    else if (chosen === 'lock') { about = await host.api('subtitles/lock', { id: item, track, locked: !shown.locked }); drawAgain('more'); }
    else if (chosen === 'again') await make(!!track);
    else if (chosen === 'remove' && await ask({ title: t('Remove these subtitles?'), text: t('Files next to the video stay.'), confirm: t('Remove') })) {
      about = await host.api('subtitles/remove', { id: item, track });
      player.withdraw?.(idOf(track));
      drawAgain('make');
    }
  };
  const saveBeside = async () => {
    const { name: saved } = await host.api('subtitles/beside', { id: item, track: about.shown?.track || '', form: 'srt' });
    toast(t`Saved as “${saved}”, next to the video.`);
    await load();
  };

  const draw = () => {
    const { tracks, shown, beside } = about;
    if (job) {
      sayHow();
      fill(body, said, h('div', {}, act('stop', { label: t('Stop'), icon: 'x', onClick: () => { if (job) void stopJob(job); } })));
      return;
    }
    const heard = tracks.some(one => !one.track);
    fill(body,
      !shown && h('p', { class: 'soft' }, t('Veil can listen to this video and write its subtitles.')),
      tracks.length > 1 && choiceField({ label: t('Language of the subtitles'), value: shown?.track || '', options: tracks.map(one => /** @type {[string, string]} */ ([one.track, trackName(one)])), onChange: track => { void attempt(async () => { await load(track); draw(); show(true); }); } }),
      shown && h('p', { class: 'soft small' }, tracks.length === 1 && `${trackName(shown)}. `, shown.locked ? t('Locked. Only you can change them.') : shown.track ? t`Translated by “${shown.model}”. It can be wrong.` : t`Written by the model “${shown.model}”. It can be wrong.`),
      shown && lines(shown),
      h('div', { class: 'row' },
        !heard && act('make', { label: t('Make subtitles'), icon: 'captions', kind: shown ? undefined : 'primary', onClick: () => { void attempt(() => make(false)); } }),
        (!!tracks.some(one => one.count) || beside.length > 0) && act('translate', { label: t('Translate'), icon: 'languages', onClick: () => { void attempt(() => make(true)); } }),
        !!shown?.count && act('beside', { label: t('Save next to the video'), icon: 'folder-down', onClick: () => { void attempt(saveBeside); } }),
        shown && act('more', { label: t('More'), icon: 'ellipsis', onClick: () => { void attempt(() => more(shown)); } })));
  };

  signal?.addEventListener('abort', () => { unfollow(); life.abort(); });
  fill(body, h('p', { class: 'soft small' }, t('Loading …')));
  void load('').then(draw, error => fill(body, h('p', { class: 'soft small' }, explain(error))));
  if (automatic) void host.api('subtitles/options').then(({ auto }) => fill(always, switchField({ label: t('Make subtitles for every video that I open'), help: t('Only if it has none, and while the computer has time.'), checked: auto, onChange: on => { void attempt(() => host.api('subtitles/options', { auto: on })); } }).element), () => {});
  return element;
}
