/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What the parts of the page share: what the server tells, signs for files, and the bar that shows every connection.

import { many, number, t } from '../../kit/i18n.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {{ id: number, name: string, host: string, size: number, loaded: number, state: 'waiting' | 'paused' | 'done' | 'failed', note: string, login: boolean, checksum: string, checked: '' | 'right' | 'wrong',
 *   limit: number, kind: string, plain: boolean, here: boolean, ready: boolean, saved: string, unpacked: string, archive: boolean, seen: { id: string, name: string } | null }} Item ``seen`` is the addon that shows it, such as the Gallery
 * @typedef {{ id: number, name: string, place: string, items: Item[] }} Package
 * @typedef {{ loaded: number, size: number, speed: number, doing: 'resolving' | 'loading' | 'waiting' | 'checking' | 'unpacking', connections: number, parts: [number, number, number][] }} Now ``parts`` have a start, a position and an end
 * @typedef {{ id: number, url: string, from: string, name: string, size: number, checksum: string, state: 'new' | 'ready' | 'page' | 'refused', page: boolean, error: string, login: boolean, maybe: boolean, chosen: boolean,
 *   host: string, kind: string, archive: boolean, plain: boolean }} Link ``from`` is the page on which the file was found, ``maybe`` a link that the page only has among others
 * @typedef {{ id: number, name: string, job: string, links: Link[] }} Batch ``job`` is the search that runs
 * @typedef {{ version: number, running: boolean, speed: number, now: Record<string, Now>, history?: number[], peak?: number, packages: Package[], batches: Batch[] }} State
 */

/** @type {Record<string, string>} */
const SIGNS = { image: 'image', video: 'film', audio: 'music', text: 'file-text', document: 'file-text', table: 'file-text', subtitle: 'file-text', book: 'book-open', ebook: 'book-open-text', deck: 'layers', calendar: 'calendar' };

/** The sign for a kind of file, and a name for its colour. @param {{ kind: string, archive: boolean, page?: boolean }} file @returns {[string, string]} */
export function signOf({ kind, archive, page }) {
  if (page) return ['globe', 'page'];
  if (archive) return ['file-archive', 'archive'];
  return [SIGNS[kind] || 'file', ['image', 'video', 'audio'].includes(kind) ? kind : SIGNS[kind] ? 'text' : 'other'];
}

/** @param {number} seconds */
export function duration(seconds) {
  for (const [length, say] of /** @type {[number, (count: number) => string][]} */ ([
    [86400, count => many(count, '{n} day', '{n} days')], [3600, count => many(count, '{n} hour', '{n} hours')], [60, count => many(count, '{n} minute', '{n} minutes')]])) {
    const count = Math.round(seconds / length);
    if (count >= 1) return say(count);
  }
  return t('less than a minute');
}

/** @param {number} part from 0 to 1 */
export const percent = part => number(Math.floor(Math.min(1, Math.max(0, part)) * 100) / 100, { style: 'percent' });

/** Change a text only if it is another one, so that nothing is drawn or read out again. @param {Element} element @param {string} text */
export const say = (element, text) => { if (element.textContent !== text) element.textContent = text; };

/** Show exactly these elements, without taking the focus away from one that stays. @param {HTMLElement} list @param {HTMLElement[]} elements */
export function arrange(list, elements) {
  if (elements.length === list.children.length && elements.every((element, index) => list.children[index] === element)) return;
  const focused = document.activeElement;
  list.replaceChildren(...elements);
  if (focused instanceof HTMLElement && list.contains(focused)) focused.focus({ preventScroll: true });
}

/**
 * How far a file is. With several connections, each piece of the file fills on its own.
 * @param {Host} host
 */
export function createBar({ h }) {
  const element = h('div', { class: 'fetch-bar', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100 });
  /** @type {{ element: HTMLElement, inside: HTMLElement }[]} */
  const pieces = [];
  return {
    element,
    /** @param {{ name: string, size: number, loaded: number, parts?: [number, number, number][], busy: boolean }} now ``busy`` says that something moves, even if nobody knows how far it is */
    draw: ({ name, size, loaded, parts = [], busy }) => {
      const known = size > 0;
      const shown = /** @type {[number, number, number][]} */ (known && parts.length > 1 ? parts : [[0, known ? loaded : busy ? 1 : 0, known ? size : 1]]);
      while (pieces.length > shown.length) pieces.pop()?.element.remove();
      while (pieces.length < shown.length) {
        const inside = h('span'), piece = h('span', {}, inside);
        pieces.push({ element: piece, inside });
        element.append(piece);
      }
      shown.forEach(([start, at, end], index) => {
        const { element: piece, inside } = pieces[index];
        piece.style.flexGrow = String(Math.max(1, Math.round((end - start) / (known ? size : 1) * 1000)));
        inside.style.scale = `${end > start ? Math.min(1, (at - start) / (end - start)) : 1} 1`;
      });
      element.setAttribute('aria-label', name);
      if (known) element.setAttribute('aria-valuenow', String(Math.floor(Math.min(1, loaded / size) * 100))); else element.removeAttribute('aria-valuenow');
      element.classList.toggle('moving', busy && shown.length === 1);
      element.classList.toggle('unknown', busy && !known);
    },
  };
}

/** @param {Host} host @param {string} value @param {(value: string) => Promise<unknown>} save */
export function askSum(host, value, save) {
  return host.askText({ title: t('Checksum'), label: t('SHA-256 or MD5'), value, confirm: t('Use it'), maxLength: 200, help: t('A long row of digits and letters from a to f. Copy it from the website that offers the file.') }, async text => {
    const sum = text.trim().toLowerCase();
    if (!/^([0-9a-f]{64}|[0-9a-f]{32})$/.test(sum)) throw new Error(t('This is not a SHA-256 or MD5 checksum. They have 64 or 32 characters: digits, and letters from a to f.'));
    await save(sum);
  });
}
