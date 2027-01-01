/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How much space the moving previews of videos need, before somebody switches them on and afterwards.

import { many, number, t } from '../../kit/i18n.js';

/** @typedef {{ ready: boolean, videos: number, made: number, each: { silent: number, sound: number }, measured: boolean, used: number, limits: Record<string, number>, free: number, full: boolean, job: import('../../kit/events.js').Job | null }} State */

/** @param {number} seconds */
function howLong(seconds) {
  const minutes = Math.ceil(seconds / 60);
  return minutes < 90 ? many(minutes, 'about 1 minute left', 'about {n} minutes left') : many(Math.round(minutes / 60), 'about 1 hour left', 'about {n} hours left');
}

/** @param {import('../../../web/static/shell/settings-extra.js').SettingsKit} kit @returns {import('../../../web/static/kit/form.js').Extra} */
export default function part({ h, fill, button, api, ask, explain, toast, sizeText, onWork }) {
  /** @type {State | null} */
  let state = null;
  /** @type {Record<string, any>} */
  let chosen = {};
  /** When the work on the screen began, and how much was there. @type {{ id: string, at: number, done: number } | null} */
  let began = null;
  const body = h('div', { class: 'stack stack-tight fill' });
  const progress = h('div', { class: 'stack stack-tight fill', role: 'status' });
  const clear = button({ label: t('Delete these previews'), icon: 'trash', onClick: async () => {
    if (!await ask({ title: t('Delete all moving previews?'), text: t('Your videos stay as they are. The previews are made again when they are needed.'), confirm: t('Delete previews') })) return;
    try { state = await api('overviews/clear', {}); draw(); toast(t('The previews are deleted.')); } catch (error) { toast(explain(error), { problem: true }); }
  } });
  const element = h('section', { class: 'card stack fill', 'aria-label': t('Space for moving previews') }, h('h3', {}, t('Space for moving previews')), body, progress, h('div', {}, clear));

  const draw = () => {
    if (!state) return;
    const { videos, each, limits, used, free, measured, ready, made } = state;
    const need = videos * (chosen.overview_sound ? each.sound : each.silent);
    const limit = limits[chosen.overview_space] || 0;
    const line = (/** @type {string} */ name, /** @type {string} */ value) => h('div', { class: 'row row-apart' }, h('span', { class: 'soft' }, name), h('span', {}, value));
    fill(body,
      h('p', {}, !videos ? t('There are no videos in your Gallery yet.')
        : chosen.overview_sound ? t`For ${many(videos, '{n} video', '{n} videos')}, about ${sizeText(need)} with sound. Without sound, it would be about ${sizeText(videos * each.silent)}.`
          : t`For ${many(videos, '{n} video', '{n} videos')}, about ${sizeText(need)} without sound. With sound, it would be about ${sizeText(videos * each.sound)}.`),
      limit > 0 && need > limit && h('p', {}, t`Your limit of ${chosen.overview_space} is enough for about ${number(Math.floor(limit / (chosen.overview_sound ? each.sound : each.silent)))} of them. The others are made again when you need them.`),
      limit === 0 && need > free - 1e9 && videos > 0 && h('p', {}, t('This is more than the drive has room for. Veil stops before the last free gigabyte.')),
      !ready && h('p', {}, t('Videos need FFmpeg. You can set it up with one click under Media tools, or as soon as you open a video.')),
      line(t('Used now'), sizeText(used)), line(t('Limit'), limit ? sizeText(limit) : t('No limit')), line(t('Free on this drive'), sizeText(free)),
      h('p', { class: 'soft small' }, measured ? t('This is calculated from your own previews.') : t('This is an estimate. It gets more exact as soon as you have 15 previews.')));
    clear.hidden = !used;
    drawWork(state.job, made);
  };

  /** @param {import('../../kit/events.js').Job | null} job @param {number} made */
  const drawWork = (job, made) => {
    const all = state?.videos || 0;
    if (!job || !all || !chosen.overviews) {
      fill(progress, !!chosen.overviews && all > 0 && h('p', { class: 'soft small' }, t`${number(made)} of ${number(all)} previews are ready.`));
      return;
    }
    if (began?.id !== job.id) began = { id: job.id, at: Date.now(), done: job.done };
    const [done, passed] = [job.done - began.done, (Date.now() - began.at) / 1000];
    const bar = h('progress', { class: 'progress', max: job.total || 1, value: job.done, 'aria-label': t('Moving previews') });
    fill(progress, bar, h('p', { class: 'soft small' }, [t`${number(job.done)} of ${number(job.total)} previews are ready.`, job.patient ? t('Waits until this computer has time.') : done > 4 && howLong((job.total - job.done) * passed / done)].filter(Boolean).join(' ')));
  };

  let asked = false;
  const load = async () => { try { state = await api('overviews'); draw(); } catch (error) { fill(body, h('p', { class: 'problem' }, explain(error))); } };
  let busy = false;
  onWork(element, own => {
    const job = own.find(item => item.kind === 'overviews') || null;
    if (job && state) { busy = true; state.job = job; drawWork(job, job.done); } else if (busy) { busy = false; void load(); }
  });

  return {
    element, after: 'overviews_ahead',
    show: values => {
      // What was saved may have begun some work.
      const saved = chosen.overviews !== undefined && ['overviews', 'overviews_ahead'].some(name => chosen[name] !== values[name]);
      chosen = values;
      if (!asked || saved) { asked = true; void load(); } else draw();
    },
  };
}
