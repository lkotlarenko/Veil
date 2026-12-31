/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tries the settings with parts of one video, and shows how much of the picture is lost.

import { number, t, woven } from '../../kit/i18n.js';
import { FORMATS } from './settings.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('../../../web/static/kit/events.js').Job} Job
 * @typedef {import('../../../web/static/components/send-to.js').InputFile} InputFile
 * @typedef {{ name: string, metric: 'vmaf' | 'ssim', mean: number, lowest: number, fifth: number, psnr: number, score: number, score_lowest: number, rating: string,
 *   before: number, after: number, exact: boolean, speed: number, codec: string, graphics: boolean, quality: number, target: number, size: number[], note: string,
 *   advice: { kind: 'poor' | 'useless' | 'wasteful' | 'good', better: { quality?: number, target?: number, short_side?: number } }, pictures: { kind: string, at: number }[] }} Report
 */

/** @type {Record<string, [string, string, string]>} the words, the colour and the icon of each rating */
const RATINGS = {
  transparent: [t('Same as original'), 'good', 'circle-check'],
  excellent: [t('Excellent'), 'good', 'circle-check'],
  good: [t('Good'), 'good', 'circle-check'],
  noticeable: [t('Visible loss'), 'fair', 'info'],
  poor: [t('Poor'), 'poor', 'triangle-exclamation-point'],
};
const RADIUS = 80;
const ARC = Math.PI * RADIUS;

/**
 * ``start`` compresses all files with the present settings.
 * @param {Host} host
 * @param {{ settings: ReturnType<typeof import('./settings.js').createSettings>, start: () => Promise<void> }} options
 */
export function createCheck(host, { settings, start }) {
  const { h, svg, fill, button, icon, switchField, sizeText, clockText } = host;
  /** @type {InputFile[]} */
  let films = [];
  /** @type {Record<string, unknown> | string} */
  let values = '';
  let chosen = '';
  let checked = ''; // The settings and the video of the result that is shown.
  let running = false;

  const other = button({ label: t('Choose another video'), icon: 'film', onClick: () => { void pick(); } });
  const which = h('p', { class: 'cut' });
  const full = switchField({ label: t('Check the whole video'), help: t('More exact, but it takes as long as compressing the video. Otherwise, Veil looks at three short parts.'), checked: false });
  const begin = button({ label: t('Check quality'), icon: 'gauge', onClick: () => { void check(); } });
  const old = h('p', { class: 'soft', role: 'status' });
  const result = h('div', { class: 'stack fill' });
  const element = h('section', { class: 'card stack fill', hidden: true }, h('h2', {}, t('Check the quality first')),
    h('p', { class: 'soft' }, t('Veil compresses short parts of a video with your settings and compares every picture with the original. Nothing is saved.')),
    h('div', { class: 'row' }, which, other), full.element, h('div', {}, begin), old, result);

  const film = () => films.find(file => file.ref === chosen) || films[0];
  const present = () => JSON.stringify([film()?.ref, values]);
  const look = () => {
    element.hidden = !films.length && !result.firstChild; // A check may have been started earlier.
    const file = film();
    if (file) fill(which, films.length > 1 ? woven(t('Video to check: {0}'), h('strong', { class: 'private' }, file.name)) : h('strong', { class: 'private' }, file.name));
    else fill(which);
    other.hidden = films.length < 2;
    begin.disabled = running || typeof values === 'string';
    const stale = !!checked && !running && checked !== present();
    fill(old, stale ? t('You changed something since this check. Check again to see the difference.') : '');
    result.classList.toggle('stale', stale);
  };

  async function pick() {
    const next = await host.choose(t('Which video?'), films.map((file, index) => ({ value: file.ref, label: file.name, note: index ? sizeText(file.size) : t`${sizeText(file.size)}, the first one` })), film()?.ref);
    if (next !== undefined) { chosen = next; look(); }
  }

  async function check() {
    const file = film();
    if (!file || typeof values === 'string') return;
    checked = present();
    running = true;
    look();
    try {
      const { job } = await host.api('check', { file: file.ref, full: full.input.checked, ...values });
      follow(job);
    } catch (error) {
      running = false;
      checked = '';
      look();
      fill(result, h('p', { class: 'problem', role: 'alert' }, host.explain(error)));
    }
  }

  /** @param {Job} job */
  function follow(job) {
    running = true;
    const card = host.jobCard(job, done => {
      running = false;
      if (done.state !== 'succeeded') { checked = ''; look(); return host.jobProblem(done, { label: t('Back'), run: () => { fill(result); host.focusElement(begin); } }); }
      look();
      return report(done);
    });
    card.element.classList.add('check-card');
    fill(result, card.element);
    look();
  }

  /** Half a circle that is filled up to the score. @param {Report} found */
  function gauge({ metric, mean, score, rating }) {
    const [words, tone, sign] = RATINGS[rating];
    const path = `M 20 100 A ${RADIUS} ${RADIUS} 0 0 1 180 100`;
    const shown = metric === 'vmaf' ? number(mean, { maximumFractionDigits: 1 }) : number(mean, { minimumFractionDigits: 3, maximumFractionDigits: 3 });
    const picture = svg('svg', { viewBox: '0 0 200 112', 'aria-hidden': 'true' });
    picture.append(svg('path', { d: path, class: 'check-track' }), svg('path', { d: path, class: 'check-value', 'stroke-dasharray': `${(ARC * score) / 100} ${ARC}` }));
    return h('div', { class: 'check-gauge', data: { tone } }, picture,
      h('p', { class: 'check-score' }, h('strong', {}, shown), h('span', { class: 'soft small' }, metric === 'vmaf' ? t('of 100') : 'SSIM')),
      h('p', { class: 'check-rating' }, icon(sign), h('strong', {}, words)));
  }

  /** @param {Report} found */
  function facts({ metric, lowest, fifth, psnr, before, after, exact, speed, codec, graphics, size, quality, target }) {
    const digits = metric === 'vmaf' ? 1 : 3;
    const share = Math.round((after / before - 1) * 100);
    const sizes = `${sizeText(before)} → ${exact ? '' : '≈ '}${sizeText(after)} (${share > 0 ? '+' : ''}${number(share)} %)`;
    /** @type {[string, string][]} */
    const rows = [
      [t('Size'), sizes],
      [t('Worst moment'), number(lowest, { maximumFractionDigits: digits })],
      [t('95 of 100 pictures reach'), number(fifth, { maximumFractionDigits: digits })],
      [t('Speed'), t`${number(speed, { maximumSignificantDigits: 2 })} × as fast as the video plays`],
      [t('Format'), [FORMATS.find(([id]) => id === codec)?.[1], size.join(' × '), graphics ? t('graphics card') : t('processor'), quality ? settings.describe(quality, codec) : `${target} MB`].filter(Boolean).join(', ')],
      [t('Measured with'), metric === 'vmaf' ? 'VMAF' : t`SSIM and PSNR (${number(psnr, { maximumFractionDigits: 1 })} dB), because this FFmpeg has no VMAF`],
    ];
    return h('dl', { class: 'check-facts' }, rows.map(([name, value]) => h('div', {}, h('dt', { class: 'soft small' }, name), h('dd', {}, value))));
  }

  /** @param {Report} found */
  function advice({ advice: { kind, better }, codec }) {
    const improved = better.quality ? settings.describe(better.quality, codec) : better.target ? `${better.target} MB` : better.short_side ? `${better.short_side}p` : '';
    const words = {
      poor: improved ? t`This loses too much of the picture. Better settings for this video: ${improved}.` : t('This loses too much of the picture. A smaller file is not possible without that.'),
      useless: improved ? t`This saves almost nothing, so it would only cost time. Keep the original, or try this: ${improved}.` : t('This saves almost nothing, so it would only cost time. Keep the original.'),
      wasteful: improved ? t`This looks better than anyone can see. The file can be smaller: ${improved}.` : t('Looks great. You can start.'),
      good: t('Looks great. You can start.'),
    }[kind];
    const sign = kind === 'good' ? 'circle-check' : kind === 'poor' ? 'triangle-exclamation-point' : 'info';
    const use = improved && button({ label: t('Use recommended settings'), icon: 'check', kind: 'primary', onClick: () => { settings.improve(better); host.focusElement(begin); } });
    return h('div', { class: 'stack fill' }, h('p', { class: 'check-advice', role: 'status' }, icon(sign), h('span', {}, words)),
      h('div', { class: 'row' }, use, button({ label: kind === 'good' ? t('Compress with these settings') : t('Keep my settings and compress anyway'), icon: 'shrink', kind: use ? '' : 'primary', onClick: () => { void start(); } })));
  }

  /** The original and the result of the same moment, with a line between them. @param {Job} job */
  function comparison(job) {
    /** @type {Report} */
    const { pictures } = /** @type {any} */ (job.result);
    const before = h('img', { alt: '', class: 'private' });
    const after = h('img', { alt: t('The same moment before and after compressing'), class: 'private' });
    const area = h('div', { class: 'check-pictures' }, after, before);
    const split = host.createSplit({ area, picture: before });
    area.append(split.element);
    before.addEventListener('load', () => { area.style.aspectRatio = `${before.naturalWidth} / ${before.naturalHeight}`; split.show(true); });
    new ResizeObserver(() => split.draw()).observe(area);
    const show = (/** @type {number} */ index) => {
      before.src = `/api/jobs/${job.id}/file/${index * 2}`;
      after.src = `/api/jobs/${job.id}/file/${index * 2 + 1}`;
    };
    show(0);
    /** @type {[string, string][]} */
    const moments = pictures.map(({ kind, at }, index) => [String(index), kind === 'worst' ? t`Worst moment (${clockText(at)})` : t`Usual moment (${clockText(at)})`]);
    return h('div', { class: 'stack fill' }, moments.length > 1 && host.choiceField({ label: t('Moment'), options: moments, value: '0', onChange: value => show(Number(value)) }), area, h('p', { class: 'soft small' }, t('Move the line to compare. The original is on the left.')));
  }

  /** @param {Job} job */
  function report(job) {
    /** @type {Report} */
    const found = /** @type {any} */ (job.result);
    return [h('h3', { class: 'private cut' }, found.name), h('div', { class: 'check-top' }, gauge(found), facts(found)), found.note && h('p', { class: 'soft' }, found.note), advice(found), comparison(job)];
  }

  return {
    element,
    /** @param {InputFile[]} files @param {Record<string, unknown> | string} now */
    update: (files, now) => { films = files.filter(file => file.kind === 'video'); values = now; look(); },
    show: () => { const job = host.runningJob('check'); if (job && !result.firstChild) follow(job); },
  };
}
