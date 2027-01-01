/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What was found: a list, or a grid of pictures, and who found it.

import { many, t } from '../../kit/i18n.js';
import { dayText, kindName } from './parts.js';

/** @typedef {import('./parts.js').Result} Result */

const LARGE = 1_000_000, SMALL = 160_000; // Pixels of a picture.
/** @type {Record<string, (one: Result) => boolean>} */
const SIZES = { '': () => true, large: one => one.width * one.height >= LARGE, medium: one => one.width * one.height >= SMALL && one.width * one.height < LARGE, small: one => one.width * one.height > 0 && one.width * one.height < SMALL };
/** @type {Record<string, (one: Result) => boolean>} */
const SHAPES = { '': () => true, wide: one => one.width > one.height * 1.1, tall: one => one.height > one.width * 1.1, square: one => one.width > 0 && Math.abs(one.width - one.height) <= 0.1 * Math.max(one.width, one.height) };

/**
 * @param {import('./parts.js').Host} host
 * @param {{ reader: ReturnType<typeof import('./reader.js').createReader>, rule: (site: string, rule: string) => void, more: () => void }} options
 */
export function createResults(host, { reader, rule, more }) {
  const { h, fill, button } = host;
  /** @type {Result[]} */
  let all = [];
  /** @type {Result[]} */
  let pictures = [];
  let kind = 'web';
  let size = '', shape = '', moving = false;

  const list = h('ol', { class: 'seek-list', 'aria-label': t('Results') });
  const grid = host.createGrid({
    label: t('Pictures'),
    tile: index => { const one = pictures[index]; return { name: one.title, kind: 'image', thumb: one.preview ? host.url(`picture/${one.ref}`) : '', note: one.width ? `${one.width} × ${one.height}` : '' }; },
    open: index => { void openPicture(index); },
    extra: index => { void reader.keep(pictures[index], 'pictures'); },
  });
  const filters = h('div', { class: 'row seek-filters' });
  const next = button({ label: t('Show more'), icon: 'chevron-down', onClick: more });
  const foot = h('div', { class: 'row seek-more', hidden: true }, next);
  const element = h('div', { class: 'stack fill' }, filters, list, grid.element, foot);

  const openPicture = (/** @type {number} */ start) => host.openViewer({
    count: () => pictures.length,
    item: index => { const one = pictures[index]; return { name: one.title, sources: [{ url: host.url(`picture/${one.ref}`, { whole: '1' }), kind: 'image' }, { url: host.url(`picture/${one.ref}`), kind: 'image' }], download: host.url(`picture/${one.ref}`, { whole: '1' }), link: one.url }; },
    actions: [
      { label: t('Keep'), icon: 'bookmark', key: 'k', run: index => reader.keep(pictures[index], 'pictures') },
      { label: t('Save or send'), icon: 'share-2', key: 'p', run: index => reader.send(pictures[index], true) },
    ],
    details: index => { const one = pictures[index]; return [h('p', { class: 'any-name' }, one.title), h('p', { class: 'soft small' }, [one.site, one.width && `${one.width} × ${one.height}`].filter(Boolean).join(' · ')), h('div', { class: 'row' }, reader.outside(one.url))]; },
  }, start).then(index => { grid.focus(index); });

  /** @param {Result} one */
  const draw = one => {
    const first = button({ label: t`Show ${one.site} first`, about: one.title, icon: 'arrow-up', iconOnly: true, kind: 'quiet', pressed: one.rule === 'raise', onClick: () => rule(one.site, one.rule === 'raise' ? 'none' : 'raise') });
    const never = button({ label: t`Never show ${one.site} again`, about: one.title, icon: 'ban', iconOnly: true, kind: 'quiet', onClick: () => rule(one.site, 'hide') });
    return h('li', { class: 'seek-result' },
      h('div', { class: 'seek-words' },
        h('a', { class: 'seek-link', href: one.url, target: '_blank', rel: 'noopener noreferrer' },
          h('span', { class: 'seek-site' }, h('span', { class: 'cut' }, one.site), one.moment > 0 && h('span', {}, dayText(one.moment)), one.length && h('span', {}, one.length)),
          h('span', { class: 'seek-title' }, one.title)),
        one.text && h('p', { class: 'seek-text-short' }, one.text),
        h('div', { class: 'seek-foot' },
          h('span', { class: 'soft small seek-by' }, one.engines.join(' · ')),
          button({ label: t('Read here'), about: one.title, icon: 'book-open-text', iconOnly: true, kind: 'quiet', onClick: () => { void reader.read(one); } }),
          button({ label: t('Keep'), about: one.title, icon: 'bookmark', iconOnly: true, kind: 'quiet', onClick: () => { void reader.keep(one, kind); } }),
          button({ label: t('Save or send'), about: one.title, icon: 'share-2', iconOnly: true, kind: 'quiet', onClick: () => { void reader.send(one); } }),
          first, never)),
      one.preview && h('img', { class: kind === 'videos' ? 'seek-thumb seek-wide' : 'seek-thumb', src: host.url(`picture/${one.ref}`), alt: '', loading: 'lazy', decoding: 'async', on: { error: (/** @type {Event} */ event) => /** @type {Element} */ (event.target).remove() } }));
  };

  const drawFilters = () => {
    const sized = all.some(one => one.width > 0);
    const gifs = all.some(one => /\.gif(\?|$)/i.test(one.url) || /\bgif\b/i.test(one.title));
    fill(filters, kind === 'pictures' && sized && [
      host.choiceField({ label: t('Size'), options: [['', t('Any')], ['large', t('Large')], ['medium', t('Medium')], ['small', t('Small')]], value: size, onChange: value => { size = value; show(true); } }),
      host.choiceField({ label: t('Shape'), options: [['', t('Any')], ['wide', t('Wide')], ['tall', t('Tall')], ['square', t('Square')]], value: shape, onChange: value => { shape = value; show(true); } })],
    kind === 'pictures' && gifs && host.switchField({ label: t('Only pictures that move'), checked: moving, onChange: on => { moving = on; show(true); } }).element);
  };
  const show = (reset = false) => {
    pictures = kind === 'pictures' ? all.filter(one => SIZES[size](one) && SHAPES[shape](one) && (!moving || /\.gif(\?|$)/i.test(one.url) || /\bgif\b/i.test(one.title))) : [];
    grid.element.hidden = kind !== 'pictures';
    list.hidden = kind === 'pictures';
    grid.setCount(pictures.length, reset);
  };

  return {
    element, all: () => all,
    clear: () => { all = []; fill(list); fill(filters); foot.hidden = true; show(true); },
    /** @param {Result[]} found @param {string} what @param {boolean} go whether there may be more @param {boolean} first */
    add: (found, what, go, first) => {
      const known = new Set(first ? [] : all.map(one => one.url));
      const fresh = found.filter(one => !known.has(one.url));
      if (first) { if (what !== kind) { size = shape = ''; moving = false; } fill(list); all = []; }
      kind = what;
      all = [...all, ...fresh];
      if (kind !== 'pictures') list.append(...fresh.map(draw));
      if (first) drawFilters();
      show(first);
      foot.hidden = !go || !fresh.length;
      return fresh.length;
    },
    busy: (/** @type {boolean} */ on) => { next.disabled = on; },
    /** Take every result of a website away at once. @param {string} site */
    hide: site => {
      all = all.filter(one => one.site !== site && !one.site.endsWith(`.${site}`));
      fill(list, all.map(draw));
      show();
    },
    /** @param {string} site @param {string} now */
    mark: (site, now) => { all.forEach(one => { if (one.site === site) one.rule = now === 'none' ? null : now; }); const at = [...list.children].findIndex(row => row.contains(document.activeElement)); fill(list, all.map(draw)); if (at >= 0) /** @type {HTMLElement | null} */ (list.children[at]?.querySelector('[aria-pressed]'))?.focus({ preventScroll: true }); },
    focus: () => { const link = list.querySelector('a'); if (kind === 'pictures') grid.focus(0); else if (link) host.focusElement(link); },
  };
}

/** Who was asked, and who did not answer. @param {import('./parts.js').Host} host @param {{ name: string, found: number, problem: string, resting: boolean }[]} engines @param {number} seconds @param {number} count @param {string} kind */
export function askedEngines({ h, icon }, engines, seconds, count, kind) {
  const failed = engines.filter(one => one.problem);
  return h('details', { class: 'seek-engines' }, h('summary', {}, failed.length > 0 && icon('triangle-exclamation-point'), `${many(count, 'One result', '{n} results')} · ${kindName(kind)}${seconds ? ` · ${t`${seconds} s`}` : ''}`, failed.length > 0 && ` · ${many(failed.length, 'One engine did not answer', '{n} engines did not answer')}`),
    h('ul', { class: 'seek-health' }, engines.map(one => h('li', {}, icon(one.problem ? 'circle-alert' : 'circle-check'), h('span', {}, h('strong', {}, one.name), ': ', one.problem || many(one.found, 'One result', '{n} results'))))));
}

/** An answer that Veil knows by itself. @param {import('./parts.js').Host} host @param {{ kind: string, asked: string, value: string, also?: string }} known */
export function instantCard({ h, button, copyText, attempt, toast }, known) {
  const swatch = h('span', { class: 'seek-swatch', 'aria-hidden': 'true' });
  if (known.kind === 'colour') swatch.style.backgroundColor = known.value;
  return h('section', { class: 'card seek-answer', 'aria-label': t('Answer of Veil') }, known.kind === 'colour' && swatch, h('div', { class: 'grow' }, h('p', { class: 'soft small' }, `${known.asked} =`), h('p', { class: 'seek-value' }, known.value), known.also && h('p', { class: 'soft' }, known.also)),
    button({ label: t('Copy'), icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void attempt(async () => { await copyText(known.value); toast(t('Copied.')); }); } }));
}
