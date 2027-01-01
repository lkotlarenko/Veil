/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// A grid of any length. Only the tiles near the visible part exist.

import { onAction } from '../input/actions.js';
import { h, icon } from './dom.js';
import { playFilm } from './grid-film.js';
import { t } from './i18n.js';
import { dragToMove } from './order.js';

/** @type {Record<string, string>} */
export const KIND_ICONS = { image: 'image', video: 'film', audio: 'file-music', book: 'book-open', folder: 'folder' };

/** @typedef {{ name: string, thumb?: string, kind: string, saved?: boolean, selected?: boolean, note?: string, noteLabel?: string, turn?: number, thumbs?: string[], length?: string, mark?: string, markLabel?: string, moving?: string, film?: string, about?: string }} Tile ``selected`` is only given while files are being selected.
 * ``note`` is a short text on the picture, and ``noteLabel`` what a screen reader says instead. ``turn`` is how far the picture is turned, in degrees.
 * ``thumbs`` are up to four pictures side by side, for something that holds others. ``mark`` is a short word such as “GIF” in the corner.
 * ``length`` is how long a video lasts. ``moving`` is a picture that moves. It is shown instead of ``thumb`` while somebody points at the tile or has the focus on it.
 * ``film`` is a short video for the same purpose. ``about`` is a second, quiet line below the name of a card. */

const GAP = 6;
/** A finger has to rest this long on a tile, in milliseconds, and may not move further than that, in pixels. */
const HOLD = 450;
const STILL = 12;
/** Rows that are kept ready above and below. */
const EXTRA_ROWS = 2;
/** More pictures at once would block other requests of the page. */
const PARALLEL = 4;
/** Milliseconds that somebody has to stay on a tile before its picture moves. */
const STAY = 350;

/**
 * ``ratio`` is the height of a picture for a width of 1. With ``titled``, the names stand below the pictures.
 * ``film`` is asked about the sound of films on tiles.
 * With ``moved``, a mouse can drag a tile to another place. Offer buttons for that too.
 * @param {{ label: string, ratio?: number, titled?: boolean, prompts?: string, tile: (index: number) => Tile, open: (index: number) => void, extra?: (index: number) => void, need?: (last: number, first: number) => void, moved?: (from: number, to: number) => void, film?: import('./grid-film.js').FilmSound, signal?: AbortSignal }} options ``signal`` ends it
 */
export function createGrid({ label, ratio = 1, titled = false, prompts = 'grid', tile, open, extra, need, moved, film: films, signal }) {
  const element = h('div', { class: 'grid', role: 'group', 'aria-label': label, data: { prompts } });
  /** @type {Map<number, HTMLButtonElement>} */
  const shown = new Map();
  /** @type {Set<HTMLImageElement>} */
  const loading = new Set();
  let count = 0;
  let active = 0;
  let columns = 1;
  let size = 0;
  let height = 0;
  let frame = 0;
  let gap = GAP;
  /** Cards with a wide picture, the name and a second line. */
  let wide = false;

  const loadMore = () => {
    const images = [...shown.entries()].sort((a, b) => a[0] - b[0]).flatMap(([, button]) => [...button.querySelectorAll('img')].filter(image => !image.classList.contains('moving')).map(image => ({ button, image })));
    for (const { button, image } of images) {
      if (loading.size >= PARALLEL) return;
      const { src } = image.dataset;
      if (!src) continue;
      delete image.dataset.src;
      loading.add(image);
      const done = (/** @type {boolean} */ good) => {
        loading.delete(image);
        if (good) { image.classList.toggle('tall', wide && image.naturalHeight > image.naturalWidth); image.classList.add('ready'); button.classList.add('loaded'); } else image.remove();
        loadMore();
      };
      image.onload = () => done(true);
      image.onerror = () => done(false);
      image.src = src;
    }
  };

  /** @param {number} index */
  const create = index => {
    const { name, thumb, kind, saved, selected, note, noteLabel, turn, thumbs = [], length = '', mark, markLabel, moving, film, about } = tile(index);
    const source = film || moving;
    const picture = (/** @type {string} */ src) => h('img', { class: 'private', alt: '', decoding: 'async', draggable: false, data: { src } });
    const button = h('button', { type: 'button', class: `tile ${titled ? 'titled' : ''} ${wide ? 'wide' : ''}`, tabIndex: index === active ? 0 : -1, 'aria-label': `${name}${mark ? `, ${markLabel || mark}` : ''}${saved ? `, ${t('saved')}` : ''}${noteLabel ? `, ${noteLabel}` : ''}${length ? `, ${length}` : ''}`, 'aria-pressed': selected, data: { index }, on: {
      click: (/** @type {Event} */ event) => { if (held) { held = false; event.preventDefault(); return; } setActive(index); rest(); open(index); },
      focus: () => { setActive(index); if (source && !selected && !touched) move(button, source, !!film); },
      blur: () => rest(button),
      pointerenter: (/** @type {PointerEvent} */ event) => { if (source && !selected && event.pointerType === 'mouse') move(button, source, !!film); },
      pointerleave: (/** @type {PointerEvent} */ event) => { if (event.pointerType === 'mouse' && !mover?.film?.has(event.relatedTarget) && (film || document.activeElement !== button)) rest(button); },
      pointerdown: (/** @type {PointerEvent} */ event) => { touched = event.pointerType === 'touch'; held = false; again = ''; if (film && !selected && touched) hold(event, index, film); },
      contextmenu: (/** @type {Event} */ event) => { if (film && touched) { event.preventDefault(); return; } if (extra) { event.preventDefault(); extra(index); } },
    } }, h('span', { class: 'kind' }, icon(KIND_ICONS[kind] || 'image', 'icon-large')),
    thumb && picture(thumb),
    thumbs.length > 0 && h('span', { class: 'mosaic' }, thumbs.map(picture)),
    h('span', { class: `name ${titled ? '' : 'cut'}` }, name),
    wide && about && h('span', { class: 'about cut' }, about),
    note && h('span', { class: 'note' }, note),
    selected && h('span', { class: 'chosen' }, icon('circle-check')),
    h('span', { class: 'badges' }, mark && h('span', { class: 'badge mark' }, mark), saved && h('span', { class: 'badge' }, icon('star', 'icon-filled'))));
    if (kind === 'video') button.append(h('span', { class: 'play' }, icon('play', 'icon-filled')), ...(length ? [h('span', { class: 'length' }, length)] : []));
    if (turn) button.querySelector('img')?.style.setProperty('rotate', `${turn}deg`);
    if (moved) button.draggable = true;
    place(button, index);
    shown.set(index, button);
    element.append(button);
    if (film && film === again) { again = ''; move(button, film, true, 0); }
    return button;
  };

  // --- One picture at a time can move ---

  /** @type {{ button: HTMLElement, source: string, timer: number, image?: HTMLElement, film?: ReturnType<typeof playFilm> } | null} */
  let mover = null;
  /** @param {HTMLElement} [button] only if this one moves */
  const rest = button => {
    if (!mover || (button && mover.button !== button)) return;
    clearTimeout(mover.timer);
    mover.image?.remove();
    mover.film?.stop();
    mover = null;
  };
  /** @param {HTMLElement} button @param {string} source @param {boolean} isFilm @param {number} [stay] */
  const move = (button, source, isFilm, stay = STAY) => {
    const { motion, blur } = document.documentElement.dataset;
    if (mover?.button === button || motion === 'less' || (isFilm && blur === 'on')) return;
    rest();
    const mine = { button, source, image: /** @type {HTMLElement | undefined} */ (undefined), film: /** @type {ReturnType<typeof playFilm> | undefined} */ (undefined), timer: window.setTimeout(() => {
      if (isFilm) {
        mine.film = playFilm(button, source, films || { sound: () => false, muted: () => true, mute: () => {} }, event => { if (event.pointerType === 'mouse') rest(button); });
        return;
      }
      // The still picture stays below, so nothing flickers and nothing is missing if this one cannot be made.
      const image = h('img', { class: 'private moving', alt: '', draggable: false, on: { load: () => image.classList.add('ready'), error: () => image.remove() } });
      mine.image = image;
      image.src = source;
      button.querySelector('.name')?.before(image);
    }, stay) };
    mover = mine;
  };
  /** Whether the last press came from a finger, and whether it was held. Then it opens nothing. */
  let touched = false;
  let held = false;
  /** The film below a finger whose tile was drawn again. A mouse points at the new tile by itself, and a finger that rests does not. */
  let again = '';
  /** @param {PointerEvent} event @param {number} index @param {string} film */
  const hold = ({ clientX, clientY }, index, film) => {
    const life = new AbortController();
    const end = () => { clearTimeout(timer); life.abort(); };
    // The tile may have been drawn again in the meantime.
    const timer = setTimeout(() => { end(); held = true; const button = shown.get(index); if (button && tile(index).film === film) move(button, film, true, 0); else again = film; }, HOLD);
    for (const kind of ['pointerup', 'pointercancel']) addEventListener(kind, end, { signal: life.signal });
    addEventListener('pointermove', event => { if (Math.hypot(event.clientX - clientX, event.clientY - clientY) > STILL) end(); }, { signal: life.signal });
    addEventListener('pointerdown', next => { if (mover && !mover.button.contains(/** @type {Node} */ (next.target)) && !mover.film?.has(next.target)) rest(); }, { once: true, capture: true });
  };

  /** @param {HTMLElement} button @param {number} index */
  const place = (button, index) => {
    button.style.width = `${size}px`;
    button.style.height = `${height}px`;
    button.style.transform = `translate(${(index % columns) * (size + gap)}px, ${Math.floor(index / columns) * (height + gap)}px)`;
  };

  /** @param {number} index */
  const remove = index => {
    const button = shown.get(index);
    if (touched && mover?.film && mover.button === button) again = mover.source;
    rest(button);
    for (const image of button?.querySelectorAll('img') || []) { image.onload = image.onerror = null; image.removeAttribute('src'); loading.delete(image); }
    button?.remove();
    shown.delete(index);
  };

  /** @param {number} index */
  const setActive = index => {
    const old = shown.get(active);
    if (old) old.tabIndex = -1;
    active = index;
    const button = shown.get(index);
    if (button) button.tabIndex = 0;
  };

  const draw = () => {
    frame = 0;
    if (!element.isConnected || !element.clientWidth) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const style = getComputedStyle(element);
    const wish = parseFloat(style.getPropertyValue('--tile')) * rem;
    const nextColumns = Math.max(Number(style.getPropertyValue('--columns-least')) || 2, Math.floor((element.clientWidth + gap) / (wish + gap)));
    const nextSize = Math.floor((element.clientWidth - (nextColumns - 1) * gap) / nextColumns);
    const nextHeight = Math.round(nextSize * ratio) + (titled ? Math.round(parseFloat(style.getPropertyValue('--caption')) * rem) : 0);
    if (nextColumns !== columns || nextSize !== size || nextHeight !== height) {
      columns = nextColumns;
      size = nextSize;
      height = nextHeight;
      for (const [index, button] of shown) place(button, index);
    }
    const step = height + gap;
    element.style.height = `${Math.max(0, Math.ceil(count / columns) * step - gap)}px`;
    const { top } = element.getBoundingClientRect();
    const firstRow = Math.max(0, Math.floor(-top / step) - EXTRA_ROWS);
    const lastRow = Math.ceil((innerHeight - top) / step) + EXTRA_ROWS;
    const first = firstRow * columns;
    const last = Math.min(count, lastRow * columns) - 1;
    for (const index of shown.keys()) {
      // The focused tile stays, so that the focus is not lost while scrolling.
      if ((index < first || index > last) && (index >= count || shown.get(index) !== document.activeElement)) { remove(index); again = ''; }
    }
    for (let index = first; index <= last; index += 1) if (!shown.has(index)) create(index);
    if (!shown.has(active) && shown.size) setActive(Math.min(...[...shown.keys()].filter(index => index >= Math.ceil(-top / step) * columns), last));
    loadMore();
    if (count) need?.(lastRow * columns, first);
  };
  const later = () => { frame ||= requestAnimationFrame(draw); };

  /** @param {number} index */
  const focus = index => {
    if (index < 0 || index >= count) return;
    const step = height + gap;
    const button = shown.get(index) || create(index);
    setActive(index);
    button.focus({ preventScroll: true });
    const top = element.getBoundingClientRect().top + Math.floor(index / columns) * step;
    const margin = Math.min(height, Math.max(0, innerHeight - height)) / 2;
    if (top < margin) scrollBy({ top: top - margin });
    else if (top + height > innerHeight - margin) scrollBy({ top: top + height - innerHeight + margin });
    later();
  };

  /** @param {number} index */
  const refresh = index => {
    const old = shown.get(index);
    if (!old) return;
    const focused = old === document.activeElement;
    remove(index);
    const button = create(index);
    loadMore();
    if (focused) button.focus({ preventScroll: true });
  };

  onAction(element, ({ action }) => {
    if (!shown.has(active) || shown.get(active) !== document.activeElement) return false;
    const column = active % columns;
    if (action === 'extra' && extra) { extra(active); return true; }
    let next = -1;
    if (action === 'left' && column > 0) next = active - 1;
    else if (action === 'right' && column < columns - 1) next = active + 1;
    else if (action === 'up') next = active - columns;
    else if (action === 'down') next = Math.floor(active / columns) < Math.floor((count - 1) / columns) ? Math.min(active + columns, count - 1) : -1;
    if (next < 0 || next >= count) return false;
    focus(next);
    return true;
  });
  if (moved) dragToMove(element, moved);
  addEventListener('scroll', later, { passive: true, signal });
  new ResizeObserver(later).observe(element);

  return {
    element, focus,
    /**
     * Say how many items there are. ``reset`` means that all of them are new, ``stay`` that the place is kept.
     * @param {number} next @param {boolean} [reset] @param {boolean} [stay]
     */
    setCount: (next, reset = false, stay = false) => {
      // Somebody who is already in the grid stays there.
      const focused = element.contains(document.activeElement);
      if (reset) { for (const index of [...shown.keys()]) remove(index); active = stay || focused ? Math.min(active, Math.max(0, next - 1)) : 0; }
      count = next;
      if (reset && focused) focus(active);
      for (const index of [...shown.keys()]) if (index >= count) remove(index);
      later();
    },
    /** Draw everything again that is visible. */
    refreshAll: () => { for (const index of [...shown.keys()]) refresh(index); },
    /** Show the tiles in another way. @param {{ ratio: number, titled: boolean, wide: boolean, gap?: number }} shape */
    setShape: shape => {
      ({ ratio, titled, wide } = shape);
      gap = shape.gap ?? GAP;
      element.classList.toggle('wide', wide);
      for (const index of [...shown.keys()]) remove(index);
      later();
    },
    /** What is drawn now, from the top. */
    visible: () => [...shown.keys()].sort((a, b) => a - b),
    /** Nothing moves any more, until somebody points at something again. */
    still: () => rest(),
    /** Switch the sound of the film that plays. */
    turnSound: () => mover?.film?.turn() ?? false,
    /** Draw one tile again. @param {number} index */
    refresh,
    /** Draw tiles again whose content has arrived. @param {number} from @param {number} to */
    refreshRange: (from, to) => { for (const index of [...shown.keys()]) if (index >= from && index < to) refresh(index); },
  };
}
/** @typedef {ReturnType<typeof createGrid>} Grid */
