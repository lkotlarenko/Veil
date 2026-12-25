/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One page on the screen: its place is there at once, and its picture follows.

import { t } from '../../kit/i18n.js';
import { edgeFor } from './pages.js';

/**
 * @typedef {import('./parts.js').Chapter} Chapter
 * @typedef {{ id: number, work: number, work_title: string, title: string, number: number | null, volume: number | null, page: number, read: boolean, mode: string, chosen_mode: string,
 *   version: string, drawn: boolean, live: boolean, sizes: [number, number][], texts: Record<string, string>, marks: { page: number, note: string }[], previous: Chapter | null, next: Chapter | null }} Book
 * @typedef {{ element: HTMLElement, resize: (width: number, height: number) => void, load: () => void, unload: () => void, at: number, book: Book }} Frame
 */

/** The address of a page. @param {import('./parts.js').Host} host @param {Book} book @param {number} at @param {number} edge */
export const pageUrl = (host, book, at, edge) => host.url(`page/${book.id}`, { at: String(at), edge: String(edge), v: book.version });

/** Pages from the internet come as they are. @param {Book} book @param {number} at @param {number} width @param {boolean} original */
export const wantedEdge = (book, at, width, original) => (book.live ? 0 : edgeFor(book.sizes[at], width * devicePixelRatio, book.drawn, original));

/** @param {import('./parts.js').Host} host @param {Book} book @param {number} at @param {() => boolean} original whether the pictures are wanted as they are @param {(book: Book, at: number, image: HTMLImageElement) => void} measured @returns {Frame} */
export function createFrame(host, book, at, original, measured) {
  const { h, fill, icon, button } = host;
  const text = book.texts[at];
  const element = h('div', { class: `fo-page ${text === undefined ? '' : 'fo-words'}`, dir: text === undefined ? '' : 'auto', data: { page: String(at) } }, text);
  if (text !== undefined) return { element, book, at, load: () => {}, unload: () => {}, resize: width => { element.style.width = `${width}px`; } };
  let width = 0;
  let edge = -1;
  let tries = 0;
  /** @type {HTMLImageElement | null} */
  let shown = null;
  /** @type {HTMLImageElement | null} */
  let coming = null;

  const failed = async () => {
    let text = t('This page cannot be shown.');
    try {
      await host.bytes(`page/${book.id}`, { at: String(at), edge: String(edge), v: `${book.version}-${Date.now()}` });
      if (tries < 1) { tries += 1; again(); return; }
    } catch (error) { text = host.explain(error); }
    if (coming || shown || edge < 0) return;
    fill(element, h('div', { class: 'fo-note' }, icon('triangle-exclamation-point'), h('p', {}, text), button({ label: t('Try again'), icon: 'refresh-cw', onClick: again })));
  };
  const again = () => { edge = -1; load(); };
  const load = () => {
    if (!width) return;
    const wanted = wantedEdge(book, at, width, original());
    // A larger picture is there already, or this is the largest one.
    if (edge === wanted || (edge === 0 && !book.drawn) || (edge > 0 && wanted > 0 && wanted < edge)) return;
    edge = wanted;
    const next = h('img', { class: 'private', alt: t`Page ${at + 1} of ${book.sizes.length}`, draggable: false, decoding: 'async' });
    coming = next;
    next.onload = () => { if (coming !== next) return; coming = null; shown = next; fill(element, next); measured(book, at, next); };
    next.onerror = () => { if (coming !== next) return; coming = null; if (!shown) void failed(); };
    if (!shown) fill(element, icon('loader-circle', 'spinner'));
    next.src = pageUrl(host, book, at, edge);
  };
  return {
    element, book, at, load,
    resize: (nextWidth, nextHeight) => { width = nextWidth; element.style.width = `${nextWidth}px`; element.style.height = `${nextHeight}px`; },
    unload: () => { if (coming) coming.removeAttribute('src'); coming = shown = null; edge = -1; tries = 0; fill(element); },
  };
}
