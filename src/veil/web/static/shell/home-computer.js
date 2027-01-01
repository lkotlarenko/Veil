/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How the computer is doing, on the homepage of the owner. It only measures while the homepage is open and visible.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { fill, h, icon } from '../kit/dom.js';
import { many, t } from '../kit/i18n.js';
import { percentText, processorShare } from './measure.js';

/** @typedef {import('./measure.js').Now} Now */

const PAUSE = 3000;

/** @param {HTMLElement} place @param {string} name @returns {() => void} how to stop it */
export function watchComputer(place, name) {
  let timer = 0;
  let over = false;
  let measuring = false;
  /** @type {Now | null} */
  let before = null;
  /** @param {string} label @param {string} text @param {number | null} part @param {boolean} [much] */
  const meter = (label, text, part, much = false) => {
    const bar = h('span', {});
    bar.style.setProperty('--part', String(Math.max(0, Math.min(1, part ?? 0))));
    return h('span', { class: 'glance-meter' }, h('span', {}, h('span', { class: 'soft small' }, label), h('strong', { class: 'small' }, text)), h('span', { class: much ? 'glance-bar much' : 'glance-bar', 'aria-hidden': 'true' }, bar));
  };
  /** @param {Now} now */
  const draw = now => {
    const share = before ? processorShare(before, now) : null;
    before = now;
    const { veil, free, total } = now.memory;
    const { disk, jobs } = now;
    fill(place, h('span', { class: 'glance-head' }, icon('gauge'), h('span', { class: 'soft small grow' }, name), h('span', { class: 'soft small' }, jobs.running ? many(jobs.running, '{n} task is running', '{n} tasks are running') : t('No tasks'))),
      h('span', { class: 'glance-meters' },
        meter(t('Processor'), share === null ? '–' : percentText(share), share === null ? null : share / 100),
        meter(t('Memory of Veil'), veil === null ? t('Not known') : sizeText(veil), veil === null || !total ? null : veil / total),
        free !== null && !!total && meter(t('Memory in use'), percentText((100 * (total - free)) / total), 1 - free / total),
        meter(t('Free on the disk'), sizeText(disk.free), disk.total ? 1 - disk.free / disk.total : null, disk.free < 2 * disk.floor)));
  };
  const measure = async () => {
    clearTimeout(timer);
    if (over || measuring || document.hidden) return;
    measuring = true;
    try { const now = await api('/api/computer/now'); if (!over) draw(now); } catch { /* The next time it works again. */ } finally { measuring = false; }
    // The second look comes soon, because the processor needs two of them.
    if (!over) timer = window.setTimeout(() => { void measure(); }, before && place.querySelector('.glance-meter') && timer ? PAUSE : 700);
  };
  const seen = () => { if (document.hidden) clearTimeout(timer); else { before = null; void measure(); } };
  document.addEventListener('visibilitychange', seen);
  void measure();
  return () => { over = true; clearTimeout(timer); document.removeEventListener('visibilitychange', seen); };
}
