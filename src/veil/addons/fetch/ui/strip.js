/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The strip at the top: how fast everything is together, how long it takes, and what stops or limits all downloads.
// Nothing here has a clock of its own. It is drawn when the server tells something, and that is silent while nothing loads.

import { many, t } from '../../kit/i18n.js';
import { duration, say } from './parts.js';
import { speeds } from './speeds.js';

/** @typedef {import('./parts.js').State} State */

const WIDE = 300;
const TALL = 60;
const LEAST = 30; // A curve that just began only takes a part of the width.

/** The curve through the middle of every two speeds, which has no corners. @param {number[]} history @param {number} top */
export function curve(history, top) {
  const step = WIDE / (Math.max(LEAST, history.length) - 1);
  const points = history.map((speed, index) => [WIDE - (history.length - 1 - index) * step, TALL - 2 - (TALL - 6) * (top ? speed / top : 0)]);
  let path = `M${points[0].map(value => value.toFixed(1)).join(' ')}`;
  for (let index = 1; index < points.length; index += 1) {
    const [x, y] = points[index - 1], [nextX, nextY] = points[index];
    path += `Q${x.toFixed(1)} ${y.toFixed(1)} ${((x + nextX) / 2).toFixed(1)} ${((y + nextY) / 2).toFixed(1)}`;
  }
  return { line: `${path}L${WIDE} ${points[points.length - 1][1].toFixed(1)}`, start: points[0][0] };
}

/** @param {import('./parts.js').Host} host @param {(path: string, data: Record<string, unknown>) => Promise<unknown>} change */
export function createStrip(host, change) {
  const { h, svg, button, icon, sizeText } = host;
  const { speedText, askSpeed } = speeds(host);
  let limit = 0;
  const pace = h('strong', { class: 'fetch-pace' });
  const words = h('p', { class: 'soft small' });
  const peak = h('span', { class: 'soft small' });
  const line = svg('path', { class: 'fetch-line', 'vector-effect': 'non-scaling-stroke' });
  const area = svg('path', { class: 'fetch-area' });
  const drawing = svg('svg', { class: 'fetch-curve', viewBox: `0 0 ${WIDE} ${TALL}`, preserveAspectRatio: 'none', 'aria-hidden': 'true' });
  drawing.append(area, line);
  const chart = h('div', { class: 'fetch-chart' }, drawing, peak);
  const hold = button({ label: t('Pause all'), icon: 'pause', onClick: () => { void change('pause', {}); } });
  const go = button({ label: t('Resume all'), icon: 'play', onClick: () => { void change('resume', {}); } });
  const cap = h('strong');
  const speed = h('button', { type: 'button', class: 'pill fetch-pill', on: { click: async () => { const next = await askSpeed(t('Highest speed of all downloads together'), limit); if (next !== undefined) await change('limit', { speed: next }); } } },
    icon('gauge'), h('span', { class: 'soft small' }, t('Speed limit')), ' ', cap);
  const element = h('section', { class: 'card fetch-strip', 'aria-label': t('All downloads together') }, h('div', { class: 'fetch-now' }, pace, words), chart, h('div', { class: 'row fetch-controls' }, hold, go, speed));

  return {
    element,
    /** @param {State} state */
    draw: state => {
      const all = state.packages.flatMap(group => group.items);
      const waiting = all.filter(item => item.state === 'waiting');
      const active = waiting.filter(item => state.now[item.id]);
      const now = active.reduce((sum, item) => sum + state.now[item.id].speed, 0);
      const left = waiting.reduce((sum, item) => sum + Math.max(0, (state.now[item.id]?.size ?? item.size) - (state.now[item.id]?.loaded ?? item.loaded)), 0);
      limit = state.speed;
      say(pace, active.length ? t`${sizeText(now)} per second` : waiting.length ? t('Starting') : t('Nothing is loading'));
      say(words, [active.length ? t`${active.length} active` : '', all.length ? many(all.length, '{n} file on the list', '{n} files on the list') : t('The list is empty'), now && left && t`${duration(left / now)} left`].filter(Boolean).join(' · '));
      say(cap, speedText(state.speed));
      const history = active.length && state.history || [];
      chart.hidden = history.length < 2;
      if (!chart.hidden) {
        const { line: path, start } = curve(history, Math.max(...history));
        line.setAttribute('d', path);
        area.setAttribute('d', `${path}V${TALL}H${start.toFixed(1)}Z`);
        say(peak, t`Fastest: ${sizeText(state.peak || 0)} per second`);
      }
      const had = document.activeElement;
      hold.hidden = !waiting.length;
      go.hidden = !all.some(item => item.state === 'paused');
      if (had instanceof HTMLElement && element.contains(had) && had.hidden) host.focusElement(hold.hidden ? go.hidden ? speed : go : hold);
    },
  };
}
