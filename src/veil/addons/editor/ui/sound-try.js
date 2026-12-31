/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Listening to a few seconds as they will be. Veil makes them, because browsers know neither noise nor loudness.

import { t } from '../../kit/i18n.js';
import { lookToSend, needsTrying } from './sound-look.js';

/**
 * ``question`` tells what to make, ``begin`` is called before. ``ask`` starts the job, ``heard`` has its result.
 * @typedef {import('./sound-look.js').Look} Look
 * @param {import('../../../web/static/shell/host.js').Host} host
 * @param {{ ask: string, heard: string, question: () => { parts: Record<string, unknown>[], look: Look, at: number }, begin: () => void }} options
 */
export function createTrying(host, { ask, heard, question, begin }) {
  const { h, button, toast } = host;
  const audio = h('audio', { hidden: true });
  /** @type {'' | 'busy' | 'playing'} */
  let state = '';
  /** @type {() => void} */
  let stopWatching = () => {};
  const show = () => {
    const busy = state === 'busy';
    listen.disabled = busy;
    listen.firstChild?.replaceWith(host.icon(busy ? 'loader-circle' : state ? 'pause' : 'play', busy ? 'spinner' : 'icon-filled'));
    listen.lastChild?.replaceWith(busy ? t('Preparing …') : state ? t('Stop') : t('Preview with all changes'));
  };
  const stop = () => { if (!state) return; stopWatching(); stopWatching = () => {}; state = ''; audio.pause(); audio.removeAttribute('src'); show(); };
  const start = async () => {
    if (state) { stop(); return; }
    begin();
    state = 'busy';
    show();
    try {
      const { look, ...rest } = question();
      const { job } = await host.api(ask, { ...rest, look: lookToSend(look) });
      const leave = host.watchJob(job, news => {
        if (!['succeeded', 'failed', 'cancelled'].includes(news.state)) return;
        leave();
        if (state !== 'busy') return;
        if (news.state !== 'succeeded') { stop(); toast(news.error || t('This could not be prepared.'), { problem: true }); return; }
        state = 'playing';
        show();
        audio.src = host.url(heard, { job: job.id });
        audio.play().catch(() => { stop(); toast(t('Your browser did not start the sound. Press the button again.')); });
      });
      stopWatching = leave;
    } catch (error) { stop(); toast(host.explain(error), { problem: true }); }
  };
  const listen = button({ label: t('Preview with all changes'), icon: 'play', onClick: () => { void start(); } });
  audio.addEventListener('ended', stop);
  return {
    stop,
    element: h('div', { class: 'stack stack-tight ed-listen' }, h('div', {}, listen), h('p', { class: 'soft small' }, t('Noise and loudness are only heard here: 15 seconds from the position on. Everything else is heard at once.')), audio),
    /** Stand out when there is something that can only be heard here. @param {Look} look */
    update: look => { listen.classList.toggle('primary', needsTrying(look)); },
  };
}
